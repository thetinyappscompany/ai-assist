# ai_assist/api.py
# Whitelisted endpoints for the AI Assist page (/assist) and the Desk widget.
# Auth = the Frappe session; permissions = the Frappe user's.

import json
import re

import frappe
from frappe import _
from frappe.utils import cint, nowdate


def _friendly_ai_error(e):
	"""The sentence to show for a turn that failed.

	Anything raised by the licence check or by the control plane already carries
	a sentence written for a person, so it is passed on as it is. Everything
	else happened on this site, and a traceback is not an answer.
	"""
	from ai_assist.ai.brain import BrainError
	from ai_assist.ai.licence import LicenceError

	if isinstance(e, (LicenceError, BrainError)):
		return str(e)
	frappe.log_error(title="AI Assist turn failed")
	return _("AI Assist could not answer just now. Please try again.")


def _company(value=None):
	return (
		value
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
		or ""
	)


# ─── The /assist page ─────────────────────────────────────────────────────────

# The side panel's departments, in the order they are listed. A department shows
# when AI Assist Settings has its `quick_<id>` box ticked and the person can read
# its doctype; a sales user has no use for a list of salary queries.
DEPARTMENTS = [
	{"id": "dashboard", "label": "Dashboard", "doctype": None},
	{"id": "accounts", "label": "Accounts & Finance", "doctype": "GL Entry"},
	{"id": "sales", "label": "Sales", "doctype": "Sales Order"},
	{"id": "purchase", "label": "Purchase", "doctype": "Purchase Order"},
	{"id": "inventory", "label": "Inventory", "doctype": "Bin"},
	{"id": "hr", "label": "HR & People", "doctype": "Employee"},
	{"id": "manufacturing", "label": "Manufacturing", "doctype": "Work Order"},
	{"id": "projects", "label": "Projects", "doctype": "Project"},
]

# CoWork's quick entries. The prompt is typed into the box for the person to
# finish; the Operator asks for anything it still needs.
COWORK_TASKS = [
	{
		"id": "cw_payment_entry",
		"label": "Payment Entry",
		"department": "accounts",
		"doctype": "Payment Entry",
		"prompt": "Record a payment received from ",
	},
	{
		"id": "cw_sales_invoice",
		"label": "Sales Invoice",
		"department": "accounts",
		"doctype": "Sales Invoice",
		"prompt": "Create a sales invoice for ",
	},
	{
		"id": "cw_purchase_invoice",
		"label": "Purchase Invoice",
		"department": "accounts",
		"doctype": "Purchase Invoice",
		"prompt": "Create a purchase invoice from ",
	},
	{
		"id": "cw_quick_quotation",
		"label": "Quotation",
		"department": "sales",
		"doctype": "Quotation",
		"prompt": "Make a quotation for ",
	},
	{
		"id": "cw_new_customer",
		"label": "New Customer",
		"department": "sales",
		"doctype": "Customer",
		"prompt": "Add a new customer called ",
	},
	{
		"id": "cw_new_lead",
		"label": "New Lead",
		"department": "sales",
		"doctype": "Lead",
		"prompt": "Add a new lead: ",
	},
	{
		"id": "cw_purchase_receipt",
		"label": "Purchase Receipt",
		"department": "purchase",
		"doctype": "Purchase Receipt",
		"prompt": "Create a purchase receipt from ",
	},
	{
		"id": "cw_new_supplier",
		"label": "New Supplier",
		"department": "purchase",
		"doctype": "Supplier",
		"prompt": "Add a new supplier called ",
	},
	{
		"id": "cw_material_request",
		"label": "Material Request",
		"department": "purchase",
		"doctype": "Material Request",
		"prompt": "Raise a material request for ",
	},
	{
		"id": "cw_stock_transfer",
		"label": "Stock Transfer",
		"department": "inventory",
		"doctype": "Stock Entry",
		"prompt": "Transfer ",
	},
	{
		"id": "cw_new_item",
		"label": "New Item",
		"department": "inventory",
		"doctype": "Item",
		"prompt": "Create an item called ",
	},
	{
		"id": "cw_stock_check",
		"label": "Stock Check",
		"department": "inventory",
		"doctype": "Bin",
		"ptype": "read",
		"prompt": "How much stock do we have of ",
	},
	{
		"id": "cw_leave_request",
		"label": "Leave Request",
		"department": "hr",
		"doctype": "Leave Application",
		"prompt": "Apply for leave from ",
	},
	{
		"id": "cw_expense_claim",
		"label": "Expense Claim",
		"department": "hr",
		"doctype": "Expense Claim",
		"prompt": "Claim an expense of ",
	},
]


