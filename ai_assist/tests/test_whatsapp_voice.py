"""Tests for who a WhatsApp voice note is transcribed as.

Written after a live failure: every voice note came back "Sorry, I could not
make out that voice note", and the Error Log said "Sign in to use AI Assist."
The node posts as Guest, so the auto-reply job runs as Guest; transcription is a
call to the control plane, which answers for a person, and Guest is nobody
there. The agent reply worked only because it switches user first. So the
transcript is now fetched as that same user, and a contact we will not answer is
never transcribed at all -- a voice note costs a model call.
"""

import unittest
from unittest import mock

import frappe

from ai_assist.whatsapp import api as wa


class _Doc(dict):
	"""Stands in for a Frappe document."""

	def __getattr__(self, k):
		return self.get(k)


def _autoreply(ai_enabled=1, as_user="Administrator", fallback=""):
	"""Drive autoreply over one voice note and report what it did."""
	seen = {"heard_as": None, "transcribed": 0, "replies": [], "composed": 0}

	msg = _Doc(name="WAM-1", direction="Incoming", instance="khan",
	           contact="2206084445", message_type="audio", body="",
	           from_number="2206084445", to_number="2206084445")
	inst = _Doc(name="khan", auto_reply=1, auto_reply_agent="analyst",
	            auto_reply_fallback=fallback)

	def _get_doc(doctype, *a, **kw):
		return msg if doctype == "WhatsApp Message" else inst

	def _voice_text(m):
		seen["transcribed"] += 1
		seen["heard_as"] = frappe.session.user
		m["body"] = m["transcript"] = "how much do my customers owe me"
		return m["body"]

	def _compose(*a, **kw):
		seen["composed"] += 1
		return ""

	with mock.patch.object(wa.frappe, "get_doc", side_effect=_get_doc), \
	     mock.patch.object(wa, "_is_direct_chat", return_value=True), \
	     mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}), \
	     mock.patch("ai_assist.ai.telemetry.set_context"), \
	     mock.patch("ai_assist.ai.telemetry.clear_context"), \
	     mock.patch.object(wa, "_contact_gate", return_value={
	         "blocked": False, "user": as_user if ai_enabled else None}), \
	     mock.patch.object(wa, "_over_the_hourly_limit", return_value=False), \
	     mock.patch.object(wa, "_once", return_value=True), \
	     mock.patch.object(wa, "_voice_text", side_effect=_voice_text), \
	     mock.patch.object(wa, "_compose_reply", side_effect=_compose), \
	     mock.patch.object(wa, "_set_typing"), \
	     mock.patch.object(wa, "_send_reply",
	                       side_effect=lambda i, m, t: seen["replies"].append(t)):
		wa.autoreply("WAM-1")
	return seen


class TestVoiceNotesAreHeardAsSomebody(unittest.TestCase):
	def setUp(self):
		self.who = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.who)

	def test_a_voice_note_is_transcribed_as_the_answering_user(self):
		# The whole bug in one assertion: Guest here means no key upstream.
		seen = _autoreply(as_user="Administrator")
		self.assertEqual(seen["heard_as"], "Administrator")
		self.assertNotEqual(seen["heard_as"], "Guest")

	def test_the_session_is_handed_back_afterwards(self):
		_autoreply(as_user="Administrator")
		self.assertEqual(frappe.session.user, self.who)

	def test_a_contact_we_will_not_answer_is_never_transcribed(self):
		# Transcription is a model call. A number nobody has approved must not
		# be able to spend one, so the gate comes first.
		seen = _autoreply(ai_enabled=0, fallback="Someone will reply shortly.")
		self.assertEqual(seen["transcribed"], 0)
		self.assertEqual(seen["composed"], 0)
		self.assertEqual(seen["replies"], ["Someone will reply shortly."])

	def test_an_unmapped_contact_is_never_transcribed(self):
		seen = _autoreply(ai_enabled=1, as_user=None)
		self.assertEqual(seen["transcribed"], 0)
		self.assertEqual(seen["replies"], [])

	def test_a_transcribed_note_goes_on_to_the_agent(self):
		seen = _autoreply(as_user="Administrator")
		self.assertEqual(seen["transcribed"], 1)
		self.assertEqual(seen["composed"], 1)
