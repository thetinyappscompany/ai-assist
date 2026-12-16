# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The shared number: WhatsApp without a phone to link.

The supplier keeps one number connected and passes this site the messages of
the phones that joined it for this company. These tests are about this site's
half: that such a message is treated exactly like one on a linked number, that
nothing here can drive a number that is not ours, and that a message this site
starts never leaves by it. The supplier is never called.
"""

import json
import time
import unittest
from unittest import mock

import frappe

from ai_assist import guide, reach
from ai_assist.ai import enrol
from ai_assist.whatsapp import api as wa
from ai_assist.whatsapp import shared

PHONE = "919900077001"
OWN = "wa-shared-test-own"
NUMBER = "919811111111"
CODE = "ABCD-EFGH"

USING = {
	"available": True,
	"using": True,
	"number": NUMBER,
	"status": "Connected",
	"join_code": CODE,
	"joined": [PHONE],
	"reply_window_hours": 24,
}
NOT_USING = {"available": True, "using": False, "number": "", "status": "", "join_code": "", "joined": []}


class _Request:
	def __init__(self, body):
		self._raw = json.dumps(body).encode()
		self.headers = {}

	def get_json(self, silent=False):
		return json.loads(self._raw)

	def get_data(self, as_text=False):
		return self._raw.decode() if as_text else self._raw


def _clean():
	names = [*frappe.get_all("AI Assist WhatsApp Instance", filters={"shared": 1}, pluck="name"), OWN]
	for name in frappe.get_all("AI Assist WhatsApp Contact", {"phone": PHONE}, pluck="name"):
		frappe.db.delete("AI Assist WhatsApp Chat", {"contact": name})
		frappe.db.delete("AI Assist WhatsApp Contact", {"name": name})
	frappe.db.delete("AI Assist WhatsApp Message", {"instance": ("in", names)})
	frappe.db.delete("AI Assist WhatsApp Instance", {"name": ("in", names)})


class SharedCase(unittest.TestCase):
	def setUp(self):
		self._request = getattr(frappe.local, "request", None)
		frappe.set_user("Administrator")
		_clean()
		self.asked = []
		self.answer = dict(USING)

		self.proofs = []  # what start() handed over, and what this site held at that moment

		def ask(action, proof=None):
			self.asked.append(action)
			if action == "start":
				self.proofs.append((proof, frappe.cache().get_value(enrol._PROOF)))
			return dict(NOT_USING) if action == "stop" else dict(self.answer)

		for patch in (
			mock.patch.object(shared, "_ask", side_effect=ask),
			mock.patch("ai_assist.ai.enrol.already_connected", return_value=True),
			mock.patch.object(wa, "_direct", return_value=False),
		):
			patch.start()
			self.addCleanup(patch.stop)

	def tearDown(self):
		frappe.db.rollback()
		_clean()
		frappe.db.commit()
		frappe.local.request = self._request
		frappe.set_user("Administrator")


class TestChoosingTheSharedNumber(SharedCase):
	def test_starting_makes_one_record_that_answers(self):
		out = shared.start()
		row = frappe.db.get_value(
			"AI Assist WhatsApp Instance",
			out["instance"],
			["shared", "enabled", "auto_reply", "status", "phone_number", "join_code"],
			as_dict=True,
		)
		self.assertEqual((row.shared, row.enabled, row.auto_reply), (1, 1, 1))
		self.assertEqual((row.status, row.phone_number, row.join_code), ("Connected", NUMBER, CODE))
		self.assertEqual(shared.instance_name(), out["instance"])

	def test_starting_twice_does_not_make_a_second(self):
		shared.start()
		shared.start()
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Instance", {"shared": 1}), 1)

	def test_what_the_screen_is_given(self):
		out = shared.start()
		self.assertEqual(out["join_message"], f"JOIN {CODE}")
		self.assertEqual(out["link"], f"https://wa.me/{NUMBER}?text=JOIN%20{CODE}")
		self.assertTrue(out["qr"].startswith("data:image/svg+xml;base64,"))
		self.assertTrue(out["connected"])

	def test_the_team_list_says_who_has_joined(self):
		rows = [
			frappe._dict(member_name="Asha", phone=PHONE),
			frappe._dict(member_name="Bilal", phone="919900077002"),
		]
		with mock.patch.object(shared.frappe, "get_all", return_value=rows):
			out = shared._shown(dict(USING), None)
		self.assertEqual(
			out["team"],
			[{"member_name": "Asha", "joined": True}, {"member_name": "Bilal", "joined": False}],
		)

	def test_a_new_code_is_kept(self):
		shared.start()
		self.answer["join_code"] = "WXYZ-2345"
		shared.new_code()
		self.assertEqual(
			frappe.db.get_value("AI Assist WhatsApp Instance", {"shared": 1}, "join_code"), "WXYZ-2345"
		)

	def test_stopping_switches_the_record_off_and_keeps_the_history(self):
		name = shared.start()["instance"]
		shared.stop()
		row = frappe.db.get_value(
			"AI Assist WhatsApp Instance",
			name,
			["enabled", "status", "join_code", "phone_number"],
			as_dict=True,
		)
		self.assertEqual(
			(row.enabled, row.status, row.join_code, row.phone_number), (0, "Disconnected", None, None)
		)
		self.assertIsNone(shared.instance_name())
		self.assertEqual(self.asked[-1], "stop")

	def test_starting_again_uses_the_same_record(self):
		name = shared.start()["instance"]
		shared.stop()
		self.assertEqual(shared.start()["instance"], name)

	def test_starting_lets_the_supplier_check_this_site_is_where_it_says(self):
		"""A value made up for the occasion, held only while the supplier asks about it."""
		shared.start()
		shared.start()
		(first, held), (second, _held) = self.proofs
		self.assertEqual(first, held)
		self.assertGreaterEqual(len(first), 40)
		self.assertNotEqual(first, second)
		self.assertIsNone(frappe.cache().get_value(enrol._PROOF))
		self.assertEqual(enrol.confirm(proof=first), {"ok": False})

	def test_it_is_not_kept_when_the_supplier_says_no(self):
		with mock.patch.object(shared, "_ask", side_effect=frappe.ValidationError("no")):
			with self.assertRaises(frappe.ValidationError):
				shared.start()
		self.assertIsNone(frappe.cache().get_value(enrol._PROOF))
		self.assertIsNone(shared.instance_name())

	def test_a_start_that_did_not_start_makes_no_record(self):
		self.answer = dict(NOT_USING)
		with self.assertRaises(frappe.ValidationError):
			shared.start()
		self.assertIsNone(frappe.db.get_value("AI Assist WhatsApp Instance", {"shared": 1}, "name"))

	def test_a_site_not_connected_yet_cannot_start(self):
		with mock.patch("ai_assist.ai.enrol.already_connected", return_value=False):
			with self.assertRaises(frappe.ValidationError):
				shared.start()
		self.assertEqual(self.asked, [])

	def test_only_whoever_runs_the_site_may_choose(self):
		frappe.set_user("Guest")
		for fn in (shared.state, shared.start, shared.new_code, shared.stop):
			with self.assertRaises(frappe.PermissionError, msg=fn.__name__):
				fn()
		self.assertEqual(self.asked, [])

	def test_none_of_it_answers_to_a_link(self):
		for fn in (shared.state, shared.start, shared.new_code, shared.stop):
			allowed = frappe.allowed_http_methods_for_whitelisted_func[fn]
			self.assertEqual(list(allowed), ["POST"], fn.__name__)

	def test_a_join_link_needs_both_halves(self):
		self.assertEqual(
			shared.join_link("+91 98111 11111", "AB-12"), "https://wa.me/919811111111?text=JOIN%20AB-12"
		)
		self.assertEqual(shared.join_link("", CODE), "")
		self.assertEqual(shared.join_link(NUMBER, ""), "")


class TestASiteWithAGatewayOfItsOwn(unittest.TestCase):
	def test_it_has_no_shared_number_to_use(self):
		with (
			mock.patch.object(wa, "_direct", return_value=True),
			mock.patch("ai_assist.ai.brain._call") as call,
		):
			with self.assertRaises(frappe.ValidationError):
				shared._ask("state")
		self.assertFalse(call.called)


class TestAMessageThatCameByIt(SharedCase):
	def _deliver(self, **over):
		body = {
			"instance": "~shared",
			"shared": 1,
			"id": "WAMID-SHARED-1",
			"from": PHONE,
			"to": PHONE,
			"type": "text",
			"text": "how much do customers owe us",
			"timestamp": int(time.time()),
		}
		body.update(over)
		frappe.local.request = _Request(body)
		self.queued = []

		def _enqueue(method, **kw):
			self.queued.append((method.rsplit(".", 1)[-1], kw.get("message_name")))

		with (
			mock.patch.object(wa, "_require_node"),
			mock.patch.object(wa.frappe, "enqueue", side_effect=_enqueue),
		):
			return wa.incoming()

	def test_it_is_filed_under_the_shared_number_and_wakes_the_assistant(self):
		name = shared.start()["instance"]
		out = self._deliver()
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Message", out["message"], "instance"), name)
		self.assertIn("autoreply", [kind for kind, _m in self.queued])

	def test_a_site_not_using_it_takes_nothing_by_it(self):
		with self.assertRaises(frappe.ValidationError):
			self._deliver()
		self.assertEqual(
			frappe.db.count("AI Assist WhatsApp Message", {"wa_message_id": "WAMID-SHARED-1"}), 0
		)

	def test_nor_does_one_that_stopped(self):
		shared.start()
		shared.stop()
		with self.assertRaises(frappe.ValidationError):
			self._deliver()

	def test_only_the_supplier_can_say_a_message_came_by_it(self):
		"""A site with a node of its own is spoken to by that node, which has
		no shared number. Its word that a message is shared changes nothing."""
		shared.start()
		with mock.patch.object(wa, "_direct", return_value=True):
			with self.assertRaises(frappe.ValidationError):
				self._deliver()

	def test_the_flag_cannot_move_a_message_off_a_linked_number(self):
		"""Without the flag, the instance named is the instance used."""
		shared.start()
		frappe.get_doc({"doctype": "AI Assist WhatsApp Instance", "instance_id": OWN, "label": "Own"}).insert(
			ignore_permissions=True
		)
		out = self._deliver(instance=OWN, shared=0)
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Message", out["message"], "instance"), OWN)

	def test_the_team_list_still_decides_who_is_answered(self):
		"""Joining says which company. It is not a place on the list."""
		shared.start()
		out = self._deliver()
		contact = frappe.db.get_value("AI Assist WhatsApp Message", out["message"], "contact")
		gate = wa._contact_gate(contact)
		self.assertIsNone(gate["user"])


class TestWhatThisSiteMayDoWithIt(SharedCase):
	def setUp(self):
		super().setUp()
		self.name = shared.start()["instance"]
		frappe.get_doc({"doctype": "AI Assist WhatsApp Instance", "instance_id": OWN, "label": "Own"}).insert(
			ignore_permissions=True
		)
		self.calls = []

		def call(method, payload, **kw):
			self.calls.append((method, payload))
			return {"id": "wamid.out"}

		patch = mock.patch("ai_assist.ai.brain._call", side_effect=call)
		patch.start()
		self.addCleanup(patch.stop)

	def test_a_reply_says_it_is_for_the_shared_number(self):
		wa._node("send", self.name, {"to": PHONE, "type": "text", "text": "Three customers."})
		method, asked = self.calls[-1]
		self.assertEqual(method, "ai_assist_control.whatsapp.wa_node")
		self.assertEqual(asked["shared"], 1)
		self.assertEqual(asked["action"], "send")

	def test_a_reply_waits_its_turn_when_the_number_is_busy(self):
		"""One number sends a few messages a minute for everybody. A full minute is not a lost reply."""
		answers = [{"busy": 1, "retry_in": 30}, {"busy": 1, "retry_in": 9999}, {"id": "wamid.late"}]
		frappe.local.request = None
		with (
			mock.patch("ai_assist.ai.brain._call", side_effect=lambda *a, **k: answers.pop(0)),
			mock.patch.object(wa.time, "sleep") as slept,
		):
			out = wa._node("send", self.name, {"to": PHONE, "type": "text", "text": "Three customers."})
		self.assertEqual(out, {"id": "wamid.late"})
		self.assertEqual([c.args[0] for c in slept.call_args_list], [30, wa.BUSY_WAIT_SECONDS])

	def test_it_does_not_wait_for_ever(self):
		frappe.local.request = None
		with (
			mock.patch("ai_assist.ai.brain._call", return_value={"busy": 1, "retry_in": 5}) as call,
			mock.patch.object(wa.time, "sleep"),
		):
			with self.assertRaises(frappe.ValidationError):
				wa._node("send", self.name, {"to": PHONE, "type": "text", "text": "Three customers."})
		self.assertEqual(call.call_count, wa.BUSY_TRIES)

	def test_somebody_at_a_screen_is_told_and_not_kept_waiting(self):
		frappe.local.request = _Request({})
		with (
			mock.patch("ai_assist.ai.brain._call", return_value={"busy": 1, "retry_in": 5}),
			mock.patch.object(wa.time, "sleep") as slept,
		):
			with self.assertRaises(frappe.ValidationError):
				wa._node("send", self.name, {"to": PHONE, "type": "text", "text": "Three customers."})
		slept.assert_not_called()

	def test_a_linked_number_is_asked_for_as_before(self):
		wa._node("send", OWN, {"to": PHONE, "type": "text", "text": "Three customers."})
		self.assertNotIn("shared", self.calls[-1][1])
		wa._node("health")
		self.assertNotIn("shared", self.calls[-1][1])

	def test_it_cannot_be_linked_or_disconnected_from_here(self):
		for fn in (wa.pair, wa.logout):
			with self.assertRaises(frappe.ValidationError, msg=fn.__name__):
				fn(self.name)
		self.assertEqual(self.calls, [])
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Instance", self.name, "status"), "Connected")


class TestAMessageThisSiteStarts(unittest.TestCase):
	"""Briefings and alerts leave by a number of the company's own, or not at all."""

	def _rows(self, *rows):
		return mock.patch.object(reach.frappe, "get_all", return_value=[frappe._dict(r) for r in rows])

	def test_the_shared_number_alone_cannot_carry_one(self):
		with self._rows({"name": "shared-number", "status": "Connected", "auto_reply": 1, "shared": 1}):
			with self.assertRaises(reach.CannotReach) as refused:
				reach.instance()
		self.assertIn("number of your own", str(refused.exception))

	def test_a_linked_number_is_used_even_beside_the_shared_one(self):
		with self._rows(
			{"name": "shared-number", "status": "Connected", "auto_reply": 1, "shared": 1},
			{"name": "head-office", "status": "Connected", "auto_reply": 0, "shared": 0},
		):
			self.assertEqual(reach.instance(), "head-office")

	def test_a_linked_number_that_is_down_is_said_to_be_down(self):
		with self._rows(
			{"name": "shared-number", "status": "Connected", "auto_reply": 1, "shared": 1},
			{"name": "head-office", "status": "Disconnected", "auto_reply": 1, "shared": 0},
		):
			with self.assertRaises(reach.CannotReach) as refused:
				reach.instance()
		self.assertIn("not connected", str(refused.exception))


