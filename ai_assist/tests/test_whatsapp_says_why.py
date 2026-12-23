# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""On WhatsApp there is no screen to show an error on, so it has to be said.

A person who writes to the number and hears nothing does not know whether it
is thinking, broken, or out of credits. Several things used to end that way:

- a turn that failed upstream (out of credits, a timeout) sent nothing at all;
- a picture or a PDF, which is not read here, was met with silence;
- a voice note the supplier could not listen to was blamed on the speaker.

And two things could go wrong quietly:

- one message with an over-long file name was refused, and a few refusals stop
  the shared number passing anything on to that company;
- a correction that was not heard, followed by "ok", carried out what the
  correction was correcting.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import form_in_hand
from ai_assist.ai import agent as site_agent
from ai_assist.ai import brain, licence
from ai_assist.whatsapp import api as wa
from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member import (
	ai_assist_whatsapp_team_member as team,
)

PHONE = "919800000001"
SOMEBODY = {"blocked": False, "user": "Administrator", "allow_create": True, "allow_build": False}


class _Doc(dict):
	def __getattr__(self, k):
		return self.get(k)

	def db_set(self, field, value=None, **_kw):
		self.update(field if isinstance(field, dict) else {field: value})


def _answer(message_type="text", body="how much is owed", compose=None, voice=None, once=True):
	"""Drive the answering job once and report what it did."""
	seen = {"replies": [], "composed": 0, "counted": 0, "forgot": [], "cleared": 0}
	msg = _Doc(
		name="WAM-1",
		direction="Incoming",
		instance="khan",
		contact=PHONE,
		chat="CHAT-1",
		message_type=message_type,
		body=body,
		from_number=PHONE,
		to_number=PHONE,
	)
	inst = _Doc(name="khan", auto_reply=1, auto_reply_agent="operator")

	def _compose(m, agent_id, gate=None, attach=None, failed=None):
		seen["composed"] += 1
		return compose(failed) if compose else "Done."

	def _count(contact):
		seen["counted"] += 1
		return False

	with (
		mock.patch.object(
			wa.frappe,
			"get_doc",
			side_effect=lambda dt, *a, **k: msg if dt == "AI Assist WhatsApp Message" else inst,
		),
		mock.patch.object(wa.frappe.db, "get_value", return_value=PHONE),
		mock.patch.object(wa, "_one_at_a_time", side_effect=lambda contact: mock.MagicMock()),
		mock.patch.object(wa.frappe.db, "rollback"),
		mock.patch.object(wa, "_is_direct_chat", return_value=True),
		mock.patch.object(wa, "_was_group", return_value=False),
		mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
		mock.patch("ai_assist.ai.licence.clear_cache", side_effect=lambda: seen.__setitem__("cleared", 1)),
		mock.patch("ai_assist.ai.telemetry.set_context"),
		mock.patch("ai_assist.ai.telemetry.clear_context"),
		mock.patch.object(wa, "_contact_gate", return_value=SOMEBODY),
		mock.patch.object(wa, "_over_the_hourly_limit", side_effect=_count),
		mock.patch.object(wa, "_once", return_value=once),
		mock.patch.object(wa, "_voice_text", side_effect=voice or (lambda m: "")),
		mock.patch.object(wa, "_compose_reply", side_effect=_compose),
		mock.patch.object(wa, "_set_typing"),
		mock.patch.object(wa, "_wants_voice", return_value=False),
		mock.patch.object(wa, "_send_reply", side_effect=lambda i, m, t: seen["replies"].append(str(t))),
		mock.patch.object(
			wa, "_nothing_is_waiting_now", side_effect=lambda m, u: seen["forgot"].append((m.contact, u))
		),
	):
		wa.autoreply("WAM-1")
	return seen


