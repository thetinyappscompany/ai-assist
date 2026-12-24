# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""WhatsApp is where the team actually talks to this, so it is held to more.

On the Desk a person has signed in, there is a screen to check a draft on, and
closing the tab ends the session. On WhatsApp the only proof of who is asking is
a phone number, there is no screen, the session never ends, and half of what
arrives is a voice note that had to be guessed into words first. Each test here
is one way that goes wrong:

- the same message delivered twice, and acted on twice;
- something said to a group, answered as if it were said to us;
- a number that still works after its owner has left the company;
- an instruction from last night, carried out when the connection comes back;
- two auto-responders answering each other until the credits are gone;
- a stranger making this number message people who never asked;
- a "yes" that answers a voice note the assistant has already forgotten.
"""

import json
import time
import unittest
from unittest import mock

import frappe

from ai_assist.whatsapp import api as wa

INSTANCE = "wa-safety-test"
PHONE = "919900012345"


class _Doc(dict):
	def __getattr__(self, k):
		return self.get(k)


class _Request:
	def __init__(self, body):
		self._raw = json.dumps(body).encode()
		self.headers = {}

	def get_json(self, silent=False):
		return json.loads(self._raw)

	def get_data(self, as_text=False):
		return self._raw.decode() if as_text else self._raw


def _clean():
	for name in frappe.get_all("AI Assist WhatsApp Contact", {"phone": PHONE}, pluck="name"):
		frappe.db.delete("AI Assist WhatsApp Chat", {"contact": name})
		frappe.db.delete("AI Assist WhatsApp Contact", {"name": name})
	frappe.db.delete("AI Assist WhatsApp Message", {"instance": INSTANCE})
	frappe.db.delete("AI Assist WhatsApp Instance", {"name": INSTANCE})


def _deliver(queued, **over):
	"""Post one inbound event through incoming(), past the signature check."""
	body = {
		"instance": INSTANCE,
		"id": "WAMID-1",
		"from": PHONE,
		"to": PHONE,
		"type": "text",
		"text": "how much do customers owe us",
		"timestamp": int(time.time()),
	}
	body.update(over)
	frappe.local.request = _Request(body)

	def _enqueue(method, **kw):
		queued.append((method.rsplit(".", 1)[-1], kw.get("message_name")))

	with (
		mock.patch.object(wa, "_require_node"),
		mock.patch.object(wa.frappe, "enqueue", side_effect=_enqueue),
	):
		return wa.incoming()


class TestWhatWakesTheAssistant(unittest.TestCase):
	"""incoming(): what is stored, and what is handed to the assistant."""

	def setUp(self):
		self._request = getattr(frappe.local, "request", None)
		_clean()
		frappe.get_doc(
			{"doctype": "AI Assist WhatsApp Instance", "instance_id": INSTANCE, "label": "Safety test"}
		).insert(ignore_permissions=True)
		self.queued = []

	def tearDown(self):
		frappe.db.rollback()
		_clean()
		frappe.db.commit()
		frappe.local.request = self._request

	def _woken(self):
		return [m for kind, m in self.queued if kind == "autoreply"]

	def test_a_message_delivered_twice_is_answered_once(self):
		first = _deliver(self.queued)
		again = _deliver(self.queued)
		self.assertTrue(again.get("duplicate"))
		self.assertEqual(again["message"], first["message"])
		self.assertEqual(len(self._woken()), 1, "a redelivery must not become a second draft")
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": INSTANCE}), 1)

	def _storing(self, wa_id="WAMID-1"):
		"""The mark one copy of a message leaves while it is being stored."""
		import hashlib

		return "ai_assist:wa:storing:" + hashlib.sha256(f"{INSTANCE}\n{wa_id}".encode()).hexdigest()

	def test_two_copies_taken_up_together_are_stored_once(self):
		# A message is handed over again when the first hand-over was slow to
		# be answered, which is when this site is busy. The copies are then
		# taken up at the same moment: each looks, each finds nothing. Looking
		# is not enough. While one copy is being stored the other is told to
		# come back, and comes back to find it there.
		self.assertTrue(wa._once(self._storing(), 60))  # the first copy, in the middle of storing
		frappe.local.response = frappe._dict()
		second = _deliver(self.queued)
		self.assertEqual(second, {"ok": False, "retry": True})
		self.assertEqual(frappe.local.response.get("http_status_code"), 503)
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": INSTANCE}), 0)
		self.assertEqual(self._woken(), [])
		frappe.local.response = frappe._dict()

	def test_once_stored_nothing_is_left_marked_as_being_stored(self):
		_deliver(self.queued)
		self.assertTrue(wa._once(self._storing(), 60), "the mark outlived the storing")
		frappe.cache().delete_value(self._storing())
		# And the copy that comes back is answered as seen, not turned away again.
		again = _deliver(self.queued)
		self.assertTrue(again.get("duplicate"))

	def test_a_copy_that_could_not_be_stored_leaves_the_way_open_for_another(self):
		# What a failed store rolls back must not include the instance this test made.
		frappe.db.commit()
		with mock.patch.object(wa, "_resolve_inbox", side_effect=RuntimeError("the database blinked")):
			out = _deliver(self.queued)
		self.assertEqual(out, {"ok": True, "stored": False})
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": INSTANCE}), 0)
		# Tried again, it is stored.
		again = _deliver(self.queued)
		self.assertTrue(again.get("message"))
		self.assertEqual(len(self._woken()), 1)

	def test_a_mark_left_by_a_worker_that_died_does_not_last(self):
		self.assertLessEqual(wa.STORING_SECONDS, 120)
		with mock.patch.object(wa.frappe, "cache") as cache:
			cache.return_value.make_key.side_effect = lambda k: k
			cache.return_value.set.return_value = True
			wa._once("ai_assist:wa:storing:x", wa.STORING_SECONDS)
		# One question to the cache, which answers for everybody at once.
		cache.return_value.set.assert_called_once_with(
			"ai_assist:wa:storing:x", 1, nx=True, ex=wa.STORING_SECONDS
		)
		cache.return_value.get_value.assert_not_called()

	def test_a_different_message_is_still_answered(self):
		_deliver(self.queued)
		_deliver(self.queued, id="WAMID-2")
		self.assertEqual(len(self._woken()), 2)

	def test_a_message_with_no_id_is_not_mistaken_for_a_duplicate(self):
		_deliver(self.queued, id="")
		_deliver(self.queued, id="")
		self.assertEqual(len(self._woken()), 2)

	def test_something_said_in_a_group_does_not_wake_it(self):
		_deliver(self.queued, is_group=True, to="120363024512345678", group_subject="120363024512345678@g.us")
		self.assertEqual(self._woken(), [])
		# Stored all the same: the inbox is for people too.
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": INSTANCE}), 1)

	def test_a_group_message_is_not_filed_in_the_persons_own_chat(self):
		# The bug: chats were found by contact alone, so a group message from a
		# colleague landed in their one-to-one chat, which is not a group, and
		# the assistant answered it with their permissions.
		direct = _deliver(self.queued)
		grouped = _deliver(
			self.queued,
			id="WAMID-G",
			is_group=True,
			to="120363024512345678",
			group_subject="120363024512345678@g.us",
		)
		chat = lambda m: frappe.db.get_value("AI Assist WhatsApp Message", m["message"], "chat")  # noqa: E731
		self.assertNotEqual(chat(direct), chat(grouped))
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Chat", chat(grouped), "is_group"), 1)
		self.assertEqual(frappe.db.get_value("AI Assist WhatsApp Chat", chat(direct), "is_group"), 0)

	def test_an_instruction_from_hours_ago_is_kept_but_not_carried_out(self):
		_deliver(self.queued, text="raise the invoice for ACME", timestamp=int(time.time()) - 3 * 3600)
		self.assertEqual(self._woken(), [])
		self.assertEqual(frappe.db.count("AI Assist WhatsApp Message", {"instance": INSTANCE}), 1)

	def test_a_message_from_a_minute_ago_is_acted_on(self):
		_deliver(self.queued, timestamp=int(time.time()) - 60)
		self.assertEqual(len(self._woken()), 1)

	def test_a_node_that_sends_no_time_is_not_silenced(self):
		_deliver(self.queued, timestamp=None)
		self.assertEqual(len(self._woken()), 1)


class TestWhoANumberIs(unittest.TestCase):
	"""_contact_gate(): a phone number is the whole of the sign-in."""

	USER = "wa-safety@example.com"

	@property
	def NOBODY(self):
		return {"blocked": False, "user": None, "allow_create": False, "allow_build": False}

	def setUp(self):
		_clean()
		frappe.db.delete("AI Assist WhatsApp Team Member", {"phone": PHONE})
		frappe.db.delete("User", {"name": self.USER})
		frappe.get_doc(
			{"doctype": "User", "email": self.USER, "first_name": "Safety", "send_welcome_email": 0}
		).insert(ignore_permissions=True)
		self.contact = (
			frappe.get_doc({"doctype": "AI Assist WhatsApp Contact", "phone": PHONE})
			.insert(ignore_permissions=True)
			.name
		)
		self.member = (
			frappe.get_doc(
				{
					"doctype": "AI Assist WhatsApp Team Member",
					"member_name": "Safety",
					"phone": PHONE,
					"user": self.USER,
					"allow_create": 0,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def tearDown(self):
		frappe.db.rollback()
		_clean()
		frappe.db.delete("AI Assist WhatsApp Team Member", {"phone": PHONE})
		frappe.db.delete("User", {"name": self.USER})
		frappe.db.commit()

	def test_a_whitelisted_number_is_answered_as_its_user(self):
		self.assertEqual(
			wa._contact_gate(self.contact),
			{"blocked": False, "user": self.USER, "allow_create": False, "allow_build": False},
		)

	def test_what_it_may_do_comes_from_its_entry(self):
		frappe.db.set_value(
			"AI Assist WhatsApp Team Member", self.member, {"allow_create": 1, "allow_build": 1}
		)
		gate = wa._contact_gate(self.contact)
		self.assertTrue(gate["allow_create"] and gate["allow_build"])

	def test_a_number_that_is_not_on_the_list_is_nobody(self):
		frappe.db.delete("AI Assist WhatsApp Team Member", {"phone": PHONE})
		self.assertEqual(wa._contact_gate(self.contact), self.NOBODY)

	def test_a_paused_entry_is_nobody(self):
		frappe.db.set_value("AI Assist WhatsApp Team Member", self.member, "enabled", 0)
		self.assertEqual(wa._contact_gate(self.contact), self.NOBODY)

	def test_someone_who_has_left_is_not_answered(self):
		# The offboarding hole. The user is disabled in ERPNext on their last
		# day; nobody remembers the WhatsApp list; the phone keeps working.
		frappe.db.set_value("User", self.USER, "enabled", 0)
		self.assertEqual(wa._contact_gate(self.contact), self.NOBODY)

	def test_a_deleted_user_is_not_answered(self):
		frappe.db.set_value("AI Assist WhatsApp Team Member", self.member, "user", "nobody@example.com")
		self.assertIsNone(wa._contact_gate(self.contact)["user"])

	def test_a_blocked_contact_is_blocked_even_on_the_list(self):
		frappe.db.set_value("AI Assist WhatsApp Contact", self.contact, "blocked", 1)
		gate = wa._contact_gate(self.contact)
		self.assertTrue(gate["blocked"])
		self.assertIsNone(gate["user"])

	def test_guest_is_never_somebody(self):
		frappe.db.set_value("AI Assist WhatsApp Team Member", self.member, "user", "Guest")
		self.assertIsNone(wa._contact_gate(self.contact)["user"])

	def test_a_number_nobody_has_seen_is_nobody(self):
		self.assertEqual(wa._contact_gate("no-such-contact"), self.NOBODY)


def _autoreply(gate, raw=None, fallback="", over_limit=False, once=True, body="hello", licence=None):
	"""Drive autoreply once and report what it did."""
	seen = {"replies": [], "composed": 0, "transcribed": 0}
	msg = _Doc(
		name="WAM-1",
		direction="Incoming",
		instance="khan",
		contact="C-1",
		chat="CHAT-1",
		message_type="text",
		body=body,
		raw=raw,
		from_number=PHONE,
		to_number=PHONE,
	)
	inst = _Doc(name="khan", auto_reply=1, auto_reply_agent="operator", auto_reply_fallback=fallback)

	def _compose(*a, **kw):
		seen["composed"] += 1
		return "Done."

	with (
		mock.patch.object(
			wa.frappe,
			"get_doc",
			side_effect=lambda dt, *a, **k: msg if dt == "AI Assist WhatsApp Message" else inst,
		),
		mock.patch.object(wa, "_is_direct_chat", return_value=True),
		mock.patch("ai_assist.ai.licence.check", return_value=licence or {"ok": True}),
		mock.patch("ai_assist.ai.telemetry.set_context"),
		mock.patch("ai_assist.ai.telemetry.clear_context"),
		mock.patch.object(wa, "_contact_gate", return_value=gate),
		mock.patch.object(wa, "_over_the_hourly_limit", return_value=over_limit),
		mock.patch.object(wa, "_once", return_value=once),
		mock.patch.object(wa, "_voice_text", side_effect=lambda m: seen.__setitem__("transcribed", 1) or ""),
		mock.patch.object(wa, "_compose_reply", side_effect=_compose),
		mock.patch.object(wa, "_set_typing"),
		mock.patch.object(wa, "_send_reply", side_effect=lambda i, m, t: seen["replies"].append(str(t))),
		mock.patch.object(wa.frappe, "set_user"),
	):
		wa.autoreply("WAM-1")
	return seen


SOMEBODY = {"blocked": False, "user": "Administrator", "allow_create": True, "allow_build": False}
NOBODY = {"blocked": False, "user": None, "allow_create": False, "allow_build": False}
BLOCKED = {"blocked": True, "user": None, "allow_create": False, "allow_build": False}


class TestWhatGoesBack(unittest.TestCase):
	"""autoreply(): the gates in front of a model call and an outbound message."""

	def test_a_known_person_is_answered(self):
		seen = _autoreply(SOMEBODY)
		self.assertEqual((seen["composed"], seen["replies"]), (1, ["Done."]))

	def test_what_is_wrong_with_the_licence_is_for_the_team_to_hear(self):
		"""Not for every number that writes in: that is this site telling strangers its business."""
		expired = {"ok": False, "message": "The licence has expired."}
		for gate in (NOBODY, BLOCKED):
			seen = _autoreply(gate, licence=expired)
			self.assertEqual((seen["composed"], seen["replies"]), (0, []), gate)
		seen = _autoreply(SOMEBODY, licence=expired)
		self.assertEqual((seen["composed"], seen["replies"]), (0, ["The licence has expired."]))

	def test_and_they_hear_it_once_in_a_while_not_every_time(self):
		expired = {"ok": False, "message": "The licence has expired."}
		seen = _autoreply(SOMEBODY, licence=expired, once=False)
		self.assertEqual((seen["composed"], seen["transcribed"], seen["replies"]), (0, 0, []))

	def test_a_group_message_is_not_answered_even_if_it_reached_here(self):
		# Second fence. incoming() should never have queued it.
		seen = _autoreply(SOMEBODY, raw=json.dumps({"is_group": True}))
		self.assertEqual((seen["composed"], seen["replies"]), (0, []))

	def test_a_blocked_contact_gets_nothing_at_all(self):
		seen = _autoreply(BLOCKED, fallback="Someone will reply shortly.")
		self.assertEqual((seen["composed"], seen["replies"]), (0, []))

	def test_a_stranger_gets_the_holding_text_once(self):
		first = _autoreply(NOBODY, fallback="Someone will reply shortly.", once=True)
		self.assertEqual(first["replies"], ["Someone will reply shortly."])
		# The same number again inside the day: nothing goes out.
		again = _autoreply(NOBODY, fallback="Someone will reply shortly.", once=False)
		self.assertEqual(again["replies"], [])
		self.assertEqual(first["composed"] + again["composed"], 0)

	def test_a_stranger_cannot_spend_a_transcription(self):
		seen = _autoreply(NOBODY, body="")
		self.assertEqual(seen["transcribed"], 0)

	def test_a_runaway_conversation_is_stopped_before_the_model(self):
		seen = _autoreply(SOMEBODY, over_limit=True)
		self.assertEqual(seen["composed"], 0)
		self.assertEqual(len(seen["replies"]), 1)
		self.assertIn("pausing", seen["replies"][0])

	def test_the_pause_is_announced_once_not_on_every_message(self):
		# Otherwise the notice is itself the loop it was meant to stop.
		seen = _autoreply(SOMEBODY, over_limit=True, once=False)
		self.assertEqual((seen["composed"], seen["replies"]), (0, []))


class TestTheBrakes(unittest.TestCase):
	def setUp(self):
		frappe.cache().delete_keys("ai_assist:wa:")

	tearDown = setUp

	def test_once_is_true_once(self):
		self.assertTrue(wa._once("ai_assist:wa:fallback:test", 60))
		self.assertFalse(wa._once("ai_assist:wa:fallback:test", 60))
		self.assertTrue(wa._once("ai_assist:wa:fallback:other", 60))

	def test_once_is_true_again_when_what_it_was_for_did_not_happen(self):
		self.assertTrue(wa._once("ai_assist:wa:fallback:test", 60))
		frappe.cache().delete_value("ai_assist:wa:fallback:test")
		self.assertTrue(wa._once("ai_assist:wa:fallback:test", 60))

	def test_a_cache_that_cannot_be_asked_says_yes(self):
		# Better to say a thing twice than never, because a key could not be set.
		with mock.patch.object(wa.frappe, "cache", side_effect=RuntimeError("down")):
			self.assertTrue(wa._once("ai_assist:wa:fallback:test", 60))

	def test_the_hourly_limit_counts_per_number(self):
		with mock.patch.object(wa, "TURNS_PER_HOUR", 3):
			self.assertEqual(
				[wa._over_the_hourly_limit("C-1") for _ in range(5)], [False, False, False, True, True]
			)
			self.assertFalse(wa._over_the_hourly_limit("C-2"))

	def test_a_broken_cache_does_not_silence_the_team(self):
		with mock.patch.object(wa.frappe, "cache", side_effect=RuntimeError("redis is down")):
			self.assertFalse(wa._over_the_hourly_limit("C-1"))
			self.assertTrue(wa._once("k", 60))

	def test_staleness(self):
		now = int(time.time())
		self.assertFalse(wa._stale(now))
		self.assertFalse(wa._stale(now - wa.MAX_AGE_SECONDS + 30))
		self.assertTrue(wa._stale(now - wa.MAX_AGE_SECONDS - 30))
		for unknown in (None, "", 0, "not a time"):
			self.assertFalse(wa._stale(unknown), repr(unknown))


class TestAVoiceNoteIsRemembered(unittest.TestCase):
	def test_a_spoken_request_is_in_the_history_its_yes_answers(self):
		# A person who talks to this instead of typing says "create a payment
		# of five thousand from ACME", is asked to confirm, and says "yes".
		# With audio rows left out of the history the "yes" answered nothing.
		asked = {}

		def _get_all(doctype, **kw):
			asked.update(kw)
			return [
				_Doc(direction="Outgoing", body="Shall I create it?"),
				_Doc(direction="Incoming", body="create a payment of 5000 from ACME"),
			]

		with mock.patch.object(wa.frappe, "get_all", side_effect=_get_all):
			history = wa._chat_history(_Doc(name="WAM-9", chat="CHAT-1"))
		self.assertIn("audio", asked["filters"]["message_type"][1])
		self.assertEqual(
			history,
			[
				{"role": "user", "content": "create a payment of 5000 from ACME"},
				{"role": "assistant", "content": "Shall I create it?"},
			],
		)

	def test_a_note_that_could_not_be_heard_adds_nothing(self):
		with mock.patch.object(wa.frappe, "get_all", return_value=[_Doc(direction="Incoming", body="")]):
			self.assertEqual(wa._chat_history(_Doc(name="WAM-9", chat="CHAT-1")), [])


class TestTheAdminCallsNeedAPost(unittest.TestCase):
	def test_nothing_that_changes_a_session_can_be_done_with_a_link(self):
		# A GET carries the session cookie when someone follows a link, and
		# Frappe checks CSRF on POST only. So a link in an email could log a
		# number out, or rotate its credentials, for whoever clicked it.
		for fn in (wa.pair, wa.logout, wa.regenerate_credentials, wa.client_credentials):
			allowed = frappe.allowed_http_methods_for_whitelisted_func[fn]
			self.assertEqual(list(allowed), ["POST"], fn.__name__)
