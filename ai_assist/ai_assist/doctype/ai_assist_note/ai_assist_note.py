# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""What the assistant should know about this company, written by its own people.

Every business has facts that are in nobody's ledger: the year runs April to
March, "the Pune unit" means one warehouse in particular, a dealer price is
always the Wholesale list. A person who has worked here a month knows them. The
assistant does not, and gets asked the same clarifying question for ever.

A note is one such fact. The ones switched on travel with every question, from
the app and from WhatsApp, for everybody.

A note is background and nothing more. It cannot widen what anyone sees: each
answer is still read from the books with the asker's own permissions, and a
note saying otherwise changes nothing about what this site will hand over.
"""

import frappe
from frappe import _
from frappe.model.document import Document

DOCTYPE = "AI Assist Note"

# One note is a sentence or two, not a manual.
MAX_NOTE = 400
# How many travel with a question, newest first, and how much room they take.
MAX_NOTES = 25
MAX_TOTAL = 2500

_CACHE = "ai_assist:business_notes"


class AIAssistNote(Document):
	def validate(self):
		from ai_assist import reach

		reach.only_a_person_may_change_this(_("Business notes"))
		self.note = " ".join((self.note or "").split())
		if not self.note:
			frappe.throw(_("Write the note first."))
		if len(self.note) > MAX_NOTE:
			frappe.throw(
				_("Keep a note to {0} characters. Split a longer one into two notes.").format(MAX_NOTE)
			)

	def on_update(self):
		frappe.cache().delete_value(_CACHE)

	def on_trash(self):
		from ai_assist import reach

		reach.only_a_person_may_change_this(_("Business notes"))
		frappe.cache().delete_value(_CACHE)


def in_use():
	"""The notes switched on, newest first, within what a question can carry."""
	cache = frappe.cache()
	notes = cache.get_value(_CACHE)
	if notes is None:
		notes, room = [], MAX_TOTAL
		for note in frappe.get_all(
			DOCTYPE,
			filters={"enabled": 1},
			pluck="note",
			order_by="modified desc",
			limit=MAX_NOTES,
		):
			note = (note or "").strip()[:MAX_NOTE]
			if not note or len(note) > room:
				continue
			notes.append(note)
			room -= len(note)
		cache.set_value(_CACHE, notes, expires_in_sec=3600)
	return notes


def as_context():
	"""The notes as they travel with a question, or an empty string."""
	try:
		notes = in_use()
	except Exception:
		return ""
	if not notes:
		return ""
	return "\n\nBUSINESS NOTES (kept by this company's administrators):\n" + "\n".join(
		f"- {note}" for note in notes
	)
