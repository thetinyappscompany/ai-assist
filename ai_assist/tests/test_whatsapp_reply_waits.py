# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""An answer that has been made is sent, even if the shared number was busy.

The shared number sends a few messages a minute for every company together.
When a reply found it full for a minute and a half, the reply was marked
failed and dropped. By then the answer had been made and charged for, and the
person who asked heard nothing.

It now waits, and a job that runs every two minutes sends it when there is
room. What has to hold: it is sent once, it is not sent to somebody who has
since been taken off the list, it does not wait for ever, and the job costs
nothing when nothing is waiting.
"""

import unittest
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_to_date, now_datetime

from ai_assist import hooks
from ai_assist.whatsapp import api as wa

MSG = "AI Assist WhatsApp Message"
PHONE = "919800000055"
ANSWERED = {"blocked": False, "user": "Administrator", "allow_create": False, "allow_build": False}


class _Doc(dict):
	def __getattr__(self, k):
		return self.get(k)

	def db_set(self, field, value=None, **_kw):
		self.update(field if isinstance(field, dict) else {field: value})

	def insert(self, **_kw):
		return self


class TestABusyNumberIsNotAFailure(unittest.TestCase):
	def _send(self, raised):
		out = _Doc(name="OUT-1")
		inst = _Doc(name="shared")
		msg = _Doc(contact=PHONE, chat=None, from_number=PHONE)
		with (
			mock.patch.object(wa.frappe, "get_doc", return_value=out),
			mock.patch.object(wa, "_node", side_effect=raised),
			mock.patch.object(wa.frappe.db, "commit"),
			mock.patch.object(wa, "_something_is_waiting") as told,
		):
			wa._send_reply(inst, msg, "Sales today are 3,000.")
		return out, told

	def test_the_reply_waits_and_word_is_left_for_the_job_that_sends_it(self):
		out, told = self._send(wa.SharedNumberBusy("busy"))
		self.assertEqual((out["status"], out["error"]), ("Queued", wa.WAITING))
		told.assert_called_once()

	def test_anything_else_that_goes_wrong_is_still_a_failure(self):
		out, told = self._send(frappe.ValidationError("WhatsApp is not linked."))
		self.assertEqual(out["status"], "Failed")
		self.assertIn("not linked", out["error"])
		told.assert_not_called()

	def test_busy_is_still_the_refusal_it_always_was_to_everything_else(self):
		# Somebody at a screen, and code that catches the usual error, see no change.
		self.assertTrue(issubclass(wa.SharedNumberBusy, frappe.ValidationError))

	def test_the_job_that_resends_does_not_wait_a_second_time(self):
		with (
			mock.patch.object(wa, "_direct", return_value=False),
			mock.patch("ai_assist.whatsapp.shared.is_shared", return_value=True),
			mock.patch("ai_assist.ai.brain._call", return_value={"busy": 1, "retry_in": 30}) as asked,
			mock.patch.object(wa.time, "sleep") as slept,
			mock.patch.object(wa.frappe, "request", None, create=True),
		):
			self.assertRaises(wa.SharedNumberBusy, wa._node, "send", "shared", {"to": PHONE}, wait=False)
		self.assertEqual(asked.call_count, 1)
		slept.assert_not_called()

	def test_a_number_of_the_sites_own_can_be_busy_too_and_is_named_rightly(self):
		for shared, said in ((True, "The shared number is busy."), (False, "This WhatsApp number is busy.")):
			with (
				mock.patch.object(wa, "_direct", return_value=False),
				mock.patch("ai_assist.whatsapp.shared.is_shared", return_value=shared),
				mock.patch("ai_assist.ai.brain._call", return_value={"busy": 1, "retry_in": 5}),
				mock.patch.object(wa.frappe, "request", None, create=True),
				self.assertRaises(wa.SharedNumberBusy) as busy,
			):
				wa._node("send", "main", {"to": PHONE}, wait=False)
			self.assertIn(said, str(busy.exception))

	def _direct_answer(self, status, body):
		answer = mock.Mock(status_code=status, text=str(body))
		if body is None:
			answer.json.side_effect = ValueError("not json")
		else:
			answer.json.return_value = body
		return answer

	def test_a_gateway_of_the_sites_own_that_says_busy_is_waited_for_too(self):
		# Where this site talks to a gateway itself, the gateway answers for itself.
		busy = self._direct_answer(429, {"error": "ahead", "busy": True, "retry_in": 7})
		sent = self._direct_answer(200, {"id": "wamid.direct"})
		with (
			mock.patch.object(wa, "_direct", return_value=True),
			mock.patch.object(wa, "_node_url", return_value="http://127.0.0.1:8088"),
			mock.patch.object(wa, "_node_secret", return_value="s"),
			mock.patch.object(wa.requests, "post", side_effect=[busy, sent]) as posted,
			mock.patch.object(wa.time, "sleep") as slept,
			mock.patch.object(wa.frappe, "request", None, create=True),
		):
			out = wa._node("send", "main", {"to": PHONE, "type": "text", "text": "hello"})
		self.assertEqual(out, {"id": "wamid.direct"})
		self.assertEqual(posted.call_count, 2)
		slept.assert_called_once_with(7)

	def test_a_gateway_of_the_sites_own_that_stays_busy_leaves_the_reply_waiting(self):
		busy = self._direct_answer(429, {"busy": True, "retry_in": 9999})
		with (
			mock.patch.object(wa, "_direct", return_value=True),
			mock.patch.object(wa, "_node_url", return_value="http://127.0.0.1:8088"),
			mock.patch.object(wa, "_node_secret", return_value="s"),
			mock.patch.object(wa.requests, "post", return_value=busy),
			mock.patch.object(wa.frappe, "request", None, create=True),
			self.assertRaises(wa.SharedNumberBusy) as raised,
		):
			wa._node("send", "main", {"to": PHONE}, wait=False)
		self.assertIn("This WhatsApp number is busy.", str(raised.exception))

	def test_any_other_refusal_from_a_gateway_of_the_sites_own_is_still_one(self):
		for answer in (
			self._direct_answer(429, {"error": "463", "restricted": True}),
			self._direct_answer(429, None),
			self._direct_answer(409, {"error": "session not connected"}),
			self._direct_answer(500, {"busy": True}),
		):
			with (
				mock.patch.object(wa, "_direct", return_value=True),
				mock.patch.object(wa, "_node_url", return_value="http://127.0.0.1:8088"),
				mock.patch.object(wa, "_node_secret", return_value="s"),
				mock.patch.object(wa.requests, "post", return_value=answer),
				self.assertRaises(frappe.ValidationError) as raised,
			):
				wa._node("send", "main", {"to": PHONE})
			self.assertNotIsInstance(raised.exception, wa.SharedNumberBusy)

	def test_the_supplier_is_told_this_app_knows_how_to_wait(self):
		# An app from before a number of a site's own could be busy reads any
		# answer that is not an error as "sent". The supplier only says busy to
		# one that has said it understands.
		with (
			mock.patch.object(wa, "_direct", return_value=False),
			mock.patch("ai_assist.whatsapp.shared.is_shared", return_value=False),
			mock.patch("ai_assist.ai.brain._call", return_value={"id": "wamid.1"}) as called,
		):
			wa._node("send", "main", {"to": PHONE, "type": "text", "text": "hello"})
		method, asked = called.call_args.args
		self.assertEqual(method, "ai_assist_control.whatsapp.wa_node")
		self.assertEqual(asked.get("waits"), 1)

	def test_it_runs_every_two_minutes(self):
		self.assertIn("ai_assist.whatsapp.api.send_waiting", hooks.scheduler_events["cron"]["*/2 * * * *"])


class TestSendingWhatWaited(IntegrationTestCase):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")
		frappe.db.delete(MSG, {"to_number": PHONE})
		frappe.cache().delete_value(wa._WAITING_FLAG)
		self.sent = []

	def tearDown(self):
		frappe.db.delete(MSG, {"to_number": PHONE})
		frappe.cache().delete_value(wa._WAITING_FLAG)
		for name in getattr(self, "made", []):
			frappe.cache().delete_value(f"ai_assist:wa:resending:{name}")
		super().tearDown()

	def _waiting(self, body="Sales today are 3,000.", minutes_ago=1, error=wa.WAITING, status="Queued"):
		doc = frappe.get_doc(
			{
				"doctype": MSG,
				"direction": "Outgoing",
				"status": status,
				"to_number": PHONE,
				"message_type": "text",
				"body": body,
				"error": error,
			}
		)
		doc.flags.ignore_links = True
		doc.insert(ignore_permissions=True, ignore_mandatory=True)
		frappe.db.set_value(MSG, doc.name, "creation", add_to_date(now_datetime(), minutes=-minutes_ago))
		self.made = [*getattr(self, "made", []), doc.name]
		return doc.name

	def _run(self, node=None, gate=ANSWERED, flag=True):
		if flag:
			wa._something_is_waiting()

		def send(action, instance=None, payload=None, method="POST", wait=True):
			self.sent.append((payload["text"], wait))
			if node:
				raise node
			return {"id": "wamid.sent-late"}

		with (
			mock.patch.object(wa, "_node", side_effect=send),
			mock.patch.object(wa, "_contact_gate", return_value=gate),
			mock.patch.object(wa.frappe.db, "commit"),
		):
			wa.send_waiting()

	def _state(self, name):
		return frappe.db.get_value(MSG, name, ["status", "error", "wa_message_id"])

	def test_it_is_sent_when_there_is_room_and_marked_so(self):
		name = self._waiting()
		self._run()
		self.assertEqual(self.sent, [("Sales today are 3,000.", False)])
		self.assertEqual(self._state(name), ("Sent", None, "wamid.sent-late"))

	def test_it_is_sent_once_however_the_runs_overlap(self):
		name = self._waiting()
		self._run()
		# The second run finds nothing waiting. And had it started before the
		# first finished, the reply was already being sent by somebody.
		self._run()
		self.assertEqual(len(self.sent), 1)
		frappe.db.set_value(MSG, name, {"status": "Queued", "error": wa.WAITING})
		self._run()
		self.assertEqual(len(self.sent), 1)

	def test_while_the_number_is_still_busy_everything_goes_on_waiting(self):
		first, second = self._waiting("one"), self._waiting("two")
		self._run(node=wa.SharedNumberBusy("busy"))
		# One try, then the rest are left for the next run.
		self.assertEqual([text for text, _wait in self.sent], ["one"])
		self.assertEqual(self._state(first)[:2], ("Queued", wa.WAITING))
		self.assertEqual(self._state(second)[:2], ("Queued", wa.WAITING))
		# And the first is free to be tried again then.
		self.sent.clear()
		self._run()
		self.assertEqual(sorted(text for text, _wait in self.sent), ["one", "two"])

	def test_the_oldest_goes_first(self):
		self._waiting("later", minutes_ago=1)
		self._waiting("earlier", minutes_ago=5)
		self._run()
		self.assertEqual([text for text, _wait in self.sent], ["earlier", "later"])

	def test_it_does_not_wait_for_ever(self):
		name = self._waiting(minutes_ago=31)
		self._run()
		self.assertEqual(self.sent, [])
		status, error, _id = self._state(name)
		self.assertEqual(status, "Failed")
		self.assertIn("stayed busy for half an hour", error)

	def test_somebody_taken_off_the_list_meanwhile_is_not_sent_it(self):
		for gate in (
			{"blocked": True, "user": None, "allow_create": False, "allow_build": False},
			{"blocked": False, "user": None, "allow_create": False, "allow_build": False},
		):
			name = self._waiting()
			self._run(gate=gate)
			self.assertEqual(self.sent, [])
			status, error, _id = self._state(name)
			self.assertEqual(status, "Failed")
			self.assertIn("no longer one this site answers", error)

	def test_a_send_that_fails_for_another_reason_is_given_up_on_with_the_reason(self):
		name = self._waiting()
		self._run(node=frappe.ValidationError("WhatsApp is not linked."))
		status, error, _id = self._state(name)
		self.assertEqual(status, "Failed")
		self.assertIn("not linked", error)

	def test_only_replies_that_were_made_to_wait_are_sent(self):
		# One left Queued by a job that died is not this job's to send: nobody
		# knows whether it went.
		self._waiting("died mid-way", error=None)
		self._waiting("failed", status="Failed", error="WhatsApp is not linked.")
		self._waiting("already sent", status="Sent", error=None)
		self._run()
		self.assertEqual(self.sent, [])

	def test_with_nothing_waiting_it_does_not_look(self):
		self._waiting()
		with mock.patch.object(wa.frappe, "get_all") as looked:
			self._run(flag=False)
		looked.assert_not_called()
		self.assertEqual(self.sent, [])

	def test_word_that_something_waits_is_taken_away_once_nothing_does(self):
		self._run()
		self.assertFalse(frappe.cache().get_value(wa._WAITING_FLAG, use_local_cache=False))
