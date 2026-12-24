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


# A person asking as fast as they can type does not reach this. A script left
# running against these endpoints does, and what it would spend is the
# company's credits.
TURNS_PER_HOUR = 120


def only_staff():
	"""The assistant is for the people who work in this ERP.

	A customer or supplier with a portal login is signed in as well, and a
	signed-in person may call any method here. Left open, they could put
	questions to the assistant, spend the company's credits doing it, read the
	company's own notes to it, and be issued a key in their name.
	"""
	user = frappe.session.user
	if user == "Administrator":
		return
	if not user or user == "Guest" or frappe.db.get_value("User", user, "user_type") != "System User":
		frappe.throw(_("AI Assist is for the people who work in this ERP."), frappe.PermissionError)


def _too_many_this_hour():
	"""Count this person's paid turns in the current hour; True once past the line."""
	try:
		hour = frappe.utils.now_datetime().strftime("%Y%m%d%H")
		key = f"ai_assist:desk:turns:{frappe.session.user}:{hour}"
		cache = frappe.cache()
		used = cint(cache.get_value(key))
		if used >= TURNS_PER_HOUR:
			return True
		cache.set_value(key, used + 1, expires_in_sec=3900)
	except Exception:
		pass
	return False


def _slow_down():
	return _(
		"That is a lot of questions in one hour, so I am pausing for a while. "
		"Please try again a little later."
	)


def _runs_the_site():
	"""True for somebody who may buy credits for this site, and so may see how many are left."""
	try:
		return bool(frappe.has_permission("AI Assist Settings", "write"))
	except Exception:
		return False


def _what_it_cost(out):
	"""What goes back to the screen about credits, for whoever is looking.

	Everybody is told what their own answer took: it is their question, and a
	figure in credits says nothing about anybody else. How many the company
	has left, and that it is running low, is for the people who can do
	something about it, the same people the Account page is for.
	"""
	cost = {}
	try:
		spent = float(out.get("credits_spent") or 0)
	except (TypeError, ValueError):
		spent = 0.0
	if spent > 0:
		cost["credits_spent"] = round(spent, 2)
	if _runs_the_site() and out.get("credits") is not None:
		try:
			cost["credits_left"] = round(float(out["credits"]), 2)
		except (TypeError, ValueError):
			pass
		if out.get("credits_low"):
			cost["credits_low"] = True
	return cost


# The page where credits are bought, as a link both screens will draw.
_BUY = "/app/ai-assist-account"


def _with_what_to_do(reply):
	"""A refusal for want of credits, with the next step for whoever reads it.

	"Buy more to carry on" is an instruction only to somebody who can. An
	administrator is given the link. Everybody else is told who to ask,
	which is the one thing they can do about it.
	"""
	text = str(reply or "")
	# Every refusal that buying credits would end names them: run out, expired,
	# and a free trial that is over.
	if "AI Assist credits" not in text:
		return reply
	if _runs_the_site():
		return text + " " + _("[Open Account & Credits]({0})").format(_BUY)
	return text + " " + _("Please ask whoever runs this site to buy more.")


def _company(value=None):
	found = value or frappe.defaults.get_user_default("Company")
	if found:
		return found
	try:
		return frappe.db.get_single_value("Global Defaults", "default_company") or ""
	except Exception:
		# A site with no ERPNext on it has no such setting to read.
		return ""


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


# The documents a bill is offered as before it has been read.
BILL_DOCTYPES = ("Purchase Invoice", "Expense Claim", "Journal Entry")


def quick_departments():
	"""The ready-made answers this person may run, by department.

	Returns (departments, catalogue, problem). `problem` is a sentence for the
	person when the catalogue could not be fetched; typed questions still work.
	"""
	from ai_assist.ai import brain

	catalog, problem = [], None
	try:
		catalog = brain.quick_catalog()
	except brain.BrainError as e:
		problem = str(e)
	except Exception:
		frappe.log_error(title="AI Assist quick query catalogue")
		problem = _("Quick queries could not be loaded just now.")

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
	return departments, catalog, problem


def quick_entries():
	"""CoWork's quick entries, for what this person may create."""
	dept_label = {d["id"]: d["label"] for d in DEPARTMENTS}
	return [
		{
			"id": t["id"],
			"label": t["label"],
			"prompt": t["prompt"],
			"department": t["department"],
			"group": dept_label.get(t["department"], ""),
		}
		for t in COWORK_TASKS
		if _can(t["doctype"], t.get("ptype", "create"))
	]