class TestTheGuidePointsAtIt(unittest.TestCase):
	def _whatsapp(self, *rows):
		real = frappe.get_all

		def get_all(doctype, *args, **kwargs):
			if doctype == guide.INSTANCE:
				return [frappe._dict(r) for r in rows]
			return real(doctype, *args, **kwargs)

		with mock.patch.object(guide.frappe, "get_all", side_effect=get_all):
			return guide._whatsapp("Administrator", True)

	def test_the_link_types_the_join_message(self):
		out = self._whatsapp(
			{
				"name": "shared-number",
				"status": "Connected",
				"phone_number": NUMBER,
				"auto_reply": 1,
				"shared": 1,
				"join_code": CODE,
			}
		)
		self.assertTrue(out["shared"])
		self.assertTrue(out["linked"])
		self.assertEqual(out["link"], f"https://wa.me/{NUMBER}?text=JOIN%20{CODE}")

	def test_a_linked_number_still_says_hello(self):
		out = self._whatsapp(
			{
				"name": "head-office",
				"status": "Connected",
				"phone_number": "919822222222",
				"auto_reply": 1,
				"shared": 0,
				"join_code": None,
			}
		)
		self.assertFalse(out["shared"])
		self.assertEqual(out["link"], f"https://wa.me/919822222222?text={guide.HELLO}")


