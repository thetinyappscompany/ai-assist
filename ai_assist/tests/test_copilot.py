"""Tests for the Copilot page's backend.

Three promises are worth a test here, because all three are things a user would
only discover had broken at the worst moment.

A conversation with an ERP holds salaries, margins and customer names. The
doctype's only permission rule is `if_owner`, and `_mine` refuses by name as
well. If either of those ever softens, one of these tests fails.

The page tells a user that a failed question "was not saved, so you can send it
again". That sentence is only true because the agent is called before anything
is written down, which is easy to reverse by accident when adding a feature.

A thread names itself after the first question, but must never rename one the
user has titled by hand.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import copilot


def _reply(text="Two customers owe you money.", actions=None):
	return {
		"success": True,
		"reply": text,
		"state": {"phase": "idle"},
		"history": [{"role": "user", "content": "q"}, {"role": "assistant", "content": text}],
		"actions": actions or [],
	}


class TestCopilotConversations(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.made = []

	def tearDown(self):
		frappe.set_user("Administrator")
		for name in self.made:
			try:
				frappe.delete_doc("AI Conversation", name, force=True, ignore_permissions=True)
			except frappe.DoesNotExistError:
				pass
		frappe.db.rollback()

	def _track(self, res):
		name = res["conversation"]["name"]
		self.made.append(name)
		return name

	# ── persistence ────────────────────────────────────────────────────

	def test_a_question_and_its_answer_are_both_written_down(self):
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send("Who owes me money?")
		name = self._track(res)

		thread = copilot.conversation(name)
		roles = [m["role"] for m in thread["messages"]]
		self.assertEqual(roles, ["user", "assistant"])
		self.assertEqual(thread["messages"][0]["content"], "Who owes me money?")
		self.assertEqual(thread["messages"][1]["content"], "Two customers owe you money.")

	def test_the_thread_is_named_after_the_first_question(self):
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send("Which customers have outstanding invoices?")
		name = self._track(res)
		self.assertEqual(
			frappe.db.get_value("AI Conversation", name, "title"),
			"Which customers have outstanding invoices?",
		)

	def test_a_long_first_question_is_cut_at_a_word(self):
		question = "Show me every sales invoice raised in the last ninety days " \
			"together with the customer and the amount still outstanding on it"
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send(question)
		name = self._track(res)
		title = frappe.db.get_value("AI Conversation", name, "title")
		self.assertTrue(title.endswith("..."))
		self.assertLess(len(title), len(question))
		self.assertFalse(title.replace("...", "").endswith(" "))

	def test_a_title_the_user_typed_is_never_overwritten(self):
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send("First question")
			name = self._track(res)
			copilot.rename(name, "Quarter end")
			copilot.send("Second question", conversation=name)
		self.assertEqual(frappe.db.get_value("AI Conversation", name, "title"), "Quarter end")

	def test_a_second_turn_joins_the_same_thread(self):
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send("First")
			name = self._track(res)
			copilot.send("Second", conversation=name)
		self.assertEqual(len(copilot.conversation(name)["messages"]), 4)
		self.assertEqual(frappe.db.get_value("AI Conversation", name, "message_count"), 4)

	def test_actions_survive_the_round_trip(self):
		acts = [{"type": "list", "doctype": "Sales Invoice", "filters": {"status": "Overdue"}}]
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply(actions=acts)):
			res = copilot.send("Overdue invoices")
		name = self._track(res)
		stored = copilot.conversation(name)["messages"][1]["actions"]
		self.assertEqual(stored[0]["doctype"], "Sales Invoice")
		self.assertEqual(stored[0]["filters"]["status"], "Overdue")

	# ── the promise the page makes on failure ──────────────────────────

	def test_a_failed_question_leaves_nothing_behind(self):
		"""The page says the question was not saved. It has to be true.

		Counted without rolling back on purpose. Frappe would roll a failed
		request back anyway, which would hide an empty thread written before
		the agent was called. This asserts the ordering inside send(), not the
		request handler's safety net.
		"""
		before = frappe.db.count("AI Conversation", {"user": frappe.session.user})
		with mock.patch("ai_assist.api.desk_chat", side_effect=RuntimeError("provider down")):
			with self.assertRaises(RuntimeError):
				copilot.send("Who owes me money?")
		after = frappe.db.count("AI Conversation", {"user": frappe.session.user})
		self.assertEqual(before, after)

	def test_a_failed_second_turn_does_not_corrupt_the_thread(self):
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			name = self._track(copilot.send("First"))
		with mock.patch("ai_assist.api.desk_chat", side_effect=RuntimeError("provider down")):
			with self.assertRaises(RuntimeError):
				copilot.send("Second", conversation=name)
		self.assertEqual(len(copilot.conversation(name)["messages"]), 2)

	def test_an_empty_question_is_refused(self):
		with self.assertRaises(frappe.ValidationError):
			copilot.send("   ")

	# ── privacy ────────────────────────────────────────────────────────

	def test_another_users_conversation_cannot_be_opened_by_name(self):
		user = _throwaway_user()
		frappe.set_user(user)
		try:
			with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
				res = copilot.send("My private question")
			name = res["conversation"]["name"]
			self.made.append(name)
		finally:
			frappe.set_user("Administrator")

		other = _throwaway_user("copilot-nosy@example.com")
		frappe.set_user(other)
		try:
			with self.assertRaises(frappe.PermissionError):
				copilot.conversation(name)
		finally:
			frappe.set_user("Administrator")

	def test_a_website_user_is_refused(self):
		"""The doctype's permission row says role "All", which reaches portal
		users. Copilot is a Desk page and every answer costs the site a model
		call, so a customer with a portal login must not be able to call it
		straight even though the row would let them own a row."""
		portal = _throwaway_website_user()
		frappe.set_user(portal)
		try:
			with self.assertRaises(frappe.PermissionError):
				copilot.send("Spending someone else's credits")
			with self.assertRaises(frappe.PermissionError):
				copilot.conversations()
		finally:
			frappe.set_user("Administrator")

	def test_the_list_only_shows_your_own(self):
		user = _throwaway_user()
		frappe.set_user(user)
		try:
			with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
				self.made.append(copilot.send("Mine")["conversation"]["name"])
			mine = copilot.conversations()["conversations"]
		finally:
			frappe.set_user("Administrator")
		self.assertTrue(mine)
		self.assertTrue(all(
			frappe.db.get_value("AI Conversation", c["name"], "user") == user for c in mine
		))

	def test_the_model_transcript_is_not_sent_to_the_browser(self):
		"""History can carry tool calls and raw rows. The page never needs it."""
		with mock.patch("ai_assist.api.desk_chat", return_value=_reply()):
			res = copilot.send("Anything")
		name = self._track(res)
		self.assertNotIn("history", copilot.conversation(name))
		self.assertTrue(frappe.db.get_value("AI Conversation", name, "history"))


def _throwaway_user(email="copilot-tester@example.com"):
	if not frappe.db.exists("User", email):
		frappe.get_doc({
			"doctype": "User",
			"email": email,
			"first_name": "Copilot",
			"last_name": "Tester",
			"send_welcome_email": 0,
			"roles": [{"role": "System Manager"}],
		}).insert(ignore_permissions=True)
	return email


def _throwaway_website_user(email="copilot-portal@example.com"):
	if not frappe.db.exists("User", email):
		frappe.get_doc({
			"doctype": "User",
			"email": email,
			"first_name": "Copilot",
			"last_name": "Portal",
			"send_welcome_email": 0,
			"user_type": "Website User",
		}).insert(ignore_permissions=True)
	return email