@frappe.whitelist()
def boot():
	"""Everything the /assist page draws before the first question, in one call."""
	only_staff()
	from ai_assist import shortcuts

	departments, catalog, catalog_error = quick_departments()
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
		"tasks": quick_entries(),
		# Which documents a bill may become here, for this person. One that
		# cannot be made is not offered for a file that has yet to be read.
		"can_create": [d for d in BILL_DOCTYPES if _can(d, "create")],
		# What they have saved, and what has been saved for everybody.
		"shortcuts": shortcuts.saved(),
		"can_share": shortcuts.may_share(),
		"shortcut_limits": shortcuts._limits(),
	}


@frappe.whitelist(methods=["POST"])
def quick_query(query_id: str, company: str | None = None):
	"""Run one quick query. What it does is decided upstream; this just asks."""
	only_staff()
	if _too_many_this_hour():
		return {"success": False, "error": _slow_down()}
	from ai_assist.ai import brain

	try:
		out = brain.quick_run(query_id, company=_company(company))
	except brain.BrainError as e:
		return {"success": False, "error": _with_what_to_do(str(e))}
	return {
		"success": True,
		"result": out.get("result") or {},
		"credits_used": out.get("credits_spent") or 0,
		**_what_it_cost(out),
	}


# ─── The draft card's two buttons ─────────────────────────────────────────────

# Everything a failed submit or delete wrote is taken back to here. The request
# itself ends well, with a sentence for the person, and a request that ends
# well is committed: without this, a submit refused half-way (a credit limit,
# negative stock, a closed period) would be saved as submitted, with whatever
# part of its postings had been made before the refusal.
_DRAFT_SAVEPOINT = "ai_assist_draft_button"


def _why(e):
	"""The reason a document gave for refusing, as one plain line."""
	text = frappe.utils.strip_html(str(e) or "").strip()
	return " ".join(text.split())[:200] or _("it was refused")


def _a_draft_of_theirs(draft):
	"""(doctype, name) of the draft a button was pressed for, or None.

	What the screen sends back is only a pointer. The document itself decides
	everything else: that it exists, that it is still a draft, and whether this
	person may do to it what they asked.
	"""
	if not isinstance(draft, dict):
		return None
	doctype, name = draft.get("doctype"), draft.get("docname")
	if not (isinstance(doctype, str) and isinstance(name, str) and doctype and name):
		return None
	if not frappe.db.exists("DocType", doctype) or not frappe.db.exists(doctype, name):
		return None
	return doctype, name


def approval_needed(doctype):
	"""True when documents of this type go through an approval workflow.

	Such a document is never submitted from here. On its own form the Submit
	button is replaced by the workflow's actions, and each action is open only
	to the role the workflow names. A plain submit would skip all of that and
	leave the document looking approved.
	"""
	try:
		from frappe.model.workflow import get_workflow_name

		return bool(get_workflow_name(doctype))
	except Exception:
		return False


def submittable(doctype):
	"""True when a document of this type is a draft until somebody submits it."""
	try:
		return bool(cint(frappe.get_meta(doctype).is_submittable))
	except Exception:
		return True


def for_the_card(draft):
	"""A draft as the screens are told about it, with what may be done to it next.

	`submit` is "yes" for a draft this person may try to submit from the card,
	"approval" for one that goes through a workflow, and "no" for a record
	that is simply saved, such as a customer or an item, where there is
	nothing to submit. The card draws its buttons from that, and the server
	decides again when one is pressed.
	"""
	if not isinstance(draft, dict) or not draft.get("doctype"):
		return draft
	doctype = draft["doctype"]
	if not submittable(doctype):
		how = "no"
	elif approval_needed(doctype):
		how = "approval"
	else:
		how = "yes"
	return {**draft, "submit": how}


def _submit_draft(draft, state, history):
	found = _a_draft_of_theirs(draft)
	if not found:
		return {
			"success": True,
			"reply": _("That draft is no longer there, so there is nothing to submit."),
			"state": {"phase": "idle"},
			"history": [],
		}
	doctype, name = found
	form = [{"type": "form", "doctype": doctype, "name": name}]
	if not submittable(doctype):
		return {
			"success": True,
			"reply": _("**{0}** is saved already. There is nothing to submit for it.").format(name),
			"state": {"phase": "idle"},
			"history": [],
			"actions": form,
		}
	if approval_needed(doctype):
		return {
			"success": True,
			"reply": _(
				"**{0}** goes through an approval workflow, so it is not submitted from here. "
				"Open it and use its action button."
			).format(name),
			"state": state,
			"history": history or [],
			"actions": form,
		}
	heard = len(frappe.local.message_log)
	frappe.db.savepoint(_DRAFT_SAVEPOINT)
	try:
		doc = frappe.get_doc(doctype, name)
		if int(doc.docstatus) != 0:
			return {
				"success": True,
				"reply": _("**{0}** is not a draft any more, so there is nothing to submit.").format(name),
				"state": {"phase": "idle"},
				"history": [],
				"actions": form,
			}
		doc.submit()
	except Exception as e:
		frappe.db.rollback(save_point=_DRAFT_SAVEPOINT)
		# Whatever the refusal queued to show on a Desk is said here instead.
		del frappe.local.message_log[heard:]
		return {
			"success": True,
			"reply": _("Could not submit **{0}**: {1}. It is still a draft.").format(name, _why(e)),
			"state": state,
			"history": history or [],
			"actions": form,
		}
	_remember("creation", f'{nowdate()}: submitted {doctype} "{name}"')
	return {
		"success": True,
		"reply": _("Submitted. **{0}** is now live.").format(name),
		"state": {"phase": "idle"},
		"history": [],
		"actions": form,
	}


