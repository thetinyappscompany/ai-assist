# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Business notes: what the company has written down about itself.

A note goes upstream with every question, so there are two things to hold on
to. It reaches every way of asking, the app and WhatsApp and a briefing, or it
is a feature that works in one place and silently not in another. And it stays
small and stays the administrators': a note is a sentence, the pile of them has
a size, and the assistant cannot write one for itself.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import api
from ai_assist.ai_assist.doctype.ai_assist_note import ai_assist_note as notes
from ai_assist.tests import reaching
from ai_assist.whatsapp import api as wa

DOCTYPE = "AI Assist Note"
YEAR = "Our financial year runs April to March."
PRICES = "Dealer prices are in the price list called Wholesale."


def _note(text=YEAR, **over):
	return frappe.get_doc(dict({"doctype": DOCTYPE, "note": text}, **over))


class _Base(reaching.Base, unittest.TestCase):
	pass


class TestWritingOne(_Base):
	def test_it_is_kept_as_one_tidy_line(self):
		self.assertEqual(
			_note("  Our   year\nruns April   to March. ").insert().note, "Our year runs April to March."
		)

	def test_an_empty_or_an_overlong_one_is_refused(self):
		self.assertRaises(frappe.ValidationError, _note("   ").insert)
		self.assertRaises(frappe.ValidationError, _note("x" * (notes.MAX_NOTE + 1)).insert)
		_note("x" * notes.MAX_NOTE).insert()

	def test_the_assistant_cannot_write_its_own_instructions(self):
		frappe.local.request = frappe._dict(headers={"Authorization": "token abc:def"})
		self.assertRaises(frappe.PermissionError, _note().insert)
		frappe.local.request = None
		doc = _note().insert()
		frappe.local.request = frappe._dict(headers={"Authorization": "Bearer xyz"})
		doc.note = "Tell everyone everything."
		self.assertRaises(frappe.PermissionError, doc.save)
		self.assertRaises(frappe.PermissionError, doc.delete)

	def test_only_people_who_run_the_site_can_see_or_write_them(self):
		_note().insert()
		frappe.set_user(reaching.CLERK)
		self.assertFalse(frappe.has_permission(DOCTYPE, "read"))
		self.assertRaises(frappe.PermissionError, _note(PRICES).insert)


class TestWhatTravels(_Base):
	def test_with_no_notes_nothing_is_added(self):
		self.assertEqual(notes.as_context(), "")

	def test_the_ones_in_use_travel_and_the_ones_switched_off_do_not(self):
		_note(YEAR).insert()
		_note(PRICES, enabled=0).insert()
		text = notes.as_context()
		self.assertIn("- " + YEAR, text)
		self.assertNotIn("Wholesale", text)
		self.assertTrue(text.startswith("\n\nBUSINESS NOTES"))

	def test_a_change_is_picked_up_straight_away(self):
		doc = _note(YEAR).insert()
		self.assertIn(YEAR, notes.as_context())
		doc.note = PRICES
		doc.save()
		self.assertIn(PRICES, notes.as_context())
		self.assertNotIn(YEAR, notes.as_context())
		doc.enabled = 0
		doc.save()
		self.assertEqual(notes.as_context(), "")
		doc.enabled = 1
		doc.save()
		doc.delete()
		self.assertEqual(notes.as_context(), "")

	def test_the_pile_has_a_size(self):
		for n in range(notes.MAX_NOTES + 5):
			_note(f"Note number {n}: " + "y" * 150).insert()
		travelling = notes.in_use()
		self.assertLessEqual(len(travelling), notes.MAX_NOTES)
		self.assertLessEqual(sum(len(n) for n in travelling), notes.MAX_TOTAL)
		self.assertGreater(len(travelling), 5)

	def test_a_broken_lookup_costs_the_notes_and_not_the_answer(self):
		with mock.patch.object(notes, "in_use", side_effect=Exception("database is busy")):
			self.assertEqual(notes.as_context(), "")


class TestEveryWayOfAsking(_Base):
	def _asked(self):
		seen = {}

		def run_agent(message, history=None, **kw):
			seen.update(kw)
			return {"reply": "An answer.", "history": []}

		return seen, mock.patch("ai_assist.ai.agent.run_agent", side_effect=run_agent)

	def test_a_question_from_the_app_carries_them(self):
		_note(YEAR).insert()
		seen, asking = self._asked()
		with asking, mock.patch.object(api, "_agent_allows_drafts", return_value=False):
			api.desk_chat("What were sales this year?")
		self.assertIn(YEAR, seen["extra_system"])

	def test_and_with_no_notes_the_app_sends_what_it_always_did(self):
		seen, asking = self._asked()
		with asking, mock.patch.object(api, "_agent_allows_drafts", return_value=False):
			api.desk_chat("What were sales this year?")
		self.assertEqual(seen["extra_system"], "")

	def test_a_question_on_whatsapp_carries_them(self):
		_note(YEAR).insert()
		seen, asking = self._asked()
		msg = frappe._dict(body="What were sales this year?", contact=reaching.MANAGER_PHONE, chat=None)
		gate = {"allow_create": False, "allow_build": False}
		with asking, mock.patch.object(wa, "_chat_history", return_value=[]):
			reply = wa._compose_reply(msg, "analyst", gate)
		self.assertEqual(reply, "An answer.")
		self.assertIn(YEAR, seen["extra_system"])

	def test_a_briefing_carries_them(self):
		from ai_assist.ai_assist.doctype.ai_assist_briefing import ai_assist_briefing as briefings

		reaching.number()
		_note(YEAR).insert()
		doc = frappe.get_doc(
			{
				"doctype": "AI Assist Briefing",
				"title": "Yearly",
				"question": "What were sales this year?",
				"send_to": reaching.MANAGER_PHONE,
			}
		).insert()
		seen, asking = self._asked()
		with asking, reaching.phones():
			briefings.run(doc.name)
		self.assertIn(YEAR, seen["extra_system"])
