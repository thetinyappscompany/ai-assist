# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The two buttons under a draft: Submit and Discard.

Pressing one is the only place in the product where a document is made final
or removed, so three things are held here.

A submit that is refused leaves nothing behind. The request that carried it
ends well, with a sentence for the person, and a request that ends well is
committed. A document refused half-way, by a credit limit or by stock that is
not there, used to be committed as submitted with part of its postings made.

A document that goes through an approval workflow is not submitted from here.
On its own form the workflow's actions stand where Submit would be, each open
to the role the workflow names. A plain submit would walk past all of it.

And what the person is told is what happened: a draft that could not be deleted
is not called deleted.
"""

import os
import unittest
from unittest import mock

import frappe

from ai_assist import api

ORDER = "Draft Button Order"
NOTE = "Draft Button Note"
CLERK = "drafts-a-thing@example.com"
REFUSE = "ai_assist.tests.test_draft_buttons.refuse_after_posting"
ROLE = "Draft Button Clerk"


def refuse_after_posting(doc, method=None):
	"""Stands in for a submit that posts something and is then refused."""
	frappe.get_doc({"doctype": "ToDo", "description": f"posted for {doc.name}"}).insert(
		ignore_permissions=True
	)
	frappe.msgprint("Queued for the Desk before the refusal.")
	frappe.throw("Credit limit has been crossed for customer <b>Asha Traders</b>")


def _doctype(name, submittable):
	if frappe.db.exists("DocType", name):
		return
	everything = {"read": 1, "write": 1, "create": 1, "delete": 1}
	if submittable:
		everything.update(submit=1, cancel=1)
	frappe.get_doc(
		{
			"doctype": "DocType",
			"name": name,
			"module": "Custom",
			"custom": 1,
			"is_submittable": 1 if submittable else 0,
			"autoname": "hash",
			"fields": [{"fieldname": "customer", "fieldtype": "Data", "label": "Customer"}],
			"permissions": [
				{"role": "System Manager", **everything},
				# May make one and change it, and nothing more. Delete is
				# switched off by name: a permission row grants it otherwise.
				{"role": ROLE, "read": 1, "write": 1, "create": 1, "delete": 0},
			],
		}
	).insert(ignore_permissions=True)


def _card(doc):
	return {"doctype": doc.doctype, "docname": doc.name}


class _Base(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		if not frappe.db.exists("Role", ROLE):
			frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
				ignore_permissions=True
			)
		_doctype(ORDER, True)
		_doctype(NOTE, False)
		if not frappe.db.exists("User", CLERK):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": CLERK,
					"first_name": "Clerk",
					"send_welcome_email": 0,
					"enabled": 1,
				}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", CLERK).add_roles(ROLE)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		for name in (ORDER, NOTE):
			frappe.db.delete(name)
			frappe.delete_doc("DocType", name, force=True, ignore_permissions=True)
		frappe.delete_doc("User", CLERK, force=True, ignore_missing=True)
		frappe.delete_doc("Role", ROLE, force=True, ignore_missing=True)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		# Each test's own records are committed, as a draft made in an earlier
		# request is, so that what a refusal takes back can be told apart from it.
		self.order = frappe.get_doc({"doctype": ORDER, "customer": "Asha Traders"}).insert()
		frappe.db.commit()
		frappe.local.message_log = []

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.db.delete(ORDER)
		frappe.db.delete(NOTE)
		frappe.db.delete("ToDo", {"description": ("like", "posted for %")})
		frappe.db.commit()
		frappe.local.doc_events_hooks = None

	def _state(self, doc=None):
		return {"phase": "drafted", "draft": _card(doc or self.order)}

	def _refusing(self):
		frappe.local.doc_events_hooks = None
		frappe.get_doc_hooks()[ORDER] = {"on_submit": [REFUSE]}

	def _status(self, doc=None):
		return frappe.db.get_value(ORDER, (doc or self.order).name, "docstatus")


class TestSubmit(_Base):
	def test_a_draft_is_submitted(self):
		out = api._submit_draft(_card(self.order), self._state(), [])
		self.assertIn("Submitted", out["reply"])
		self.assertEqual(out["state"], {"phase": "idle"})
		self.assertEqual(self._status(), 1)

	def test_a_refused_submit_leaves_a_draft_and_none_of_its_postings(self):
		self._refusing()
		out = api._submit_draft(_card(self.order), self._state(), [{"role": "user", "content": "x"}])
		# The request ends well, so everything still standing is committed.
		frappe.db.commit()
		self.assertEqual(self._status(), 0)
		self.assertFalse(frappe.db.exists("ToDo", {"description": f"posted for {self.order.name}"}))
		self.assertIn("Could not submit", out["reply"])
		self.assertIn("still a draft", out["reply"])
		self.assertIn("Credit limit has been crossed for customer Asha Traders", out["reply"])
		# The card stays, so they can open it, fix it and try again.
		self.assertEqual(out["state"], self._state())
		self.assertEqual(out["history"], [{"role": "user", "content": "x"}])

	def test_what_the_refusal_queued_for_a_desk_is_not_shown_twice(self):
		self._refusing()
		frappe.msgprint("Said before the button was pressed.")
		api._submit_draft(_card(self.order), self._state(), [])
		self.assertEqual(len(frappe.local.message_log), 1)

	def test_somebody_who_may_not_submit_is_refused_and_it_stays_a_draft(self):
		frappe.set_user(CLERK)
		out = api._submit_draft(_card(self.order), self._state(), [])
		frappe.db.commit()
		self.assertIn("Could not submit", out["reply"])
		self.assertEqual(self._status(), 0)

	def test_one_that_goes_through_approval_is_not_submitted_from_here(self):
		with mock.patch.object(api, "approval_needed", return_value=True):
			out = api._submit_draft(_card(self.order), self._state(), [])
		self.assertEqual(self._status(), 0)
		self.assertIn("approval workflow", out["reply"])
		self.assertEqual(out["state"], self._state())
		self.assertEqual(out["actions"], [{"type": "form", "doctype": ORDER, "name": self.order.name}])

	def test_a_record_that_is_simply_saved_has_nothing_to_submit(self):
		note = frappe.get_doc({"doctype": NOTE, "customer": "Asha Traders"}).insert()
		out = api._submit_draft(_card(note), self._state(note), [])
		self.assertIn("saved already", out["reply"])
		self.assertEqual(frappe.db.get_value(NOTE, note.name, "docstatus"), 0)

	def test_one_submitted_already_is_not_submitted_again(self):
		self.order.submit()
		out = api._submit_draft(_card(self.order), self._state(), [])
		self.assertIn("not a draft any more", out["reply"])

	def test_a_draft_that_is_gone_or_was_never_one_is_just_said_so(self):
		for card in (
			{"doctype": ORDER, "docname": "no-such-order"},
			{"doctype": "No Such DocType", "docname": "x"},
			{"doctype": ORDER},
			{"doctype": 7, "docname": ["x"]},
			"ORDER-1",
			None,
		):
			with self.subTest(card=card):
				out = api._submit_draft(card, {"phase": "drafted", "draft": card}, [])
				self.assertIn("no longer there", out["reply"])
				self.assertEqual(out["state"], {"phase": "idle"})


class TestApproval(_Base):
	def test_a_workflow_on_the_document_type_is_what_asks_for_approval(self):
		self.assertFalse(api.approval_needed(ORDER))
		with mock.patch("frappe.model.workflow.get_workflow_name", return_value="Order Approval"):
			self.assertTrue(api.approval_needed(ORDER))
		with mock.patch("frappe.model.workflow.get_workflow_name", side_effect=RuntimeError("boom")):
			self.assertFalse(api.approval_needed(ORDER))

	def test_the_card_is_told_what_may_be_done_next(self):
		self.assertEqual(api.for_the_card(_card(self.order))["submit"], "yes")
		self.assertEqual(api.for_the_card({"doctype": NOTE, "docname": "x"})["submit"], "no")
		with mock.patch.object(api, "approval_needed", return_value=True):
			self.assertEqual(api.for_the_card(_card(self.order))["submit"], "approval")
			# Nothing to submit, so nothing to approve from here either.
			self.assertEqual(api.for_the_card({"doctype": NOTE, "docname": "x"})["submit"], "no")
		# What it was given is kept, and what is not a draft is left alone.
		self.assertEqual(
			api.for_the_card({"doctype": ORDER, "docname": "A", "link": "/app/x"})["link"], "/app/x"
		)
		for nothing in (None, {}, {"docname": "A"}):
			self.assertEqual(api.for_the_card(nothing), nothing)


class TestDiscard(_Base):
	def test_a_draft_is_deleted(self):
		out = api._discard_draft(_card(self.order), self._state(), [])
		self.assertIn("deleted", out["reply"])
		self.assertEqual(out["state"], {"phase": "idle"})
		self.assertFalse(frappe.db.exists(ORDER, self.order.name))

	def test_one_that_could_not_be_deleted_is_not_called_deleted(self):
		frappe.set_user(CLERK)
		out = api._discard_draft(_card(self.order), self._state(), [])
		frappe.db.commit()
		self.assertTrue(frappe.db.exists(ORDER, self.order.name))
		self.assertIn("Could not delete", out["reply"])
		self.assertIn("still there", out["reply"])
		self.assertEqual(out["state"], self._state())

	def test_a_submitted_document_is_not_discarded(self):
		self.order.submit()
		out = api._discard_draft(_card(self.order), self._state(), [])
		self.assertTrue(frappe.db.exists(ORDER, self.order.name))
		self.assertIn("cannot be discarded", out["reply"])

	def test_one_that_is_gone_already_is_just_gone(self):
		out = api._discard_draft({"doctype": ORDER, "docname": "no-such-order"}, self._state(), [])
		self.assertIn("already gone", out["reply"])
		self.assertEqual(out["state"], {"phase": "idle"})


class TestTheChatUsesThem(_Base):
	def _say(self, text, agent_may_draft=True):
		with (
			mock.patch.object(api, "_agent_allows_drafts", return_value=agent_may_draft),
			mock.patch("ai_assist.ai.agent.run_agent") as asked,
		):
			asked.return_value = {"reply": "From the assistant.", "history": []}
			out = api.desk_chat(text, history=[], agent="operator", state=self._state())
		return out, asked

	def test_submit_and_discard_are_done_here_and_ask_nobody(self):
		out, asked = self._say("submit")
		self.assertIn("Submitted", out["reply"])
		asked.assert_not_called()
		other = frappe.get_doc({"doctype": ORDER, "customer": "Ramesh & Co"}).insert()
		with (
			mock.patch.object(api, "_agent_allows_drafts", return_value=True),
			mock.patch("ai_assist.ai.agent.run_agent") as asked,
		):
			out = api.desk_chat("discard", history=[], agent="operator", state=self._state(other))
		self.assertIn("deleted", out["reply"])
		asked.assert_not_called()

	def test_an_agent_that_may_not_draft_cannot_submit_by_saying_so(self):
		out, asked = self._say("submit", agent_may_draft=False)
		asked.assert_called_once()
		self.assertEqual(self._status(), 0)
		self.assertEqual(out["reply"], "From the assistant.")

	def test_a_draft_goes_to_the_screen_with_what_may_be_done_to_it(self):
		with (
			mock.patch.object(api, "_agent_allows_drafts", return_value=True),
			mock.patch("ai_assist.ai.agent.run_agent") as asked,
		):
			asked.return_value = {"reply": "Drafted.", "history": [], "last_draft": _card(self.order)}
			out = api.desk_chat("make an order for Asha", history=[], agent="operator")
		self.assertEqual(out["draft"]["submit"], "yes")
		self.assertEqual(out["state"]["draft"]["submit"], "yes")


class TestTheScreens(unittest.TestCase):
	"""Both screens draw Submit only where the server says it may be pressed."""

	def _script(self, name):
		here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
		with open(os.path.join(here, "public", "js", name), encoding="utf-8") as f:
			return f.read()

	def test_submit_is_drawn_only_for_a_draft_that_can_be_submitted_here(self):
		for name in ("assist_widget.bundle.js", "assist_page.bundle.js"):
			script = self._script(name)
			with self.subTest(script=name):
				self.assertIn('var how = d.submit || "yes";', script)
				self.assertIn('how === "yes"', script)
				self.assertIn('how === "approval"', script)
				# The button is inside the condition, not beside it.
				drawn = script.split('how === "yes"', 1)[1][:160]
				self.assertIn("Submit</button>", drawn)
