# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""When a WhatsApp answer is also sent as a voice message, and when it is not.

The text reply is the answer. The voice is the same answer again for someone
who would rather listen, so it comes second, it is never the only copy, and
nothing that goes wrong with it may undo the reply that already went. It is
only ever made for a person on the whitelist: a stranger's message must not be
able to make this number speak, or to spend anything.
"""

import unittest
from unittest import mock

import frappe

from ai_assist.ai import brain
from ai_assist.whatsapp import api as wa

ANSWER = "You have 14 unpaid invoices worth 3,42,000."


class _Doc(dict):
	"""Stands in for a Frappe document."""

	def __getattr__(self, k):
		return self.get(k)


def _autoreply(mode="When They Send A Voice Note", kind="audio", as_user="Administrator",
               blocked=False, fallback="", licence_ok=True, reply=ANSWER):
	"""Drive autoreply over one message and report what went out, in order."""
	seen = {"out": [], "spoken_as": None}

	msg = _Doc(name="WAM-1", direction="Incoming", instance="sales", chat="CHAT-1",
	           contact="919800000001", message_type=kind,
	           body="" if kind == "audio" else "how much do customers owe",
	           from_number="919800000001", to_number="919800000001")
	inst = _Doc(name="sales", auto_reply=1, auto_reply_agent="analyst",
	            auto_reply_fallback=fallback, voice_replies=mode)

	def _get_doc(doctype, *a, **kw):
		return msg if doctype == "WhatsApp Message" else inst

	def _voice_text(m):
		m["body"] = m["transcript"] = "how much do customers owe"
		return m["body"]

	def _send_voice(i, m, text, user):
		seen["out"].append(("voice", text))
		seen["spoken_as"] = user

	with mock.patch.object(wa.frappe, "get_doc", side_effect=_get_doc), \
	     mock.patch.object(wa, "_is_direct_chat", return_value=True), \
	     mock.patch.object(wa, "_was_group", return_value=False), \
	     mock.patch("ai_assist.ai.licence.check",
	                return_value={"ok": licence_ok, "message": "No licence."}), \
	     mock.patch("ai_assist.ai.telemetry.set_context"), \
	     mock.patch("ai_assist.ai.telemetry.clear_context"), \
	     mock.patch.object(wa, "_contact_gate", return_value={
	         "blocked": blocked, "user": as_user, "allow_create": 0, "allow_build": 0}), \
	     mock.patch.object(wa, "_over_the_hourly_limit", return_value=False), \
	     mock.patch.object(wa, "_once", return_value=True), \
	     mock.patch.object(wa, "_voice_text", side_effect=_voice_text), \
	     mock.patch.object(wa, "_compose_reply", return_value=reply), \
	     mock.patch.object(wa, "_set_typing"), \
	     mock.patch.object(wa, "_send_voice", side_effect=_send_voice), \
	     mock.patch.object(wa, "_send_reply",
	                       side_effect=lambda i, m, t: seen["out"].append(("text", t))):
		wa.autoreply("WAM-1")
	return seen


class TestWhenAnAnswerIsSpoken(unittest.TestCase):
	def setUp(self):
		self.who = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.who)

	def test_a_voice_note_is_answered_in_text_and_then_in_voice(self):
		seen = _autoreply()
		self.assertEqual([kind for kind, _ in seen["out"]], ["text", "voice"])

	def test_the_text_always_goes_first(self):
		for mode in ("When They Send A Voice Note", "Always"):
			self.assertEqual(_autoreply(mode=mode)["out"][0][0], "text", mode)

	def test_what_is_spoken_is_the_answer_without_their_own_words_read_back(self):
		seen = _autoreply()
		text, voice = seen["out"][0][1], seen["out"][1][1]
		self.assertIn("how much do customers owe", text)   # shown, so a mishearing is caught
		self.assertEqual(voice, ANSWER)                     # but not said back to them

	def test_someone_who_typed_is_not_spoken_to(self):
		seen = _autoreply(kind="text")
		self.assertEqual([kind for kind, _ in seen["out"]], ["text"])

	def test_always_speaks_to_typed_messages_too(self):
		seen = _autoreply(mode="Always", kind="text")
		self.assertEqual([kind for kind, _ in seen["out"]], ["text", "voice"])

	def test_never_and_unset_mean_never(self):
		for mode in ("Never", None, "", "Something Else"):
			seen = _autoreply(mode=mode)
			self.assertEqual([kind for kind, _ in seen["out"]], ["text"], repr(mode))

	def test_it_is_asked_for_as_the_person_being_answered(self):
		self.assertEqual(_autoreply(as_user="Administrator")["spoken_as"], "Administrator")

	def test_no_answer_means_nothing_to_say(self):
		self.assertEqual(_autoreply(reply="")["out"], [])


class TestWhoIsNeverSpokenTo(unittest.TestCase):
	"""Every message this number sends without an answer behind it stays text."""

	def test_a_stranger_gets_the_holding_text_and_no_voice(self):
		seen = _autoreply(mode="Always", as_user=None, fallback="Someone will reply shortly.")
		self.assertEqual(seen["out"], [("text", "Someone will reply shortly.")])

	def test_a_blocked_number_gets_nothing_at_all(self):
		self.assertEqual(_autoreply(mode="Always", blocked=True)["out"], [])

	def test_the_licence_notice_is_not_read_out(self):
		seen = _autoreply(mode="Always", licence_ok=False)
		self.assertEqual(seen["out"], [("text", "No licence.")])


def _send_voice(spoken=None, speak_fails=False, node_fails=False):
	"""Run the real _send_voice with the supplier and the node stood in for."""
	seen = {"node": [], "rows": [], "asked_as": None}
	msg = _Doc(name="WAM-1", contact="919800000001", chat="CHAT-1", from_number="919800000001")
	inst = _Doc(name="sales")

	class _Row(dict):
		def insert(self, **kw):
			seen["rows"].append(self)
			return self

		def db_set(self, values):
			self.update(values)

	def _speak(text):
		seen["asked_as"] = frappe.session.user
		if speak_fails:
			raise brain.BrainError("down")
		return spoken

	def _node(action, instance, payload):
		seen["node"].append((action, instance, payload))
		if node_fails:
			raise frappe.ValidationError("node down")
		return {"id": "WA-OUT-1"}

	with mock.patch.object(brain, "speak", side_effect=_speak), \
	     mock.patch.object(wa.frappe, "get_doc", side_effect=lambda d: _Row(d)), \
	     mock.patch.object(wa.frappe.db, "commit"), \
	     mock.patch.object(wa.frappe, "log_error"), \
	     mock.patch.object(wa, "_node", side_effect=_node):
		sent = wa._send_voice(inst, msg, ANSWER, "Administrator")
	return sent, seen


AUDIO = {"audio": "T2dnUw==", "mime": "audio/ogg; codecs=opus", "ptt": True, "said": ANSWER}


class TestSendingTheVoice(unittest.TestCase):
	def setUp(self):
		self.who = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.who)

	def test_the_audio_goes_to_the_node_as_a_voice_note(self):
		sent, seen = _send_voice(AUDIO)
		self.assertTrue(sent)
		action, instance, payload = seen["node"][0]
		self.assertEqual((action, instance), ("send", "sales"))
		self.assertEqual(payload, {"to": "919800000001", "type": "audio", "audio_b64": "T2dnUw==",
		                           "mime": "audio/ogg; codecs=opus", "ptt": True})

	def test_it_is_logged_without_a_body_so_history_holds_the_answer_once(self):
		_sent, seen = _send_voice(AUDIO)
		row = seen["rows"][0]
		self.assertEqual((row["direction"], row["message_type"], row["status"]),
		                 ("Outgoing", "audio", "Sent"))
		self.assertFalse(row.get("body"))
		self.assertEqual(row["transcript"], ANSWER)

	def test_no_audio_back_sends_nothing_and_logs_nothing(self):
		# Voice replies off upstream, or an answer that is a list.
		for reply in ({"audio": None, "skipped": "off"}, {}, None):
			sent, seen = _send_voice(reply)
			self.assertFalse(sent)
			self.assertEqual((seen["node"], seen["rows"]), ([], []))

	def test_a_supplier_that_is_down_is_not_raised(self):
		sent, seen = _send_voice(speak_fails=True)
		self.assertFalse(sent)
		self.assertEqual(seen["node"], [])

	def test_a_node_that_refuses_is_recorded_not_raised(self):
		sent, seen = _send_voice(AUDIO, node_fails=True)
		self.assertFalse(sent)
		self.assertEqual(seen["rows"][0]["status"], "Failed")

	def test_the_session_is_handed_back_whatever_happens(self):
		for kw in ({"spoken": AUDIO}, {"speak_fails": True}):
			_sent, seen = _send_voice(**kw)
			self.assertEqual(seen["asked_as"], "Administrator")
			self.assertEqual(frappe.session.user, self.who)


class TestTheSettingIsThere(unittest.TestCase):
	def test_each_number_chooses_and_the_default_is_never(self):
		field = frappe.get_meta("WhatsApp Instance").get_field("voice_replies")
		self.assertEqual(field.options.split("\n"),
		                 [wa.VOICE_NEVER, wa.VOICE_FOR_VOICE, wa.VOICE_ALWAYS])
		self.assertEqual(field.default, wa.VOICE_NEVER)

	def test_the_request_upstream_carries_text_and_who_is_asking_only(self):
		sent = {}

		def _call(method, payload, timeout=None):
			sent.update(method=method, payload=payload)
			return {"audio": None}

		with mock.patch.object(brain, "_call", side_effect=_call), \
		     mock.patch.object(brain, "_who", return_value={"user": "a@example.com"}):
			brain.speak("Hello.")
		self.assertEqual(sent["method"], "ai_assist_control.api.speak")
		self.assertEqual(set(sent["payload"]), {"text", "context"})


if __name__ == "__main__":
	unittest.main()