def _can(doctype, ptype="read"):
	if not doctype:
		return True
	return bool(frappe.db.exists("DocType", doctype)) and frappe.has_permission(doctype, ptype)


def _can_build():
	from ai_assist.builder import engine

	try:
		return bool(engine.can_build() and engine.settings()["enabled"])
	except Exception:
		return False


@frappe.whitelist()
def boot():
	"""Everything the /assist page draws before the first question, in one call."""
	from ai_assist.ai import brain

	catalog, catalog_error = [], None
	try:
		catalog = brain.quick_catalog()
	except brain.BrainError as e:
		catalog_error = str(e)
	except Exception:
		frappe.log_error(title="AI Assist quick query catalogue")
		catalog_error = _("Quick queries could not be loaded just now.")

	by_dept = {}
	for q in catalog:
		by_dept.setdefault(q.get("department") or "", []).append({"id": q["id"], "label": q["label"]})
	settings = frappe.get_cached_doc("AI Assist Settings")
	known = {d["id"] for d in DEPARTMENTS}
	# A department added upstream after this release still shows, under its own id.
	extra = [
		{"id": d, "label": d.replace("_", " ").title(), "doctype": None}
		for d in by_dept
		if d and d not in known
	]
	departments = [
		{"id": d["id"], "label": d["label"], "queries": by_dept[d["id"]]}
		for d in DEPARTMENTS + extra
		if by_dept.get(d["id"])
		and (d["id"] not in known or cint(settings.get("quick_" + d["id"])))
		and _can(d["doctype"])
	]

	dept_label = {d["id"]: d["label"] for d in DEPARTMENTS}
	user = frappe.get_doc("User", frappe.session.user)
	companies = frappe.get_list("Company", pluck="name", order_by="name asc")
	company = _company()
	if companies and company not in companies:
		company = companies[0]
	return {
		"user": {"name": user.name, "full_name": user.full_name or user.name, "image": user.user_image},
		"is_manager": "System Manager" in frappe.get_roles(),
		# Whether to draw the Builder tab. What Builder may actually do is checked
		# again, on this site, every time a change is staged or applied.
		"can_build": _can_build(),
		"companies": companies,
		"company": company,
		"departments": departments,
		# Follow-ups can point at a query in a hidden department; the chip still needs a
		# name, and its department's colour.
		"labels": {q["id"]: q["label"] for q in catalog},
		"query_departments": {q["id"]: q.get("department") or "" for q in catalog},
		"catalog_error": catalog_error,
		"tasks": [
			{
				"id": t["id"],
				"label": t["label"],
				"prompt": t["prompt"],
				"department": t["department"],
				"group": dept_label.get(t["department"], ""),
			}
			for t in COWORK_TASKS
			if _can(t["doctype"], t.get("ptype", "create"))
		],
	}


@frappe.whitelist(methods=["POST"])
def quick_query(query_id: str, company: str | None = None):
	"""Run one quick query. What it does is decided upstream; this just asks."""
	from ai_assist.ai import brain

	try:
		out = brain.quick_run(query_id, company=_company(company))
	except brain.BrainError as e:
		return {"success": False, "error": str(e)}
	return {"success": True, "result": out.get("result") or {}, "credits_used": out.get("credits_spent") or 0}


