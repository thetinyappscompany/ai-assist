# ai_assist/builder/catalogue.py
# What Builder is allowed to change, and how dangerous each thing is.
#
# Builder proposes changes to ERPNext itself: fields, workflows, views, reports,
# permissions, automations. That is a different kind of write from a draft
# invoice. A document affects one row; a Custom Field affects every row of that
# doctype forever, a Workflow decides who may submit, and a Server Script is
# arbitrary Python running as the site.
#
# So nothing here is open by default. A target has to be named in this file to be
# touched at all, and each one carries a risk class that decides where it may be
# approved: SAFE from anywhere including WhatsApp, CAREFUL from a Desk screen
# where a human can read a diff, CODE only when the site has deliberately turned
# code on and only from Desk.

import json

import frappe
from frappe import _

SAFE = "Safe"
CAREFUL = "Careful"
CODE = "Code"

RANK = {SAFE: 0, CAREFUL: 1, CODE: 2}

# Only ever adds a way to look at data that already exists. Deleting one takes
# the view away and nothing else.
_SAFE_TARGETS = (
	"Dashboard",
	"Dashboard Chart",
	"Number Card",
	"Workspace",
	"Kanban Board",
	"Calendar View",
	"List View Settings",
	"Email Template",
	"Workflow State",
	"Workflow Action Master",
)

# Changes how the ERP behaves for everybody: a column on a form, who may submit,
# what gets emailed out. Reversible, but worth a human reading it first.
_CAREFUL_TARGETS = (
	"Custom Field",
	"Property Setter",
	"Workflow",
	"Workflow Document State",
	"Workflow Transition",
	"Notification",
	"Assignment Rule",
	"Auto Repeat",
	"Role",
	"Custom DocPerm",
	"Print Format",
)

# Executes, or sends data somewhere we cannot see, or rewrites the schema.
_CODE_TARGETS = (
	"Server Script",
	"Client Script",
	"Webhook",
	"Scheduled Job Type",
	"DocType",
	"Module Def",
	"Dashboard Chart Source",
)

TARGETS = {}
for _t in _SAFE_TARGETS:
	TARGETS[_t] = SAFE
for _t in _CAREFUL_TARGETS:
	TARGETS[_t] = CAREFUL
for _t in _CODE_TARGETS:
	TARGETS[_t] = CODE

ACTIONS = ("Create", "Update", "Delete")

# A report is two different animals wearing one doctype. Report Builder is a
# saved set of columns and filters; Query and Script reports carry SQL or Python
# that runs on the server.
_REPORT_SAFE_TYPES = {"report builder"}


def risk_of(action, target_doctype, payload=None):
	"""How dangerous one step is, reading the payload where the doctype alone
	cannot say."""
	target = (target_doctype or "").strip()
	if target == "Report":
		kind = str((payload or {}).get("report_type") or "").strip().lower()
		return CAREFUL if kind in _REPORT_SAFE_TYPES else CODE
	return TARGETS.get(target)


def worst(risks):
	"""The riskiest class in a change set, which is the one that gates it."""
	found = [r for r in risks if r in RANK]
	if not found:
		return SAFE
	return max(found, key=lambda r: RANK[r])


def at_most(risk, ceiling):
	return RANK.get(risk, 99) <= RANK.get(ceiling, -1)


def parse(payload):
	"""A step's payload as a dict, however it arrived."""
	if payload in (None, ""):
		return {}
	if isinstance(payload, dict):
		return payload
	try:
		out = json.loads(payload)
	except (TypeError, ValueError):
		raise frappe.ValidationError(_("That change could not be read as JSON."))
	if not isinstance(out, dict):
		raise frappe.ValidationError(_("A change has to be a JSON object."))
	return out


def check(action, target_doctype, target_name=None, payload=None):
	"""Refuse a step we will not build, with the reason in the exception.

	Returns the risk class when the step is allowed.
	"""
	action = (action or "").strip().title()
	target = (target_doctype or "").strip()
	if action not in ACTIONS:
		frappe.throw(_("{0} is not something Builder can do.").format(action or "?"))
	if target == "Report" or target in TARGETS:
		risk = risk_of(action, target, parse(payload))
	else:
		frappe.throw(
			_("Builder does not change {0}. It can change: {1}.").format(
				target or "?", ", ".join(sorted(TARGETS))
			)
		)
	if action in ("Update", "Delete") and not (target_name or "").strip():
		frappe.throw(_("A {0} step has to name the record it changes.").format(action.lower()))
	if action == "Create" and not parse(payload):
		frappe.throw(_("A create step needs the record to create."))
	# Our own tables are not Builder's business, whatever the allowlist says.
	if target in ("AI Build", "AI Build Step", "AI Assist Settings"):
		frappe.throw(_("Builder cannot change AI Assist itself."))
	return risk
