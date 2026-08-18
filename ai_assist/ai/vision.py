# ai_assist/ai/vision.py
# Invoice/receipt extraction: image or PDF → structured fields → a chat message that
# drives the normal CoWork flow. PDFs are rendered (page 1) via poppler's pdftoppm.
# Nothing is stored — temp files are removed immediately.

import base64
import json
import os
import re
import shutil
import subprocess
import tempfile

import frappe

from ai_assist.ai import providers

PROMPT = """You extract a business document to record in the RECIPIENT's ERPNext.
Return ONLY JSON:
{"doc_kind":"purchase_invoice|sales_invoice|quotation|purchase_order|receipt|unknown","party":"the OTHER company",
 "party_role":"supplier|customer","bill_no":"their invoice/bill number","bill_date":"YYYY-MM-DD",
 "currency":"INR","lines":[{"item":"description","qty":1,"rate":0,"hsn":"HSN/SAC if shown"}],
 "grand_total":0,"notes":""}
Rules:
- A bill the recipient RECEIVED from a vendor (vendor name/GSTIN at the TOP, "Bill To" = the
  recipient) is "purchase_invoice"; party = the VENDOR (the issuer), party_role = "supplier".
- An invoice the recipient ISSUED to a customer is "sales_invoice"; party = that customer.
- A QUOTATION / PROFORMA / ESTIMATE (says "Quotation", "Quote", "Valid Until", "Quote For")
  is doc_kind "quotation" — it is NOT an invoice; never label it purchase_invoice or
  sales_invoice. A PURCHASE ORDER is "purchase_order".
- "party" is ALWAYS the other company — never the recipient.
- Transcribe EVERY line with quantity and UNIT rate (NOT the line total). null if unknown.
- Never invent values."""


def pdf_first_page_to_data_url(pdf_b64):
	if not shutil.which("pdftoppm"):
		frappe.throw("PDF support needs poppler-utils (pdftoppm) installed on the server.")
	d = tempfile.mkdtemp(prefix="erpera-pdf-")
	try:
		src = os.path.join(d, "in.pdf")
		with open(src, "wb") as f:
			f.write(base64.b64decode(pdf_b64))
		subprocess.run(
			["pdftoppm", "-png", "-r", "150", "-f", "1", "-l", "1", src, os.path.join(d, "page")],
			timeout=25,
			check=True,
			capture_output=True,
		)
		pngs = [f for f in os.listdir(d) if f.endswith(".png")]
		if not pngs:
			frappe.throw("Couldn't read that PDF — try a clearer scan or an image.")
		with open(os.path.join(d, pngs[0]), "rb") as f:
			return "data:image/png;base64," + base64.b64encode(f.read()).decode()
	finally:
		shutil.rmtree(d, ignore_errors=True)


def extract(image_data_url):
	"""data URL (image/* or application/pdf) → structured dict."""
	m = re.match(r"^data:application/pdf;base64,(.+)$", image_data_url, re.S)
	if m:
		image_data_url = pdf_first_page_to_data_url(m.group(1))
	elif not re.match(r"^data:image/[a-zA-Z+]+;base64,", image_data_url):
		frappe.throw("Upload an image or PDF of the invoice/receipt.")

	text = providers.vision(image_data_url, PROMPT)
	jm = re.search(r"\{[\s\S]*\}", text or "")
	if not jm:
		frappe.throw("Couldn't read the document.")
	raw = json.loads(jm.group(0))
	lines = []
	for l in raw.get("lines") or []:
		item = str(l.get("item") or l.get("description") or "").strip()[:140]
		if not item:
			continue
		hsn = re.sub(r"[^0-9]", "", str(l.get("hsn") or ""))[:8]
		lines.append(
			{
				"item": item,
				"qty": float(l.get("qty") or 1),
				"rate": float(l.get("rate") or 0),
				**({"hsn": hsn} if hsn else {}),
			}
		)
	bill_date = str(raw.get("bill_date") or "")
	return {
		"doc_kind": str(raw.get("doc_kind") or "unknown"),
		"party": raw.get("party") or None,
		"party_role": raw.get("party_role") if raw.get("party_role") in ("supplier", "customer") else None,
		"bill_no": raw.get("bill_no") or None,
		"bill_date": bill_date if re.match(r"^\d{4}-\d{2}-\d{2}$", bill_date) else None,
		"currency": raw.get("currency") or None,
		"grand_total": float(raw.get("grand_total") or 0) or None,
		"notes": raw.get("notes") or None,
		"lines": lines,
	}


def to_message(v):
	"""Extraction → the chat message that drives the normal draft flow."""
	if v.get("doc_kind") in ("quotation", "purchase_order", "unknown"):
		label = {"quotation": "QUOTATION", "purchase_order": "PURCHASE ORDER"}.get(v.get("doc_kind"), "document")
		parts = [f"I uploaded a {label}"]
		if v.get("bill_no"):
			parts.append(f"number {v['bill_no']}")
		if v.get("party"):
			parts.append(f"from {v['party']}")
		if v.get("bill_date"):
			parts.append(f"dated {v['bill_date']}")
		lines = "; ".join(
			f"{l['item']} qty {l['qty']:g} rate {l['rate']:g}" for l in v.get("lines") or []
		)
		if lines:
			parts.append(f"with lines: {lines}")
		parts.append(
			"— this is NOT an invoice, so do not create one. Summarize it and ask me what "
			"I want to do with it (e.g. record a Supplier Quotation draft, or nothing)."
		)
		return " ".join(parts)
	sales = v.get("doc_kind") == "sales_invoice" or v.get("party_role") == "customer"
	kind = "sales invoice" if sales else "purchase invoice"
	party_word = "customer" if sales else "supplier"
	parts = [f"Create a {kind}"]
	if v.get("party"):
		parts.append(f"for {party_word} {v['party']}")
	if v.get("bill_no"):
		parts.append(f"bill no {v['bill_no']}")
	if v.get("bill_date"):
		parts.append(f"dated {v['bill_date']}")
	lines = "; ".join(
		f"{l['item']} qty {l['qty']:g} rate {l['rate']:g}" + (f" hsn {l['hsn']}" if l.get("hsn") else "")
		for l in v.get("lines") or []
	)
	if lines:
		parts.append(f"with lines: {lines}")
	return " ".join(parts)
