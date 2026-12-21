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
	upload: str | None = None,
):
	"""The widget's and the /assist page's endpoint. Which agent is asking
	travels up; what that agent may do is decided upstream.

	`screen` is what the widget says is open in front of the person, sent only
	when they have chosen to have forms typed on screen. See ai_assist.live.

	`upload` names a bill this person uploaded and is still held for them. It
	is attached to the draft this turn makes, if it makes one. See
	ai_assist.held_upload."""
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
	attached = None
	if upload and can_draft and out.get("last_draft"):
		from ai_assist import held_upload

		attached = held_upload.attach(upload, out["last_draft"]["doctype"], out["last_draft"]["docname"])
		if attached:
			reply = (reply + "\n\n" if reply else "") + held_upload.note(attached)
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
		# The uploaded bill, once it is on the draft. Until then the browser keeps asking.
		"attached": attached,
	}


def _screen_given(screen):
	if isinstance(screen, str):
		try:
			return json.loads(screen or "null")
		except ValueError:
			return None
	return screen


def _booked_here(found, screen, upload):
	"""A matched bill booked on this site, with its file attached where there is a draft to carry it."""
	from ai_assist import bills, held_upload, live

	booked = bills.book(found, screen=live.seen(_screen_given(screen)))
	if not booked:
		return None
	draft = booked.get("draft")
	if not draft:
		# Typed on the screen: there is no document until they save, and the
		# browser asks for the file to be attached then.
		return {**booked, "upload": upload}
	_remember("creation", f'{nowdate()}: drafted {draft["doctype"]} "{draft["docname"]}"')
	attached = held_upload.attach(upload, draft["doctype"], draft["docname"]) if upload else None
	if attached:
		booked["reply"] += "\n\n" + held_upload.note(attached)
	return {**booked, "attached": attached, "upload": None}


def _carry_out(upload, choice, read, message, screen):
	"""Do one of the things offered for a document that was read.

	Booking an invoice is tried on this site first, from its own books, and
	costs nothing more. Anything this site cannot do alone comes back as a
	`message` for the assistant, in the person's name.
	"""
	from ai_assist import bills

	out = {"state": {"phase": "idle"}, "actions": [], "upload": upload}
	if choice == bills.SUMMARY:
		return {**out, "reply": bills.summary(read), "choices": bills.choices(read)}
	if choice != "invoice":
		return {**out, "message": bills.request_for(choice, read)}

	try:
		found = bills.match(read)
		booked = _booked_here(found, screen, upload)
	except Exception:
		# Matching is a saving, never a reason for a bill not to be booked.
		frappe.log_error(
			title="A bill could not be matched on this site", message=frappe.get_traceback()[:2000]
		)
		found, booked = None, None
	if booked:
		return {**out, **booked}
	return {**out, "message": message + _already_checked(found)}


def _already_checked(found):
	from ai_assist import bills

	known = bills.already_found(found)
	return "\n\n" + _("Already checked on this site:") + " " + known if known else ""


# How much of what a person types with an upload is taken as their instruction.
MAX_INSTRUCTION = 2000


@frappe.whitelist(methods=["POST"])
def vision_extract(
	image: str,
	agent: str | None = None,
	screen: str | dict | None = None,
	filename: str | None = None,
	instruction: str | None = None,
	choice: str | None = None,
):
	"""Read an uploaded document, and do with it what the person said.

	Nothing is read until they send it. A file they attach waits in their
	browser while they say what they want done with it, and this is called once
	they have: reading is the part that costs something.

	What happens next depends on what came with it, for an agent that may draft:

	- `choice`: one of the ready-made requests, sent as it was. It is carried
	  out like the button of the same name (see `use_upload`), on this site
	  alone when that is enough.
	- `instruction`: their own words. That is for the assistant, so it comes
	  back as a `message` that says what they asked and what was read.
	- neither: they are shown what was read and offered what can be done with
	  it, as buttons.

	The file and the reading are held for them meanwhile, so the file can be
	attached to whatever document comes of it. Any other agent gets the
	reading, and what was asked of it, as a `message`.
	"""
	from ai_assist import bills, held_upload
	from ai_assist.ai import vision

	extracted, message = vision.read(image)
	out = {"success": True, "extracted": extracted, "message": message}
	said = " ".join(str(instruction or "").split())[:MAX_INSTRUCTION]
	if not agent or not _agent_allows_drafts(agent):
		if said:
			out["message"] = said + "\n\n" + bills.about(extracted)
		return out

	try:
		upload = held_upload.hold(image, filename, read=extracted, message=message)
		offered = bills.choices(extracted) if upload else []
		chosen = bills.picked(choice, extracted) if upload else None
	except Exception:
		# Holding it is a convenience, never a reason for a bill not to be booked.
		frappe.log_error(title="An uploaded bill could not be held", message=frappe.get_traceback()[:2000])
		upload, offered, chosen = None, [], None

	if chosen:
		return {**out, "message": "", **_carry_out(upload, chosen, extracted, message, screen)}
	if said:
		# Their own words are more than this site can follow by itself. The
		# assistant is told what they asked, what was read, and what this site
		# has already found, so that it does not look that up again.
		try:
			known = _already_checked(bills.match(extracted))
		except Exception:
			known = ""
		return {**out, "message": said + "\n\n" + bills.about(extracted) + known, "upload": upload}
	if upload and offered:
		return {
			**out,
			"message": "",
			"reply": bills.read_as(extracted) + "\n\n" + _("What should I do with it?"),
			"choices": offered,
			"upload": upload,
			"state": {"phase": "idle"},
			"actions": [],
		}

	# Nothing could be held, so nothing can be chosen later: book it now if it
	# matches, and otherwise hand it to the assistant.
	try:
		found = bills.match(extracted)
		booked = _booked_here(found, screen, None)
	except Exception:
		frappe.log_error(
			title="A bill could not be matched on this site", message=frappe.get_traceback()[:2000]
		)
		return out
	if booked:
		return {**out, **booked, "message": ""}
	out["message"] = message + _already_checked(found)
	return out


@frappe.whitelist(methods=["POST"])
def use_upload(
	upload: str,
	choice: str,
	agent: str | None = None,
	screen: str | dict | None = None,
):
	"""Do what the person chose for a document they uploaded.

	The choice is one of those this site offered them for that document, and is
	checked again here.
	"""
	from ai_assist import bills, held_upload

	if not agent or not _agent_allows_drafts(agent):
		frappe.throw(_("This agent does not make documents. Use CoWork."), frappe.PermissionError)
	read, message = held_upload.reading(upload)
	if not read:
		return {
			"success": True,
			"reply": _("That upload is no longer here. Upload it again."),
			"state": {"phase": "idle"},
			"upload": None,
		}
	if choice not in {offer["id"] for offer in bills.choices(read)}:
		frappe.throw(_("That is not something that can be done with this document."))
	return {"success": True, **_carry_out(upload, choice, read, message, screen)}


@frappe.whitelist(methods=["POST"])
def attach_upload(upload: str, doctype: str, name: str):
	"""Attach an uploaded bill to the document the person has just saved from it.

	For a form that was filled in on their screen: there was nothing to attach
	the file to until they pressed Save. Whose file it is, and whether the
	document is theirs, new and still a draft, is settled in held_upload.
	"""
	from ai_assist import held_upload

	return {"success": True, "attached": held_upload.attach(upload, doctype, name)}
