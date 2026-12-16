# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A form filled in front of the person, and what this site lets be typed into it.

What comes back from upstream is a request. These tests are about the two
places it is held to account here: what is said about the screen on the way up,
and which steps reach the browser on the way down. ToDo and its like are used
because every site has them.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist import api, live
from ai_assist.ai import brain

PLAN = [{"op": "new", "doctype": "ToDo", "values": {"description": "Call Ramesh", "docstatus": 1}}]


def _ops(out):
	return [s["op"] for s in out["steps"]]


class TestWhatMayBeTyped(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_a_new_form_and_its_fields(self):
		out = live.steps(
			[{"op": "new", "doctype": "ToDo", "values": {"description": "Call Ramesh", "priority": "High"}}]
		)
		self.assertEqual(_ops(out), ["new", "set", "set"])
		self.assertEqual(out["steps"][0], {"op": "new", "doctype": "ToDo"})
		self.assertEqual(
			{s["field"]: s["value"] for s in out["steps"][1:]},
			{"description": "Call Ramesh", "priority": "High"},
		)
		self.assertEqual(out["skipped"], [])

	def test_there_is_no_step_that_saves_or_submits(self):
		for op in ("save", "submit", "cancel", "delete", "amend", "run", "eval", "route", "", None):
			out = live.steps([{"op": op, "doctype": "ToDo", "values": {"description": "x"}, "name": "x"}])
			self.assertEqual(out["steps"], [], op)

	def test_a_field_that_is_not_there_is_left_out_and_said(self):
		out = live.steps([{"op": "new", "doctype": "ToDo", "values": {"colour": "red", "description": "x"}}])
		self.assertEqual([s.get("field") for s in out["steps"]], [None, "description"])
		self.assertEqual(len(out["skipped"]), 1)
		self.assertIn("colour", out["skipped"][0])

	def test_what_is_never_typed_whatever_was_asked(self):
		for field in ("docstatus", "owner", "name", "modified_by", "creation", "idx", "naming_series"):
			out = live.steps([{"op": "new", "doctype": "ToDo", "values": {field: "1"}}])
			self.assertEqual(_ops(out), ["new"], field)

	def test_a_read_only_or_hidden_field_is_not_typed_into(self):
		meta = frappe.get_meta("ToDo")
		for prop in ("read_only", "hidden"):
			df = meta.get_field("priority")
			old = df.get(prop)
			df.set(prop, 1)
			try:
				out = live.steps([{"op": "new", "doctype": "ToDo", "values": {"priority": "High"}}])
			finally:
				df.set(prop, old)
			self.assertEqual(_ops(out), ["new"], prop)
			self.assertEqual(len(out["skipped"]), 1, prop)

	def test_a_field_above_their_permission_level_is_not_typed_into(self):
		meta = frappe.get_meta("ToDo")
		df = meta.get_field("priority")
		df.permlevel = 3
		try:
			with mock.patch.object(type(meta), "get_permlevel_access", return_value=[0]):
				out = live.steps([{"op": "new", "doctype": "ToDo", "values": {"priority": "High"}}])
		finally:
			df.permlevel = 0
		self.assertEqual(_ops(out), ["new"])

	def test_a_link_must_name_a_real_record(self):
		out = live.steps(
			[{"op": "new", "doctype": "ToDo", "values": {"allocated_to": "nobody-at-all@example.com"}}]
		)
		self.assertEqual(_ops(out), ["new"])
		self.assertIn("nobody-at-all@example.com", out["skipped"][0])
		out = live.steps([{"op": "new", "doctype": "ToDo", "values": {"allocated_to": "Administrator"}}])
		self.assertEqual(_ops(out), ["new", "set"])

	def test_who_and_what_are_typed_before_how_much(self):
		"""Choosing a record makes the form fetch things; a stated value lands after."""
		out = live.steps(
			[
				{
					"op": "new",
					"doctype": "ToDo",
					"values": {"description": "x", "priority": "High", "allocated_to": "Administrator"},
				}
			]
		)
		self.assertEqual([s["field"] for s in out["steps"][1:]], ["allocated_to", "description", "priority"])

	def test_a_value_is_one_plain_thing_of_a_sane_size(self):
		out = live.steps(
			[
				{
					"op": "new",
					"doctype": "ToDo",
					"values": {"description": "x" * 5000, "priority": ["High"], "status": {"$ne": 1}},
				}
			]
		)
		self.assertEqual([s.get("field") for s in out["steps"]], [None, "description"])
		self.assertEqual(len(out["steps"][1]["value"]), live.MAX_TEXT)

	def test_someone_who_may_not_create_it_gets_no_form(self):
		with mock.patch.object(live.frappe, "has_permission", return_value=False):
			out = live.steps([{"op": "new", "doctype": "ToDo", "values": {"description": "x"}}])
		self.assertEqual(out["steps"], [])
		self.assertIn("permission", out["skipped"][0])

	def test_not_everything_is_a_form(self):
		for doctype in ("System Settings", "DocField", "No Such Thing", "", None, ["ToDo"]):
			out = live.steps([{"op": "new", "doctype": doctype, "values": {"x": 1}}])
			self.assertEqual(out["steps"], [], doctype)

	def test_rows_go_into_a_table_the_form_has(self):
		out = live.steps(
			[
				{
					"op": "new",
					"doctype": "Contact",
					"values": {"first_name": "Ramesh"},
					"rows": {
						"links": [
							{"link_doctype": "User"},
							{"link_doctype": "No Such Thing"},
							{"colour": "red"},
						],
						"nothing": [{"a": 1}],
					},
				}
			]
		)
		self.assertEqual(_ops(out), ["new", "set", "row"])
		row = out["steps"][2]
		self.assertEqual(
			(row["table"], row["values"][0]["field"], row["values"][0]["value"]),
			("links", "link_doctype", "User"),
		)
		self.assertEqual(len(out["skipped"]), 3)

	def test_a_row_is_typed_whole_or_not_at_all(self):
		"""A line with a quantity and no item is worse than no line."""
		rows = {"links": [{"link_doctype": "No Such Thing", "link_title": "Ramesh"}]}
		out = live.steps([{"op": "new", "doctype": "Contact", "rows": rows}])
		self.assertEqual(_ops(out), ["new"])

	def test_how_much_one_turn_types_has_an_end(self):
		rows = {"email_ids": [{"email_id": "a@example.com"}] * (live.MAX_STEPS + 40)}
		out = live.steps([{"op": "new", "doctype": "Contact", "rows": rows}])
		self.assertEqual(len(out["steps"]), live.MAX_STEPS)
		self.assertTrue(out["skipped"])

	def test_junk_is_nothing(self):
		for plan in (None, "new", 7, {"op": "new"}, [None, 3, "x", []], [{"op": "new"}]):
			self.assertEqual(live.steps(plan)["steps"], [], plan)


class TestChangingTheFormThatIsOpen(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		self.todo = frappe.get_doc({"doctype": "ToDo", "description": "Call Ramesh"}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def test_each_step_says_which_form_it_is_for(self):
		out = live.steps(
			[{"op": "change", "doctype": "ToDo", "name": self.todo.name, "set": {"priority": "High"}}]
		)
		self.assertEqual(
			out["steps"],
			[
				{
					"op": "set",
					"field": "priority",
					"label": "Priority",
					"value": "High",
					"on": {"doctype": "ToDo", "name": self.todo.name},
				}
			],
		)

	def test_a_form_not_saved_yet_can_be_changed_by_someone_who_may_create_one(self):
		out = live.steps(
			[{"op": "change", "doctype": "ToDo", "name": "new-todo-abc", "set": {"priority": "High"}}]
		)
		self.assertEqual(_ops(out), ["set"])
		with mock.patch.object(live.frappe, "has_permission", return_value=False):
			out = live.steps(
				[{"op": "change", "doctype": "ToDo", "name": "new-todo-abc", "set": {"priority": "High"}}]
			)
		self.assertEqual(out["steps"], [])

	def test_a_document_they_may_not_write_is_not_typed_into(self):
		with mock.patch("frappe.model.document.Document.has_permission", return_value=False):
			out = live.steps(
				[{"op": "change", "doctype": "ToDo", "name": self.todo.name, "set": {"priority": "High"}}]
			)
		self.assertEqual(out["steps"], [])
		self.assertIn("cannot be changed", out["skipped"][0])

	def test_a_submitted_document_is_not_typed_into(self):
		doc = frappe.get_doc("ToDo", self.todo.name)
		doc.docstatus = 1
		with mock.patch.object(live.frappe, "get_doc", return_value=doc):
			out = live.steps(
				[{"op": "change", "doctype": "ToDo", "name": self.todo.name, "set": {"priority": "High"}}]
			)
		self.assertEqual(out["steps"], [])

	def test_rows_are_removed_from_the_bottom_up(self):
		"""Or taking out line 1 would make the old line 3 the new line 2."""
		out = live.steps(
			[
				{
					"op": "change",
					"doctype": "Contact",
					"name": "new-contact-x",
					"remove_rows": [
						{"table": "email_ids", "row": 1},
						{"table": "email_ids", "row": 3},
						{"table": "email_ids", "row": 0},
						{"table": "nothing", "row": 1},
					],
					"set_rows": [{"table": "email_ids", "row": 2, "values": {"email_id": "b@example.com"}}],
					"add_rows": {"email_ids": [{"email_id": "c@example.com"}]},
				}
			]
		)
		self.assertEqual(_ops(out), ["row_set", "row_remove", "row_remove", "row"])
		self.assertEqual([s["row"] for s in out["steps"][1:3]], [3, 1])


class TestWhatIsSaidAboutTheScreen(unittest.TestCase):
	def test_no_screen_is_no_screen(self):
		for raw in (None, "", "Sales Order", 7, ["x"]):
			self.assertIsNone(live.seen(raw), raw)

	def test_a_screen_with_no_form_or_an_unknown_one_is_empty(self):
		self.assertEqual(live.seen({}), {})
		self.assertEqual(live.seen({"doctype": "No Such Thing", "values": {"a": 1}}), {})

	def test_it_is_cut_to_a_shape_and_a_size(self):
		seen = live.seen(
			{
				"doctype": "ToDo",
				"name": "x" * 900,
				"is_new": "yes",
				"docstatus": 9,
				"extra": "dropped",
				"values": {**{f"f{i}": "v" * 900 for i in range(200)}, "deep": {"a": 1}, "many": [1, 2]},
				"rows": {f"t{i}": [{"a": "b\n" * 400, "deep": {"x": 1}}] * 200 for i in range(40)},
			}
		)
		self.assertEqual((seen["doctype"], seen["is_new"], seen["docstatus"]), ("ToDo", 1, 0))
		self.assertEqual(len(seen["name"]), live.SEEN_TEXT)
		self.assertLessEqual(len(seen["values"]), live.SEEN_VALUES)
		self.assertNotIn("deep", seen["values"])
		self.assertNotIn("extra", seen)
		self.assertLessEqual(len(seen["rows"]), live.SEEN_TABLES)
		for rows in seen["rows"].values():
			self.assertLessEqual(len(rows), live.SEEN_ROWS)
			self.assertNotIn("\n", rows[0]["a"])
			self.assertNotIn("deep", rows[0])
		self.assertLess(len(json.dumps(seen)), 60000)


class TestTheChatEndpoint(unittest.TestCase):
	"""desk_chat: who is offered a screen, and what comes back to the browser."""

	def setUp(self):
		frappe.set_user("Administrator")

	def _chat(self, agent, screen, plan=None, can_draft=True):
		sent = {}

		def ask(message, **kw):
			sent.update(kw)
			out = {"reply": "On your screen.", "history": []}
			if plan is not None:
				out["screen"] = plan
			return out

		with (
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=can_draft),
			mock.patch.object(api, "_agent_builds", return_value=False),
			mock.patch.object(brain, "ask", side_effect=ask),
			mock.patch(
				"ai_assist.ai_assist.doctype.ai_assist_note.ai_assist_note.as_context", return_value=""
			),
			mock.patch.object(api, "_memories", return_value=[]),
		):
			out = api.desk_chat("an order for Ramesh", agent=agent, screen=screen)
		return out, sent

	def test_the_screen_goes_up_for_an_agent_that_may_draft(self):
		_out, sent = self._chat(
			"operator", json.dumps({"doctype": "ToDo", "name": "new-todo-1", "is_new": 1})
		)
		self.assertEqual(sent["screen"]["doctype"], "ToDo")
		_out, sent = self._chat("operator", "{}")
		self.assertEqual(sent["screen"], {})

	def test_and_for_nobody_else(self):
		_out, sent = self._chat("analyst", json.dumps({"doctype": "ToDo"}), can_draft=False)
		self.assertIsNone(sent["screen"])

	def test_no_screen_sent_means_none_offered(self):
		for screen in (None, "", "not json", "[1]"):
			_out, sent = self._chat("operator", screen)
			self.assertIsNone(sent["screen"], screen)

	def test_what_comes_back_is_checked_before_the_browser_sees_it(self):
		out, _sent = self._chat("operator", "{}", plan=PLAN)
		self.assertEqual(
			[(s["op"], s.get("field")) for s in out["screen"]["steps"]],
			[("new", None), ("set", "description")],
		)
		self.assertTrue(out["screen"]["skipped"])

	def test_steps_for_an_agent_that_may_not_draft_are_dropped(self):
		out, _sent = self._chat("analyst", "{}", plan=PLAN, can_draft=False)
		self.assertIsNone(out["screen"])

	def test_an_answer_that_typed_nothing_carries_no_steps(self):
		out, _sent = self._chat("operator", "{}")
		self.assertIsNone(out["screen"])


class TestTheScreenTravelsOnlyWhenThereIsOne(unittest.TestCase):
	def _context(self, **kw):
		with (
			mock.patch.object(brain, "register_user"),
			mock.patch.object(brain, "_call", return_value={}) as call,
		):
			brain.ask("hello", user="Administrator", **kw)
		return json.loads(call.call_args.kwargs["payload"]["context"])

	def test_not_said_at_all_without_one(self):
		self.assertNotIn("screen", self._context())

	def test_said_when_there_is_even_an_empty_one(self):
		self.assertEqual(self._context(screen={})["screen"], {})
		self.assertEqual(self._context(screen={"doctype": "ToDo"})["screen"], {"doctype": "ToDo"})
