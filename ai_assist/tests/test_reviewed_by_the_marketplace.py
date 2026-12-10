# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""What a marketplace review asks of the code, kept true by tests.

A reviewer reads an app for three things before letting it near other people's
sites: does it start other programs, does it change who it is running as, and
does it save half-finished work behind the framework's back. Each has a narrow,
written-down answer here. These tests are what stop the answer from quietly
growing: a second place that switches user, a commit with no reason beside it,
a helper that shells out.
"""

import os
import re
import unittest

import frappe

from ai_assist.acting import acting_as
from ai_assist.ai_assist.doctype.ai_call_log import ai_call_log

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(APP)
OTHER = "reviewed-other@example.com"


def _sources():
	for folder, _dirs, files in os.walk(APP):
		if os.sep + "tests" in folder or "node_modules" in folder:
			continue
		for name in files:
			if name.endswith(".py"):
				path = os.path.join(folder, name)
				with open(path, encoding="utf-8") as f:
					yield os.path.relpath(path, APP), f.read()


class TestActingAs(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		if not frappe.db.exists("User", OTHER):
			frappe.get_doc(
				{"doctype": "User", "email": OTHER, "first_name": "Reviewed", "send_welcome_email": 0}
			).insert(ignore_permissions=True)

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.delete("User", {"name": OTHER})

	def setUp(self):
		frappe.set_user("Administrator")

	def test_the_block_runs_as_the_named_user_and_no_longer(self):
		with acting_as(OTHER):
			self.assertEqual(frappe.session.user, OTHER)
		self.assertEqual(frappe.session.user, "Administrator")

	def test_the_caller_is_put_back_when_the_block_fails(self):
		with self.assertRaises(ValueError):
			with acting_as(OTHER):
				raise ValueError("went wrong while acting as somebody else")
		self.assertEqual(frappe.session.user, "Administrator")

	def test_naming_nobody_changes_nothing(self):
		with acting_as(None):
			self.assertEqual(frappe.session.user, "Administrator")
		with acting_as("Administrator"):
			self.assertEqual(frappe.session.user, "Administrator")
		self.assertEqual(frappe.session.user, "Administrator")

	def test_nested_blocks_unwind_in_order(self):
		with acting_as(OTHER):
			with acting_as("Guest"):
				self.assertEqual(frappe.session.user, "Guest")
			self.assertEqual(frappe.session.user, OTHER)
		self.assertEqual(frappe.session.user, "Administrator")


class TestWhatAReviewerLooksFor(unittest.TestCase):
	def test_only_one_file_changes_who_the_code_runs_as(self):
		switching = sorted(path for path, text in _sources() if re.search(r"\bset_user\(", text))
		self.assertEqual(switching, ["acting.py"])

	def test_no_other_program_is_started(self):
		for path, text in _sources():
			with self.subTest(path=path):
				self.assertIsNone(
					re.search(r"^\s*(import|from)\s+subprocess\b|os\.system\(|os\.popen\(", text, re.M),
					f"{path} starts another program",
				)

	def test_nothing_is_written_to_a_temporary_file(self):
		for path, text in _sources():
			with self.subTest(path=path):
				self.assertIsNone(
					re.search(r"^\s*(import|from)\s+tempfile\b", text, re.M),
					f"{path} writes to a temporary file",
				)

	def test_every_manual_commit_says_why(self):
		"""A commit outside a patch carries its reason on the lines above it."""
		for path, text in _sources():
			if path.startswith("patches" + os.sep):
				continue
			lines = text.splitlines()
			for i, line in enumerate(lines):
				if "frappe.db.commit()" not in line or line.lstrip().startswith("#"):
					continue
				with self.subTest(path=path, line=i + 1):
					before = lines[i - 1].strip() if i else ""
					self.assertTrue(
						before.startswith("#") or "#" in line,
						f"{path}:{i + 1} commits without saying why",
					)

	def test_no_hook_runs_for_every_document_on_the_site(self):
		"""On a shared bench a catch-all hook taxes every save of every app."""
		from ai_assist import hooks

		for doctype, events in getattr(hooks, "doc_events", {}).items():
			with self.subTest(document=doctype):
				self.assertIsInstance(doctype, str)
				self.assertNotIn("*", doctype)
				self.assertTrue(events)

	def test_only_one_file_reads_the_secrets_this_site_keeps(self):
		"""Read anywhere else, a restored site shows a technical dialog on every page."""
		reading = sorted(
			path
			for path, text in _sources()
			if re.search(r"\bget_password\(|\bget_decrypted_password\(", text)
		)
		self.assertEqual(reading, ["sealed.py"])

	def test_the_readme_leaves_installing_to_its_own_page(self):
		"""The listing shows the README, and a listing may not carry install commands."""
		with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
			readme = f.read()
		self.assertIsNone(re.search(r"bench\s+get-app|bench\s+(--site\s+\S+\s+)?install-app", readme))
		self.assertTrue(os.path.exists(os.path.join(ROOT, "docs", "INSTALL.md")))


class TestOldContentIsCleared(unittest.TestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_it_reports_how_many_rows_it_cleared(self):
		before = frappe.db.count("AI Call Log")
		for days_ago, prompt in ((40, "an old question"), (41, "another old question"), (1, "a new one")):
			frappe.get_doc(
				{
					"doctype": "AI Call Log",
					"occurred_on": frappe.utils.add_days(frappe.utils.now_datetime(), -days_ago),
					"prompt": prompt,
					"response": "an answer",
				}
			).insert(ignore_permissions=True)
		self.assertEqual(frappe.db.count("AI Call Log"), before + 3)

		cleared = ai_call_log.purge_old_content(days=30)

		self.assertGreaterEqual(cleared, 2)
		kept = frappe.get_all("AI Call Log", filters={"prompt": "a new one"}, pluck="name")
		self.assertEqual(len(kept), 1)
		self.assertFalse(frappe.get_all("AI Call Log", filters={"prompt": ("like", "%old question")}))
