# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Who may put a question to the assistant, and how many in an hour.

Frappe lets any signed-in person call a whitelisted method, and a customer or
supplier with a portal login is a signed-in person. Left at that, they could
open the assistant, ask it things, spend the company's credits doing it, read
the notes the company wrote for it, and be issued a key in their name.

So every way in is for the people who work in the ERP. And for them there is a
ceiling per hour, far above what a person types, which is what stops a script
left running from spending the company's balance.

One more thing is held here because it is the same promise seen from a shared
computer: a conversation kept in a browser tab belongs to the person who had
it, and is not shown to whoever signs in on that tab next.
"""

import os
import unittest
from unittest import mock

import frappe

from ai_assist import api
from ai_assist.ai import brain

STAFF = "works-here@example.com"
PORTAL = "buys-from-us@example.com"

# Every method the two chat screens call.
WAYS_IN = (
	(api.boot, {}),
	(api.quick_query, {"query_id": "sales_today"}),
	(api.list_agents, {}),
	(api.desk_chat, {"message": "Today's activity"}),
	(api.vision_extract, {"image": "data:image/png;base64,AAAA"}),
	(api.use_upload, {"upload": "a" * 32, "choice": "summary", "agent": "operator"}),
	(api.attach_upload, {"upload": "a" * 32, "doctype": "ToDo", "name": "x"}),
)


class _People(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		for email, kind in ((STAFF, "System User"), (PORTAL, "Website User")):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": email,
						"first_name": "Somebody",
						"send_welcome_email": 0,
						"enabled": 1,
					}
				).insert(ignore_permissions=True)
			if kind == "System User":
				frappe.get_doc("User", email).add_roles("System Manager")
			# What makes a login a portal login is its type, whatever it started as.
			frappe.db.set_value("User", email, "user_type", kind)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		for email in (STAFF, PORTAL):
			frappe.delete_doc("User", email, force=True, ignore_missing=True)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user(STAFF)
		self._forget_the_hour()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		self._forget_the_hour()

	def _forget_the_hour(self):
		hour = frappe.utils.now_datetime().strftime("%Y%m%d%H")
		for user in (STAFF, PORTAL, "Administrator"):
			frappe.cache().delete_value(f"ai_assist:desk:turns:{user}:{hour}")


class TestOnlyThePeopleWhoWorkHere(_People):
	def test_a_portal_login_is_turned_away_at_every_way_in(self):
		frappe.set_user(PORTAL)
		for method, args in WAYS_IN:
			with (
				self.subTest(method=method.__name__),
				mock.patch.object(brain, "_call") as upstream,
				mock.patch("ai_assist.ai.vision.read") as read,
				self.assertRaises(frappe.PermissionError),
			):
				method(**args)
			# Nothing was asked of the supplier, so nothing was spent or issued.
			upstream.assert_not_called()
			read.assert_not_called()

	def test_nobody_signed_in_is_turned_away(self):
		frappe.set_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.only_staff()

	def test_staff_and_the_administrator_are_let_in(self):
		api.only_staff()
		frappe.set_user("Administrator")
		api.only_staff()

	def test_the_page_itself_is_not_served_to_a_portal_login(self):
		from ai_assist.www.assist import index

		frappe.set_user(PORTAL)
		with self.assertRaises(frappe.PermissionError):
			index.get_context(frappe._dict())

	def test_the_page_is_told_who_it_is_for(self):
		from ai_assist.www.assist import index

		context = index.get_context(frappe._dict())
		self.assertEqual(context.asking_user, STAFF)


class TestAnHourHasACeiling(_People):
	def _ask(self):
		with (
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=False),
			mock.patch.object(api, "_memories", return_value=[]),
			mock.patch("ai_assist.ai.agent.run_agent") as asked,
		):
			asked.return_value = {"reply": "42", "history": []}
			out = api.desk_chat("How many?", history=[], agent="analyst")
		return out, asked

	def test_past_it_nothing_more_is_asked_upstream(self):
		with mock.patch.object(api, "TURNS_PER_HOUR", 3):
			for _turn in range(3):
				out, asked = self._ask()
				self.assertEqual(out["reply"], "42")
				asked.assert_called_once()
			out, asked = self._ask()
		asked.assert_not_called()
		self.assertIn("a lot of questions in one hour", out["reply"])
		self.assertTrue(out["success"])

	def test_it_is_one_ceiling_for_questions_queries_and_bills(self):
		with (
			mock.patch.object(api, "TURNS_PER_HOUR", 2),
			mock.patch.object(brain, "quick_run", return_value={"result": {}}) as ran,
			mock.patch("ai_assist.ai.vision.read") as read,
		):
			self._ask()
			self.assertTrue(api.quick_query("sales_today")["success"])
			refused = api.quick_query("sales_today")
			self.assertFalse(refused["success"])
			self.assertIn("a lot of questions", refused["error"])
			self.assertEqual(ran.call_count, 1)
			bill = api.vision_extract("data:image/png;base64,AAAA", agent="operator")
			self.assertFalse(bill["success"])
			read.assert_not_called()

	def test_it_is_each_persons_own(self):
		with mock.patch.object(api, "TURNS_PER_HOUR", 1):
			self._ask()
			frappe.set_user("Administrator")
			_out, asked = self._ask()
		asked.assert_called_once()

	def test_the_buttons_under_a_draft_do_not_count(self):
		state = {"phase": "drafted", "draft": {"doctype": "ToDo", "docname": "no-such-todo"}}
		with (
			mock.patch.object(api, "TURNS_PER_HOUR", 1),
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=True),
		):
			for _press in range(3):
				out = api.desk_chat("discard", history=[], agent="operator", state=state)
				self.assertIn("already gone", out["reply"])


class TestAConversationBelongsToWhoHadIt(unittest.TestCase):
	"""Kept in the browser tab, which outlives a sign-out on a shared computer."""

	def _script(self, name):
		here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
		with open(os.path.join(here, "public", "js", name), encoding="utf-8") as f:
			return f.read()

	def test_both_screens_keep_it_under_the_persons_name_and_drop_another_persons(self):
		for name, who, key in (
			("assist_widget.bundle.js", "asking()", "SS_KEY"),
			("assist_page.bundle.js", "ASKING", "CHATS_KEY"),
		):
			script = self._script(name)
			with self.subTest(script=name):
				self.assertIn(f"var out = {{ for: {who} }};", script)
				self.assertIn(f"if (saved.for !== {who}) {{", script)
				self.assertIn(f"sessionStorage.removeItem({key});", script)

	def test_the_widget_reads_who_is_signed_in_and_the_page_is_told(self):
		self.assertIn("frappe.session.user", self._script("assist_widget.bundle.js"))
		self.assertIn('meta[name="aa-user"]', self._script("assist_page.bundle.js"))
		here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
		with open(os.path.join(here, "www", "assist", "index.html"), encoding="utf-8") as f:
			self.assertIn('<meta name="aa-user" content="{{ asking_user | e }}">', f.read())