class TestATurnThatFailedSaysSo(unittest.TestCase):
	def _failing(self, reason):
		def compose(failed):
			failed.append(reason)
			return ""

		return compose

	def test_the_suppliers_own_sentence_is_passed_on(self):
		said = "This site has run out of AI Assist credits. Buy more to carry on."
		seen = _answer(compose=self._failing(said))
		self.assertEqual(seen["replies"], [said])

	def test_anything_else_is_one_plain_line_and_none_of_this_sites_workings(self):
		seen = _answer(compose=self._failing(""))
		self.assertEqual(len(seen["replies"]), 1)
		self.assertIn("could not answer that just now", seen["replies"][0])

	def test_it_is_said_once_in_a_while_and_not_for_every_message(self):
		seen = _answer(compose=self._failing("Out of credits."), once=False)
		self.assertEqual(seen["replies"], [])

	def test_what_this_site_believes_about_its_licence_is_looked_at_again(self):
		seen = _answer(compose=self._failing("Out of credits."))
		self.assertEqual(seen["cleared"], 1)

	def test_an_answer_that_was_made_is_sent_as_before(self):
		seen = _answer()
		self.assertEqual((seen["replies"], seen["cleared"]), (["Done."], 0))

	def test_the_reply_function_gives_the_reason_and_not_a_traceback(self):
		msg = _Doc(name="WAM-1", contact=PHONE, chat="CHAT-1", body="what is owed")
		for raised, expected in (
			(
				brain.BrainError("This site has run out of AI Assist credits."),
				"This site has run out of AI Assist credits.",
			),
			(
				licence.LicenceError("AI Assist is not set up on this site yet."),
				"AI Assist is not set up on this site yet.",
			),
			(RuntimeError("KeyError: 'tabGL Entry' at line 40"), ""),
		):
			failed = []
			with (
				mock.patch("ai_assist.ai.agent.run_agent", side_effect=raised),
				mock.patch.object(wa, "_chat_history", return_value=[]),
				mock.patch.object(wa, "_agent_builds", return_value=False),
				mock.patch.object(frappe, "log_error"),
			):
				reply = wa._compose_reply(
					msg, "analyst", {"allow_create": 0, "allow_build": 0}, failed=failed
				)
			self.assertEqual((reply, failed), ("", [expected]))


class TestWhatIsNotReadHere(unittest.TestCase):
	def test_a_picture_or_a_file_is_answered_with_one_line(self):
		for kind in ("image", "document", "video"):
			seen = _answer(message_type=kind, body="")
			self.assertEqual(len(seen["replies"]), 1, kind)
			self.assertIn("not pictures or files", seen["replies"][0])
			self.assertEqual(seen["composed"], 0, kind)

	def test_once_in_a_while(self):
		self.assertEqual(_answer(message_type="image", body="", once=False)["replies"], [])

	def test_a_sticker_or_a_thumbs_up_is_let_go_by(self):
		for kind in ("text", "other"):
			seen = _answer(message_type=kind, body="  ")
			self.assertEqual((seen["replies"], seen["composed"]), ([], 0), kind)

	def test_none_of_it_counts_as_a_question_this_hour(self):
		for kind in ("image", "document", "text", "other"):
			self.assertEqual(_answer(message_type=kind, body="")["counted"], 0, kind)
		self.assertEqual(_answer()["counted"], 1)

	def test_a_picture_with_words_under_it_is_read_as_the_words(self):
		seen = _answer(message_type="image", body="book this to courier charges")
		self.assertEqual((seen["composed"], seen["replies"]), (1, ["Done."]))

	def test_being_told_so_ends_whatever_was_waiting_on_a_yes(self):
		self.assertEqual(_answer(message_type="document", body="")["forgot"], [(PHONE, "Administrator")])


