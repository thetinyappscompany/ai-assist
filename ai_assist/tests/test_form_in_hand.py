# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A form held for somebody on WhatsApp, where there is no screen to fill it on.

What must hold: nothing is saved until the person says so; what is saved is
what they were last shown; saving is done as them, under this site's own
permissions, and never submits; the form belongs to the one person it was
started for; and what comes back from upstream is a request, held to the same
checks as a form typed on a screen. ToDo and Contact are used because every
site has them.
"""

import unittest
from datetime import timedelta
from unittest import mock

import frappe
from frappe.utils import now_datetime

from ai_assist import form_in_hand as held
from ai_assist.whatsapp import api as wa

HOLDER = "test-form-in-hand"
ASHA = "form-in-hand-asha@example.com"
TODO = {"op": "new", "doctype": "ToDo", "values": {"description": "Call Ramesh", "priority": "High"}}
CONTACT = {
	"op": "new",
	"doctype": "Contact",
	"values": {"first_name": "Mina"},
	"rows": {"email_ids": [{"email_id": "mina@example.com"}, {"email_id": "mina@work.example.com"}]},
}
# Something only an administrator may create.
ROLE = {"op": "new", "doctype": "Role", "values": {"role_name": "Form In Hand Test Role"}}
KEEP = {"op": "keep", "doctype": "ToDo"}
DROP = {"op": "drop", "doctype": "ToDo"}


def _change(doctype="ToDo", **parts):
	return {"op": "change", "doctype": doctype, "name": "", **parts}


def _todos():
	return frappe.db.count("ToDo", {"description": ("like", "%Call Ramesh%")})


class _Base(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		held.drop(HOLDER)
		held._done_saving(HOLDER)

	def tearDown(self):
		frappe.set_user("Administrator")
		held.drop(HOLDER)
		held._done_saving(HOLDER)
		frappe.db.rollback()

	def say(self, *plan, user="Administrator", said=""):
		return held.answer(HOLDER, user, list(plan), said=said)

	def in_hand(self, user="Administrator"):
		return held.get(HOLDER, user)


class TestNothingIsSavedUntilTheySaySo(_Base):
	def test_a_new_form_is_held_and_shown_and_not_saved(self):
		before = _todos()
		shown = self.say(TODO)
		self.assertIn("*ToDo* · not saved", shown)
		self.assertIn("Description: Call Ramesh", shown)
		self.assertIn("Priority: High", shown)
		self.assertIn("Reply *save*", shown)
		self.assertEqual(_todos(), before)
		self.assertEqual(self.in_hand()["values"], {"description": "Call Ramesh", "priority": "High"})

	def test_a_correction_changes_the_form_in_hand_and_still_saves_nothing(self):
		before = _todos()
		self.say(TODO)
		shown = self.say(_change(set={"priority": "Low"}))
		self.assertIn("Priority: Low", shown)
		self.assertIn("Description: Call Ramesh", shown)
		self.assertEqual(_todos(), before)

	def test_save_keeps_it_as_it_was_shown(self):
		before = _todos()
		self.say(TODO)
		said = self.say(KEEP)
		self.assertIn("Saved *ToDo ", said)
		self.assertEqual(_todos(), before + 1)
		doc = frappe.get_last_doc("ToDo", filters={"description": ("like", "%Call Ramesh%")})
		self.assertEqual((doc.priority, doc.docstatus), ("High", 0))
		# And it is not waiting to be saved a second time.
		self.assertIsNone(self.in_hand())

	def test_a_form_is_not_saved_in_the_message_that_changed_it(self):
		"""What a person agrees to is what they have read."""
		before = _todos()
		for plan in ([TODO, KEEP], [KEEP, TODO]):
			held.drop(HOLDER)
			shown = self.say(*plan)
			self.assertIn("It has just changed, so I have not saved it", shown)
			self.assertEqual(_todos(), before)
		shown = self.say(_change(set={"priority": "Low"}), KEEP)
		self.assertIn("It has just changed, so I have not saved it", shown)
		self.assertIn("Priority: Low", shown)
		self.assertEqual(_todos(), before)
		self.assertIn("Saved *ToDo ", self.say(KEEP))
		self.assertEqual(_todos(), before + 1)

	def test_save_with_nothing_in_hand_saves_nothing(self):
		before = _todos()
		self.assertIn("no form waiting", self.say(KEEP))
		self.assertEqual(_todos(), before)

	def test_save_sent_twice_saves_once(self):
		before = _todos()
		self.say(TODO)
		self.say(KEEP)
		self.assertIn("no form waiting", self.say(KEEP))
		self.assertEqual(_todos(), before + 1)

	def test_a_save_that_is_already_running_is_not_run_again(self):
		before = _todos()
		self.say(TODO)
		self.assertTrue(held._first_to_save(HOLDER))
		self.assertIn("already being saved", self.say(KEEP))
		self.assertEqual(_todos(), before)
		self.assertIsNotNone(self.in_hand())

	def test_drop_forgets_it_and_saves_nothing(self):
		before = _todos()
		self.say(TODO)
		self.assertIn("Nothing was saved", self.say(DROP))
		self.assertIsNone(self.in_hand())
		self.assertEqual(_todos(), before)

	def test_there_is_no_word_that_submits_cancels_or_deletes(self):
		self.say(TODO)
		for op in ("submit", "cancel", "delete", "amend", "save", "insert", "run", "", None):
			said = self.say({"op": op, "doctype": "ToDo", "name": "x", "values": {"description": "x"}})
			self.assertEqual(said, "Nothing was changed.", op)
		self.assertEqual(self.in_hand()["values"]["description"], "Call Ramesh")

	def test_it_is_forgotten_after_a_while(self):
		self.say(TODO)
		form = self.in_hand()
		form["at"] = now_datetime() - timedelta(seconds=held.TTL + 5)
		frappe.cache().set_value(held._key(HOLDER), form, expires_in_sec=60)
		self.assertIsNone(self.in_hand())
		self.assertIn("no form waiting", self.say(KEEP))


class TestWhatGoesIntoIt(_Base):
	def test_rows_are_added_changed_and_removed_by_number(self):
		self.say(CONTACT)
		shown = self.say(
			_change(
				"Contact",
				set_rows=[{"table": "email_ids", "row": 1, "values": {"email_id": "mina@home.example.com"}}],
				remove_rows=[{"table": "email_ids", "row": 2}],
				add_rows={"phone_nos": [{"phone": "9900000009"}]},
			)
		)
		form = self.in_hand()
		self.assertEqual(form["rows"]["email_ids"], [{"email_id": "mina@home.example.com"}])
		self.assertEqual(form["rows"]["phone_nos"], [{"phone": "9900000009"}])
		self.assertIn("1. Email ID: mina@home.example.com", shown)
		self.assertNotIn("mina@work.example.com", shown)

	def test_a_line_that_is_not_there_is_said_and_nothing_else_is_lost(self):
		self.say(CONTACT)
		shown = self.say(
			_change(
				"Contact",
				set={"last_name": "Shah"},
				remove_rows=[{"table": "email_ids", "row": 9}],
			)
		)
		self.assertIn("has no line 9", shown)
		self.assertEqual(len(self.in_hand()["rows"]["email_ids"]), 2)
		self.assertEqual(self.in_hand()["values"]["last_name"], "Shah")

	def test_what_may_not_be_typed_on_a_screen_may_not_be_held_either(self):
		shown = self.say(
			{
				"op": "new",
				"doctype": "ToDo",
				"values": {"description": "Call Ramesh", "docstatus": 1, "owner": "x", "colour": "red"},
			}
		)
		self.assertEqual(self.in_hand()["values"], {"description": "Call Ramesh"})
		self.assertIn("Left out:", shown)

	def test_a_link_to_a_record_that_does_not_exist_is_left_out(self):
		shown = self.say(
			{
				"op": "new",
				"doctype": "ToDo",
				"values": {"description": "x", "allocated_to": "nobody@nowhere.example"},
			}
		)
		self.assertNotIn("allocated_to", self.in_hand()["values"])
		self.assertIn("was not found", shown)

	def test_a_document_type_that_is_not_one_starts_nothing(self):
		said = self.say({"op": "new", "doctype": "No Such Thing", "values": {"a": 1}})
		self.assertIsNone(self.in_hand())
		self.assertIn("is not a document type on this site", said)
		self.assertNotIn("not saved", said)

	def test_a_change_meant_for_another_form_is_not_made_to_this_one(self):
		self.say(TODO)
		for other in (
			_change("Contact", set={"first_name": "Mina"}),
			{**_change(set={"priority": "Low"}), "name": "x"},
		):
			self.say(other)
			self.assertEqual(self.in_hand()["doctype"], "ToDo")
			self.assertEqual(self.in_hand()["values"]["priority"], "High")

	def test_a_new_form_replaces_the_one_in_hand_and_says_so(self):
		self.say(TODO)
		shown = self.say(CONTACT)
		self.assertIn("The ToDo you had not saved was dropped.", shown)
		self.assertEqual(self.in_hand()["doctype"], "Contact")

	def test_how_much_one_form_holds_has_an_end(self):
		self.say(CONTACT)
		many = [{"email_id": f"m{i}@example.com"} for i in range(held.MAX_ROWS + 10)]
		shown = self.say(_change("Contact", add_rows={"email_ids": many}))
		self.assertEqual(len(self.in_hand()["rows"]["email_ids"]), held.MAX_ROWS)
		self.assertIn("The rest was left out", shown)
		self.assertLessEqual(len(shown), 3000)

	def test_what_the_answer_itself_said_comes_before_the_form(self):
		shown = self.say(TODO, said="I could not find anyone called Suresh.")
		self.assertTrue(shown.startswith("I could not find anyone called Suresh.\n\n*ToDo*"))

	def test_a_form_this_site_cannot_work_out_is_still_shown_as_it_was_typed(self):
		with (
			mock.patch.object(held, "_worked_out", side_effect=RuntimeError("no price list")),
			mock.patch.object(frappe, "log_error") as logged,
		):
			shown = self.say(CONTACT)
		self.assertIn("*Contact* · not saved", shown)
		self.assertIn("First Name: Mina", shown)
		self.assertIn("1. email_id: mina@example.com", shown)
		self.assertIn("Reply *save*", shown)
		logged.assert_called_once()
		self.assertIsNotNone(self.in_hand())

	def test_markup_in_a_value_is_shown_as_plain_words(self):
		shown = self.say(
			{
				"op": "new",
				"doctype": "ToDo",
				"values": {"description": "<b>Call</b> <script>x</script>Ramesh"},
			}
		)
		self.assertNotIn("<", shown.split("Reply *save*")[0])


class TestItIsSavedAsThePersonAndUnderThisSitesRules(_Base):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		if not frappe.db.exists("User", ASHA):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": ASHA,
					"first_name": "Asha",
					"send_welcome_email": 0,
					"enabled": 1,
				}
			).insert(ignore_permissions=True)
			frappe.db.commit()  # nosemgrep: frappe-manual-commit

	def test_someone_who_may_not_create_one_holds_nothing(self):
		frappe.set_user(ASHA)
		said = self.say(ROLE, user=ASHA)
		self.assertIn("You do not have permission to create a Role.", said)
		self.assertNotIn("not saved", said)
		self.assertIsNone(self.in_hand(ASHA))

	def test_permission_is_asked_again_when_it_is_saved(self):
		"""Held while they were allowed, saved after they were not: refused by the site itself."""
		held._put(
			HOLDER,
			{
				"doctype": "Role",
				"user": ASHA,
				"values": dict(ROLE["values"]),
				"rows": {},
				"shown": True,
				"at": now_datetime(),
			},
		)
		frappe.set_user(ASHA)
		said = self.say({"op": "keep", "doctype": "Role"}, user=ASHA)
		self.assertIn("Your ERP would not save it: You do not have permission to save this.", said)
		frappe.set_user("Administrator")
		self.assertFalse(frappe.db.exists("Role", ROLE["values"]["role_name"]))
		# Refused, not lost: it is still theirs to drop or to have someone else enter.
		self.assertIsNotNone(self.in_hand(ASHA))

	def test_a_form_started_by_one_person_is_not_another_persons_to_finish(self):
		before = _todos()
		self.say(TODO)
		self.assertIsNone(self.in_hand(ASHA))
		frappe.set_user(ASHA)
		self.assertIn("no form waiting", self.say(KEEP, user=ASHA))
		frappe.set_user("Administrator")
		self.assertEqual(_todos(), before)
		# And it is gone for the first person too: the number changed hands.
		self.assertIsNone(self.in_hand())

	def test_what_this_site_refuses_is_said_and_the_form_stays_in_hand(self):
		self.say(TODO)
		with mock.patch.object(
			frappe.model.document.Document, "insert", side_effect=frappe.ValidationError("Not on a Sunday")
		):
			said = self.say(KEEP)
		self.assertIn("Your ERP would not save it: Not on a Sunday", said)
		self.assertIn("It is still here", said)
		self.assertIsNotNone(self.in_hand())

	def test_it_never_submits(self):
		self.say(TODO)
		with (
			mock.patch.object(frappe.model.document.Document, "submit") as submit,
			mock.patch.object(frappe.model.document.Document, "save") as save,
		):
			self.say(KEEP)
		submit.assert_not_called()
		save.assert_not_called()

	def test_working_it_out_to_show_it_leaves_nothing_behind(self):
		before = frappe.db.count("Contact")

		def writes(self):
			frappe.get_doc({"doctype": "Contact", "first_name": "Left Behind"}).insert(
				ignore_permissions=True
			)

		with mock.patch.object(frappe.model.document.Document, "set_missing_values", writes, create=True):
			self.say(CONTACT)
		self.assertEqual(frappe.db.count("Contact"), before)
		self.assertFalse(frappe.db.exists("Contact", {"first_name": "Left Behind"}))


class TestWhatGoesUpWithTheirMessage(_Base):
	def test_a_chat_with_no_form_says_only_that_it_can_hold_one(self):
		self.assertEqual(held.seen(None), {"held": 1})

	def test_the_form_in_hand_goes_up_cut_to_size_and_marked_as_just_shown(self):
		self.say(CONTACT)
		up = held.seen(self.in_hand())
		self.assertEqual((up["held"], up["just_shown"], up["doctype"], up["is_new"]), (1, 1, "Contact", 1))
		self.assertEqual(up["values"], {"first_name": "Mina"})
		self.assertEqual(len(up["rows"]["email_ids"]), 2)
		self.assertNotIn("user", up)

	def test_after_another_answer_a_yes_is_no_longer_about_the_form(self):
		self.say(TODO)
		held.another_answer_went(HOLDER, "Administrator")
		self.assertEqual(held.seen(self.in_hand())["just_shown"], 0)
		# Shown again, it is.
		self.say(_change(set={"priority": "Low"}))
		self.assertEqual(held.seen(self.in_hand())["just_shown"], 1)


class TestTheWhatsAppTurn(_Base):
	"""The one place it is wired in: what is sent up, and what is done with what comes back."""

	def _turn(self, answer, gate=None, body="a task to call Ramesh", agent="operator", builds=False):
		sent = {}

		def run_agent(text, history, **kw):
			sent.update(kw)
			return dict(answer)

		msg = frappe._dict(name="WAM-1", body=body, contact=HOLDER, chat="CHAT-1")
		with (
			mock.patch("ai_assist.ai.agent.run_agent", side_effect=run_agent),
			mock.patch.object(wa, "_chat_history", return_value=[]),
			mock.patch.object(wa, "_agent_builds", return_value=builds),
		):
			reply = wa._compose_reply(msg, agent, gate or {"allow_create": True, "allow_build": False})
		return reply, sent

	def test_a_number_trusted_to_create_is_offered_a_form(self):
		_reply, sent = self._turn({"reply": "ok"})
		self.assertEqual(sent["screen"], {"held": 1})

	def test_a_number_that_only_asks_questions_is_not(self):
		before = _todos()
		reply, sent = self._turn(
			{"reply": "", "screen": [TODO]}, gate={"allow_create": False, "allow_build": False}
		)
		self.assertIsNone(sent["screen"])
		# And a form sent back anyway is not held, shown or saved.
		self.assertIsNone(self.in_hand())
		self.assertNotIn("not saved", reply)
		self.assertEqual(_todos(), before)

	def test_the_builder_is_not(self):
		_reply, sent = self._turn({"reply": "ok"}, builds=True)
		self.assertIsNone(sent["screen"])

	def test_nobody_signed_in_holds_nothing(self):
		frappe.set_user("Guest")
		_reply, sent = self._turn({"reply": "ok"})
		self.assertIsNone(sent["screen"])

	def test_the_form_is_shown_then_saved_on_their_word(self):
		before = _todos()
		reply, _sent = self._turn({"reply": "", "screen": [TODO]})
		self.assertIn("*ToDo* · not saved", reply)
		self.assertEqual(_todos(), before)
		reply, sent = self._turn({"reply": "", "screen": [KEEP]}, body="save")
		self.assertEqual(sent["screen"]["doctype"], "ToDo")
		self.assertEqual(sent["screen"]["just_shown"], 1)
		self.assertIn("Saved *ToDo ", reply)
		self.assertEqual(_todos(), before + 1)

	def test_with_a_form_in_hand_the_free_answer_is_not_asked_for(self):
		"""A correction must not be answered as if it were a question."""
		_reply, sent = self._turn({"reply": "ok"})
		self.assertTrue(sent["allow_instant"])
		self._turn({"reply": "", "screen": [TODO]})
		_reply, sent = self._turn(
			{"reply": "", "screen": [_change(set={"priority": "Low"})]}, body="make it low"
		)
		self.assertFalse(sent["allow_instant"])

	def test_an_ordinary_answer_leaves_the_form_in_hand_but_a_yes_is_then_not_about_it(self):
		self._turn({"reply": "", "screen": [TODO]})
		reply, _sent = self._turn({"reply": "You have 3 open tasks."}, body="how many tasks do I have")
		self.assertEqual(reply, "You have 3 open tasks.")
		_reply, sent = self._turn({"reply": "ok"}, body="yes")
		self.assertEqual(sent["screen"]["doctype"], "ToDo")
		self.assertEqual(sent["screen"]["just_shown"], 0)

	def test_an_answer_with_nothing_to_say_and_nothing_to_show_is_still_an_answer(self):
		reply, _sent = self._turn({"reply": "Done."})
		self.assertEqual(reply, "Done.")