def _discard_draft(draft, state, history):
	found = _a_draft_of_theirs(draft)
	if not found:
		# Gone already, which is what was asked for.
		return {
			"success": True,
			"reply": _("That draft is already gone."),
			"state": {"phase": "idle"},
			"history": [],
		}
	doctype, name = found
	form = [{"type": "form", "doctype": doctype, "name": name}]
	heard = len(frappe.local.message_log)
	frappe.db.savepoint(_DRAFT_SAVEPOINT)
	try:
		doc = frappe.get_doc(doctype, name)
		if int(doc.docstatus) != 0:
			return {
				"success": True,
				"reply": _(
					"**{0}** has been submitted, so it cannot be discarded from here. "
					"Cancel it on its own form if it is wrong."
				).format(name),
				"state": {"phase": "idle"},
				"history": [],
				"actions": form,
			}
		doc.delete()
	except Exception as e:
		frappe.db.rollback(save_point=_DRAFT_SAVEPOINT)
		del frappe.local.message_log[heard:]
		return {
			"success": True,
			"reply": _("Could not delete **{0}**: {1}. It is still there as a draft.").format(name, _why(e)),
			"state": state,
			"history": history or [],
			"actions": form,
		}
	return {
		"success": True,
		"reply": _("Discarded. Draft {0} is deleted.").format(name),
		"state": {"phase": "idle"},
		"history": [],
	}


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
	only_staff()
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
	only_staff()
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
			"reply": _with_what_to_do(lic.get("message") or licence.NO_KEY_MESSAGE),
			"state": state or {"phase": "idle"},
			"history": history or [],
		}

	# One Desk question can cost several model roundtrips; a shared correlation id
	# is what lets the log add them up per turn instead of per call.
	telemetry.set_context(channel="Desk", user=frappe.session.user, agent=agent)
	can_draft = _agent_allows_drafts(agent)
	draft = (state or {}).get("draft") if (state or {}).get("phase") == "drafted" else None

	if can_draft and draft and SUBMIT_RE.match(msg):
		return _submit_draft(draft, state, history)
	if can_draft and draft and DISCARD_RE.match(msg):
		return _discard_draft(draft, state, history)

	if _too_many_this_hour():
		return {
			"success": True,
			"reply": _slow_down(),
			"state": state or {"phase": "idle"},
			"history": history or [],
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
			# Changing how the ERP works is for those who may. Said here as
			# well as checked when a change is staged, so that somebody who
			# may not is told at once and not after several paid turns.
			deny_build=not _can_build(),
		)
	except Exception as e:
		return {
			"success": True,
			"reply": _with_what_to_do(_friendly_ai_error(e)),
			"state": state or {"phase": "idle"},
			"history": history or [],
		}

	new_state = {"phase": "idle"}
	if out.get("last_draft"):
		out["last_draft"] = for_the_card(out["last_draft"])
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
		# What this answer took, and for those who run the site, what is left.
		**_what_it_cost(out),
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
	# The card is told what may be done with it next, as for any other draft.
	booked = {**booked, "draft": for_the_card(draft)}
	if isinstance(booked.get("state"), dict) and booked["state"].get("draft"):
		booked["state"] = {**booked["state"], "draft": booked["draft"]}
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

	only_staff()
	if _too_many_this_hour():
		return {"success": False, "error": _slow_down()}
	heard = len(frappe.local.message_log)
	try:
		extracted, message = vision.read(image)
	except frappe.ValidationError as e:
		# Out of credits, not connected, a PDF that will not open: each of
		# these already carries a sentence for a person. Raised, it would
		# reach the screen as "something went wrong" and nothing else, and
		# the file they attached would be gone with no word of why.
		del frappe.local.message_log[heard:]
		return {"success": False, "error": _why(e) if str(e).strip() else _friendly_ai_error(e)}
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
			"reply": "\n\n".join(
				[bills.read_as(extracted), *bills.to_check(extracted), _("What should I do with it?")]
			),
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
	only_staff()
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
	only_staff()
	from ai_assist import held_upload

	return {"success": True, "attached": held_upload.attach(upload, doctype, name)}