class TestAVoiceNote(unittest.TestCase):
	def test_one_that_could_not_be_made_out_is_asked_for_again(self):
		seen = _answer(message_type="audio", body="")
		self.assertEqual(len(seen["replies"]), 1)
		self.assertIn("could not make out that voice note", seen["replies"][0])
		self.assertEqual(seen["composed"], 0)

	def test_and_what_was_waiting_on_a_yes_no_longer_is(self):
		# The correction was spoken and not heard. "ok" next must not carry
		# out the thing it was correcting.
		self.assertEqual(_answer(message_type="audio", body="")["forgot"], [(PHONE, "Administrator")])

	def test_when_the_listening_itself_failed_the_speaker_is_not_blamed(self):
		def cannot(m):
			raise wa.CannotHear("This site has run out of AI Assist credits. Buy more to carry on.")

		seen = _answer(message_type="audio", body="", voice=cannot)
		self.assertEqual(
			seen["replies"], ["This site has run out of AI Assist credits. Buy more to carry on."]
		)
		self.assertNotIn("make out", seen["replies"][0])

	def test_a_service_that_failed_is_told_apart_from_a_note_with_nothing_in_it(self):
		from ai_assist.ai import transcribe as T

		msg = _Doc(name="WAM-1", media_url="/private/files/x.ogg", media_mime="audio/ogg", contact=PHONE)
		file = mock.Mock()
		file.get_content.return_value = b"OggS"
		with (
			mock.patch.object(wa.frappe, "get_doc", return_value=file),
			mock.patch.object(wa, "_speaks", return_value=None),
			mock.patch.object(frappe, "log_error"),
		):
			with mock.patch.object(T, "transcribe", return_value=""):
				self.assertEqual(wa._voice_text(msg), "")
			with (
				mock.patch.object(T, "transcribe", side_effect=T.TranscriptionError("Out of credits.")),
				self.assertRaises(wa.CannotHear) as failed,
			):
				wa._voice_text(msg)
		self.assertEqual(str(failed.exception), "Out of credits.")


class TestAnOddMessageIsStillTaken(unittest.TestCase):
	def test_what_a_phone_sends_is_cut_to_what_a_column_holds(self):
		self.assertEqual(len(wa._short("x" * 500)), wa.SHORT)
		self.assertEqual(wa._short("  a\n very   long\tname.pdf "), "a very long name.pdf")
		self.assertIsNone(wa._short(None))
		self.assertIsNone(wa._short("   "))
		self.assertEqual(wa._short(12345), "12345")

	def test_a_kind_nobody_listed_is_another_kind_and_not_a_refusal(self):
		for known in wa.MESSAGE_TYPES:
			self.assertEqual(wa._kind_of(known), known)
		for odd in ("sticker", "reaction", "location", "LIVE_LOCATION", 7, {"a": 1}):
			self.assertEqual(wa._kind_of(odd), "other")
		self.assertEqual(wa._kind_of(None), "text")
		self.assertEqual(wa._kind_of("IMAGE"), "image")

	def test_a_length_that_is_not_a_number_is_no_length(self):
		for value, seconds in ((None, 0), ("", 0), ("12", 12), (7.9, 7), ("abc", 0), (-4, 0), (10**9, 86400)):
			self.assertEqual(wa._seconds(value), seconds, value)

	def _incoming(self, data, insert=None):
		made = {}

		class _New(_Doc):
			def insert(self, **_kw):
				if insert:
					raise insert
				made.update(self)
				return self

		request = mock.Mock()
		request.get_json.return_value = data
		with (
			mock.patch.object(wa, "_require_node"),
			mock.patch.object(wa.frappe, "request", request, create=True),
			mock.patch.object(wa, "_instance_of", return_value="khan"),
			mock.patch.object(wa.frappe.db, "exists", return_value=True),
			mock.patch.object(wa.frappe.db, "get_value", return_value=None),
			mock.patch.object(wa, "_resolve_inbox", return_value=("C-1", None)),
			mock.patch.object(wa.frappe, "get_doc", side_effect=lambda d: _New(d)),
			mock.patch.object(wa.frappe.db, "commit"),
			mock.patch.object(wa.frappe.db, "rollback"),
			mock.patch.object(wa.frappe, "log_error"),
			mock.patch.object(wa.frappe, "enqueue"),
			mock.patch.object(wa, "_stale", return_value=True),
		):
			out = wa.incoming()
		return out, made

	def test_a_document_with_a_very_long_name_is_stored(self):
		out, made = self._incoming(
			{
				"id": "A" * 300,
				"from": PHONE,
				"to": "919811111111",
				"type": "document",
				"file_name": "Tax invoice " * 40 + ".pdf",
				"mime": "application/pdf; " + "x" * 300,
				"seconds": "n/a",
				"text": {"not": "text"},
			}
		)
		self.assertTrue(out["ok"])
		self.assertEqual(made["message_type"], "document")
		for column in ("wa_message_id", "file_name", "media_mime"):
			self.assertLessEqual(len(made[column]), wa.SHORT, column)
		self.assertEqual(made["duration_seconds"], 0)
		self.assertIsNone(made["body"])

	def test_one_that_cannot_be_stored_is_not_a_refusal_to_whoever_delivered_it(self):
		out, made = self._incoming(
			{"id": "A1", "from": PHONE, "type": "text", "text": "hello"},
			insert=RuntimeError("Data too long for column"),
		)
		self.assertEqual(out, {"ok": True, "stored": False})
		self.assertEqual(made, {})


