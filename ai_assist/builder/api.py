# ai_assist/builder/api.py
# What Builder exposes: to the Desk screen, and to the agent upstream.
#
# The agent never writes metadata. It reads the site to understand it, and it
# stages a change set, which is inert rows until a person applies it. That is
# the whole trust model: an agent can propose anything, and nothing happens
# until somebody with the rights says yes in a place where they can see what
# they are saying yes to.

import json

import frappe
from frappe import _
from frappe.utils import get_url

from ai_assist.builder import catalogue, engine

MAX_STEPS = 25


def _parsed(value, default=None):
	if value in (None, ""):
		return default
	if isinstance(value, (dict, list)):
		return value
	try:
		return json.loads(value)
	except (TypeError, ValueError):
		return default


def url(name):
	return get_url(f"/app/ai-build/{name}")


# ─── reading, so the agent can ask the right questions ───────────────────────


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def describe(doctype):
	"""What one doctype looks like right now, customisations included.

	The agent reads this before proposing anything. Half of building well is
	knowing what is already there: a site that already has a "Credit Days" field
	does not need another one, and a workflow cannot be added twice.
	"""
	engine.require_build_rights()
	if not frappe.db.exists("DocType", doctype):
		frappe.throw(_("There is no {0} on this site.").format(doctype))
	meta = frappe.get_meta(doctype)
	fields = [
		{
			"fieldname": f.fieldname,
			"label": f.label,
			"fieldtype": f.fieldtype,
			"options": f.options,
			"reqd": f.reqd,
			"hidden": f.hidden,
			"read_only": f.read_only,
			"custom": bool(getattr(f, "is_custom_field", 0)),
		}
		for f in meta.fields
		if f.fieldtype not in ("Column Break", "Section Break", "Tab Break")
	]
	return {
		"doctype": doctype,
		"is_submittable": bool(meta.is_submittable),
		"is_single": bool(meta.issingle),
		"module": meta.module,
		"title_field": meta.title_field,
		"fields": fields,
		"custom_fields": frappe.get_all(
			"Custom Field",
			filters={"dt": doctype},
			fields=["name", "fieldname", "label", "fieldtype", "insert_after"],
		),
		"property_setters": frappe.get_all(
			"Property Setter",
			filters={"doc_type": doctype},
			fields=["name", "field_name", "property", "value"],
			limit=50,
		),
		"workflows": frappe.get_all(
			"Workflow",
			filters={"document_type": doctype},
			fields=["name", "workflow_state_field", "is_active"],
		),
		"notifications": frappe.get_all(
			"Notification",
			filters={"document_type": doctype},
			fields=["name", "subject", "event", "enabled"],
			limit=20,
		),
	}


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def inspect(target_doctype, target_name):
	"""One metadata record as it stands, so a change can be proposed against
	what is really there rather than what the model assumes."""
	engine.require_build_rights()
	if target_doctype not in catalogue.TARGETS and target_doctype != "Report":
		frappe.throw(_("Builder does not read {0}.").format(target_doctype))
	if not frappe.db.exists(target_doctype, target_name):
		return {"exists": False, "doctype": target_doctype, "name": target_name}
	return {
		"exists": True,
		"doctype": target_doctype,
		"name": target_name,
		"data": engine._clean(frappe.get_doc(target_doctype, target_name)),
	}


# ─── staging ─────────────────────────────────────────────────────────────────


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def propose(title=None, summary=None, plan=None, steps=None, channel="Desk"):
	"""Stage a change set. Nothing is applied and nothing is changed.

	Returns what the agent needs to tell the user in words: how many steps, how
	risky, where to review it, and whether they can approve it from where they
	are standing.
	"""
	engine.require_build_rights()
	conf = engine.settings()
	if not conf["enabled"]:
		frappe.throw(_("Builder is switched off for this site."))

	rows = _parsed(steps, []) or []
	if not isinstance(rows, list) or not rows:
		frappe.throw(_("A change needs at least one step."))
	if len(rows) > MAX_STEPS:
		frappe.throw(_("That is {0} steps. Break it into smaller changes.").format(len(rows)))

	build = frappe.new_doc("AI Build")
	build.title = (title or "Untitled change")[:140]
	build.summary = summary or ""
	build.plan = plan or ""
	build.channel = channel if channel in ("Desk", "WhatsApp", "API") else "Desk"
	build.requested_by = frappe.session.user
	build.status = "Ready"

	risks = []
	for row in rows:
		if not isinstance(row, dict):
			frappe.throw(_("A step has to be an object."))
		action = (row.get("action") or "Create").strip().title()
		target = (row.get("target_doctype") or row.get("doctype") or "").strip()
		name = (row.get("target_name") or row.get("name") or "").strip() or None
		payload = catalogue.parse(row.get("payload") or row.get("data"))
		risk = catalogue.check(action, target, name, payload)
		if risk == catalogue.CODE and not conf["allow_code"]:
			frappe.throw(_("{0} runs code, and code is switched off for this site.").format(target))
		risks.append(risk)
		build.append(
			"steps",
			{
				"action": action,
				"target_doctype": target,
				"target_name": name,
				"payload": json.dumps(payload, default=str, indent=1),
				"note": (row.get("note") or "")[:300],
				"risk": risk,
				"state": "Pending",
			},
		)

	build.risk = catalogue.worst(risks)
	build.insert()
	frappe.db.commit()

	allowed = engine.ceiling(channel)
	return {
		"ok": True,
		"name": build.name,
		"title": build.title,
		"risk": build.risk,
		"steps": len(build.steps),
		"plan": engine.summarise(build),
		"url": url(build.name),
		"can_apply_here": bool(allowed and catalogue.at_most(build.risk, allowed)),
	}


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def review(name):
	"""The change set and its diff, for the review screen or for the agent to
	read back in words."""
	engine.require_build_rights()
	build = frappe.get_doc("AI Build", name)
	return {
		"name": build.name,
		"title": build.title,
		"status": build.status,
		"risk": build.risk,
		"summary": build.summary,
		"plan": build.plan,
		"url": url(build.name),
		"error": build.error,
		"steps": engine.diff(build),
	}


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def pending(limit=10):
	"""Change sets waiting on somebody, newest first."""
	engine.require_build_rights()
	return frappe.get_all(
		"AI Build",
		filters={"status": ["in", ("Ready", "Failed")]},
		fields=["name", "title", "risk", "status", "creation"],
		order_by="creation desc",
		limit=int(limit or 10),
	)


# ─── deciding ────────────────────────────────────────────────────────────────


@frappe.whitelist()
def apply(name, channel="Desk"):
	return engine.apply_build(name, channel=channel)


@frappe.whitelist()
def revert(name):
	return engine.revert_build(name)


@frappe.whitelist()
def discard(name):
	return engine.discard_build(name)
