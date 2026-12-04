# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Every whitelisted method says what it takes, and Frappe holds callers to it.

A type hint on a whitelisted method is not documentation. When a request is
present Frappe checks each hinted argument before the method runs, refuses the
call if the value does not fit, and hands the method the value as the hint
reads it. So a hint that is too narrow is an outage for whoever was sending the
other shape, and nothing about the method's own body shows it.

The same argument reaches these endpoints in two shapes. The Desk widget posts
a form, where a list is its JSON text and a number is a string of digits. The
/assist page and anything calling from outside post JSON, where a list is a
list. These tests send both and expect the same thing back, and then send
something that is neither and expect to be refused before anything runs.

Nothing here touches the network, and nothing is left in the database.
"""

import ast
import json
import os
import unittest
from typing import ClassVar
from unittest import mock

import frappe
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from ai_assist import api
from ai_assist.ai import billing, licence
from ai_assist.builder import api as builder
from ai_assist.builder import engine
from ai_assist.mcp import probe
from ai_assist.whatsapp import api as wa

APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

Refused = frappe.FrappeTypeError


def _post(fn, **body):
	"""Call an endpoint the way the request handler does, with a request present."""
	before = getattr(frappe.local, "request", None)
	frappe.local.request = Request(EnvironBuilder(method="POST").get_environ())
	try:
		return frappe.call(fn, **body)
	finally:
		frappe.local.request = before


def _whitelisted():
	"""Every whitelisted function in the app, read from source: (file, function)."""
	for root, dirs, names in os.walk(APP):
		dirs[:] = [d for d in dirs if d not in ("node_modules", "__pycache__")]
		for name in names:
			if not name.endswith(".py"):
				continue
			path = os.path.join(root, name)
			with open(path, encoding="utf-8") as f:
				tree = ast.parse(f.read())
			for node in ast.walk(tree):
				if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
					continue
				for d in node.decorator_list:
					target = d.func if isinstance(d, ast.Call) else d
					if isinstance(target, ast.Attribute) and target.attr == "whitelist":
						yield path, tree, node


class TestEveryEndpointSaysWhatItTakes(unittest.TestCase):
	def test_the_app_was_actually_read(self):
		# A scan that finds nothing because it looked at nothing passes forever.
		found = {node.name for _path, _tree, node in _whitelisted()}
		self.assertGreater(len(found), 20)
		self.assertTrue({"desk_chat", "propose", "send"} <= found, found)

	def test_no_argument_is_left_untyped(self):
		bare = []
		for path, _tree, node in _whitelisted():
			a = node.args
			for arg in [*a.posonlyargs, *a.args, *a.kwonlyargs]:
				if arg.annotation is None and arg.arg not in ("self", "cls"):
					bare.append(f"{os.path.relpath(path, APP)}:{node.lineno}: {node.name}({arg.arg})")
		self.assertEqual(bare, [], "say what it takes, and send both shapes at it in this file")

	def test_the_hints_are_ones_frappe_can_check(self):
		# Frappe skips a hint it is handed as text. With annotations deferred to
		# strings, every hint in the file reads as checked and none of them is.
		for path, tree, _node in _whitelisted():
			deferred = [
				n
				for n in tree.body
				if isinstance(n, ast.ImportFrom)
				and n.module == "__future__"
				and any(alias.name == "annotations" for alias in n.names)
			]
			self.assertEqual(deferred, [], os.path.relpath(path, APP))


class TestChatTakesAListOrItsJson(unittest.TestCase):
	"""desk_chat: `history` and `state` come as JSON text from the widget and as
	a list and an object from the /assist page."""

	HISTORY: ClassVar[tuple] = ({"role": "user", "content": "what do customers owe us"},)
	STATE: ClassVar[dict] = {"phase": "drafted", "draft": {"doctype": "ToDo", "docname": "TODO-1"}}

	def _ask(self, **body):
		# An unlicensed site answers with what it was sent, as it read it, which
		# is exactly the thing to look at: no agent, no network.
		with mock.patch.object(licence, "check", return_value={"ok": False, "message": "no"}) as checked:
			out = _post(api.desk_chat, **body)
		checked.assert_called_once()
		return out

	def test_the_page_sends_a_list_and_an_object(self):
		out = self._ask(message="hi", history=list(self.HISTORY), agent="analyst", state=self.STATE)
		self.assertEqual(out["history"], list(self.HISTORY))
		self.assertEqual(out["state"], self.STATE)

	def test_the_widget_sends_the_same_things_as_text(self):
		out = self._ask(
			message="hi",
			history=json.dumps(list(self.HISTORY)),
			agent="analyst",
			state=json.dumps(self.STATE),
		)
		self.assertEqual(out["history"], list(self.HISTORY))
		self.assertEqual(out["state"], self.STATE)

	def test_a_thread_that_has_not_started_yet(self):
		# A form sends "nothing" as an empty string; JSON sends null, or leaves it out.
		for empty in ({"history": "", "state": ""}, {"history": None, "state": None}, {"history": []}, {}):
			out = self._ask(message="hi", **empty)
			self.assertEqual(out["history"], [], empty)
			self.assertEqual(out["state"], {"phase": "idle"}, empty)

	def test_anything_else_is_refused_before_it_runs(self):
		wrong = (
			{"message": "hi", "history": {"role": "user", "content": "hi"}},  # one turn, not a list of them
			{"message": "hi", "history": 5},
			{"message": "hi", "state": ["drafted"]},
			{"message": "hi", "state": 5},
			{"message": ["hi"]},
			{"message": None},
			{"message": "hi", "agent": {"id": "analyst"}},
		)
		with mock.patch.object(licence, "check") as checked:
			for body in wrong:
				with self.assertRaises(Refused, msg=body):
					_post(api.desk_chat, **body)
		checked.assert_not_called()


class _Build:
	"""Stands in for an AI Build, so staging one writes nothing."""

	name = "BUILD-26-00001"
	title = risk = None

	def __init__(self):
		self.steps = []

	def append(self, _table, row):
		self.steps.append(frappe._dict(row, idx=len(self.steps) + 1))

	def insert(self):
		return self


class TestAChangeSetTakesItsStepsEitherWay(unittest.TestCase):
	"""propose: the agent sends `steps` as a list in a JSON body, or as the JSON
	text of one in a form."""

	STEPS: ClassVar[tuple] = (
		{
			"action": "Create",
			"target_doctype": "Number Card",
			"payload": {"label": "Open tasks", "document_type": "ToDo", "function": "Count"},
			"note": "a card counting open tasks",
		},
	)

	def _propose(self, **body):
		build = _Build()
		conf = {"enabled": True, "allow_code": False, "whatsapp": False}
		with (
			mock.patch.object(engine, "require_build_rights"),
			mock.patch.object(engine, "settings", return_value=conf),
			mock.patch.object(frappe, "new_doc", return_value=build) as staged,
			mock.patch.object(frappe.db, "commit"),
		):
			self.staged = staged
			out = _post(builder.propose, **body)
		return out, build

	def test_a_list_and_its_json_stage_the_same_change(self):
		as_list, built_from_list = self._propose(title="Tasks card", steps=list(self.STEPS))
		as_text, built_from_text = self._propose(title="Tasks card", steps=json.dumps(list(self.STEPS)))
		self.assertEqual(as_list["steps"], 1)
		self.assertEqual(as_list, as_text)
		self.assertEqual(built_from_list.steps, built_from_text.steps)
		self.assertEqual(built_from_list.steps[0].target_doctype, "Number Card")

	def test_what_was_optional_still_is(self):
		out, build = self._propose(steps=list(self.STEPS), title=None, summary=None, plan=None, channel=None)
		self.assertTrue(out["ok"])
		self.assertEqual(
			(build.title, build.summary, build.plan, build.channel), ("Untitled change", "", "", "Desk")
		)

	def test_anything_else_is_refused_before_it_is_staged(self):
		wrong = (
			{"steps": dict(self.STEPS[0])},  # one step, not a list of them
			{"steps": 5},
			{"steps": list(self.STEPS), "title": 5},
			{"steps": list(self.STEPS), "summary": ["a", "b"]},
			# The plan is prose for a person to read. A list or an object of it
			# never could be saved; now it is turned away at the door.
			{"steps": list(self.STEPS), "plan": ["first", "then"]},
			{"steps": list(self.STEPS), "plan": {"first": "then"}},
			{"steps": list(self.STEPS), "channel": 5},
		)
		for body in wrong:
			with self.assertRaises(Refused, msg=body):
				self._propose(**body)
			self.staged.assert_not_called()

	def test_how_many_to_list_is_a_number_or_its_digits(self):
		for sent, used in ((3, 3), ("3", 3), ("", 10), (None, 10)):
			with (
				mock.patch.object(engine, "require_build_rights"),
				mock.patch.object(frappe, "get_all", return_value=[]) as listed,
			):
				_post(builder.pending, limit=sent)
			self.assertEqual(listed.call_args.kwargs["limit"], used, repr(sent))
		with mock.patch.object(engine, "require_build_rights"), self.assertRaises(Refused):
			_post(builder.pending, limit=[3])


class TestSendTakesANumberAsDigitsOrAsText(unittest.TestCase):
	"""send: other sites call this over HTTP, and a phone number in a JSON body
	is as often a number as a string."""

	def _send(self, **body):
		message = mock.Mock()
		message.name = "WAM-1"
		message.insert.return_value = message
		with (
			mock.patch.object(wa, "_client_instance", return_value=frappe._dict(name="khan")) as authed,
			mock.patch.object(wa, "_rate_limit"),
			mock.patch.object(wa, "_node", return_value={"id": "WAMID-1"}) as node,
			mock.patch.object(wa.frappe, "get_doc", return_value=message) as stored,
			mock.patch.object(frappe.db, "commit"),
		):
			self.authed = authed
			out = _post(wa.send, **body)
		return out, node.call_args.args[2], stored.call_args.args[0]

	def test_text_and_digits_reach_the_same_number(self):
		for to in ("919812300001", 919812300001):
			out, sent, stored = self._send(to=to, text="Hello from ERPNext")
			self.assertTrue(out["ok"])
			self.assertEqual(sent["to"], "919812300001", repr(to))
			self.assertEqual(stored["to_number"], "919812300001", repr(to))
			self.assertEqual(sent["type"], "text")

	def test_a_missing_number_is_still_answered_in_words(self):
		# Not a type error: the caller is told what to send, as before.
		with self.assertRaises(frappe.ValidationError) as refused:
			self._send(to=None, text="Hello")
		self.assertNotIsInstance(refused.exception, Refused)

	def test_anything_else_is_refused(self):
		wrong = (
			{"to": ["919812300001"], "text": "Hello"},
			{"to": 91.5, "text": "Hello"},
			{"to": "919812300001", "text": ["Hello"]},
			{"to": "919812300001", "text": {"body": "Hello"}},
			{"to": "919812300001", "text": "Hello", "media_url": 5},
		)
		for body in wrong:
			with self.assertRaises(Refused, msg=body):
				self._send(**body)
			self.authed.assert_not_called()


class TestASwitchIsANumberOrItsDigit(unittest.TestCase):
	"""A form sends 0 and 1 as "0" and "1". Each of these reads its switch with
	cint, or passes it on, so it has to arrive as it was sent."""

	def test_the_connector_test_reads_both(self):
		# Who may run it is not what is being asked here, and whoever the test
		# before this one signed in as should not decide the answer.
		for sent in (0, 1, "0", "1"):
			with (
				mock.patch.object(probe.frappe, "has_permission", return_value=True),
				mock.patch.object(probe, "_walk", return_value={"results": []}) as walked,
			):
				_post(probe.run, write=sent)
			walked.assert_called_once_with(sent)

	def test_and_refuses_what_is_neither(self):
		with mock.patch.object(probe, "_walk") as walked:
			for body in ({"write": [1]}, {"write": {"on": 1}}, {"write": 0, "as_user": 5}):
				with self.assertRaises(Refused, msg=body):
					_post(probe.run, **body)
		walked.assert_not_called()


class TestWhatIsRelayedIsWhatWasSent(unittest.TestCase):
	"""billing: these pass their arguments on to the licence server. A hint must
	not quietly turn the "500" a form sent into the number 500 on the way."""

	def _relayed(self, fn, **body):
		with (
			mock.patch.object(billing, "_guard"),
			mock.patch.object(billing, "_call", return_value={}) as call,
			mock.patch.object(licence, "clear_cache"),
		):
			_post(fn, **body)
		return call.call_args.args[1]

	def test_a_count_goes_up_as_it_came(self):
		for sent in ("500", 500):
			self.assertEqual(self._relayed(billing.quote, credits=sent), {"credits": sent})
			self.assertEqual(self._relayed(billing.create_order, credits=sent), {"credits": sent})
		for sent in ("30", 30):
			self.assertEqual(self._relayed(billing.usage, days=sent), {"days": sent})
		self.assertEqual(
			self._relayed(billing.simulate, order_id="order_1", fail="1"),
			{"order_id": "order_1", "fail": "1"},
		)

	def test_a_payment_is_three_strings(self):
		sent = {"razorpay_order_id": "order_1", "razorpay_payment_id": "pay_1", "razorpay_signature": "abc"}
		self.assertEqual(self._relayed(billing.confirm, **sent), sent)

	def test_anything_else_is_refused_before_it_is_relayed(self):
		wrong = (
			(billing.quote, {"credits": [500]}),
			(billing.create_order, {"credits": {"credits": 500}}),
			(billing.create_order, {"credits": 10.5}),
			(billing.usage, {"days": [30]}),
			(billing.simulate, {"order_id": 5}),
			(billing.confirm, {"razorpay_order_id": ["order_1"]}),
		)
		with mock.patch.object(billing, "_guard"), mock.patch.object(billing, "_call") as call:
			for fn, body in wrong:
				with self.assertRaises(Refused, msg=body):
					_post(fn, **body)
		call.assert_not_called()
