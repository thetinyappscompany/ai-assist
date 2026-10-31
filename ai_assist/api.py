# ai_assist/api.py
# Whitelisted endpoints for the AI Assist chat page (served at /assist). The frontend keeps its
# legacy request/response shapes; a small fetch adapter in the page maps old REST
# paths onto these methods. Auth = the Frappe session; permissions = the Frappe user's.

import json
import re

import frappe
from frappe import _
from frappe.utils import flt, nowdate


ALL_MODES = ["basic", "pro", "max", "cowork"]


def _friendly_ai_error(e):
	from ai_assist.ai.licence import LicenceError

	# A licence failure already carries a sentence written for a person; it must
	# not be rewritten as a provider problem the operator cannot act on.
	if isinstance(e, LicenceError):
		return str(e)
	msg = str(e)
	if "tier_not_allowed" in msg or ("403" in msg and "subscription" in msg.lower()):
		return ("The configured AI model isn't available on this API key's plan. Set a "
			"free-tier model (e.g. 'mistral-small-latest') or a different provider/key in "
			"AI Assist Settings.")
	if "NameResolutionError" in msg or "Max retries exceeded" in msg or "Connection" in msg:
		return ("Couldn't reach the AI provider. Your internet/VPN connection dropped for a "
			"moment. Check the connection and try again.")
	if "429" in msg or "rate" in msg.lower():
		return "The AI provider is rate-limiting right now. Wait a moment and try again. (Tip: switch to Groq or DeepSeek in AI Assist Settings for higher limits.)"
	if "401" in msg or "invalid" in msg.lower() and "key" in msg.lower():
		return "The AI key looks invalid. Check AI Assist Settings."
	return "AI error: " + msg[:200]


def _company(value=None):
	return (
		value
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
		or ""
	)


def _user_payload():
	u = frappe.get_doc("User", frappe.session.user)
	roles = set(frappe.get_roles())
	role = "admin" if ("System Manager" in roles or "Administrator" == u.name) else "user"
	return {
		"id": u.name,
		"email": u.email or u.name,
		"full_name": u.full_name or u.first_name or u.name,
		"role": role,
		"plan": "max",
		"subscription_status": "active",
		"trial_used": True,
		"trial_days_left": None,
		"sub_ends_at": None,
		"onboarding_complete": True,
		"team_id": None,
		"permissions": ALL_MODES,
	}


@frappe.whitelist()
def boot():
	"""Session bootstrap for the app shell: user + csrf for subsequent POSTs."""
	if frappe.session.user == "Guest":
		frappe.throw("Not logged in", frappe.AuthenticationError)
	return {
		"csrf_token": frappe.sessions.get_csrf_token(),
		"user": _user_payload(),
		"connection": {"base_url": frappe.utils.get_url()},
		"company": _company(),
	}


@frappe.whitelist()
def me():
	return {"success": True, "user": _user_payload(), "connection": {"base_url": frappe.utils.get_url()}}


# ─── Basic / Pro ──────────────────────────────────────────────────────────────

@frappe.whitelist()
def basic_query(query_id, company=None):
	"""Run one quick query. What it does is decided upstream; this just asks."""
	from ai_assist.ai import brain

	out = brain.quick_run(query_id, company=_company(company))
	return {
		"success": True,
		"mode": "basic",
		"result": out.get("result") or {},
		"suggestions": out.get("suggestions") or [],
		"query_id": query_id,
		"usage": {"input_tokens": 0, "output_tokens": 0},
		"credits_used": out.get("credits_spent") or 0,
	}


@frappe.whitelist()
def basic(message, company=None):
	"""Answer from the registry with no model call at all.

	The matcher, the registry and the wording of a near-miss all live on the
	control plane now, so this hands over the sentence and returns what comes
	back.
	"""
	from ai_assist.ai import brain

	out = brain.quick_ask(message, company=_company(company))
	out.pop("ok", None)
	out["credits_used"] = out.pop("credits_spent", 0) or 0
	return {"success": True, "usage": {"input_tokens": 0, "output_tokens": 0}, **out}


