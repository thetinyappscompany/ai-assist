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


class TestWhatAnAnswerCost(_People):
	"""Under each answer: what it took. And for those who can buy more, what is left."""

	def _ask(self, **back):
		with (
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=False),
			mock.patch.object(api, "_memories", return_value=[]),
			mock.patch("ai_assist.ai.agent.run_agent") as asked,
		):
			asked.return_value = {"reply": "42", "history": [], **back}
			return api.desk_chat("How many?", history=[], agent="analyst")

	def test_everybody_is_told_what_their_own_answer_took(self):
		with mock.patch.object(api, "_runs_the_site", return_value=False):
			out = self._ask(credits_spent=12.456, credits=4500.0, credits_low=True)
		self.assertEqual(out["credits_spent"], 12.46)
		# What the company has left is not for everybody.
		self.assertNotIn("credits_left", out)
		self.assertNotIn("credits_low", out)

	def test_whoever_can_buy_more_is_told_what_is_left(self):
		with mock.patch.object(api, "_runs_the_site", return_value=True):
			out = self._ask(credits_spent=5, credits=38.0, credits_low=True)
		self.assertEqual((out["credits_spent"], out["credits_left"], out["credits_low"]), (5.0, 38.0, True))
		with mock.patch.object(api, "_runs_the_site", return_value=True):
			plenty = self._ask(credits_spent=5, credits=38000.0)
		self.assertNotIn("credits_low", plenty)

	def test_an_answer_that_took_nothing_says_nothing_of_cost(self):
		with mock.patch.object(api, "_runs_the_site", return_value=False):
			out = self._ask(credits_spent=0)
		self.assertNotIn("credits_spent", out)
		for odd in ({"credits_spent": "n/a"}, {"credits_spent": None}, {}):
			self.assertEqual(api._what_it_cost(odd), {})

	def test_a_ready_made_query_says_what_it_took_too(self):
		with (
			mock.patch.object(
				brain, "quick_run", return_value={"result": {}, "credits_spent": 5, "credits": 195}
			),
			mock.patch.object(api, "_runs_the_site", return_value=True),
		):
			out = api.quick_query("sales_today")
		self.assertEqual((out["credits_spent"], out["credits_left"]), (5.0, 195.0))

	def test_who_runs_the_site_is_whoever_may_change_its_settings(self):
		with mock.patch.object(frappe, "has_permission", return_value=True) as asked:
			self.assertTrue(api._runs_the_site())
		self.assertEqual(asked.call_args.args, ("AI Assist Settings", "write"))
		with mock.patch.object(frappe, "has_permission", side_effect=RuntimeError("no such doctype")):
			self.assertFalse(api._runs_the_site())


class TestOutOfCreditsSaysWhatToDo(_People):
	OUT = "This site has run out of AI Assist credits. Buy more to carry on."

	def test_whoever_can_buy_is_given_the_page_to_buy_on(self):
		with mock.patch.object(api, "_runs_the_site", return_value=True):
			said = api._with_what_to_do(self.OUT)
		self.assertIn("(/app/ai-assist-account)", said)
		self.assertTrue(said.startswith(self.OUT))

	def test_everybody_else_is_told_who_to_ask(self):
		with mock.patch.object(api, "_runs_the_site", return_value=False):
			said = api._with_what_to_do(self.OUT)
		self.assertIn("ask whoever runs this site", said)
		self.assertNotIn("/app/", said)

	def test_a_trial_that_has_ended_is_given_the_same_next_step(self):
		ended = "This site's free trial ended on 19-12-2026. Buy AI Assist credits to carry on."
		with mock.patch.object(api, "_runs_the_site", return_value=True):
			self.assertIn("(/app/ai-assist-account)", api._with_what_to_do(ended))
		with mock.patch.object(api, "_runs_the_site", return_value=False):
			self.assertIn("ask whoever runs this site", api._with_what_to_do(ended))

	def test_any_other_refusal_is_left_as_it_was(self):
		for other in (
			"This site's AI Assist subscription is suspended.",
			"AI Assist could not answer just now.",
			"",
			None,
		):
			self.assertEqual(api._with_what_to_do(other), other)

	def test_it_is_said_whether_the_site_or_the_supplier_noticed(self):
		refused = {"ok": False, "reason": "no_credits", "message": self.OUT}
		with (
			mock.patch("ai_assist.ai.licence.check", return_value=refused),
			mock.patch.object(api, "_runs_the_site", return_value=False),
		):
			first = api.desk_chat("How many?", history=[], agent="analyst")
		self.assertIn("ask whoever runs this site", first["reply"])
		with (
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=False),
			mock.patch.object(api, "_memories", return_value=[]),
			mock.patch("ai_assist.ai.agent.run_agent", side_effect=brain.BrainError(self.OUT)),
			mock.patch.object(api, "_runs_the_site", return_value=True),
		):
			second = api.desk_chat("How many?", history=[], agent="analyst")
		self.assertIn("(/app/ai-assist-account)", second["reply"])


class TestTheScreensShowIt(unittest.TestCase):
	def _script(self, name):
		here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
		with open(os.path.join(here, "public", "js", name), encoding="utf-8") as f:
			return f.read()

	def test_both_keep_the_cost_with_the_answer_and_draw_it_under_it(self):
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._script(name)
			with self.subTest(script=name):
				self.assertIn("cost: costOf(m),", script)
				self.assertIn("function costHtml(cost) {", script)
				self.assertIn('" left"', script)
				self.assertIn("/app/ai-assist-account", script)

	def test_nothing_the_server_sent_is_put_in_the_page_as_markup(self):
		# Only numbers reach the line, and they are made numbers first.
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			drawing = (
				self._script(name)
				.split("function costOf(m) {", 1)[1]
				.split("function costHtml(cost) {", 1)[0]
			)
			self.assertIn("Number(", drawing)
			self.assertNotIn("innerHTML", drawing)
