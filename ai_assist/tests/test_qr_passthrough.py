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

	def test_only_a_picture_is_passed_through_as_one(self):
		"""What a gateway sends is put on an administrator's screen."""
		for sent in (
			'data:image/png;base64,AAAA" onerror="alert(1)',
			"data:image/png;base64,AAAA' onerror='alert(1)",
			"data:image/png;base64,AAAA><script>alert(1)</script>",
			"data:text/html;base64,PHNjcmlwdD5hbGVydCgxKTwvc2NyaXB0Pg==",
			"data:text/html,<script>alert(1)</script>",
			"data:image/svg+xml;base64,PHN2ZyBvbmxvYWQ9ImFsZXJ0KDEpIi8+",
			"data:image/png;base64,",
			"data:image/png;base64,AAAA BBBB",
			"data:",
			"data:image/png;base64," + "A" * (wa.MAX_PICTURE_CHARS + 1),
		):
			self.assertEqual(wa.qr_data_url(sent), "", sent[:60])

	def test_the_kinds_of_picture_a_gateway_may_send(self):
		for kind in ("png", "jpeg", "gif", "webp"):
			sent = f"data:image/{kind};base64,iVBORw0KGgoAAAANSUhEUg=="
			self.assertEqual(wa.qr_data_url(sent), sent)

	def test_a_pairing_string_cannot_be_dressed_as_a_picture_by_its_case(self):
		# Not a data URL to us, so it is drawn as a code like any other string.
		self.assertTrue(wa.qr_data_url("DATA:image/png;base64,AAAA").startswith("data:image/svg+xml;base64,"))
