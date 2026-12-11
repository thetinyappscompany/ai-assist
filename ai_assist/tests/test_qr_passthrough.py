# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

from frappe.tests.utils import FrappeTestCase

from ai_assist.whatsapp import api as wa

PNG = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="


class TestQrDataUrl(FrappeTestCase):
	"""A gateway may hand back the pairing string or a picture of it."""

	def test_a_pairing_string_is_rendered_here(self):
		out = wa.qr_data_url("2@abcdef,ghijkl,mnopqr==")
		self.assertTrue(out.startswith("data:image/svg+xml;base64,"))

	def test_a_rendered_code_is_passed_straight_through(self):
		"""Re-encoding a picture makes a QR of its own base64, which scans as nothing."""
		self.assertEqual(wa.qr_data_url(PNG), PNG)

	def test_nothing_in_still_renders_rather_than_crashing(self):
		self.assertTrue(wa.qr_data_url("").startswith("data:image/svg+xml;base64,"))
