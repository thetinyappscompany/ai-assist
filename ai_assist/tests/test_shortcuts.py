# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Shortcuts: what a person asks often, kept so that it is one press.

Each person keeps their own. An administrator can keep some for everybody. On
WhatsApp, "menu" sends them as a numbered list and a number picks one.

What has to hold: nobody sees or changes another person's own shortcuts, only
an administrator decides what everybody is shown, a portal login gets nothing,
and a number on WhatsApp means a choice only while the list is the last thing
that phone was sent.
"""

import os
import unittest
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from ai_assist import api, shortcuts
from ai_assist.ai import brain
from ai_assist.ai_assist.doctype.ai_assist_shortcut import ai_assist_shortcut as record
from ai_assist.whatsapp import api as wa
from ai_assist.whatsapp import menu

ASHA = "shortcut-asha@example.com"
RAVI = "shortcut-ravi@example.com"
PORTAL = "shortcut-portal@example.com"
PHONE = "919800000077"


def _user(email, user_type="System User"):
	if frappe.db.exists("User", email):
		return
	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
	)
	doc.insert(ignore_permissions=True)
	if user_type == "System User":
		# A role with a desk makes somebody one of the people who work here.
		doc.add_roles("Desk User")
	frappe.db.set_value("User", email, "user_type", user_type)


class _People(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		_user(ASHA)
		_user(RAVI)
		_user(PORTAL, "Website User")

	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		frappe.db.delete(shortcuts.SHORTCUT)

	def tearDown(self):
		frappe.set_user("Administrator")
		super().tearDown()

	def _as(self, user):
		frappe.set_user(user)

	def _labels(self):
		return [row["label"] for row in shortcuts.saved()]


class TestTheWords(unittest.TestCase):
	def test_a_name_is_one_line_with_nothing_unprinted_in_it(self):
		self.assertEqual(record.one_line("  Sales \n today\t ", 40), "Sales today")
		self.assertEqual(record.one_line("Sa\u200bles\u202e today\x07", 40), "Sales today")
		self.assertEqual(len(record.one_line("x" * 200, 40)), 40)
		self.assertEqual(record.one_line(None, 40), "")

	def test_a_request_keeps_its_lines_and_loses_the_rest(self):
		self.assertEqual(
			record.tidy("  Create an invoice \n\n  for  [customer] ", 600),
			"Create an invoice\nfor [customer]",
		)
		self.assertEqual(len(record.tidy("y" * 5000, 600)), 600)

	def test_a_blank_is_something_in_square_brackets(self):
		for prompt in ("Invoice for [customer]", "Pay [amount] to [supplier]", "Stock of [item name]"):
			self.assertTrue(record.has_blanks(prompt), prompt)
		for prompt in ("Sales today", "Top 10 customers", "[]", "", None, "[" + "x" * 60 + "]"):
			self.assertFalse(record.has_blanks(prompt), prompt)


class TestKeepingOnesOwn(_People):
	def test_what_is_typed_is_kept_and_comes_back_in_the_list(self):
		self._as(ASHA)
		out = shortcuts.save(label="Morning sales", prompt="Sales today by customer", used_in="Chat")
		self.assertEqual(len(out["saved"]), 1)
		row = out["saved"][0]
		self.assertEqual(
			(row["label"], row["prompt"], row["used_in"], row["shared"], row["mine"], row["blanks"]),
			("Morning sales", "Sales today by customer", "Chat", 0, True, False),
		)
		self.assertEqual(frappe.db.get_value(shortcuts.SHORTCUT, out["name"], "user"), ASHA)

	def test_one_with_no_name_is_named_after_what_it_asks(self):
		self._as(ASHA)
		shortcuts.save(prompt="Create a sales invoice for [customer] for [amount]", used_in="CoWork")
		row = shortcuts.saved()[0]
		self.assertEqual(row["label"], "Create a sales invoice for [customer] fo")
		self.assertTrue(row["blanks"])
		self.assertEqual(row["used_in"], "CoWork")

	def test_nothing_to_ask_is_not_a_shortcut(self):
		self._as(ASHA)
		for nothing in ("", "   ", None, "\u200b\n"):
			self.assertRaises(frappe.ValidationError, shortcuts.save, label="Empty", prompt=nothing)
		self.assertEqual(shortcuts.saved(), [])

	def test_a_place_it_does_not_know_is_chat(self):
		self._as(ASHA)
		shortcuts.save(prompt="Sales today", used_in="Everywhere; drop table")
		self.assertEqual(shortcuts.saved()[0]["used_in"], "Chat")

	def test_it_can_be_changed_and_removed_by_its_owner(self):
		self._as(ASHA)
		name = shortcuts.save(label="Sales", prompt="Sales today")["name"]
		shortcuts.save(name=name, label="Sales now", prompt="Sales today so far")
		self.assertEqual(self._labels(), ["Sales now"])
		self.assertEqual(shortcuts.remove(name)["saved"], [])
		self.assertFalse(frappe.db.exists(shortcuts.SHORTCUT, name))

	def test_only_so_many_are_kept(self):
		self._as(ASHA)
		with mock.patch.object(shortcuts, "MINE_MAX", 2):
			shortcuts.save(prompt="One")
			shortcuts.save(prompt="Two")
			self.assertRaises(frappe.ValidationError, shortcuts.save, prompt="Three")
		# Somebody else's count is their own.
		self._as(RAVI)
		with mock.patch.object(shortcuts, "MINE_MAX", 2):
			shortcuts.save(prompt="Ravi's first")


class TestOtherPeoplesAreTheirs(_People):
	def test_nobody_is_shown_another_persons_own_shortcuts(self):
		self._as(ASHA)
		shortcuts.save(label="Asha's", prompt="What did I sell today")
		self._as(RAVI)
		self.assertEqual(shortcuts.saved(), [])
		self.assertEqual(shortcuts.listing()["saved"], [])

	def test_nobody_can_change_or_remove_them_either(self):
		self._as(ASHA)
		name = shortcuts.save(label="Asha's", prompt="What did I sell today")["name"]
		self._as(RAVI)
		self.assertRaises(frappe.PermissionError, shortcuts.remove, name)
		self.assertRaises(frappe.PermissionError, shortcuts.save, name=name, prompt="Mine now")
		self._as(ASHA)
		self.assertEqual(shortcuts.saved()[0]["prompt"], "What did I sell today")

	def test_one_that_is_not_there_is_refused_in_the_same_words(self):
		self._as(ASHA)
		theirs = shortcuts.save(prompt="Asha's own")["name"]
		self._as(RAVI)
		said = []
		for name in (theirs, "no-such-shortcut", "", None):
			with self.assertRaises(frappe.PermissionError) as refused:
				shortcuts.remove(name)
			said.append(str(refused.exception))
		self.assertEqual(len(set(said)), 1)

	def test_a_name_that_is_not_text_finds_nothing(self):
		self._as(ASHA)
		shortcuts.save(prompt="Asha's own")
		self._as(RAVI)
		for name in ({"$ne": ""}, ["like", "%"], 1):
			# Refused for its type before it is looked at, or as not theirs.
			self.assertRaises(Exception, shortcuts.remove, name)
		self._as(ASHA)
		self.assertEqual(len(shortcuts.saved()), 1)


class TestWhatEverybodyIsShown(_People):
	def test_only_an_administrator_shares_one(self):
		self._as(ASHA)
		self.assertRaises(frappe.PermissionError, shortcuts.save, prompt="For all", shared=1)
		self.assertEqual(shortcuts.saved(), [])
		self._as("Administrator")
		shortcuts.save(label="Company morning", prompt="Today's activity", shared=1)
		for person in (ASHA, RAVI):
			self._as(person)
			row = shortcuts.saved()[0]
			self.assertEqual((row["label"], row["shared"], row["mine"]), ("Company morning", 1, False))

	def test_a_shared_one_is_not_an_ordinary_persons_to_change(self):
		self._as("Administrator")
		name = shortcuts.save(label="Company", prompt="Today's activity", shared=1)["name"]
		self._as(ASHA)
		self.assertRaises(frappe.PermissionError, shortcuts.remove, name)
		self.assertRaises(frappe.PermissionError, shortcuts.save, name=name, prompt="Changed", shared=1)
		self._as("Administrator")
		self.assertEqual(shortcuts.remove(name)["saved"], [])

	def test_the_record_itself_refuses_too(self):
		# Whatever way it is saved, not only through this app's own calls.
		self._as(ASHA)
		doc = frappe.get_doc({"doctype": shortcuts.SHORTCUT, "label": "X", "prompt": "Y", "shared": 1})
		self.assertRaises(frappe.PermissionError, doc.insert, ignore_permissions=True)

	def test_their_own_come_first_then_the_companys(self):
		self._as("Administrator")
		shortcuts.save(label="B company", prompt="Business overview", shared=1)
		shortcuts.save(label="A company", prompt="Outstanding receivables", shared=1)
		self._as(ASHA)
		shortcuts.save(label="Mine", prompt="What did I sell today")
		self.assertEqual(self._labels(), ["Mine", "A company", "B company"])

	def test_who_may_share_is_whoever_may_change_the_settings(self):
		with mock.patch.object(frappe, "has_permission", return_value=True) as asked:
			self.assertTrue(record.may_share())
		self.assertEqual(asked.call_args.args, ("AI Assist Settings", "write"))
		with mock.patch.object(frappe, "has_permission", side_effect=RuntimeError("no")):
			self.assertFalse(record.may_share())


class TestAPortalLoginGetsNothing(_People):
	def test_every_call_is_for_the_people_who_work_here(self):
		self._as("Administrator")
		name = shortcuts.save(label="Company", prompt="Today's activity", shared=1)["name"]
		self._as(PORTAL)
		self.assertRaises(frappe.PermissionError, shortcuts.listing)
		self.assertRaises(frappe.PermissionError, shortcuts.save, prompt="Mine")
		self.assertRaises(frappe.PermissionError, shortcuts.remove, name)


class TestTheListInOneCall(_People):
	CATALOG = (
		{"id": "sales_today", "label": "Sales Today", "department": "dashboard"},
		{"id": "receivables", "label": "Outstanding Receivables", "department": "dashboard"},
	)

	def test_it_carries_theirs_the_ready_made_ones_and_what_they_may_do(self):
		self._as("Administrator")
		shortcuts.save(prompt="Sales today")
		with mock.patch.object(brain, "quick_catalog", return_value=list(self.CATALOG)):
			out = shortcuts.listing()
		self.assertEqual([row["prompt"] for row in out["saved"]], ["Sales today"])
		self.assertEqual(out["departments"][0]["id"], "dashboard")
		self.assertEqual([q["id"] for q in out["departments"][0]["queries"]], ["sales_today", "receivables"])
		self.assertTrue(out["can_share"])
		self.assertIsNone(out["catalog_error"])
		self.assertEqual(out["limits"]["label"], record.LABEL_MAX)
		self.assertIsInstance(out["tasks"], list)

	def test_a_supplier_that_cannot_be_reached_leaves_their_own_shortcuts_working(self):
		self._as("Administrator")
		shortcuts.save(prompt="Sales today")
		with mock.patch.object(brain, "quick_catalog", side_effect=brain.BrainError("Not connected yet.")):
			out = shortcuts.listing()
		self.assertEqual(len(out["saved"]), 1)
		self.assertEqual(out["departments"], [])
		self.assertEqual(out["catalog_error"], "Not connected yet.")

	def test_the_full_page_is_given_them_when_it_opens(self):
		self._as("Administrator")
		shortcuts.save(prompt="Sales today")
		real = frappe.get_list

		def listed(doctype, *args, **kwargs):
			# This site has no companies to list: it has no ERPNext on it.
			return [] if doctype == "Company" else real(doctype, *args, **kwargs)

		with (
			mock.patch.object(brain, "quick_catalog", return_value=list(self.CATALOG)),
			mock.patch.object(frappe, "get_list", side_effect=listed),
		):
			out = api.boot()
		self.assertEqual([row["prompt"] for row in out["shortcuts"]], ["Sales today"])
		self.assertTrue(out["can_share"])
		self.assertEqual(out["shortcut_limits"]["prompt"], record.PROMPT_MAX)

	def test_before_the_table_exists_there_are_simply_none(self):
		with mock.patch.object(frappe, "get_all", side_effect=frappe.db.TableMissingError("no table")):
			self.assertEqual(shortcuts.saved(), [])


# ─── WhatsApp ─────────────────────────────────────────────────────────────────


class _Doc(dict):
	def __getattr__(self, k):
		return self.get(k)

	def db_set(self, field, value=None, **_kw):
		self.update(field if isinstance(field, dict) else {field: value})
		self.setdefault("_stored", []).append(dict(field) if isinstance(field, dict) else {field: value})


def _msg(body="menu", message_type="text"):
	return _Doc(
		name="WAM-9",
		direction="Incoming",
		instance="khan",
		contact=PHONE,
		chat="CHAT-9",
		message_type=message_type,
		body=body,
		from_number=PHONE,
		to_number=PHONE,
	)


class TestAskingForTheList(unittest.TestCase):
	def test_the_word_alone_asks_for_it(self):
		for said in (
			"menu",
			"Menu",
			" MENU ",
			"menu!",
			"help",
			"Help.",
			"?",
			"shortcuts",
			"options",
			"/menu",
			"मेनू",
		):
			self.assertTrue(menu.asked_for(said), said)

	def test_a_request_that_only_has_the_word_in_it_does_not(self):
		for said in (
			"help me raise an invoice",
			"menu items low on stock",
			"what options do we have",
			"",
			None,
			"2",
		):
			self.assertFalse(menu.asked_for(said), said)


class TestWhatIsOnTheList(unittest.TestCase):
	def _saved(self, *rows):
		return [
			{
				"name": f"S{i}",
				"label": label,
				"prompt": prompt,
				"used_in": used_in,
				"shared": 0,
				"mine": True,
				"blanks": record.has_blanks(prompt),
			}
			for i, (label, prompt, used_in) in enumerate(rows)
		]

	def _build(self, rows, may_create=True):
		with mock.patch("ai_assist.shortcuts.saved", return_value=self._saved(*rows)):
			return menu.build("Administrator", may_create)

	def test_their_own_come_first_then_the_questions_everybody_asks(self):
		text, items = self._build([("Morning sales", "Sales today by customer", "Chat")])
		self.assertEqual(items[0], {"label": "Morning sales", "prompt": "Sales today by customer"})
		self.assertEqual([i["prompt"] for i in items[1:]], menu.ready_made())
		self.assertIn("1. Morning sales", text)
		self.assertIn("2. Today's activity", text)
		self.assertIn("Reply with a number.", text)

	def test_one_with_a_blank_or_for_a_file_is_not_offered_here(self):
		_text, items = self._build(
			[
				("Invoice", "Create a sales invoice for [customer]", "CoWork"),
				("Bill", "Book this bill to Office Expenses", "With a file"),
				("Sales", "Sales today", "Chat"),
			]
		)
		self.assertEqual([i["label"] for i in items][:1], ["Sales"])
		self.assertNotIn("Invoice", [i["label"] for i in items])
		self.assertNotIn("Bill", [i["label"] for i in items])

	def test_a_number_that_may_not_create_is_not_offered_things_to_create(self):
		rows = [("Reorder", "Raise a material request for 10 Widget", "CoWork")]
		self.assertEqual(self._build(rows, may_create=True)[1][0]["label"], "Reorder")
		self.assertNotIn("Reorder", [i["label"] for i in self._build(rows, may_create=False)[1]])

	def test_there_are_never_more_than_one_digit_can_pick(self):
		rows = [(f"Q{i}", f"Question {i}", "Chat") for i in range(20)]
		text, items = self._build(rows)
		self.assertEqual(len(items), menu.MAX_ITEMS)
		self.assertNotIn("10.", text)

	def test_the_same_question_is_listed_once(self):
		_text, items = self._build([("Mine", "today's  ACTIVITY", "Chat")])
		self.assertEqual(len([i for i in items if i["prompt"].lower().split() == ["today's", "activity"]]), 1)


class TestANumberInReply(unittest.TestCase):
	ITEMS = (
		{"label": "Sales", "prompt": "Sales today"},
		{"label": "Owed", "prompt": "Outstanding receivables"},
	)

	def setUp(self):
		frappe.cache().delete_value(menu._key(PHONE))
		self.msg = _msg("2")

	def tearDown(self):
		frappe.cache().delete_value(menu._key(PHONE))

	def _listed(self, text="the list"):
		menu.remember(self.msg, text, list(self.ITEMS))

	def _chosen(self, said, last="the list"):
		with mock.patch.object(menu, "_last_thing_said", return_value=last):
			return menu.chosen(self.msg, said)

	def test_it_stands_for_what_was_listed_under_it(self):
		for said in ("2", " 2 ", "2.", "2)"):
			self._listed()
			self.assertEqual(
				self._chosen(said), {"label": "Owed", "prompt": "Outstanding receivables", "number": 2}
			)

	def test_the_list_is_answered_once(self):
		self._listed()
		self.assertIsNotNone(self._chosen("1"))
		self.assertIsNone(self._chosen("1"))

	def test_anything_else_they_say_ends_it(self):
		self._listed()
		self.assertIsNone(self._chosen("what is our bank balance"))
		# The number that follows is an answer to something else.
		self.assertIsNone(self._chosen("2"))

	def test_a_number_that_is_not_on_the_list_is_not_a_choice(self):
		for said in ("0", "3", "9", "12", "2 units", "two", "-1", "2.5"):
			self._listed()
			self.assertIsNone(self._chosen(said), said)

	def test_with_no_list_a_number_is_only_a_number(self):
		self.assertIsNone(self._chosen("2"))

	def test_after_anything_else_was_sent_to_them_the_number_is_a_reply_to_that(self):
		self._listed()
		self.assertIsNone(self._chosen("2", last="Stock of Widget is low. How many shall I order?"))

	def test_a_broken_cache_means_no_choice_and_no_error(self):
		with mock.patch.object(frappe, "cache", side_effect=RuntimeError("down")):
			self.assertIsNone(menu.chosen(self.msg, "2"))


class TestOnThePhone(unittest.TestCase):
	"""The answering job, end to end, with the assistant and the phone stood in for."""

	def setUp(self):
		frappe.cache().delete_value(menu._key(PHONE))

	def tearDown(self):
		frappe.cache().delete_value(menu._key(PHONE))

	def _answer(self, body, message_type="text", may_create=True):
		seen = {"replies": [], "asked": [], "forgot": 0, "counted": 0}
		msg = _msg(body, message_type)
		inst = _Doc(name="khan", auto_reply=1, auto_reply_agent="operator")
		gate = {"blocked": False, "user": "Administrator", "allow_create": may_create, "allow_build": False}

		def compose(m, agent_id, gate=None, attach=None, failed=None):
			seen["asked"].append(m.body)
			return "Here it is."

		def counted(contact):
			seen["counted"] += 1
			return False

		def sent(i, m, text):
			seen["replies"].append(str(text))
			seen["last"] = str(text)

		with (
			mock.patch.object(
				wa.frappe,
				"get_doc",
				side_effect=lambda dt, *a, **k: msg if dt == "AI Assist WhatsApp Message" else inst,
			),
			mock.patch.object(wa.frappe.db, "get_value", return_value=PHONE),
			mock.patch.object(wa, "_one_at_a_time", side_effect=lambda contact: mock.MagicMock()),
			mock.patch.object(wa.frappe.db, "rollback"),
			mock.patch.object(wa, "_is_direct_chat", return_value=True),
			mock.patch.object(wa, "_was_group", return_value=False),
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch("ai_assist.ai.telemetry.set_context"),
			mock.patch("ai_assist.ai.telemetry.clear_context"),
			mock.patch.object(wa, "_contact_gate", return_value=gate),
			mock.patch.object(wa, "_over_the_hourly_limit", side_effect=counted),
			mock.patch.object(wa, "_once", return_value=True),
			mock.patch.object(wa, "_compose_reply", side_effect=compose),
			mock.patch.object(wa, "_set_typing"),
			mock.patch.object(wa, "_wants_voice", return_value=False),
			mock.patch.object(wa, "_send_reply", side_effect=sent),
			mock.patch.object(
				wa, "_nothing_is_waiting_now", side_effect=lambda m, u: seen.__setitem__("forgot", 1)
			),
			mock.patch("ai_assist.shortcuts.saved", return_value=[]),
			mock.patch.object(menu, "_last_thing_said", side_effect=lambda m: self.last),
		):
			wa.autoreply("WAM-9")
		if seen.get("last"):
			self.last = seen["last"]
		seen["msg"] = msg
		return seen

	last = ""

	def test_menu_is_answered_with_the_list_and_nothing_is_asked_of_the_assistant(self):
		seen = self._answer("Menu")
		self.assertEqual(len(seen["replies"]), 1)
		self.assertIn("1. Today's activity", seen["replies"][0])
		self.assertEqual(seen["asked"], [])
		# It is still a message to a phone, so it is counted like one.
		self.assertEqual(seen["counted"], 1)
		# And a yes after it no longer means whatever was proposed before it.
		self.assertEqual(seen["forgot"], 1)

	def test_a_number_after_it_is_answered_as_if_it_had_been_typed(self):
		self._answer("menu")
		seen = self._answer("3")
		self.assertEqual(seen["asked"], ["Outstanding receivables"])
		self.assertEqual(len(seen["replies"]), 1)
		# What the number stood for is said first: a digit is easy to mistype.
		self.assertTrue(seen["replies"][0].startswith("\u201cOutstanding receivables\u201d\n\n"))
		self.assertTrue(seen["replies"][0].endswith("Here it is."))
		# And the record says both what was sent and what it meant.
		self.assertEqual(seen["msg"]["_stored"], [{"body": "3. Outstanding receivables"}])

	def test_a_number_with_no_list_before_it_is_put_to_the_assistant_as_it_is(self):
		seen = self._answer("3")
		self.assertEqual(seen["asked"], ["3"])
		self.assertEqual(seen["replies"], ["Here it is."])
		self.assertNotIn("_stored", seen["msg"])

	def test_a_number_two_messages_later_is_not_a_choice(self):
		self._answer("menu")
		self._answer("how much stock of widgets")
		seen = self._answer("2")
		self.assertEqual(seen["asked"], ["2"])

	def test_a_voice_note_is_never_a_menu_word_or_a_choice(self):
		self._answer("menu")
		seen = self._answer("2", message_type="audio")
		self.assertEqual(seen["asked"], ["2"])


class TestTheScreensOfferThem(unittest.TestCase):
	def _read(self, *parts):
		here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
		with open(os.path.join(here, *parts), encoding="utf-8") as f:
			return f.read()

	def test_both_screens_fetch_save_and_remove_through_the_same_calls(self):
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._read("public", "js", name)
			with self.subTest(script=name):
				self.assertIn("ai_assist.shortcuts.save", script)
				self.assertIn("ai_assist.shortcuts.remove", script)

	def test_with_a_file_waiting_a_shortcut_is_put_in_the_box_and_never_sent(self):
		# Reading the file is what costs. They are to say what they want first.
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._read("public", "js", name)
			using = script.split("function useShortcut(row) {", 1)[1].split("\n\tfunction ", 1)[0]
			with self.subTest(script=name):
				waiting = using.index("if (row.blanks || st ||")
				typed = using.index("return typeIntoBox(row.prompt);")
				sent = using.index("sendText(")
				self.assertLess(waiting, typed)
				self.assertLess(typed, sent)

	def test_a_shortcut_with_a_blank_is_finished_by_the_person(self):
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._read("public", "js", name)
			with self.subTest(script=name):
				# The first blank is selected, and Tab goes to the next.
				self.assertIn(
					"if (first) ta.setSelectionRange(first.index, first.index + first[0].length);", script
				)
				self.assertIn("if (nextBlank(e.shiftKey ? -1 : 1)) e.preventDefault();", script)
				# A slash asks for the list only in an empty box.
				self.assertIn(
					'if (e.key === "/" && !ta.value && !e.ctrlKey && !e.metaKey && !e.altKey) {', script
				)

	def test_the_list_is_asked_for_only_by_the_people_who_use_it(self):
		# Not on every Desk page of every person: the first time the window is opened.
		widget = self._read("public", "js", "assist_widget.bundle.js")
		starting = widget.split("\tfunction start() {", 1)[1].split("\n\t}\n", 1)[0]
		self.assertNotIn("loadShortcuts", starting)
		opening = widget.split("\tfunction togglePanel(show) {", 1)[1].split("\n\t}\n", 1)[0]
		self.assertIn("loadShortcuts();", opening)

	def test_what_somebody_saved_is_never_put_in_the_page_as_markup(self):
		# A shared shortcut is written by one person and drawn on everybody's screen.
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._read("public", "js", name)
			drawing = script.split("function shortcutRow(", 1)[1].split("\n\tfunction ", 1)[0]
			with self.subTest(script=name):
				self.assertIn("esc(", drawing)
				for raw in ("+ s.label +", "+ s.prompt +", "+ row.label +", "+ row.prompt +"):
					self.assertNotIn(raw, drawing)