class TestItHasNoKeyThatSends(SharedCase):
	"""A linked number can be sent from by another system holding its key. This one cannot."""

	def setUp(self):
		super().setUp()
		self.name = shared.start()["instance"]

	def _as_client(self):
		doc = frappe.get_doc("AI Assist WhatsApp Instance", self.name)
		request = _Request({})
		request.headers = {
			"X-WA-Key": doc.api_key,
			"X-WA-Secret": doc.get_password("api_secret"),
		}
		frappe.local.request = request

	def test_its_key_is_refused_like_one_that_does_not_exist(self):
		self._as_client()
		with mock.patch("ai_assist.ai.brain._call") as call:
			for fn, args in ((wa.send, {"to": PHONE, "text": "Hello"}), (wa.status, {})):
				with self.assertRaises(frappe.AuthenticationError, msg=fn.__name__):
					fn(**args)
		self.assertFalse(call.called)
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": self.name}), 0)

	def test_its_credentials_are_neither_shown_nor_renewed(self):
		before = frappe.db.get_value("AI Assist WhatsApp Instance", self.name, "api_key")
		for fn in (wa.client_credentials, wa.regenerate_credentials):
			with self.assertRaises(frappe.ValidationError, msg=fn.__name__):
				fn(self.name)
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Instance", self.name, "api_key"), before)


