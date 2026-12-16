# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The language a team member speaks goes up with their voice notes.

A voice note is heard upstream, and for most languages nothing more is needed.
Some cannot be told apart by ear alone, so an entry on the team list may say
what its person speaks, and that is sent along with the audio. These tests are
about that one fact arriving, and about it never being the reason a note goes
unheard: no entry, an empty field or a lookup that fails all send the note
exactly as before.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist.ai import brain
from ai_assist.ai import transcribe as T
from ai_assist.whatsapp import api as wa

MEMBER = "AI Assist WhatsApp Team Member"
INDIAN = {
	"Assamese",
	"Bengali",
	"Bodo",
	"Dogri",
	"Gujarati",
	"Hindi",
	"Kannada",
	"Kashmiri",
	"Konkani",
	"Maithili",
	"Malayalam",
	"Manipuri",
	"Marathi",
	"Nepali",
	"Odia",
	"Punjabi",
	"Sanskrit",
	"Santali",
	"Sindhi",
	"Tamil",
	"Telugu",
	"Urdu",
}


class _Msg(dict):
	__getattr__ = dict.get

	def db_set(self, values):
		self.update(values)


def _speaks(member):
	msg = _Msg(name="WAM-1", contact="919812300001")
	with (
		mock.patch.object(wa.frappe.db, "get_value", return_value="919812300001"),
		mock.patch(
			"ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member.member_for",
			return_value=member,
		),
	):
		return wa._speaks(msg)


class TestTheListSaysWhatSomeoneSpeaks(unittest.TestCase):
	def test_every_indian_language_can_be_chosen_and_none_is_the_default(self):
		field = frappe.get_meta(MEMBER).get_field("speaks")
		options = (field.options or "").split("\n")
		self.assertEqual(options[0], "")
		self.assertEqual(set(options) - {""}, INDIAN)
		self.assertFalse(field.reqd)
		self.assertFalse(field.default)

	def test_the_entry_for_a_number_carries_it(self):
		from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member import (
			ai_assist_whatsapp_team_member as team,
		)

		entry = {"name": "919812300077", "user": "a@example.com", "speaks": "Odia"}
		with mock.patch.object(team.frappe.db, "get_value", return_value=entry) as get_value:
			self.assertEqual(team.member_for("+91 98123 00077").get("speaks"), "Odia")
		self.assertIn("speaks", get_value.call_args.args[2])

	def test_what_the_sender_speaks_is_read_from_their_entry(self):
		self.assertEqual(_speaks({"user": "a@example.com", "speaks": "Marathi"}), "Marathi")

	def test_no_entry_or_an_empty_field_is_nothing(self):
		self.assertIsNone(_speaks(None))
		self.assertIsNone(_speaks({"user": "a@example.com", "speaks": ""}))
		self.assertIsNone(_speaks({"user": "a@example.com", "speaks": None}))
		self.assertIsNone(_speaks({"user": "a@example.com"}))

	def test_a_lookup_that_fails_never_stops_a_note_being_heard(self):
		msg = _Msg(name="WAM-1", contact="919812300001")
		with mock.patch.object(wa.frappe.db, "get_value", side_effect=Exception("db gone")):
			self.assertIsNone(wa._speaks(msg))


class TestItTravelsWithTheNote(unittest.TestCase):
	def _voice_text(self, speaks):
		msg = _Msg(
			name="WAM-1", contact="919812300001", media_url="/private/files/v.ogg", media_mime="audio/ogg"
		)
		file = mock.Mock()
		file.get_content.return_value = b"OggS-audio"
		with (
			mock.patch.object(wa.frappe, "get_doc", return_value=file),
			mock.patch.object(wa, "_speaks", return_value=speaks),
			mock.patch.object(T, "transcribe", return_value="heard") as heard,
		):
			text = wa._voice_text(msg)
		return text, heard.call_args

	def test_the_note_is_sent_with_the_senders_language(self):
		text, call = self._voice_text("Tamil")
		self.assertEqual(text, "heard")
		self.assertEqual(call.kwargs.get("language"), "Tamil")

	def test_and_with_none_when_nothing_is_known(self):
		_text, call = self._voice_text(None)
		self.assertIsNone(call.kwargs.get("language"))

	def test_transcribe_hands_it_on(self):
		with mock.patch.object(brain, "hear", return_value={"text": "ok"}) as hear:
			self.assertEqual(T.transcribe(b"audio", language="Odia"), "ok")
		self.assertEqual(hear.call_args.kwargs.get("language"), "Odia")

	def _context(self, **kw):
		with (
			mock.patch.object(brain, "_who", return_value={"user": "a@example.com"}),
			mock.patch.object(brain, "_call", return_value={"text": ""}) as call,
		):
			brain.hear("YXVkaW8=", **kw)
		method, payload = call.call_args.args[0], call.call_args.args[1]
		self.assertEqual(method, "ai_assist_control.api.hear")
		return json.loads(payload["context"])

	def test_the_language_goes_up_beside_who_is_asking(self):
		self.assertEqual(self._context(language="Marathi"), {"user": "a@example.com", "language": "Marathi"})

	def test_nothing_is_added_when_it_is_not_known(self):
		for nothing in (None, ""):
			self.assertEqual(self._context(language=nothing), {"user": "a@example.com"})
		self.assertEqual(self._context(), {"user": "a@example.com"})

	def test_what_goes_up_is_bounded(self):
		self.assertEqual(len(self._context(language="x" * 500)["language"]), 40)