class TestOnePersonsMessagesAreAnsweredInTurn(unittest.TestCase):
	def test_a_place_is_taken_and_given_back(self):
		lock = mock.Mock()
		lock.acquire.return_value = True
		cache = mock.Mock()
		cache.lock.return_value = lock
		cache.make_key.side_effect = lambda k: "site|" + k
		with mock.patch.object(wa.frappe, "cache", return_value=cache):
			with wa._one_at_a_time(PHONE):
				lock.acquire.assert_called_once()
				lock.release.assert_not_called()
		lock.release.assert_called_once()
		self.assertEqual(cache.lock.call_args.args[0], f"site|ai_assist:wa:turn:{PHONE}")
		self.assertEqual(cache.lock.call_args.kwargs["blocking_timeout"], wa.ONE_AT_A_TIME_WAIT)

	def test_a_message_is_never_dropped_for_want_of_a_place(self):
		for broken in (RuntimeError("redis is down"), None):
			cache = mock.Mock()
			if broken:
				cache.lock.side_effect = broken
			else:
				cache.lock.return_value.acquire.return_value = False
			ran = []
			with mock.patch.object(wa.frappe, "cache", return_value=cache):
				with wa._one_at_a_time(PHONE):
					ran.append(1)
			self.assertEqual(ran, [1])
			if not broken:
				cache.lock.return_value.release.assert_not_called()

	def test_a_form_in_hand_is_read_from_where_it_is_kept_every_time(self):
		cache = mock.Mock()
		cache.get_value.return_value = None
		with mock.patch.object(form_in_hand.frappe, "cache", return_value=cache):
			form_in_hand.get(PHONE, "Administrator")
		self.assertIs(cache.get_value.call_args.kwargs["use_local_cache"], False)


class TestWhichPhone(unittest.TestCase):
	def test_the_phone_goes_up_with_the_turn(self):
		sent = {}

		def call(method=None, payload=None, **_kw):
			sent.update(payload)
			return {"reply": "ok", "history": []}

		with mock.patch.object(brain, "register_user"), mock.patch.object(brain, "_call", side_effect=call):
			brain.ask("yes", channel="WhatsApp", user="Administrator", contact=PHONE)
		self.assertEqual(frappe.parse_json(sent["context"])["contact"], PHONE)

	def test_a_desk_turn_names_no_phone(self):
		sent = {}

		def call(method=None, payload=None, **_kw):
			sent.update(payload)
			return {"reply": "ok", "history": []}

		with mock.patch.object(brain, "register_user"), mock.patch.object(brain, "_call", side_effect=call):
			brain.ask("how much", channel="Desk", user="Administrator")
		self.assertNotIn("contact", frappe.parse_json(sent["context"]))

	def test_the_reply_function_passes_it_on(self):
		msg = _Doc(name="WAM-1", contact=PHONE, chat="CHAT-1", body="pay Ramesh 500")
		with (
			mock.patch("ai_assist.ai.agent.run_agent", return_value={"reply": "ok"}) as asked,
			mock.patch.object(wa, "_chat_history", return_value=[]),
			mock.patch.object(wa, "_agent_builds", return_value=False),
		):
			wa._compose_reply(msg, "analyst", {"allow_create": 0, "allow_build": 0})
		self.assertEqual(asked.call_args.kwargs["contact"], PHONE)

	def test_dropping_what_was_held_never_fails_a_reply(self):
		with mock.patch.object(brain, "_call", side_effect=brain.BrainError("no such method")) as called:
			brain.forget_held("Administrator", contact=PHONE)
		self.assertEqual(called.call_args.args[0], "ai_assist_control.api.forget_held")
		self.assertEqual(
			frappe.parse_json(called.call_args.args[1]["context"]),
			{"user": "Administrator", "channel": "WhatsApp", "contact": PHONE},
		)


