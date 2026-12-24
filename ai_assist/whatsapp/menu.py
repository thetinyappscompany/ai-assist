# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""MENU on WhatsApp: the things a person asks often, each answered by a number.

Typing a question on a phone is the slow part of asking it. Somebody who sends
"menu" is sent a short numbered list: their own shortcuts, the company's, and a
few questions everybody asks. They reply with the number.

The list itself is made here and costs nothing: no question has been asked
yet. Picking from it is the same as having typed it, and is answered, counted
and charged in exactly the same way.

A bare number only means a choice while the list is the last thing this number
was sent. Said after anything else, "2" is an answer to whatever was asked.
"""

import hashlib
import re

import frappe
from frappe import _

# What asks for the list. The whole message, not a word in it: "help me raise
# an invoice" is a request, not a request for a list.
ASKS = frozenset(
	{
		"menu",
		"/menu",
		"help",
		"/help",
		"shortcuts",
		"shortcut",
		"options",
		"?",
		"मेनू",
		"मदद",
		"મેનુ",
		"મદદ",
	}
)

# One digit to reply with, so nine at most.
MAX_ITEMS = 9
# How long a list stays answerable.
MENU_SECONDS = 15 * 60

_NUMBER = re.compile(r"\s*(\d)\s*[.)]?\s*")


def ready_made():
	"""Questions everybody asks, worded to be answered at once and for the least."""
	return [
		_("Today's activity"),
		_("Business overview"),
		_("Outstanding receivables"),
		_("Low stock items"),
	]


def asked_for(text):
	return " ".join(str(text or "").lower().split()).strip(" !.") in ASKS


def _key(contact):
	return f"ai_assist:wa:menu:{contact}"


def _mark(text):
	return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def build(as_user, may_create):
	"""(the message to send, what each number stands for) for this person."""
	from ai_assist import shortcuts

	items, seen = [], set()

	def offer(label, prompt):
		said = " ".join(str(prompt or "").lower().split())
		if said and said not in seen and len(items) < MAX_ITEMS:
			seen.add(said)
			items.append({"label": str(label or prompt)[:60], "prompt": str(prompt)})

	for row in shortcuts.saved(as_user):
		# A blank cannot be filled in by a number, there are no files here,
		# and a number that may not create is not offered things to create.
		if row["blanks"] or row["used_in"] == "With a file":
			continue
		if row["used_in"] == "CoWork" and not may_create:
			continue
		offer(row["label"], row["prompt"])
	for question in ready_made():
		offer(question, question)

	lines = [_("*What would you like?*"), _("Reply with a number."), ""]
	lines += [f"{n}. {item['label']}" for n, item in enumerate(items, 1)]
	lines += ["", _("Or type or speak any question. Save your own shortcuts in AI Assist in ERPNext.")]
	return "\n".join(lines), items


def remember(msg, text, items):
	"""Keep what each number stands for, for as long as this list is what they are answering."""
	try:
		frappe.cache().set_value(
			_key(msg.contact), {"said": _mark(text), "items": items}, expires_in_sec=MENU_SECONDS
		)
	except Exception:
		pass


def _last_thing_said(msg):
	rows = frappe.get_all(
		"AI Assist WhatsApp Message",
		filters={"chat": msg.chat, "direction": "Outgoing"},
		fields=["body"],
		order_by="creation desc",
		limit=1,
	)
	return (rows[0].body or "") if rows else ""


def chosen(msg, text):
	"""What a bare number stands for, or None when it is not a choice from the list.

	Whatever they said, the list is forgotten: it was there to be answered
	once, by the very next message.
	"""
	try:
		cache = frappe.cache()
		held = cache.get_value(_key(msg.contact), use_local_cache=False)
		if not held:
			return None
		cache.delete_value(_key(msg.contact))
		found = _NUMBER.fullmatch(str(text or ""))
		if not found or not isinstance(held, dict):
			return None
		items = held.get("items") or []
		n = int(found.group(1))
		if not (1 <= n <= len(items)):
			return None
		# Something else has been sent to them since: an alert, a briefing,
		# another answer. The number is then a reply to that.
		if _mark(_last_thing_said(msg)) != held.get("said"):
			return None
		item = items[n - 1]
		if not isinstance(item, dict) or not str(item.get("prompt") or "").strip():
			return None
		return {"label": str(item.get("label") or ""), "prompt": str(item["prompt"]), "number": n}
	except Exception:
		return None