# ─── Chat and CoWork (one endpoint, two agents) ───────────────────────────────

SUBMIT_RE = re.compile(r"^\s*(submit|finali[sz]e|confirm|post it|yes submit)\s*!?\.?\s*$", re.I)
DISCARD_RE = re.compile(r"^\s*(discard|cancel|delete it|forget it)\s*!?\.?\s*$", re.I)


def _remember(kind, content):
	try:
		doc = frappe.get_doc(
			{
				"doctype": "AI Assist Memory",
				"user": frappe.session.user,
				"kind": kind,
				"content": str(content)[:500],
			}
		)
		doc.insert(ignore_permissions=True)
		# What the person just told us is kept even if the answer after it fails.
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
		rows = [
			{
				"agent_id": "analyst",
				"label": "Analyst",
				"description": "Answers questions about your data and opens the right lists and reports.",
				"allow_drafts": 0,
			}
		]
		return {
			"success": True,
			"agents": rows,
			"degraded": True,
			"reason": reason or _("AI Assist could not be reached, so only the read-only agent is offered."),
		}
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


def _agent_builds(agent_id):
	"""Whether the chosen agent changes the ERP itself, as the control plane
	sees it. Used here only to keep instant answers out of a build thread."""
	for a in list_agents()["agents"]:
		if a.get("agent_id") == agent_id:
			return bool(a.get("allow_build"))
	return False


@frappe.whitelist(methods=["POST"])
def desk_chat(
	message: str,
	history: str | list | None = None,
	agent: str = "analyst",
	state: str | dict | None = None,
	screen: str | dict | None = None,
):
	"""The widget's and the /assist page's endpoint. Which agent is asking
	travels up; what that agent may do is decided upstream.

	`screen` is what the widget says is open in front of the person, sent only
	when they have chosen to have forms typed on screen. See ai_assist.live."""
	from ai_assist import live
	from ai_assist.ai.agent import run_agent

	if isinstance(history, str):
		history = json.loads(history or "[]")
	if isinstance(state, str):
		state = json.loads(state or "null")
	if isinstance(screen, str):
		try:
			screen = json.loads(screen or "null")
		except ValueError:
			screen = None
	msg = (message or "").strip()
	from ai_assist.ai import licence, telemetry

	# Checked here as well as at the provider, so an unlicensed site gets one
	# clear sentence instead of a working instant answer followed by a failure
	# the moment a question needs a model.
	lic = licence.check()
	if not lic.get("ok"):
		return {
			"success": True,
			"reply": lic.get("message") or licence.NO_KEY_MESSAGE,
			"state": state or {"phase": "idle"},
			"history": history or [],
		}

	# One Desk question can cost several model roundtrips; a shared correlation id
	# is what lets the log add them up per turn instead of per call.
	telemetry.set_context(channel="Desk", user=frappe.session.user, agent=agent)
	can_draft = _agent_allows_drafts(agent)
	draft = (state or {}).get("draft") if (state or {}).get("phase") == "drafted" else None

	if can_draft and draft and SUBMIT_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			doc.submit()
			_remember("creation", f'{nowdate()}: submitted {draft["doctype"]} "{draft["docname"]}"')
			return {
				"success": True,
				"reply": f"Submitted. **{draft['docname']}** is now live.",
				"state": {"phase": "idle"},
				"history": [],
				"actions": [{"type": "form", "doctype": draft["doctype"], "name": draft["docname"]}],
			}
		except Exception as e:
			return {
				"success": True,
				"reply": f"Couldn't submit {draft['docname']}: {str(e)[:200]}",
				"state": state,
				"history": history or [],
			}
	if can_draft and draft and DISCARD_RE.match(msg):
		try:
			doc = frappe.get_doc(draft["doctype"], draft["docname"])
			if int(doc.docstatus) == 0:
				doc.delete()
		except Exception:
			pass
		return {
			"success": True,
			"reply": f"Discarded. Draft {draft['docname']} deleted.",
			"state": {"phase": "idle"},
			"history": [],
		}

	from ai_assist.ai_assist.doctype.ai_assist_note import ai_assist_note as notes

	# What the company has written down about itself goes with every question.
	extra = notes.as_context()
	mem = _memories()
	if mem and can_draft:
		extra += "\n\nMEMORY (from earlier sessions):\n" + "\n".join(f"- [{m.kind}] {m.content}" for m in mem)
	try:
		# The registry answers a fresh question for free upstream, before any
		# model is called. Never mid-thread or on a pending draft, where it
		# would hijack the conversation.
		# Builder is never a one-liner: an instant canned answer in the middle of
		# "what should I call the field" would throw the conversation away.
		out = run_agent(
			msg,
			history=history or [],
			extra_system=extra,
			allow_instant=not history and not draft and not _agent_builds(agent),
			# Only for an agent that may draft: nobody else types anything.
			screen=live.seen(screen) if can_draft else None,
		)
	except Exception as e:
		return {
			"success": True,
			"reply": _friendly_ai_error(e),
			"state": state or {"phase": "idle"},
			"history": history or [],
		}

	new_state = {"phase": "idle"}
	if out.get("last_draft"):
		new_state = {"phase": "drafted", "draft": out["last_draft"]}
		_remember(
			"creation",
			f'{nowdate()}: drafted {out["last_draft"]["doctype"]} "{out["last_draft"]["docname"]}"',
		)
	# Both screens turn actions into links of their own — strip redundant "View in Desk" ones.
	reply = out["reply"]
	if out.get("actions"):
		reply = re.sub(r"\[View in Desk\]\([^)]*\)", "", reply)
		reply = re.sub(r"(?im)^[\s>*-]*view in desk[\s.!]*$", "", reply).strip()
	# An instant answer carries the rows it was read from; the widget shows the
	# first few under the reply, the page the whole table.
	return {
		"success": True,
		"reply": reply,
		"state": new_state,
		"history": out["history"],
		"actions": out.get("actions") or [],
		"draft": out.get("last_draft"),
		"result": out.get("result"),
		"build": out.get("last_build"),
		# What to type, after this site has had its say about each step.
		"screen": live.steps(out["screen"]) if can_draft and out.get("screen") else None,
	}


