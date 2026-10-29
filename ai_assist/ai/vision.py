# ai_assist/ai/vision.py
# Getting a bill in front of the model, and nothing more.
#
# What the model is told to look for, and how its answer becomes an instruction
# the agent can act on, moved to the control plane. What is left here is the
# one part that genuinely belongs on this machine: a PDF has to become an image
# before anything can look at it, and rendering page one with poppler is plain
# work with no product in it. Sending a whole PDF upstream to render it there
# would cost bandwidth for nothing.
#
# Nothing is stored. The temp directory goes before this function returns.

import base64
import os
import re
import shutil
import subprocess
import tempfile

import frappe


def pdf_first_page_to_data_url(pdf_b64):
	if not shutil.which("pdftoppm"):
		frappe.throw("PDF support needs poppler-utils (pdftoppm) installed on the server.")
	d = tempfile.mkdtemp(prefix="ai-assist-pdf-")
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


def read(image_data_url):
	"""A data URL (image or PDF) → {extracted, message}, decided upstream."""
	from ai_assist.ai import brain

	m = re.match(r"^data:application/pdf;base64,(.+)$", image_data_url or "", re.S)
	if m:
		image_data_url = pdf_first_page_to_data_url(m.group(1))
	elif not re.match(r"^data:image/[a-zA-Z+]+;base64,", image_data_url or ""):
		frappe.throw("Upload an image or PDF of the invoice/receipt.")

	out = brain.read_document(image_data_url)
	return out.get("extracted") or {}, out.get("message") or ""
