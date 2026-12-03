# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The /assist page and the script that drives it have to agree on the tabs.

They are two files, edited separately, and nothing joins them until a browser
does. When Builder was added to the script and not to the template, the script
looked up a conversation pane that was not there, threw on its first pass, and
the whole page stopped at "Loading quick queries": no side panel, no chat, for
everybody. No Python test loads a page, so this one reads both files instead.
"""

import os
import re
import unittest
from unittest import mock

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
	with open(os.path.join(APP, *parts), encoding="utf-8") as f:
		return f.read()


class TestTabsExistOnBothSides(unittest.TestCase):
	def setUp(self):
		self.script = _read("public", "js", "assist_page.bundle.js")
		self.page = _read("www", "assist", "index.html")
		found = re.search(r"var TAB_IDS = \[([^\]]+)\]", self.script)
		self.assertIsNotNone(found, "the script no longer declares its tabs this way")
		self.tabs = re.findall(r'"([a-z_]+)"', found.group(1))

	def test_the_script_declares_the_tabs_we_think_it_does(self):
		self.assertEqual(self.tabs, ["chat", "cowork", "builder"])

	def test_every_tab_has_a_button_and_a_conversation_pane(self):
		for tab in self.tabs:
			self.assertIn(f'data-tab="{tab}"', self.page, f"no tab button for {tab}")
			self.assertIn(f'data-thread="{tab}"', self.page, f"no conversation pane for {tab}")

	def test_the_page_has_no_tab_the_script_does_not_know(self):
		for tab in re.findall(r'data-(?:tab|thread)="([a-z_]+)"', self.page):
			self.assertIn(tab, self.tabs)

	def test_a_missing_pane_no_longer_stops_the_page(self):
		# The guard that turns the next mismatch into a missing tab rather than
		# a dead page.
		self.assertIn("TAB_IDS = TAB_IDS.filter(", self.script)

	def test_builder_starts_hidden_and_is_shown_by_the_server(self):
		button = re.search(r'<button[^>]*data-tab="builder"[^>]*>', self.page).group(0)
		self.assertIn("hidden", button)
		self.assertIn("B.can_build", self.script)


class TestWhoIsOfferedBuilder(unittest.TestCase):
	def test_only_someone_who_could_apply_a_change(self):
		from ai_assist import api
		from ai_assist.builder import engine

		on, off = {"enabled": True}, {"enabled": False}
		for can, conf, want in ((True, on, True), (False, on, False), (True, off, False)):
			with (
				mock.patch.object(engine, "can_build", return_value=can),
				mock.patch.object(engine, "settings", return_value=conf),
			):
				self.assertIs(api._can_build(), want, (can, conf))

	def test_a_broken_setting_hides_it_rather_than_breaking_the_page(self):
		from ai_assist import api
		from ai_assist.builder import engine

		with mock.patch.object(engine, "can_build", side_effect=RuntimeError("boom")):
			self.assertIs(api._can_build(), False)