@frappe.whitelist()
def basic_filtered(query_id, applied_filters=None, sort_by=None, company=None):
	if isinstance(applied_filters, str):
		applied_filters = json.loads(applied_filters or "[]")
	extra = []
	for af in applied_filters or []:
		for f in af.get("erp_filters") or []:
			extra.append(f)
	order_by = None
	if isinstance(sort_by, str) and sort_by:
		m = re.match(r"^([a-zA-Z0-9_]+)\s+(asc|desc)$", sort_by.strip())
		if m:
			order_by = f"{m.group(1)} {m.group(2)}"
	from ai_assist.ai import brain

	out = brain.quick_run(query_id, company=_company(company), extra_filters=extra,
	                      order_by=order_by)
	return {"success": True, "mode": "pro", "result": out.get("result") or {},
		"query_id": query_id, "usage": {"input_tokens": 0, "output_tokens": 0},
		"credits_used": out.get("credits_spent") or 0}


# ─── Max (read-only agent) ────────────────────────────────────────────────────

@frappe.whitelist()
def max_chat(message, conversation_history=None):
	from ai_assist.ai.agent import run_agent

	if isinstance(conversation_history, str):
		conversation_history = json.loads(conversation_history or "[]")
	try:
		out = run_agent(message, history=conversation_history or [], mode="max")
	except Exception as e:
		return {"success": False, "error": _friendly_ai_error(e)}
	return {
		"success": True,
		"answer": out["reply"],
		"conversation_history": out["history"],
		"session_id": None,
		"suggestions": [],
		"deskLinks": [],
		"usage": {"input_tokens": 0, "output_tokens": 0},
		"credits_used": out.get("credits_spent") or 0,
	}


# ─── CoWork (agent + deterministic approval gate) ────────────────────────────

SUBMIT_RE = re.compile(r"^\s*(submit|finali[sz]e|confirm|post it|yes submit)\s*!?\.?\s*$", re.I)
DISCARD_RE = re.compile(r"^\s*(discard|cancel|delete it|forget it)\s*!?\.?\s*$", re.I)