class TestATurnIsWrittenDown(unittest.TestCase):
	"""This site's own log: what the usage report adds up, and how the guide knows."""

	def test_an_answer_is_logged_with_what_it_cost(self):
		with (
			mock.patch.object(
				brain, "ask", return_value={"reply": "42", "history": [], "credits_spent": 12.5}
			),
			mock.patch("ai_assist.ai.telemetry.log_call") as logged,
		):
			site_agent.run_agent("how many?")
		kwargs = logged.call_args.kwargs
		self.assertEqual((kwargs["kind"], kwargs["status"], kwargs["relayed"]), ("chat", "Success", True))
		self.assertEqual((kwargs["prompt"], kwargs["response"], kwargs["credits"]), ("how many?", "42", 12.5))

	def test_a_turn_that_failed_is_logged_as_failed_and_still_fails(self):
		with (
			mock.patch.object(brain, "ask", side_effect=brain.BrainError("Out of credits.")),
			mock.patch("ai_assist.ai.telemetry.log_call") as logged,
			self.assertRaises(brain.BrainError),
		):
			site_agent.run_agent("how many?")
		self.assertEqual(logged.call_args.kwargs["status"], "Failed")
		self.assertEqual(logged.call_args.kwargs["error"], "Out of credits.")

	def test_a_log_that_cannot_be_written_does_not_cost_the_answer(self):
		with (
			mock.patch.object(brain, "ask", return_value={"reply": "42", "history": []}),
			mock.patch("ai_assist.ai.telemetry.log_call", side_effect=RuntimeError("table is locked")),
		):
			self.assertEqual(site_agent.run_agent("how many?")["reply"], "42")


class TestANumberAsWhatsAppReportsIt(unittest.TestCase):
	def _typed(self, raw, region="IN"):
		with mock.patch.object(team, "_region", return_value=region):
			return team.as_whatsapp_reports(raw)

	def test_one_typed_without_its_country_code_is_given_this_countrys(self):
		for typed in ("98765 43210", "9876543210", "098765 43210", "(98765) 43210"):
			self.assertEqual(self._typed(typed), "919876543210", typed)

	def test_a_whole_number_is_left_as_it_is(self):
		for typed in ("+91 98765 43210", "919876543210", "91 98765-43210", "+1 650 253 0000", "16502530000"):
			self.assertEqual(self._typed(typed), "".join(c for c in typed if c.isdigit()), typed)

	def test_one_that_is_a_number_nowhere_is_left_for_the_ordinary_checks(self):
		for typed in ("12345", "5550100", ""):
			self.assertEqual(self._typed(typed), "".join(c for c in typed if c.isdigit()), typed)

	def test_with_no_country_known_nothing_is_guessed(self):
		self.assertEqual(self._typed("98765 43210", region=None), "9876543210")


class TestTheNumberThatAnswersCannotAlsoAsk(unittest.TestCase):
	"""Somebody links the business WhatsApp on their only phone, then adds that number as theirs."""

	def _member(self, phone):
		return frappe.get_doc({"doctype": "AI Assist WhatsApp Team Member", "phone": phone})

	def test_the_linked_number_is_refused_as_a_persons_own(self):
		linked, somebody = self._member("919811111111"), self._member("919876543210")
		with mock.patch.object(team.frappe, "get_all", return_value=["+91 98111 11111", None, ""]):
			with self.assertRaises(frappe.ValidationError) as refused:
				linked._not_the_number_that_answers()
			self.assertIn("answers from", str(refused.exception))
			# Anybody else's number is nothing to do with it.
			somebody._not_the_number_that_answers()

	def test_only_numbers_of_this_sites_own_are_looked_at(self):
		member = self._member("919811111111")
		with mock.patch.object(team.frappe, "get_all", return_value=[]) as listed:
			member._not_the_number_that_answers()
		self.assertEqual(listed.call_args.kwargs["filters"], {"shared": 0})

	def test_a_site_that_cannot_say_refuses_nobody(self):
		member = self._member("919811111111")
		with mock.patch.object(team.frappe, "get_all", side_effect=RuntimeError("no such table")):
			member._not_the_number_that_answers()
