# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""This site holds no model, no provider and no key, and cannot be handed one.

A site used to call a model itself. The settings form had a provider, a model
and a key for each of three slots, and an hourly job adopted whatever the
control plane sent down, key included. All of that is gone, and these tests are
what stops it drifting back: the form has nowhere to put a key, the job stores
none even when it is sent one, the values an older site typed in are wiped, and
a failed turn never names a vendor to the person looking at it.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import api
from ai_assist.ai import brain, federation, licence, telemetry
from ai_assist.patches.v1_0 import forget_local_model_settings as forget

SETTINGS = "AI Assist Settings"


class TestTheFormHasNowhereToPutAKey(unittest.TestCase):
	def test_no_provider_model_or_provider_key_field(self):
		names = {f.fieldname for f in frappe.get_meta(SETTINGS).fields}
		for gone in forget.PLAIN + forget.KEYS:
			self.assertNotIn(gone, names)

	def test_the_only_secret_is_this_sites_own_token(self):
		secrets = {f.fieldname for f in frappe.get_meta(SETTINGS).fields
		           if f.fieldtype == "Password"}
		self.assertEqual(secrets, {"control_token"})


class TestTheHourlyPullAdoptsLoggingOnly(unittest.TestCase):
	def setUp(self):
		self._before = {f: frappe.db.get_single_value(SETTINGS, f)
		                for f in ("log_calls", "log_content", "content_retention_days")}

	def tearDown(self):
		frappe.db.set_single_value(SETTINGS, self._before)
		frappe.db.commit()
		frappe.clear_document_cache(SETTINGS, SETTINGS)

	def _pull(self, reply):
		response = mock.Mock()
		response.json.return_value = {"message": reply}
		response.raise_for_status.return_value = None
		conf = {"url": "https://control.invalid", "site": "s", "token": "t"}
		with mock.patch.object(federation, "_conf", return_value=conf), \
		     mock.patch("requests.get", return_value=response):
			return federation.pull_config()

	def test_a_key_sent_down_is_not_stored(self):
		# An older control plane, or a hostile one, may still send these.
		self._pull({
			"relay": 0,
			"primary": {"provider": "acme-ai", "model": "big-1", "api_key": "sk-sent-down"},
			"fallback": {"provider": "other-ai", "model": "small-1", "api_key": "sk-other"},
			"log_calls": 1, "log_content": 0, "content_retention_days": 7,
		})
		stored = frappe.db.sql(
			"select field, value from tabSingles where doctype = %s", SETTINGS)
		flat = " ".join(f"{field}={value}" for field, value in stored)
		for leaked in ("acme-ai", "big-1", "other-ai", "small-1", "sk-sent-down", "sk-other"):
			self.assertNotIn(leaked, flat)
		kept = frappe.db.sql(
			"select fieldname from `__Auth` where doctype = %s and name = %s",
			(SETTINGS, SETTINGS))
		self.assertFalse({row[0] for row in kept} & set(forget.KEYS))

	def test_the_logging_settings_are_adopted(self):
		self._pull({"log_calls": 1, "log_content": 0, "content_retention_days": 7})
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "log_content"), 0)
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "content_retention_days"), 7)

	def test_a_site_allowed_its_own_settings_keeps_them(self):
		frappe.db.set_single_value(SETTINGS, "content_retention_days", 30)
		frappe.clear_document_cache(SETTINGS, SETTINGS)
		self._pull({"allow_site_override": 1, "content_retention_days": 7})
		self.assertEqual(frappe.db.get_single_value(SETTINGS, "content_retention_days"), 30)

	def test_an_unreachable_control_plane_breaks_nothing(self):
		conf = {"url": "https://control.invalid", "site": "s", "token": "t"}
		with mock.patch.object(federation, "_conf", return_value=conf), \
		     mock.patch("requests.get", side_effect=OSError("down")), \
		     mock.patch.object(frappe, "log_error"):
			self.assertIsNone(federation.pull_config())


class TestWhatAnOlderSiteTypedInIsWiped(unittest.TestCase):
	def test_values_and_keys_are_removed(self):
		for field, value in (("provider", "acme-ai"), ("model", "big-1"),
		                     ("fallback_provider", "other-ai"), ("vision_model", "eyes-1")):
			frappe.db.sql(
				"insert into tabSingles (doctype, field, value) values (%s, %s, %s)",
				(SETTINGS, field, value))
		for field in forget.KEYS:
			frappe.db.sql(
				"""insert into `__Auth` (doctype, name, fieldname, password, encrypted)
				   values (%s, %s, %s, %s, 1)
				   on duplicate key update password = values(password)""",
				(SETTINGS, SETTINGS, field, "ciphertext-of-a-provider-key"))

		forget.execute()

		left = frappe.db.sql(
			"select field from tabSingles where doctype = %s and field in %s",
			(SETTINGS, forget.PLAIN + forget.KEYS))
		self.assertEqual(left, ())
		keys = frappe.db.sql(
			"select fieldname from `__Auth` where doctype = %s and fieldname in %s",
			(SETTINGS, forget.KEYS))
		self.assertEqual(keys, ())

	def test_this_sites_own_token_survives(self):
		# The one credential that is this site's, and that everything depends on.
		frappe.db.sql(
			"""insert into `__Auth` (doctype, name, fieldname, password, encrypted)
			   values (%s, %s, 'control_token', 'ciphertext-of-the-site-token', 1)
			   on duplicate key update password = values(password)""",
			(SETTINGS, SETTINGS))
		try:
			forget.execute()
			kept = frappe.db.sql(
				"select password from `__Auth` where doctype = %s and fieldname = 'control_token'",
				SETTINGS)
			self.assertEqual(kept[0][0], "ciphertext-of-the-site-token")
		finally:
			frappe.db.rollback()

	def tearDown(self):
		frappe.db.rollback()


class TestAFailedTurnNamesNoVendor(unittest.TestCase):
	def test_the_control_planes_own_sentence_is_passed_on(self):
		said = "This site has used all its credits. Buy more on the Account page."
		self.assertEqual(api._friendly_ai_error(brain.BrainError(said)), said)
		self.assertEqual(api._friendly_ai_error(licence.LicenceError(said)), said)

	def test_anything_else_is_one_plain_sentence(self):
		# What used to be matched on and turned into "switch to <vendor>".
		for raw in ("HTTP 429: rate limit", "401 invalid api key",
		            "NameResolutionError: Max retries exceeded", "tier_not_allowed"):
			with mock.patch.object(frappe, "log_error"):
				shown = api._friendly_ai_error(RuntimeError(raw))
			self.assertNotIn(raw, shown)
			self.assertNotIn("key", shown.lower())
			self.assertNotIn("provider", shown.lower())


class TestACallLogRowCarriesNoPrice(unittest.TestCase):
	def test_a_connector_call_is_logged_with_no_cost(self):
		with mock.patch.object(telemetry, "_settings", return_value=None):
			telemetry.set_context(channel="MCP", user="Administrator")
			try:
				row = telemetry.log_call(kind="tool", provider="mcp",
				                         prompt="{}", result={"text": "{}"}, duration_ms=3)
			finally:
				telemetry.clear_context()
				frappe.db.rollback()
		self.assertIsNotNone(row, "logging must still work with the pricing gone")
		self.assertEqual(row["cost"], 0.0)
		self.assertEqual(row["rated"], 0)
		self.assertFalse(hasattr(telemetry, "compute_cost"))
