# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A site restored from a backup, or moved to another server.

Such a site usually comes back with a new encryption key, and then nothing it
saved in secret can be read: the key that connects it to AI Assist, each
person's own key, the WhatsApp gateway's. The data is all still there. The
site has an account, a plan and credits, and no way to prove it.

Four things are promised about that state. Nobody is shown the framework's
technical dialog on every page for something they cannot fix. The site says
what happened, in words. It gets its key back by itself, by proving to the
licence server that it still answers at its own address, which a copy of the
site running somewhere else cannot do. And where that is not possible, an
administrator can put the key back by hand, without registering twice and
without losing the account.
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
RECONNECT = "ai_assist.ai.enrol.reconnect_if_lost"


class _Answer:
	"""What the licence server sent back."""

	def __init__(self, message=None, status=200, refusal=None):
		self.status_code = status
		self.ok = status == 200
		self._body = {"message": message} if message is not None else {}
		if refusal:
			self._body["_server_messages"] = frappe.as_json([frappe.as_json({"message": refusal})])

	def json(self):
		return self._body


def the_licence_server(answer, seen=None):
	"""Stands in for the licence server. Records what it was sent and where."""

	def post(url, json=None, timeout=None, **kw):
		if seen is not None:
			seen.append((url, json))
		return answer(url, json) if callable(answer) else answer

	return mock.patch("requests.post", side_effect=post)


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
		self._forget()
		# Getting the key back is started in the background and saved at once.
		# Here the job is only counted, and nothing outlives the test.
		queued = mock.patch.object(frappe, "enqueue")
		self.queued = queued.start()
		self.addCleanup(queued.stop)
		saved = mock.patch.object(frappe.db, "commit")
		saved.start()
		self.addCleanup(saved.stop)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.local.message_log = []
		licence.clear_cache()
		self._forget()

	def _forget(self):
		for key in (enrol._PROOF, enrol._ASKED, enrol._REFUSED):
			frappe.cache().delete_value(key)

	def reconnects_queued(self):
		return [c for c in self.queued.call_args_list if c.args and c.args[0] == RECONNECT]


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
		self.assertEqual(list(frappe.allowed_http_methods_for_whitelisted_func[enrol.use_key]), ["POST"])


