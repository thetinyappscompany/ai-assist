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
import re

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
	# Words sent out in the company's name, rendered for whoever uses it.
	"Email Template",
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


# A record of an ordinary type can still carry something that runs. A template
# is rendered with the site's own functions in reach: one that calls them can
# change or delete records, or send data out, each time anybody renders it. A
# "depends on" that begins "eval:", and a dashboard's dynamic filters, are
# JavaScript run in the browser of whoever opens the page. A condition is a
# Python expression. Where any of that is in a payload, the step is code, and
# is gated as code, whichever document type happens to hold it.

# What sits between the braces of a template.
_TAG = re.compile(r"{{(.*?)}}|{%(.*?)%}", re.S)
# Statements that pull in or define something that runs.
_TEMPLATE_STATEMENT = re.compile(r"^\s*-?\s*(set|include|import|from|macro|call|extends|filter|do)\b")
# Keys whose value the browser evaluates as written.
_BROWSER_RUNS = ("dynamic_filters_json", "filters_config")
# Keys holding a Python expression the server evaluates.
_CONDITIONS = ("condition", "assign_condition", "unassign_condition", "close_condition")
_MARKUP_RUNS = re.compile(r"<\s*script|<[^>]*\son[a-z]+\s*=|javascript\s*:", re.I)


def _template_runs(text):
	"""True when a template does more than put a named value in a sentence.

	"{{ doc.customer_name }}" and "{% if doc.is_return %}" only read. Anything
	called, or reached by subscript, is a function running.
	"""
	for expression, statement in _TAG.findall(text):
		inside = expression or statement
		if "(" in inside or "[" in inside:
			return True
		if statement and _TEMPLATE_STATEMENT.match(statement):
			return True
	return False


def _empty_json(text):
	try:
		return not json.loads(text)
	except (TypeError, ValueError):
		return False


# The pieces a condition is made of when all it does is compare the document's
# own fields with fixed values: `doc.grand_total > 200000`, `doc.status in
# ("Open", "Overdue")`, `doc.is_return == 1 && !doc.update_stock`.
_PIECE = re.compile(
	r"""\s*(?:
		(?P<text>"[^"\\\n]*"|'[^'\\\n]*')
		| (?P<number>\d+(?:\.\d+)?)
		| (?P<name>[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*)
		| (?P<sign>===|!==|==|!=|>=|<=|&&|\|\||[<>!,()\[\]+\-*/%])
	)""",
	re.X,
)
_WORDS = {"and", "or", "not", "in", "is", "None", "True", "False", "true", "false", "null", "undefined"}


def plain_condition(text):
	"""True when a condition only compares the document's own fields with fixed values.

	Nothing is called, nothing is reached by subscript, and the only thing
	named is `doc` and a field of it. Whatever is not recognised is not plain.
	"""
	text = str(text or "").strip()
	at, before = 0, None
	while at < len(text):
		piece = _PIECE.match(text, at)
		if not piece or piece.end() == at:
			return False
		kind, said = piece.lastgroup, piece.group(piece.lastgroup)
		if kind == "name":
			if said in _WORDS:
				kind = "word"
			elif not (said.startswith("doc.") and said.count(".") == 1):
				return False
		# A bracket straight after a name is a call or a subscript.
		if kind == "sign" and said in "([" and before == "name":
			return False
		at, before = piece.end(), kind
	return True


def runs_something(payload):
	"""True when a record's values, or its rows' values, include something that executes."""
	if isinstance(payload, dict):
		for key, value in payload.items():
			if isinstance(value, str) and value.strip():
				if key in _BROWSER_RUNS and not _empty_json(value):
					return True
				if key in _CONDITIONS:
					if not plain_condition(value):
						return True
					continue
			if runs_something(value):
				return True
		return False
	if isinstance(payload, (list, tuple)):
		return any(runs_something(row) for row in payload)
	if isinstance(payload, str):
		text = payload.strip()
		if text.lower().startswith("eval:"):
			# Shown or hidden by the browser running this. A comparison of the
			# form's own fields is the ordinary use, and all that is let by.
			return not plain_condition(text[5:])
		return bool(_template_runs(text) or _MARKUP_RUNS.search(text))
	return False


def risk_of(action, target_doctype, payload=None):
	"""How dangerous one step is, reading the payload where the doctype alone
	cannot say."""
	target = (target_doctype or "").strip()
	if target == "Report":
		kind = str((payload or {}).get("report_type") or "").strip().lower()
		return CAREFUL if kind in _REPORT_SAFE_TYPES else CODE
	risk = TARGETS.get(target)
	if risk and risk != CODE and runs_something(payload):
		return CODE
	if risk == SAFE and target == "Number Card" and str((payload or {}).get("type") or "") == "Custom":
		# A custom card's figure comes from a method named in the record.
		return CODE
	return risk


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
