"""Tests for Builder: what it may change, where it may be approved, and whether
a change can really be taken back.

Builder writes ERP metadata, which is the one kind of write where getting it
wrong is not one bad row but every row of a doctype. So the fence (the
catalogue), the ceiling (which channel may approve what) and the undo (the
snapshot a revert restores) each get tests of their own.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist.builder import catalogue, engine


class _Doc(dict):
	"""Stands in for a Frappe document or child row."""

	def __getattr__(self, k):
		return self.get(k)

	def db_set(self, field, value=None, update_modified=True):
		self.update(field if isinstance(field, dict) else {field: value})

	def as_dict(self):
		return dict(self)


class TestWhatBuilderMayTouch(unittest.TestCase):
	def test_an_unlisted_doctype_is_refused(self):
		# The allowlist is the fence. Anything not named in it is not ours.
		for doctype in ["User", "Sales Invoice", "OAuth Client", "System Settings"]:
			with self.assertRaises(Exception, msg=doctype):
				catalogue.check("Create", doctype, payload={"x": 1})

	def test_ai_assist_cannot_rewrite_itself(self):
		with self.assertRaises(Exception):
			catalogue.check("Update", "AI Build", "BUILD-26-00001", {"status": "Applied"})

	def test_a_view_is_safe_and_a_workflow_is_not(self):
		self.assertEqual(catalogue.check("Create", "Dashboard Chart", payload={"chart_name": "x"}),
		                 catalogue.SAFE)
		self.assertEqual(catalogue.check("Create", "Workflow", payload={"workflow_name": "x"}),
		                 catalogue.CAREFUL)
		self.assertEqual(catalogue.check("Create", "Server Script", payload={"script": "x"}),
		                 catalogue.CODE)

	def test_a_report_is_judged_by_what_kind_of_report_it_is(self):
		# Report Builder is saved columns and filters. A Query Report carries SQL.
		self.assertEqual(
			catalogue.check("Create", "Report", payload={"report_type": "Report Builder"}),
			catalogue.CAREFUL)
		self.assertEqual(
			catalogue.check("Create", "Report", payload={"report_type": "Query Report",
			                                             "query": "select 1"}),
			catalogue.CODE)

	def test_a_change_to_something_has_to_say_which_something(self):
		with self.assertRaises(Exception):
			catalogue.check("Update", "Custom Field", None, {"label": "x"})

	def test_the_riskiest_step_decides_the_set(self):
		self.assertEqual(catalogue.worst([catalogue.SAFE, catalogue.CODE, catalogue.CAREFUL]),
		                 catalogue.CODE)
		self.assertEqual(catalogue.worst([]), catalogue.SAFE)
		self.assertTrue(catalogue.at_most(catalogue.SAFE, catalogue.CAREFUL))
		self.assertFalse(catalogue.at_most(catalogue.CODE, catalogue.CAREFUL))


class TestWhereAChangeMayBeApproved(unittest.TestCase):
	def _ceiling(self, channel, **conf):
		base = {"enabled": True, "allow_code": False, "whatsapp": True}
		base.update(conf)
		with mock.patch.object(engine, "settings", return_value=base):
			return engine.ceiling(channel)

	def test_whatsapp_may_approve_only_the_harmless_kind(self):
		# There is no diff on a phone, so the only thing that can be approved
		# there is the kind that adds a way to look at data.
		self.assertEqual(self._ceiling("WhatsApp"), catalogue.SAFE)

	def test_whatsapp_can_be_switched_off_entirely(self):
		self.assertIsNone(self._ceiling("WhatsApp", whatsapp=False))

	def test_desk_stops_at_careful_until_code_is_allowed(self):
		self.assertEqual(self._ceiling("Desk"), catalogue.CAREFUL)
		self.assertEqual(self._ceiling("Desk", allow_code=True), catalogue.CODE)


class TestTheDiffAHumanReads(unittest.TestCase):
	def _build(self, steps):
		return _Doc(name="BUILD-26-00001", steps=[_Doc(idx=i + 1, **s)
		                                          for i, s in enumerate(steps)])

	def test_a_create_shows_everything_it_will_write(self):
		build = self._build([{
			"action": "Create", "target_doctype": "Custom Field", "target_name": None,
			"payload": json.dumps({"dt": "Sales Order", "label": "Credit Days"}),
			"note": "Add a credit days box", "risk": "Careful", "state": "Pending",
		}])
		with mock.patch.object(frappe.db, "exists", return_value=False):
			rows = engine.diff(build)
		self.assertEqual(len(rows), 1)
		self.assertEqual({c["field"] for c in rows[0]["changes"]}, {"dt", "label"})
		self.assertTrue(all(c["from"] is None for c in rows[0]["changes"]))

	def test_an_update_shows_only_what_moves(self):
		# A form has eighty fields. A review that lists all eighty is not a
		# review, so only the fields that actually change are shown.
		build = self._build([{
			"action": "Update", "target_doctype": "Notification", "target_name": "Overdue",
			"payload": json.dumps({"subject": "New subject", "enabled": 1}),
			"before": json.dumps({"subject": "Old subject", "enabled": 1, "message": "hi"}),
			"note": "Reword it", "risk": "Careful", "state": "Pending",
		}])
		rows = engine.diff(build)
		self.assertEqual([c["field"] for c in rows[0]["changes"]], ["subject"])
		self.assertEqual(rows[0]["changes"][0]["from"], "Old subject")
		self.assertEqual(rows[0]["changes"][0]["to"], "New subject")


class TestItCanBeTakenBack(unittest.TestCase):
	def test_a_create_is_undone_by_deleting_what_it_made(self):
		step = _Doc(action="Create", target_doctype="Dashboard Chart",
		            target_name="Sales By Month", payload="{}")
		with mock.patch.object(frappe.db, "exists", return_value=True), \
		     mock.patch.object(frappe, "delete_doc") as deleted:
			engine._revert_step(step)
		deleted.assert_called_once()
		self.assertEqual(deleted.call_args[0][:2], ("Dashboard Chart", "Sales By Month"))

	def test_an_update_restores_only_the_fields_it_changed(self):
		# Anything else that moved since was somebody else's work, and undoing
		# it would be this change taking back a change it never made.
		doc = _Doc(subject="New", enabled=1, message="edited by a human later")
		saved = {}
		step = _Doc(action="Update", target_doctype="Notification", target_name="Overdue",
		            payload=json.dumps({"subject": "New"}),
		            before=json.dumps({"subject": "Old", "message": "original"}))

		class _Target(_Doc):
			def save(self):
				saved.update(self)

		target = _Target(doc)
		with mock.patch.object(frappe.db, "exists", return_value=True), \
		     mock.patch.object(frappe, "get_doc", return_value=target):
			engine._revert_step(step)
		self.assertEqual(saved["subject"], "Old")
		self.assertEqual(saved["message"], "edited by a human later")

	def test_a_delete_is_undone_by_putting_the_record_back(self):
		step = _Doc(action="Delete", target_doctype="Dashboard Chart", target_name="Old Chart",
		            payload="{}", before=json.dumps({"chart_name": "Old Chart", "type": "Bar"}))
		made = {}

		class _New(_Doc):
			def insert(self, set_name=None):
				made.update(self)
				made["set_name"] = set_name

		with mock.patch.object(frappe.db, "exists", return_value=False), \
		     mock.patch.object(frappe, "get_doc", side_effect=lambda d: _New(d)):
			engine._revert_step(step)
		self.assertEqual(made["doctype"], "Dashboard Chart")
		self.assertEqual(made["set_name"], "Old Chart")
