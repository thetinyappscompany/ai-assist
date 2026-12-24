# ai_assist/ai/vision.py
# Getting a bill in front of the model, and nothing more.
#
# What the model is told to look for, and how its answer becomes an instruction
# the agent can act on, moved to the control plane. What is left here is the
# one part that genuinely belongs on this machine: a PDF has to become an image
# before anything can look at it, and rendering page one is plain work with no
# product in it. Sending a whole PDF upstream to render it there would cost
# bandwidth for nothing.
#
# That rendering now happens inside this process. pypdfium2 carries its own
# engine in the wheel, so a site needs nothing but Python installed to attach a
# bill. That matters because the bench image on Frappe Cloud is not ours to add
# system packages to, and a customer who has just been sold "send it a photo of
# the bill" should not be told to go and talk to a sysadmin.
#
# Reading stores nothing and touches no disk: the PDF is read from memory and
# the picture is written to memory. No other program is started. The file
# itself is kept only once a document is made from it, attached to that
# document: see ai_assist.held_upload.

import base64
import io
import re

import frappe
from frappe import _

DPI = 150


def _render_pdfium(data):
	"""(page one as PNG bytes, how many pages there are), in this process.

	(None, 0) if the wheel isn't here.
	"""
	try:
		import pypdfium2
	except ImportError:
		return None, 0

	try:
		pdf = pypdfium2.PdfDocument(data)
	except Exception:
		frappe.throw(_("Couldn't open that PDF. It may be password-protected or damaged."))

	try:
		if len(pdf) < 1:
			frappe.throw(_("That PDF has no pages in it."))
		pages = len(pdf)
		bitmap = pdf[0].render(scale=DPI / 72)
		buf = io.BytesIO()
		bitmap.to_pil().convert("RGB").save(buf, format="PNG")
		return buf.getvalue(), pages
	finally:
		pdf.close()


def pdf_first_page_to_data_url(pdf_b64):
	return first_page(pdf_b64)[0]


def first_page(pdf_b64):
	"""(page one as a picture, how many pages the PDF has)."""
	try:
		data = base64.b64decode(pdf_b64)
	except Exception:
		frappe.throw(_("That attachment didn't arrive in one piece. Try sending it again."))
	if not data:
		frappe.throw(_("That attachment arrived empty."))

	png, pages = _render_pdfium(data)
	if not png:
		frappe.throw(
			_(
				"This site can't turn a PDF into a picture yet. Send a photo or screenshot of "
				"the bill instead, or ask whoever runs the site to install pypdfium2."
			)
		)
	return "data:image/png;base64," + base64.b64encode(png).decode(), pages


def read(image_data_url):
	"""A data URL (image or PDF) → {extracted, message}, decided upstream.

	Only the first page of a PDF is read. When there are more, `extracted`
	says so in `pages`, so that nobody downstream presents the lines of page
	one as the whole bill: the rest of the lines, and often the total, are on
	the pages after it.
	"""
	from ai_assist.ai import brain

	pages = 1
	m = re.match(r"^data:application/pdf;base64,(.+)$", image_data_url or "", re.S)
	if m:
		image_data_url, pages = first_page(m.group(1))
	elif not re.match(r"^data:image/[a-zA-Z+]+;base64,", image_data_url or ""):
		frappe.throw(_("Upload an image or PDF of the invoice/receipt."))

	out = brain.read_document(image_data_url)
	extracted = out.get("extracted") or {}
	if isinstance(extracted, dict) and pages and pages > 1:
		extracted["pages"] = int(pages)
	return extracted, out.get("message") or ""
