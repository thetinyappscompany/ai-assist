# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""This site's key is sent in the body of a request, never in its address.

An address is written into the access log of every server and proxy it passes
through. The licence was checked every hour with the key in the address, and
so were the account and the settings. That key spends the site's credits, and
with it somebody could ask the assistant as any user of this ERP.

Also here, because it is the same page's job: once a payment has landed, this
site stops saying it has run out.
"""

import unittest
from unittest import mock

import frappe

from ai_assist.ai import billing, federation, licence

CONF = {"url": "https://supplier.invalid", "site": "erp.example.com", "token": "the-site-key"}


def _answer(message):
	response = mock.Mock(ok=True, status_code=200)
	response.json.return_value = {"message": message}
	response.raise_for_status.return_value = None
	return response


class TestNoKeyInAnAddress(unittest.TestCase):
	def _sent(self, call):
		with (
			mock.patch("requests.post", return_value=_answer({"ok": True})) as posted,
			mock.patch("requests.get", side_effect=AssertionError("asked by address")) as got,
		):
			call()
		got.assert_not_called()
		url = posted.call_args.args[0]
		self.assertNotIn("the-site-key", url)
		self.assertNotIn("?", url)
		self.assertNotIn("params", posted.call_args.kwargs)
		self.assertEqual(posted.call_args.kwargs["json"]["token"], "the-site-key")
		return posted

	def test_the_hourly_licence_check(self):
		with mock.patch("ai_assist.ai.control.server_url", return_value=CONF["url"]):
			posted = self._sent(lambda: licence.ask(CONF["site"], CONF["token"]))
		self.assertTrue(posted.call_args.args[0].endswith("ai_assist_control.api.verify"))

	def test_the_account_its_usage_and_a_quote(self):
		frappe.set_user("Administrator")
		with mock.patch.object(billing, "_conf", return_value=CONF):
			for call in (billing.account, billing.usage, lambda: billing.quote(50000)):
				self._sent(call)

	def test_the_hourly_settings(self):
		with (
			mock.patch.object(federation, "_conf", return_value=CONF),
			mock.patch.object(frappe, "get_doc"),
		):
			self._sent(federation.pull_config)


class TestAPaymentThatHasLandedEndsTheRefusal(unittest.TestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		licence.clear_cache()

	def tearDown(self):
		licence.clear_cache()

	def _remembered(self, state):
		frappe.cache().set_value(licence._CACHE_KEY, state, expires_in_sec=licence.DENY_TTL)

	def _account(self, **account):
		with mock.patch.object(billing, "_call", return_value=account):
			return billing.account()

	def test_credits_in_the_account_forget_a_remembered_no_credits(self):
		for reason in ("no_credits", "credits_expired"):
			self._remembered({"ok": False, "reason": reason, "message": "Buy more to carry on."})
			self._account(balance=50000, expired=False)
			self.assertIsNone(frappe.cache().get_value(licence._CACHE_KEY), reason)

	def test_an_account_still_empty_or_expired_changes_nothing(self):
		state = {"ok": False, "reason": "no_credits", "message": "Buy more to carry on."}
		for account in (
			{"balance": 0, "expired": False},
			{"balance": 500, "expired": True},
			{"balance": -40},
		):
			self._remembered(state)
			self._account(**account)
			self.assertEqual(frappe.cache().get_value(licence._CACHE_KEY), state, account)

	def test_a_refusal_for_another_reason_is_not_this_pages_to_forget(self):
		state = {"ok": False, "reason": "suspended", "message": "This site's subscription is suspended."}
		self._remembered(state)
		self._account(balance=50000, expired=False)
		self.assertEqual(frappe.cache().get_value(licence._CACHE_KEY), state)

	def test_a_yes_that_is_remembered_is_left_alone(self):
		state = {"ok": True, "reason": "ok", "message": None}
		self._remembered(state)
		self._account(balance=50000, expired=False)
		self.assertEqual(frappe.cache().get_value(licence._CACHE_KEY), state)

	def test_an_answer_that_is_not_an_account_breaks_nothing(self):
		with mock.patch.object(billing, "_call", return_value=None):
			self.assertIsNone(billing.account())

	def test_somebody_not_connected_is_told_where_to_connect(self):
		with (
			mock.patch.object(licence, "_conf", return_value=None),
			self.assertRaises(frappe.ValidationError) as told,
		):
			billing._conf()
		self.assertIn("Setup & Status", str(told.exception))
		self.assertNotIn("API key", str(told.exception))
