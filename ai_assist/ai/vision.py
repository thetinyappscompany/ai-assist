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
# the bill" should not be told to go and talk to a sysadmin. poppler is still
# used where it happens to be sitting on the machine, as a second way through.
#
# Nothing is stored. The pdfium path never touches disk at all.

import base64
import io
import os
import re
import shutil
import subprocess
import tempfile

import frappe
from frappe import _

DPI = 150


def _render_pdfium(data):
	"""Page one as PNG bytes, in this process. None if the wheel isn't here."""
	try:
		import pypdfium2
	except ImportError:
		return None

	try:
		pdf = pypdfium2.PdfDocument(data)
	except Exception:
		frappe.throw(_("Couldn't open that PDF. It may be password-protected or damaged."))

	try:
		if len(pdf) < 1:
			frappe.throw(_("That PDF has no pages in it."))
		bitmap = pdf[0].render(scale=DPI / 72)
		buf = io.BytesIO()
		bitmap.to_pil().convert("RGB").save(buf, format="PNG")
		return buf.getvalue()
	finally:
		pdf.close()


def _render_poppler(data):
	"""The same page, for a machine that already has poppler. None if it doesn't."""
	if not shutil.which("pdftoppm"):
		return None
	d = tempfile.mkdtemp(prefix="ai-assist-pdf-")
	try:
		src = os.path.join(d, "in.pdf")
		with open(src, "wb") as f:
			f.write(data)
		subprocess.run(
			["pdftoppm", "-png", "-r", str(DPI), "-f", "1", "-l", "1", src, os.path.join(d, "page")],
			timeout=25,
			check=True,
			capture_output=True,
		)
		pngs = sorted(f for f in os.listdir(d) if f.endswith(".png"))
		if not pngs:
			return None
		with open(os.path.join(d, pngs[0]), "rb") as f:
			return f.read()
	except (subprocess.SubprocessError, OSError):
		return None
	finally:
		shutil.rmtree(d, ignore_errors=True)


def pdf_first_page_to_data_url(pdf_b64):
	try:
		data = base64.b64decode(pdf_b64)
	except Exception:
		frappe.throw(_("That attachment didn't arrive in one piece. Try sending it again."))
	if not data:
		frappe.throw(_("That attachment arrived empty."))

	png = _render_pdfium(data)
	if png is None:
		png = _render_poppler(data)
	if not png:
		frappe.throw(
			_(
				"This site can't turn a PDF into a picture yet. Send a photo or screenshot of "
				"the bill instead, or ask whoever runs the site to install pypdfium2."
			)
		)
	return "data:image/png;base64," + base64.b64encode(png).decode()


def read(image_data_url):
	"""A data URL (image or PDF) → {extracted, message}, decided upstream."""
	from ai_assist.ai import brain

	m = re.match(r"^data:application/pdf;base64,(.+)$", image_data_url or "", re.S)
	if m:
		image_data_url = pdf_first_page_to_data_url(m.group(1))
	elif not re.match(r"^data:image/[a-zA-Z+]+;base64,", image_data_url or ""):
		frappe.throw(_("Upload an image or PDF of the invoice/receipt."))

	out = brain.read_document(image_data_url)
	return out.get("extracted") or {}, out.get("message") or ""