@frappe.whitelist(methods=["POST"])
def vision_extract(image: str, agent: str | None = None, screen: str | dict | None = None):
	"""Read an uploaded bill. The PDF is rendered here; the reading happens upstream.

	For an agent that may draft, the reading is first held against this site's
	own books. A bill whose supplier and lines are all found is filled in on
	the screen, or drafted where there is no screen, and nothing but the
	reading is charged. Anything else comes back as a `message` for the
	assistant, as it always did, with what was found here said in it.
	"""
	from ai_assist import bills, live
	from ai_assist.ai import vision

	extracted, message = vision.read(image)
	out = {"success": True, "extracted": extracted, "message": message}
	if not agent or not _agent_allows_drafts(agent):
		return out

	if isinstance(screen, str):
		try:
			screen = json.loads(screen or "null")
		except ValueError:
			screen = None
	try:
		found = bills.match(extracted)
		booked = bills.book(found, screen=live.seen(screen))
	except Exception:
		# Matching is a saving, never a reason for a bill not to be booked.
		frappe.log_error(
			title="A bill could not be matched on this site", message=frappe.get_traceback()[:2000]
		)
		return out

	if booked:
		if booked.get("draft"):
			_remember(
				"creation",
				f'{nowdate()}: drafted {booked["draft"]["doctype"]} "{booked["draft"]["docname"]}"',
			)
		return {**out, **booked, "message": ""}

	known = bills.already_found(found)
	if known:
		out["message"] = message + "\n\n" + _("Already checked on this site:") + " " + known
	return out