class TestWhatTheSupplierSaysIsHeldToAShape(unittest.TestCase):
	"""It is written to a record and drawn on a screen, so it is checked first."""

	def test_an_ordinary_answer_is_kept_as_it_is(self):
		self.assertEqual(shared._checked(dict(USING)), USING)

	def test_markup_in_any_field_does_not_survive(self):
		nasty = '"><img src=x onerror=alert(1)>'
		out = shared._checked(
			{
				"available": 1,
				"using": 1,
				"number": f"+91 98111 11111{nasty}",
				"status": nasty,
				"join_code": f"ABCD-EFGH{nasty}",
				"joined": [nasty, f"{PHONE}{nasty}", {"a": 1}],
				"reply_window_hours": nasty,
			}
		)
		self.assertNotIn("<", json.dumps(out))
		self.assertTrue(out["number"].isdigit() and len(out["number"]) <= 15)
		self.assertEqual((out["status"], out["join_code"]), ("", ""))
		self.assertTrue(all(p.isdigit() for p in out["joined"]))

	def test_something_that_is_not_an_answer_is_no_answer(self):
		for odd in (None, "ok", ["a"], 7):
			out = shared._checked(odd)
			self.assertFalse(out["using"], repr(odd))
			self.assertEqual((out["number"], out["join_code"], out["joined"]), ("", "", []))

	def test_the_link_can_only_ever_point_at_whatsapp(self):
		for number, code in (("evil.example.com/x?", "ABCD-EFGH"), ("919811111111", "A&to=evil#")):
			link = shared.join_link(number, code)
			self.assertTrue(link == "" or link.startswith("https://wa.me/"), link)
			self.assertNotIn("evil.example.com", link.split("?")[0])
			self.assertNotIn("&", link)
			self.assertNotIn("#", link)