class TestItReconnectsByItself(_Base):
	def test_a_question_on_a_restored_site_starts_getting_the_key_back_once(self):
		with a_real_request(), restored():
			out = api.desk_chat(message="Hello", history=[], agent="analyst")
			self.assertIn("reconnecting by itself", out["reply"])
			self.assertEqual(len(self.reconnects_queued()), 1)
			licence.clear_cache()
			api.desk_chat(message="Hello again", history=[], agent="analyst")
			self.assertEqual(len(self.reconnects_queued()), 1)

	def test_opening_the_setup_page_starts_it_too(self):
		with a_real_request(), restored():
			enrol.status()
		self.assertEqual(len(self.reconnects_queued()), 1)

	def test_a_working_site_and_one_never_connected_start_nothing(self):
		reads = mock.patch.object(enrol, "_access_state", return_value={"status": "Connected"})
		with a_real_request(), the_server_says(ok=True, reason=None), reads:
			licence.check(force=True)
			enrol.status(recheck=1)
		frappe.db.delete("__Auth", {"doctype": SETTINGS, "fieldname": "control_token"})
		with a_real_request():
			licence.check(force=True)
			enrol.status(recheck=1)
			self.assertIsNone(enrol.reconnect_if_lost())
		self.assertEqual(self.reconnects_queued(), [])

	def test_it_is_looked_at_every_hour(self):
		from ai_assist import hooks

		self.assertIn(RECONNECT, hooks.scheduler_events["hourly"])

	def test_the_site_proves_itself_with_a_value_only_it_holds(self):
		seen, said_while_open = [], []

		def answers(url, sent):
			# The licence server puts the value back to the site while the question is open.
			said_while_open.append(enrol.confirm(proof=sent["proof"])["ok"])
			said_while_open.append(enrol.confirm(proof="x" * 43)["ok"])
			return _Answer({"ok": True, "site": "restored.example.com", "token": "a-new-key"})

		with restored(), the_licence_server(answers, seen):
			out = enrol.reconnect()
			self.assertEqual(out, {"ok": True})
			self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), "a-new-key")
			self.assertTrue(enrol.already_connected())

		url, sent = seen[0]
		self.assertTrue(url.endswith("/api/method/ai_assist_control.api.reissue"))
		self.assertEqual(sent["site"], "restored.example.com")
		self.assertGreaterEqual(len(sent["proof"]), 32)
		self.assertEqual(said_while_open, [True, False])
		# Once it is over the value proves nothing to anybody.
		self.assertFalse(enrol.confirm(proof=sent["proof"])["ok"])
		frappe.db.commit.assert_called()

	def test_with_no_question_open_nothing_is_confirmed(self):
		for offered in (None, "", "anything-at-all"):
			with self.subTest(offered=offered):
				self.assertEqual(enrol.confirm(proof=offered), {"ok": False})

	def test_the_question_is_only_ever_put_by_the_licence_server(self):
		self.assertEqual(list(frappe.allowed_http_methods_for_whitelisted_func[enrol.confirm]), ["POST"])
		self.assertIn(enrol.confirm, frappe.guest_methods)
		self.assertNotIn(enrol.reconnect_now, frappe.guest_methods)
		self.assertNotIn(enrol.use_key, frappe.guest_methods)

	def test_a_copy_of_the_site_is_refused_and_then_waits_a_day(self):
		seen = []
		no = _Answer(status=417, refusal="We could not confirm that this request came from that site.")
		with restored(), the_licence_server(no, seen):
			self.assertEqual(enrol.reconnect_if_lost(), {"ok": False, "reason": "refused"})
			self.assertFalse(enrol.already_connected())
			# The hourly look, and a question asked, do not try again today.
			self.assertIsNone(enrol.reconnect_if_lost())
			self.assertFalse(enrol.reconnect_soon())
			self.assertEqual(len(seen), 1)
			# An administrator pressing the button is another matter.
			self.assertRaises(frappe.ValidationError, enrol.reconnect_now)
			self.assertEqual(len(seen), 2)

	def test_a_licence_server_that_cannot_be_reached_is_asked_again_next_time(self):
		down = mock.patch("requests.post", side_effect=OSError("no route"))
		with restored(), down as posted:
			self.assertEqual(enrol.reconnect_if_lost(), {"ok": False, "reason": "unreachable"})
			self.assertEqual(enrol.reconnect_if_lost(), {"ok": False, "reason": "unreachable"})
			self.assertEqual(posted.call_count, 2)
			with self.assertRaises(frappe.ValidationError) as told:
				enrol.reconnect_now()
			self.assertIn("Could not reach", str(told.exception))

	def test_an_administrator_can_have_it_done_at_once(self):
		yes = _Answer({"ok": True, "site": "restored.example.com", "token": "a-new-key"})
		with restored(), the_licence_server(yes):
			out = enrol.reconnect_now()
			self.assertTrue(out["ok"])
			self.assertNotIn("a-new-key", str(out))
			self.assertTrue(enrol.already_connected())
			self.assertTrue(enrol.reconnect_now()["already"])

	def test_only_someone_who_runs_the_site_may_press_it(self):
		if not frappe.db.exists("User", CLERK):
			frappe.get_doc(
				{"doctype": "User", "email": CLERK, "first_name": "Clerk", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		frappe.set_user(CLERK)
		with restored(), the_licence_server(_Answer({"ok": True, "token": "a-new-key"})) as posted:
			self.assertRaises(frappe.PermissionError, enrol.reconnect_now)
			posted.assert_not_called()

	def test_connecting_a_site_that_is_registered_already_gets_its_key_back_instead(self):
		"""A reinstalled site has nothing saved at all, and its administrator presses Connect."""
		frappe.db.delete("__Auth", {"doctype": SETTINGS, "fieldname": "control_token"})
		seen = []

		def answers(url, sent):
			if url.endswith(".enrol"):
				return _Answer(status=417, refusal="restored.example.com is already registered.")
			return _Answer({"ok": True, "site": "restored.example.com", "token": "a-new-key"})

		with the_licence_server(answers, seen):
			out = enrol.connect(email="owner@example.com", company_name="Restored Ltd")
		self.assertTrue(out["ok"])
		self.assertEqual([url.rsplit(".", 1)[1] for url, _sent in seen], ["enrol", "reissue"])
		self.assertEqual(sealed.read(SETTINGS, SETTINGS, "control_token"), "a-new-key")

	def test_and_when_that_is_refused_too_the_first_refusal_is_what_is_shown(self):
		frappe.db.delete("__Auth", {"doctype": SETTINGS, "fieldname": "control_token"})

		def answers(url, sent):
			if url.endswith(".enrol"):
				return _Answer(status=417, refusal="This licence server is not accepting new sites.")
			return _Answer(status=417, refusal="We could not confirm that this request came from that site.")

		with the_licence_server(answers):
			with self.assertRaises(frappe.ValidationError) as refused:
				enrol.connect(email="owner@example.com", company_name="Restored Ltd")
		self.assertIn("not accepting new sites", str(refused.exception))


class TestOtherSecretsAfterARestore(_Base):
	def test_a_persons_own_key_is_issued_afresh_without_a_dialog(self):
		from ai_assist.ai import brain

		user = frappe.get_doc("User", "Administrator")
		user.api_key = user.api_key or frappe.generate_hash(length=15)
		user.api_secret = "the-old-secret"
		user.save(ignore_permissions=True)
		with restored():
			key, secret = brain._keypair("Administrator")
			self.assertEqual(key, user.api_key)
			self.assertNotEqual(secret, "the-old-secret")
			self.assertEqual(sealed.read("User", "Administrator", "api_secret"), secret)
		self.assertEqual(frappe.local.message_log, [])
