# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Endpoints for the Copilot page.

The Desk widget keeps its thread in the browser and loses it on reload. This
page keeps threads in AI Conversation instead, so a question asked on Monday is
still there on Friday and on another machine.

Every call here is scoped to frappe.session.user. The doctype's only permission
rule is `if_owner`, so the database enforces that too; the filters below are the
belt, the permission rule is the braces.
"""

import json

import frappe
from frappe.utils.user import is_website_user
from frappe import _
from frappe.utils import get_datetime, now_datetime

LIST_LIMIT = 80


def _desk_only():
	"""Copilot is a Desk page, so a Website User has no business here.

	Everything below is scoped to frappe.session.user, which keeps threads
	private but does not say who may have one. A portal customer is a logged-in
	user: without this they could call send() straight and spend the site's AI
	credits on a page they cannot even open. The doctype's permission row says
	role "All" because every Desk user needs their own thread, and "All"
	reaches website users too; this is where that is narrowed.
	"""
	if is_website_user():
		raise frappe.PermissionError(_("Copilot is available in the Desk."))


def _mine(name):
	"""Load a conversation, refusing anyone else's by name."""
	doc = frappe.get_doc("AI Conversation", name)
	if doc.user != frappe.session.user and frappe.session.user != "Administrator":
		raise frappe.PermissionError(_("That conversation belongs to someone else."))
	return doc


def _loads(raw, fallback):
	try:
		return json.loads(raw) if raw else fallback
	except (ValueError, TypeError):
		return fallback


def _row(doc_or_dict):
	d = doc_or_dict
	return {
		"name": d.get("name"),
		"title": d.get("title") or _("New chat"),
		"agent": d.get("agent") or "analyst",
		"last_message_on": str(d.get("last_message_on") or d.get("modified") or ""),
		"message_count": d.get("message_count") or 0,
	}


@frappe.whitelist()
def conversations(limit=LIST_LIMIT):
	"""The sidebar list, newest first. Grouping by day is the page's job."""
	_desk_only()
	rows = frappe.get_all(
		"AI Conversation",
		filters={"user": frappe.session.user},
		fields=["name", "title", "agent", "last_message_on", "message_count", "modified"],
		order_by="last_message_on desc, modified desc",
		limit=int(limit or LIST_LIMIT),
	)
	return {"success": True, "conversations": [_row(r) for r in rows]}


@frappe.whitelist()
def conversation(name):
	"""One thread, as people read it. The model transcript is not sent down."""
	_desk_only()
	doc = _mine(name)
	return {
		"success": True,
		"conversation": _row(doc.as_dict()),
		"state": _loads(doc.state, None),
		"messages": [
			{
				"role": m.role,
				"content": m.content or "",
				"agent": m.agent,
				"sent_on": str(m.sent_on or ""),
				"actions": _loads(m.actions_json, []),
			}
			for m in (doc.messages or [])
		],
	}


@frappe.whitelist()
def start(agent="analyst"):
	"""An empty thread. Created up front so the first reply has somewhere to land."""
	_desk_only()
	doc = frappe.get_doc({
		"doctype": "AI Conversation",
		"title": _("New chat"),
		"user": frappe.session.user,
		"agent": agent or "analyst",
		"last_message_on": now_datetime(),
	}).insert()
	return {"success": True, "conversation": _row(doc.as_dict())}


@frappe.whitelist()
def send(message, conversation=None, agent="analyst"):
	"""One turn: ask the agent, then write both halves down.

	The agent is called first and the thread saved after. If the model fails,
	nothing is persisted and the page can offer the question again rather than
	leaving a user message hanging with no answer under it.
	"""
	_desk_only()
	from ai_assist import api

	msg = (message or "").strip()
	if not msg:
		frappe.throw(_("Ask something first."))

	# Nothing is written until the agent has answered. The page tells a user
	# that a failed question was not saved and can be sent again; that sentence
	# is only true while the call happens first, so this order is load-bearing
	# and not merely tidy.
	doc = _mine(conversation) if conversation else None
	agent_id = agent or (doc.agent if doc else None) or "analyst"

	out = api.desk_chat(
		message=msg,
		history=_loads(doc.history, []) if doc else [],
		agent=agent_id,
		state=_loads(doc.state, None) if doc else None,
	)

	if doc is None:
		doc = frappe.get_doc({
			"doctype": "AI Conversation",
			"title": _("New chat"),
			"user": frappe.session.user,
			"agent": agent_id,
		}).insert()
	doc.agent = agent_id

	doc.append_turn("user", msg, agent=doc.agent)
	doc.append_turn("assistant", out.get("reply") or "", agent=doc.agent,
	                actions=out.get("actions") or None)
	doc.history = frappe.as_json(out.get("history") or [])
	doc.state = frappe.as_json(out.get("state") or {"phase": "idle"})
	doc.retitle_from_first_question()
	doc.save()

	return {
		"success": True,
		"conversation": _row(doc.as_dict()),
		"reply": out.get("reply") or "",
		"actions": out.get("actions") or [],
		"state": out.get("state") or {"phase": "idle"},
	}


@frappe.whitelist()
def rename(conversation, title):
	_desk_only()
	doc = _mine(conversation)
	doc.title = (title or "").strip()[:220] or _("New chat")
	doc.save()
	return {"success": True, "conversation": _row(doc.as_dict())}


@frappe.whitelist()
def remove(conversation):
	_desk_only()
	doc = _mine(conversation)
	doc.delete()
	return {"success": True}


@frappe.whitelist()
def clear_all():
	"""Delete every thread of the calling user. Used by the page, never bulk."""
	_desk_only()
	names = frappe.get_all("AI Conversation", filters={"user": frappe.session.user}, pluck="name")
	for n in names:
		frappe.delete_doc("AI Conversation", n, ignore_permissions=False)
	return {"success": True, "deleted": len(names)}


@frappe.whitelist()
def shortcuts():
	"""The opening suggestions.

	Only offered on an empty thread, and only questions this app can actually
	answer, so the first click does not teach the user that Copilot guesses.
	"""
	_desk_only()
	return {"success": True, "shortcuts": [
		{"icon": "💰", "label": _("Who owes me money"), "prompt": _("Which customers have outstanding invoices, and how much?")},
		{"icon": "📈", "label": _("This month's sales"), "prompt": _("What did we sell this month compared with last month?")},
		{"icon": "📦", "label": _("Low stock"), "prompt": _("Which items are below their reorder level?")},
		{"icon": "🧾", "label": _("Unpaid bills"), "prompt": _("Which supplier invoices are still outstanding?")},
	]}
