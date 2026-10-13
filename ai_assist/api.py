# ai_assist/api.py
# Whitelisted endpoints for the ERPERA UI (served at /erpera). The frontend keeps its
# legacy request/response shapes; a small fetch adapter in the page maps old REST
# paths onto these methods. Auth = the Frappe session; permissions = the Frappe user's.

import json
import re

import frappe
from frappe.utils import flt, nowdate

from ai_assist.engine import quick_queries as qq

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
	result = qq.execute(query_id, _company(company))
	follow = result.get("followUps") or []
	return {
		"success": True,
		"mode": "basic",
		"result": result,
		"suggestions": qq.suggestion_meta(follow),
		"query_id": query_id,
		"usage": {"input_tokens": 0, "output_tokens": 0},
	}


@frappe.whitelist()
def basic(message, company=None):
	"""Answer from the registry with no model call at all.

	Three outcomes, and the middle one matters: a confident match runs the
	query, a near-miss offers the two or three intents it was choosing between
	rather than guessing, and a genuine miss says so and suggests.
	"""
	from ai_assist.engine import nlu

	m = nlu.match(message or "")
	if m["confident"]:
		res = basic_query(m["id"], company)
		if isinstance(res, dict):
			res["matched"] = {"id": m["id"], "score": m["score"]}
		return res

	def _label(qid):
		q = qq.QUERIES.get(qid)
		return q["label"] if q else qid

	near = [q for q in ([m["id"]] + m["alternatives"]) if q][:3]
	if near and m["score"] >= nlu.MIN_SCORE * 0.6:
		return {
			"success": True,
			"mode": "basic",
			"answer": "Did you mean " + " or ".join(_label(q) for q in near) + "?",
			"suggestions": qq.suggestion_meta(near),
			"usage": {"input_tokens": 0, "output_tokens": 0},
		}

	options = ", ".join(sorted({q["label"] for q in list(qq.QUERIES.values())[:12]}))
	return {
		"success": True,
		"mode": "basic",
		"answer": "I couldn't match that to a quick query. Try one from the left panel, for example: " + options + ".",
		"usage": {"input_tokens": 0, "output_tokens": 0},
	}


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
	result = qq.execute(query_id, _company(company), extra_filters=extra, order_by=order_by)
	return {"success": True, "mode": "pro", "result": result, "query_id": query_id,
		"usage": {"input_tokens": 0, "output_tokens": 0}}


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
	"""Enabled agents for the widget picker."""
	rows = frappe.get_all(
		"AI Assist Agent",
		filters={"enabled": 1},
		fields=["agent_id", "label", "description", "allow_drafts"],
		order_by="sort_order asc, label asc",
	)
	if not rows:
		from ai_assist.install import seed_agents

		seed_agents()
		rows = frappe.get_all(
			"AI Assist Agent", filters={"enabled": 1},
			fields=["agent_id", "label", "description", "allow_drafts"],
			order_by="sort_order asc, label asc",
		)
	return {"success": True, "agents": rows}


def _agent_config(agent_id):
	try:
		a = frappe.get_cached_doc("AI Assist Agent", agent_id)
		if not a.enabled:
			return None
		return {"label": a.label, "instructions": a.instructions or "",
			"allow_reads": int(a.allow_reads), "allow_navigation": int(a.allow_navigation),
			"allow_drafts": int(a.allow_drafts),
			"write_doctypes": [x.strip() for x in (a.get("write_doctypes") or "").split(",") if x.strip()]}
	except Exception:
		return None


def _instant_answer(msg):
	"""Answer from the deterministic registry, or None to let the agent run."""
	from ai_assist.engine import nlu

	m = nlu.match(msg)
	if not m["confident"] or nlu.needs_agent(msg, m["id"]) or nlu.is_write_request(msg):
		return None
	q = qq.QUERIES.get(m["id"]) or {}
	try:
		res = qq.execute(m["id"], _company())
	except Exception:
		return None  # never let the fast path break a question the agent could answer

	# A qualified question that produced nothing almost always means the match
	# was topically wrong — "which 2 customers owe us the most" landing on Top
	# Customers (by sales) returns "0 groups, ₹0.00", which reads as an answer
	# and is not one. Plain questions keep their legitimate empty results.
	if not res.get("rows") and not res.get("total_count") and nlu.is_qualified(msg):
		return None

	reply = f"**{res.get('title') or q.get('label') or ''}**: {res.get('summary') or ''}".strip(" :")
	actions = []
	if q.get("doctype"):
		filters = {}
		for f in q.get("filters") or []:
			if isinstance(f, (list, tuple)) and len(f) == 3:
				filters[f[0]] = [f[1], f[2]] if f[1] != "=" else f[2]
		actions.append({"type": "list", "doctype": q["doctype"], "filters": filters})
	return {
		"success": True,
		"reply": reply or "Here you go.",
		"state": {"phase": "idle"},
		"history": [],
		"actions": actions,
		"instant": True,
	}


@frappe.whitelist()
def desk_chat(message, history=None, agent="analyst", state=None):
	"""The Desk widget's endpoint. Agent behavior is data-driven (AI Assist Agent)."""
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
	config = _agent_config(agent) or _agent_config("analyst") or {
		"label": "Analyst", "instructions": "", "allow_reads": 1, "allow_navigation": 1, "allow_drafts": 0}
	can_draft = bool(config.get("allow_drafts"))
	draft = (state or {}).get("draft") if (state or {}).get("phase") == "drafted" else None

	# Instant path: if the registry already answers this, do not call a model.
	# It is free, it is sub-second, it cannot hallucinate a number, and it keeps
	# working when the provider is rate-limited or unreachable — which is when
	# a user most needs a straight answer. Only on a fresh question, so it can
	# never hijack a conversation that is mid-thread or awaiting a draft.
	if not history and not draft and msg:
		instant = _instant_answer(msg)
		if instant:
			return instant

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
		out = run_agent(msg, history=history or [], extra_system=extra, config=config)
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
	return {"success": True, "reply": reply, "state": new_state,
		"history": out["history"], "actions": out.get("actions") or [],
		"draft": out.get("last_draft")}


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
	from ai_assist.ai import vision

	extracted = vision.extract(image)
	return {"success": True, "extracted": extracted, "message": vision.to_message(extracted)}


# ─── Dashboard ────────────────────────────────────────────────────────────────

@frappe.whitelist()
def today_summary_api(company=None):
	from ai_assist.engine.dashboard import today_summary

	return {"success": True, "data": today_summary(_company(company))}


@frappe.whitelist()
def dashboard_trends(company=None, days=30):
	from ai_assist.engine.dashboard import get_dashboard_trends

	return {"success": True, "data": get_dashboard_trends(_company(company), int(days or 30))}


# ─── Settings ─────────────────────────────────────────────────────────────────

@frappe.whitelist()
def set_provider(llm_provider=None, llm_key=None):
	if "System Manager" not in frappe.get_roles():
		frappe.throw("Only a System Manager can change the AI provider.", frappe.PermissionError)
	s = frappe.get_doc("AI Assist Settings")
	if llm_provider:
		s.provider = llm_provider
	if llm_key:
		s.api_key = llm_key
	s.save(ignore_permissions=True)
	frappe.db.commit()
	return {"success": True}


@frappe.whitelist()
def feedback(**kwargs):
	return {"success": True}
