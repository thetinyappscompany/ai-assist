# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A site restored from a backup, or moved to another server.

Such a site usually comes back with a new encryption key, and then nothing it
saved in secret can be read: the key that connects it to AI Assist, each
person's own key, the WhatsApp gateway's. The data is all still there. The
site has an account, a plan and credits, and no way to prove it.

Three things are promised about that state. Nobody is shown the framework's
technical dialog on every page for something they cannot fix. The site says
what happened, in words, to the person who can fix it. And that person can put
the site's key back in, without registering twice and without losing the
account.
"""

import unittest
from unittest import mock

import frappe
from cryptography.fernet import Fernet
from frappe.utils.password import set_encrypted_password

from ai_assist import api, sealed
from ai_assist.ai import enrol, licence

SETTINGS = "AI Assist Settings"
THE_KEY = "the-key-this-site-was-issued"
CLERK = "restored-clerk@example.com"


def restored():
	"""The site as it is after a restore: a different encryption key from the one it saved with."""
	return mock.patch("frappe.utils.password.get_encryption_key", return_value=Fernet.generate_key().decode())


def a_real_request():
	"""The licence check is skipped under the test runner. These tests are about that check."""
	return mock.patch.dict(frappe.flags, {"in_test": False})


def the_server_says(**state):
	return mock.patch.object(licence, "ask", return_value=state)


class _Base(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.local.message_log = []
		set_encrypted_password(SETTINGS, SETTINGS, THE_KEY, "control_token")
		frappe.db.set_single_value(SETTINGS, "control_site", "restored.example.com")
		# Nothing here is ever sent: every test answers for the licence server itself.
		was = frappe.conf.get("ai_assist_control_url")
		frappe.conf.ai_assist_control_url = "https://licence.invalid"
		self.addCleanup(frappe.conf.update, {"ai_assist_control_url": was})
		licence.clear_cache()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.local.message_log = []
		licence.clear_cache()


class TestReadingWhatCanNoLongerBeRead(_Base):
	def test_a_secret_that_can_be_read_is_read(self):
		self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), THE_KEY)
		self.assertFalse(sealed.unreadable(SETTINGS, SETTINGS, "control_token"))

	def test_after_a_restore_it_is_simply_not_there_and_nobody_is_shown_a_dialog(self):
		with restored():
			self.assertIsNone(sealed.read(SETTINGS, SETTINGS, "control_token"))
			self.assertTrue(sealed.unreadable(SETTINGS, SETTINGS, "control_token"))
		self.assertEqual(frappe.local.message_log, [])

	def test_what_was_already_being_said_to_the_person_is_kept(self):
		frappe.msgprint("Saved")
		with restored():
			sealed.read(SETTINGS, SETTINGS, "control_token")
		self.assertEqual(len(frappe.local.message_log), 1)

	def test_a_secret_that_was_never_saved_is_not_one_that_was_lost(self):
		self.assertIsNone(sealed.read(SETTINGS, SETTINGS, "no_such_field"))
		with restored():
			self.assertFalse(sealed.unreadable(SETTINGS, SETTINGS, "no_such_field"))
			self.assertFalse(sealed.unreadable("User", "nobody@example.com", "api_secret"))


class TestTheSiteSaysWhatHappened(_Base):
	def test_it_is_told_apart_from_a_site_that_was_never_connected(self):
		with a_real_request(), restored():
			state = licence.check(force=True)
		self.assertEqual((state["ok"], state["reason"]), (False, "key_unreadable"))
		self.assertIn("restored or moved", state["message"])

		frappe.db.delete("__Auth", {"doctype": SETTINGS, "fieldname": "control_token"})
		with a_real_request():
			state = licence.check(force=True)
		self.assertEqual(state["reason"], "not_configured")

	def test_a_question_gets_that_sentence_and_no_dialog(self):
		with a_real_request(), restored():
			out = api.desk_chat(message="Hello", history=[], agent="analyst")
		self.assertIn("restored or moved", out["reply"])
		self.assertEqual(frappe.local.message_log, [])

	def test_the_setup_page_is_told_the_key_was_lost(self):
		with a_real_request(), restored():
			status = enrol.status()
		self.assertEqual((status["connected"], status["key_lost"]), (False, True))
		self.assertEqual(frappe.local.message_log, [])

	def test_a_healthy_site_is_not_told_so(self):
		reads = mock.patch.object(enrol, "_access_state", return_value={"status": "Connected"})
		with a_real_request(), the_server_says(ok=True, reason=None), reads:
			status = enrol.status(recheck=1)
		self.assertEqual((status["connected"], status["key_lost"]), (True, False))


class TestPuttingTheKeyBack(_Base):
	def test_the_sites_own_key_reconnects_it_without_registering_again(self):
		with a_real_request(), restored(), the_server_says(ok=True, reason=None, plan="Standard") as asked:
			with mock.patch("requests.post") as registering:
				out = enrol.use_key(key=f"  {THE_KEY}  ")
				self.assertTrue(out["ok"] and out["working"])
				self.assertNotIn(THE_KEY, str(out))
				# Asked about the name this site was registered under, not a new one.
				asked.assert_called_once_with("restored.example.com", THE_KEY)
				registering.assert_not_called()
				# And it can read what it has just been given.
				self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), THE_KEY)
				self.assertTrue(enrol.already_connected())
				self.assertEqual(licence.check(force=True)["ok"], True)
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "model_managed"), 1)

	def test_a_key_that_is_valid_but_out_of_credits_is_still_this_sites_key(self):
		with a_real_request(), restored(), the_server_says(ok=False, reason="no_credits"):
			out = enrol.use_key(key=THE_KEY)
			self.assertEqual((out["ok"], out["working"]), (True, False))
			self.assertTrue(enrol.already_connected())

	def test_somebody_elses_key_or_a_mistyped_one_changes_nothing(self):
		with a_real_request(), restored(), the_server_says(ok=False, reason="invalid_key"):
			with self.assertRaises(frappe.ValidationError) as refused:
				enrol.use_key(key="not-this-sites-key")
			self.assertIn("restored.example.com", str(refused.exception))
			self.assertFalse(enrol.already_connected())
			self.assertTrue(licence.key_unreadable())

	def test_a_key_that_could_not_be_checked_is_not_kept(self):
		with a_real_request(), restored(), mock.patch.object(licence, "ask", side_effect=OSError("no route")):
			self.assertRaises(frappe.ValidationError, enrol.use_key, key=THE_KEY)
			self.assertFalse(enrol.already_connected())

	def test_what_is_pasted_has_to_look_like_a_key(self):
		with a_real_request(), restored(), the_server_says(ok=True) as asked:
			for pasted in (None, "", "   ", "two words", "x" * 201, "line\nbreak"):
				with self.subTest(pasted=pasted):
					self.assertRaises(frappe.ValidationError, enrol.use_key, key=pasted)
			asked.assert_not_called()

	def test_a_site_whose_key_works_keeps_it(self):
		with a_real_request(), the_server_says(ok=True, reason=None) as asked:
			out = enrol.use_key(key="another-sites-key")
		self.assertTrue(out["already"])
		self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), THE_KEY)
		# Asked once, about the key it already had. The pasted one was never tried.
		asked.assert_called_once_with("restored.example.com", THE_KEY)

	def test_a_site_whose_key_was_replaced_by_the_supplier_can_take_the_new_one(self):
		def says(site, token):
			return {"ok": token == "the-new-key", "reason": None if token == "the-new-key" else "invalid_key"}

		with a_real_request(), mock.patch.object(licence, "ask", side_effect=says):
			out = enrol.use_key(key="the-new-key")
			self.assertTrue(out["working"])
			self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), "the-new-key")

	def test_only_someone_who_runs_the_site_may_do_it(self):
		if not frappe.db.exists("User", CLERK):
			frappe.get_doc(
				{"doctype": "User", "email": CLERK, "first_name": "Clerk", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.set_user(CLERK)
		with a_real_request(), restored(), the_server_says(ok=True) as asked:
			self.assertRaises(frappe.PermissionError, enrol.use_key, key=THE_KEY)
			asked.assert_not_called()

	def test_it_cannot_be_done_by_following_a_link(self):
		self.assertEqual(frappe.allowed_http_methods_for_whitelisted_func[enrol.use_key], ["POST"])


class TestOtherSecretsAfterARestore(_Base):
	def test_a_persons_own_key_is_issued_afresh_without_a_dialog(self):
		from ai_assist.ai import brain

		user = frappe.get_doc("User", "Administrator")
		user.api_key = user.api_key or frappe.generate_hash(length=15)
		user.api_secret = "the-old-secret"
		user.save(ignore_permissions=True)
		with restored(), mock.patch.object(frappe.db, "commit"):
			key, secret = brain._keypair("Administrator")
			self.assertEqual(key, user.api_key)
			self.assertNotEqual(secret, "the-old-secret")
			self.assertEqual(sealed.read("User", "Administrator", "api_secret"), secret)
		self.assertEqual(frappe.local.message_log, [])
