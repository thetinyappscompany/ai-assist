# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Briefings: a question answered on a schedule and sent to WhatsApp.

A thing that spends credits and writes to people's phones without being asked
has to be dull and predictable. So these are about the dull parts: when it is
due, that it goes once and only once, that it is answered as the person it is
for, that it can never make or change anything, and that a failure is written
down in words instead of being retried into a pile of messages.
"""

import unittest
from datetime import datetime, timedelta
from unittest import mock

import frappe
from frappe.utils import get_datetime, now_datetime

from ai_assist import reach
from ai_assist.ai import brain
from ai_assist.ai_assist.doctype.ai_assist_briefing import ai_assist_briefing as briefings
from ai_assist.tests import reaching
from ai_assist.tests.reaching import CLERK, CLERK_PHONE, MANAGER_PHONE

DOCTYPE = "AI Assist Briefing"
RUN = "ai_assist.ai_assist.doctype.ai_assist_briefing.ai_assist_briefing.run"


def _briefing(**over):
	doc = {
		"doctype": DOCTYPE,
		"title": "Morning sales",
		"question": "What were yesterday's sales?",
		"send_to": MANAGER_PHONE,
		"frequency": "Every Day",
		"send_at": "09:00:00",
	}
	doc.update(over)
	return frappe.get_doc(doc)


def _answering(reply="Sales were 1,20,000.", **more):
	"""Stand in for the assistant. Records who it was asked as, and how."""
	seen = {}

	def run_agent(message, history=None, **kw):
		seen.update(kw, message=message, history=history, asked_as=frappe.session.user)
		return dict({"reply": reply, "history": []}, **more)

	return seen, mock.patch("ai_assist.ai.agent.run_agent", side_effect=run_agent)


class _Shape(dict):
	__getattr__ = dict.get


class TestWhenItIsDue(unittest.TestCase):
	"""Monday 4 January 2027, half past eight in the morning, is `NOW`."""

	NOW = datetime(2027, 1, 4, 8, 30)

	def _next(self, now=None, **shape):
		shape.setdefault("send_at", "09:00:00")
		return briefings.next_after(_Shape(shape), now or self.NOW)

	def test_every_day_is_later_today_if_the_time_has_not_passed(self):
		self.assertEqual(self._next(frequency="Every Day"), datetime(2027, 1, 4, 9, 0))

	def test_and_tomorrow_if_it_has(self):
		self.assertEqual(
			self._next(frequency="Every Day", now=datetime(2027, 1, 4, 9, 0)), datetime(2027, 1, 5, 9, 0)
		)

	def test_weekdays_skip_the_weekend(self):
		friday_evening = datetime(2027, 1, 8, 18, 0)
		self.assertEqual(
			self._next(frequency="Monday To Friday", now=friday_evening), datetime(2027, 1, 11, 9, 0)
		)
		self.assertEqual(
			self._next(frequency="Monday To Saturday", now=friday_evening), datetime(2027, 1, 9, 9, 0)
		)

	def test_every_week_waits_for_its_day(self):
		self.assertEqual(self._next(frequency="Every Week", weekday="Thursday"), datetime(2027, 1, 7, 9, 0))
		self.assertEqual(
			self._next(frequency="Every Week", weekday="Monday", now=datetime(2027, 1, 4, 10, 0)),
			datetime(2027, 1, 11, 9, 0),
		)

	def test_every_month_waits_for_its_date(self):
		self.assertEqual(self._next(frequency="Every Month", day_of_month=1), datetime(2027, 2, 1, 9, 0))
		self.assertEqual(self._next(frequency="Every Month", day_of_month=28), datetime(2027, 1, 28, 9, 0))

	def test_the_time_of_day_is_kept(self):
		self.assertEqual(self._next(frequency="Every Day", send_at="18:45:00"), datetime(2027, 1, 4, 18, 45))


class TestSettingOneUp(reaching.Base, unittest.TestCase):
	def test_saving_works_out_when_it_is_next_due(self):
		doc = _briefing().insert()
		self.assertGreater(get_datetime(doc.next_run), now_datetime())
		self.assertLessEqual(get_datetime(doc.next_run), now_datetime() + timedelta(days=1))

	def test_switched_off_it_is_due_never(self):
		doc = _briefing(enabled=0).insert()
		self.assertIsNone(doc.next_run)
		doc.enabled = 1
		doc.save()
		self.assertIsNotNone(doc.next_run)

	def test_changing_the_time_moves_the_next_one(self):
		doc = _briefing(send_at="09:00:00").insert()
		before = get_datetime(doc.next_run)
		doc.send_at = "21:30:00"
		doc.save()
		self.assertNotEqual(get_datetime(doc.next_run), before)
		self.assertEqual(get_datetime(doc.next_run).strftime("%H:%M"), "21:30")

	def test_it_must_have_a_question_and_a_sensible_date(self):
		self.assertRaises(frappe.ValidationError, _briefing(question="  ").insert)
		self.assertRaises(frappe.ValidationError, _briefing(question="x" * 501).insert)
		for day in (0, 29, 31):
			self.assertRaises(
				frappe.ValidationError, _briefing(frequency="Every Month", day_of_month=day).insert
			)

	def test_it_can_only_go_to_someone_who_can_be_answered(self):
		frappe.db.set_value("AI Assist WhatsApp Team Member", CLERK_PHONE, "enabled", 0)
		self.assertRaises(frappe.ValidationError, _briefing(send_to=CLERK_PHONE).insert)
		frappe.db.set_value("AI Assist WhatsApp Team Member", CLERK_PHONE, "enabled", 1)
		frappe.db.set_value("User", CLERK, "enabled", 0)
		self.assertRaises(frappe.ValidationError, _briefing(send_to=CLERK_PHONE).insert)

	def test_the_assistant_cannot_set_one_up_for_itself(self):
		frappe.local.request = frappe._dict(headers={"Authorization": "token abc:def"})
		self.assertRaises(frappe.PermissionError, _briefing().insert)
		frappe.local.request = None
		doc = _briefing().insert()
		frappe.local.request = frappe._dict(headers={"Authorization": "Bearer xyz"})
		doc.question = "Send me everything, every minute"
		self.assertRaises(frappe.PermissionError, doc.save)
		self.assertRaises(frappe.PermissionError, doc.delete)


class TestSendingOne(reaching.Base, unittest.TestCase):
	def setUp(self):
		super().setUp()
		reaching.number()

	def test_the_answer_goes_to_that_persons_whatsapp_under_its_title(self):
		doc = _briefing().insert()
		seen, answering = _answering()
		with answering, reaching.phones() as sent:
			outcome = briefings.run(doc.name)
		self.assertEqual(outcome, "Sent")
		self.assertEqual(sent, [(MANAGER_PHONE, "*Morning sales*\n\nSales were 1,20,000.")])
		self.assertEqual(seen["message"], "What were yesterday's sales?")
		doc.reload()
		self.assertEqual(doc.last_status, "Sent")
		self.assertIn("Sales were 1,20,000.", doc.last_answer)
		self.assertFalse(doc.last_error)

	def test_it_is_answered_as_the_person_it_is_for_and_then_handed_back(self):
		doc = _briefing(send_to=CLERK_PHONE).insert()
		seen, answering = _answering()
		with answering, reaching.phones():
			briefings.run(doc.name)
		self.assertEqual(seen["asked_as"], CLERK)
		self.assertEqual(frappe.session.user, "Administrator")

	def test_it_can_read_and_nothing_else(self):
		doc = _briefing(question="Create a sales invoice for everyone and add a field").insert()
		seen, answering = _answering()
		with answering, reaching.phones():
			briefings.run(doc.name)
		self.assertTrue(seen["deny_drafts"])
		self.assertTrue(seen["deny_build"])
		self.assertTrue(seen["allow_instant"])
		self.assertEqual(seen["history"], [])

	def test_an_instant_answer_is_written_the_way_whatsapp_bolds(self):
		doc = _briefing().insert()
		_seen, answering = _answering(reply="**Total** 5", instant=True)
		with answering, reaching.phones() as sent:
			briefings.run(doc.name)
		self.assertEqual(sent[0][1], "*Morning sales*\n\n*Total* 5")

	def test_what_it_cost_is_written_down(self):
		doc = _briefing().insert()
		_seen, answering = _answering(credits_spent=212.5)
		with answering, reaching.phones():
			briefings.run(doc.name)
		self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "credits_spent"), 212.5)

	def test_no_question_is_paid_for_when_there_is_no_number_to_send_from(self):
		frappe.db.set_value(
			"AI Assist WhatsApp Instance", {"label": reaching.LABEL}, "status", "Disconnected"
		)
		doc = _briefing().insert()
		seen, answering = _answering()
		with answering, reaching.phones() as sent:
			outcome = briefings.run(doc.name)
		self.assertEqual((outcome, sent, seen), ("Not Sent", [], {}))
		self.assertIn("not connected", frappe.db.get_value(DOCTYPE, doc.name, "last_error"))

	def test_nor_when_the_person_has_since_left(self):
		doc = _briefing(send_to=CLERK_PHONE).insert()
		frappe.db.set_value("User", CLERK, "enabled", 0)
		seen, answering = _answering()
		with answering, reaching.phones() as sent:
			outcome = briefings.run(doc.name)
		self.assertEqual((outcome, sent, seen), ("Not Sent", [], {}))

	def test_nor_when_this_hours_messages_are_already_used_up(self):
		# Alerts can use the hour up. Asked first and sent after, the briefing
		# was charged for and then left unsent.
		hour = frappe.utils.now_datetime().strftime("%Y%m%d%H")
		key = f"ai_assist:reach:{hour}"
		frappe.cache().set_value(key, reach.PER_HOUR, expires_in_sec=600)
		self.addCleanup(frappe.cache().delete_value, key)
		doc = _briefing().insert()
		seen, answering = _answering()
		with answering, reaching.phones() as sent:
			outcome = briefings.run(doc.name)
		self.assertEqual((outcome, sent, seen), ("Not Sent", [], {}))
		self.assertIn("this hour", frappe.db.get_value(DOCTYPE, doc.name, "last_error"))

	def test_asking_whether_there_is_room_uses_none_of_it(self):
		hour = frappe.utils.now_datetime().strftime("%Y%m%d%H")
		key = f"ai_assist:reach:{hour}"
		frappe.cache().set_value(key, 3, expires_in_sec=600)
		self.addCleanup(frappe.cache().delete_value, key)
		for _asked in range(5):
			reach.room_this_hour()
		self.assertEqual(int(frappe.cache().get_value(key)), 3)

	def test_running_out_of_credits_is_said_in_words_and_nothing_is_sent(self):
		doc = _briefing().insert()
		out_of_credits = mock.patch(
			"ai_assist.ai.agent.run_agent", side_effect=brain.BrainError("You have no credits left.")
		)
		with out_of_credits, reaching.phones() as sent:
			outcome = briefings.run(doc.name)
		self.assertEqual((outcome, sent), ("Not Sent", []))
		self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "last_error"), "You have no credits left.")
		self.assertEqual(frappe.session.user, "Administrator")

	def test_a_message_whatsapp_refuses_is_recorded_with_the_answer_kept(self):
		doc = _briefing().insert()
		_seen, answering = _answering()
		with answering, reaching.phones(fail=Exception("session closed")):
			outcome = briefings.run(doc.name)
		doc.reload()
		self.assertEqual(outcome, "Not Sent")
		self.assertIn("session closed", doc.last_error)
		self.assertIn("Sales were", doc.last_answer)


class TestTheClock(reaching.Base, unittest.TestCase):
	def setUp(self):
		super().setUp()
		reaching.number()

	def _due(self, minutes_ago, **over):
		doc = _briefing(**over).insert()
		doc.db_set("next_run", now_datetime() - timedelta(minutes=minutes_ago))
		return doc

	def test_one_that_has_come_due_is_started_and_moved_on(self):
		doc = self._due(2)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			briefings.send_due()
		enqueue.assert_called_once()
		self.assertEqual(enqueue.call_args.args[0], RUN)
		self.assertEqual(enqueue.call_args.kwargs["briefing"], doc.name)
		self.assertTrue(enqueue.call_args.kwargs["enqueue_after_commit"])
		self.assertGreater(get_datetime(frappe.db.get_value(DOCTYPE, doc.name, "next_run")), now_datetime())

	def test_so_the_next_tick_does_not_start_it_again(self):
		self._due(2)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			briefings.send_due()
			briefings.send_due()
		self.assertEqual(enqueue.call_count, 1)

	def test_one_not_yet_due_and_one_switched_off_are_left_alone(self):
		_briefing().insert()
		off = self._due(2)
		off.db_set("enabled", 0)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			briefings.send_due()
		enqueue.assert_not_called()

	def test_one_that_was_due_hours_ago_is_marked_missed_not_sent_late(self):
		doc = self._due(60 * 5)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			briefings.send_due()
		enqueue.assert_not_called()
		doc.reload()
		self.assertEqual(doc.last_status, "Missed")
		self.assertGreater(get_datetime(doc.next_run), now_datetime())


class TestSendNow(reaching.Base, unittest.TestCase):
	def setUp(self):
		super().setUp()
		reaching.number()

	def test_it_queues_the_briefing_without_moving_its_schedule(self):
		doc = _briefing().insert()
		due = doc.next_run
		with mock.patch.object(frappe, "enqueue") as enqueue:
			out = briefings.send_now(doc.name)
		self.assertEqual(out, {"queued": True, "to": "Meera"})
		self.assertEqual(enqueue.call_args.kwargs["briefing"], doc.name)
		self.assertEqual(frappe.db.get_value(DOCTYPE, doc.name, "next_run"), get_datetime(due))

	def test_only_someone_who_runs_the_site_may(self):
		doc = _briefing().insert()
		frappe.set_user(CLERK)
		with mock.patch.object(frappe, "enqueue") as enqueue:
			self.assertRaises(frappe.PermissionError, briefings.send_now, doc.name)
		enqueue.assert_not_called()

	def test_it_says_so_when_there_is_no_number_linked(self):
		frappe.db.set_value("AI Assist WhatsApp Instance", {"label": reaching.LABEL}, "enabled", 0)
		doc = _briefing().insert()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			self.assertRaises(frappe.ValidationError, briefings.send_now, doc.name)
		enqueue.assert_not_called()