def _remember(kind, content):
	try:
		doc = frappe.get_doc(
			{"doctype": "AI Assist Memory", "user": frappe.session.user, "kind": kind,
				"content": str(content)[:500]}
		)
		doc.insert(ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		pass


def _memories():
	try:
		rows = frappe.get_all(
			"AI Assist Memory",
			filters={"user": frappe.session.user},
			fields=["kind", "content"],
			order_by="creation desc",
			limit_page_length=24,
		)
		return rows
	except Exception:
		return []


@frappe.whitelist()
def cowork_chat(message, state=None, history=None):
	from ai_assist.ai.agent import run_agent

	if isinstance(state, str):
		state = json.loads(state or "null")
	if isinstance(history, str):
		history = json.loads(history or "[]")
	msg = (message or "").strip()
	draft = (state or {}).get("draft") if (state or {}).get("phase") == "drafted" else None

	# The approval gate: submit/discard are deterministic, user-only actions.
	if draft and SUBMIT_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			doc.submit()  # permission-checked by Frappe
			_remember("creation", f"{nowdate()}: submitted {draft['doctype']} \"{draft['docname']}\"")
			link = draft.get("link") or f"/app/{draft['doctype'].replace(' ', '-').lower()}/{draft['docname']}"
			return {"success": True, "reply": f"Submitted. **{draft['docname']}** is now live.\n[View in Desk]({link})",
				"state": {"phase": "idle"}, "history": [], "link": link}
		except Exception as e:
			return {"success": True,
				"reply": f"Couldn't submit {draft['docname']}: {str(e)[:200]}\nFix it in ERPNext, or tell me what to change.",
				"state": state, "history": history or []}
	if draft and DISCARD_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			if int(doc.docstatus) == 0:
				doc.delete()
		except Exception:
			pass
		return {"success": True, "reply": f"Discarded. Draft {draft['docname']} deleted. What next?",
			"state": {"phase": "idle"}, "history": []}

	mem = _memories()
	extra = ""
	if mem:
		extra = "\n\nMEMORY (from earlier sessions, apply preferences and recall creations):\n" + "\n".join(
			f"- [{m.kind}] {m.content}" for m in mem
		)
	try:
		out = run_agent(msg, history=history or [], mode="cowork", extra_system=extra)
	except Exception as e:
		return {"success": True, "reply": _friendly_ai_error(e), "state": state or {"phase": "idle"},
			"history": history or []}

	if re.match(r"^\s*remember\b[:,]?\s+", msg, re.I):
		_remember("fact", re.sub(r"^\s*remember\b[:,]?\s+", "", msg, flags=re.I))

	new_state = {"phase": "idle"}
	if out.get("last_draft"):
		new_state = {"phase": "drafted", "draft": out["last_draft"]}
		_remember("creation", f"{nowdate()}: drafted {out['last_draft']['doctype']} \"{out['last_draft']['docname']}\"")
	return {"success": True, "reply": out["reply"], "state": new_state,
		"history": out["history"], "link": (out.get("last_draft") or {}).get("link")}


@frappe.whitelist()
def list_agents():
	"""The agents the widget may offer.

	The list is the control plane's, not this site's. There is nothing here to
	add to, which is the point: an agent's instructions decide what every
	answer looks like, and that is not a field a customer edits.
	"""
	from ai_assist.ai import brain

	reason = None
	try:
		rows = brain.agents()
	except brain.BrainError as e:
		rows, reason = [], str(e)
	except Exception:
		rows = []
	if not rows:
		# Unreachable for the moment. Offer the read-only one rather than an
		# empty picker, so the widget opens and says something useful — and say
		# why it is alone. A picker that is quietly short reads as a missing
		# feature, when what it means is that this site is not talking to us.
		rows = [{"agent_id": "analyst", "label": "Analyst",
		         "description": "Answers questions about your data and opens the right lists and reports.",
		         "allow_drafts": 0}]
		return {"success": True, "agents": rows, "degraded": True,
		        "reason": reason or _("AI Assist could not be reached, so only the read-only agent is offered.")}
	return {"success": True, "agents": rows}


def _agent_allows_drafts(agent_id):
	"""Whether the chosen agent drafts, as the control plane sees it.

	Only used to decide whether "submit" and "discard" mean anything in this
	thread. What the agent may actually do is settled upstream.
	"""
	for a in list_agents()["agents"]:
		if a.get("agent_id") == agent_id:
			return bool(a.get("allow_drafts"))
	return False


@frappe.whitelist()
def desk_chat(message, history=None, agent="analyst", state=None):
	"""The Desk widget's endpoint. Which agent is asking travels up; what that
	agent may do is decided upstream."""
	from ai_assist.ai.agent import run_agent

	if isinstance(history, str):
		history = json.loads(history or "[]")
	if isinstance(state, str):
		state = json.loads(state or "null")
	msg = (message or "").strip()
	from ai_assist.ai import licence, telemetry

	# Checked here as well as at the provider, so an unlicensed site gets one
	# clear sentence instead of a working instant answer followed by a failure
	# the moment a question needs a model.
	lic = licence.check()
	if not lic.get("ok"):
		return {"success": True, "reply": lic.get("message") or licence.NO_KEY_MESSAGE,
			"state": state or {"phase": "idle"}, "history": history or []}

	# One Desk question can cost several model roundtrips; a shared correlation id
	# is what lets the log add them up per turn instead of per call.
	telemetry.set_context(channel="Desk", user=frappe.session.user, agent=agent)
	can_draft = _agent_allows_drafts(agent)
	draft = (state or {}).get("draft") if (state or {}).get("phase") == "drafted" else None

	if can_draft and draft and SUBMIT_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			doc.submit()
			_remember("creation", f"{nowdate()}: submitted {draft['doctype']} \"{draft['docname']}\"")
			link = draft.get("link") or f"/app/{draft['doctype'].replace(' ', '-').lower()}/{draft['docname']}"
			return {"success": True, "reply": f"Submitted. **{draft['docname']}** is now live.",
				"state": {"phase": "idle"}, "history": [],
				"actions": [{"type": "form", "doctype": draft["doctype"], "name": draft["docname"]}]}
		except Exception as e:
			return {"success": True, "reply": f"Couldn't submit {draft['docname']}: {str(e)[:200]}",
				"state": state, "history": history or []}
	if can_draft and draft and DISCARD_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			if int(doc.docstatus) == 0:
				doc.delete()
		except Exception:
			pass
		return {"success": True, "reply": f"Discarded. Draft {draft['docname']} deleted.",
			"state": {"phase": "idle"}, "history": []}

	mem = _memories()
	extra = ""
	if mem and can_draft:
		extra = "\n\nMEMORY (from earlier sessions):\n" + "\n".join(f"- [{m.kind}] {m.content}" for m in mem)
	try:
		# The registry answers a fresh question for free upstream, before any
		# model is called. Never mid-thread or on a pending draft, where it
		# would hijack the conversation.
		out = run_agent(msg, history=history or [], extra_system=extra,
			allow_instant=not history and not draft)
	except Exception as e:
		return {"success": True, "reply": _friendly_ai_error(e),
			"state": state or {"phase": "idle"}, "history": history or []}

	new_state = {"phase": "idle"}
	if out.get("last_draft"):
		new_state = {"phase": "drafted", "draft": out["last_draft"]}
		_remember("creation", f"{nowdate()}: drafted {out['last_draft']['doctype']} \"{out['last_draft']['docname']}\"")
	# The Desk auto-opens created documents — strip redundant "View in Desk" links.
	reply = out["reply"]
	if out.get("actions"):
		reply = re.sub(r"\[View in Desk\]\([^)]*\)", "", reply)
		reply = re.sub(r"(?im)^[\s>*-]*view in desk[\s.!]*$", "", reply).strip()
	# An instant answer carries the rows it was read from; the widget shows the
	# first few under the reply.
	return {"success": True, "reply": reply, "state": new_state,
		"history": out["history"], "actions": out.get("actions") or [],
		"draft": out.get("last_draft"), "result": out.get("result")}


COWORK_TASKS = [
	{"id": "cw_stock_transfer", "label": "Stock Transfer", "department": "inventory", "doctype": "Stock Entry"},
	{"id": "cw_new_item", "label": "New Item", "department": "inventory", "doctype": "Item"},
	{"id": "cw_stock_check", "label": "Quick Stock Check", "department": "inventory", "doctype": "Bin"},
	{"id": "cw_payment_entry", "label": "Payment Entry", "department": "accounts", "doctype": "Payment Entry"},
	{"id": "cw_sales_invoice", "label": "Sales Invoice", "department": "accounts", "doctype": "Sales Invoice"},
	{"id": "cw_purchase_invoice", "label": "Purchase Invoice", "department": "accounts", "doctype": "Purchase Invoice"},
	{"id": "cw_purchase_receipt", "label": "Purchase Receipt", "department": "purchase", "doctype": "Purchase Receipt"},
	{"id": "cw_new_supplier", "label": "New Supplier", "department": "purchase", "doctype": "Supplier"},
	{"id": "cw_material_request", "label": "Material Request", "department": "purchase", "doctype": "Material Request"},
	{"id": "cw_quick_quotation", "label": "Quick Quotation", "department": "sales", "doctype": "Quotation"},
	{"id": "cw_new_customer", "label": "New Customer", "department": "sales", "doctype": "Customer"},
	{"id": "cw_new_lead", "label": "New Lead", "department": "sales", "doctype": "Lead"},
	{"id": "cw_leave_request", "label": "Leave Request", "department": "hr", "doctype": "Leave Application"},
	{"id": "cw_expense_claim", "label": "Expense Claim", "department": "hr", "doctype": "Expense Claim"},
]


@frappe.whitelist()
def cowork_tasks():
	return {"success": True, "tasks": [{**t, "icon": "", "description": t["doctype"], "fields": []} for t in COWORK_TASKS]}


@frappe.whitelist()
def cowork_search(doctype, text=""):
	from frappe.desk.search import search_link

	res = search_link(doctype, text or "", page_length=10)
	return {"success": True, "results": [{"name": r.get("value"), "description": r.get("description", "")} for r in res]}


@frappe.whitelist()
def vision_extract(image):
	"""Read an uploaded bill. The PDF is rendered here; the reading happens upstream."""
	from ai_assist.ai import vision

	extracted, message = vision.read(image)
	return {"success": True, "extracted": extracted, "message": message}


# ─── Dashboard ────────────────────────────────────────────────────────────────

@frappe.whitelist()
def today_summary_api(company=None):
	from ai_assist.ai import brain

	return {"success": True, "data": brain.dashboard(company=_company(company)).get("today") or {}}


@frappe.whitelist()
def dashboard_trends(company=None, days=30):
	from ai_assist.ai import brain

	out = brain.dashboard(company=_company(company), days=int(days or 30))
	return {"success": True, "data": out.get("trends") or {}}


# ─── Settings ─────────────────────────────────────────────────────────────────

@frappe.whitelist()
def set_provider(llm_provider=None, llm_key=None):
	"""Kept so the older screen does not break, but it no longer stores a key.

	This site does not call a model any more, so a key pasted here would be
	stored, never used, and quietly believed in. Saying so is better than
	accepting it.
	"""
	if "System Manager" not in frappe.get_roles():
		frappe.throw("Only a System Manager can change the AI provider.", frappe.PermissionError)
	return {
		"success": True,
		"managed": True,
		"message": _(
			"AI Assist chooses the model for this site, so there is no key to set here."
		),
	}


@frappe.whitelist()
def feedback(**kwargs):
	return {"success": True}
