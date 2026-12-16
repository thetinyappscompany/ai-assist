# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Typing into the form a person is looking at.

Ask for an order and the old way made a draft out of sight, then showed it.
This is the other way: the form opens in front of the person and fills in while
they watch, as if somebody quick were typing it. Nothing is saved. They can
stop it, correct it by saying so, change a field by hand, and the Save button
stays theirs. The form does its own work as each value lands, the same work it
does for a person: prices, taxes, addresses and totals come from the form's own
scripts and this site's own rules, not from anything decided upstream.

Two things pass through here, and both are checked on the way.

What is on the screen goes up with the question, so that "make it 12" can mean
the form that is open. It is the person's own form from their own browser, cut
to a shape and a size before it leaves.

What to type comes back, and is a request and nothing more. Before any of it
reaches the browser it is held to this site's own rules, as the person asking:
a document type they may create, fields that exist, that are not hidden or
read-only, at a permission level they may write, and Link values that name a
real record. Anything else is left out and said so. There is no step here that
saves, submits, cancels or deletes: the vocabulary has no word for it.
"""

import frappe
from frappe import _
from frappe.utils import cint

# How much one turn may type, and how much of a screen is sent up.
MAX_STEPS = 120
MAX_TEXT = 1000
SEEN_VALUES = 40
SEEN_TABLES = 6
SEEN_ROWS = 25
SEEN_ROW_FIELDS = 8
SEEN_TEXT = 140

# Field types nothing is typed into: layout, buttons, and things that are not text.
NOT_TYPED = {
	"Section Break",
	"Column Break",
	"Tab Break",
	"HTML",
	"Button",
	"Heading",
	"Fold",
	"Image",
	"Attach",
	"Attach Image",
	"Password",
	"Signature",
	"Geolocation",
	"Table",
	"Table MultiSelect",
	"Read Only",
}
# Never set from here, whatever the schema says.
NEVER_TYPED = {
	"name",
	"owner",
	"creation",
	"modified",
	"modified_by",
	"docstatus",
	"idx",
	"parent",
	"parenttype",
	"parentfield",
	"amended_from",
	"workflow_state",
	"naming_series",
}


def _plain(value, limit):
	if isinstance(value, bool):
		return 1 if value else 0
	if isinstance(value, (int, float)):
		return value
	return " ".join(str(value if value is not None else "").split())[:limit]


def _scalars(given, most, limit):
	out = {}
	for field, value in list((given or {}).items())[:most] if isinstance(given, dict) else []:
		if isinstance(value, (str, int, float, bool)) and value not in ("", None):
			out[str(field)[:60]] = _plain(value, limit)
	return out


def seen(raw):
	"""What the browser says is on screen, cut to a shape and a size.

	Returns None when the caller has no screen to type on, so nothing upstream
	offers to. A screen with no form open is an empty dict.
	"""
	if not isinstance(raw, dict):
		return None
	doctype = _plain(raw.get("doctype"), SEEN_TEXT)
	if not doctype or not frappe.db.exists("DocType", doctype):
		return {}
	rows = raw.get("rows") if isinstance(raw.get("rows"), dict) else {}
	return {
		"doctype": doctype,
		"name": _plain(raw.get("name"), SEEN_TEXT),
		"is_new": 1 if raw.get("is_new") else 0,
		"unsaved": 1 if raw.get("unsaved") else 0,
		"docstatus": raw.get("docstatus") if raw.get("docstatus") in (0, 1, 2) else 0,
		"values": _scalars(raw.get("values"), SEEN_VALUES, SEEN_TEXT),
		"rows": {
			str(table)[:60]: [
				_scalars(row, SEEN_ROW_FIELDS, SEEN_TEXT)
				for row in (given if isinstance(given, list) else [])[:SEEN_ROWS]
			]
			for table, given in list(rows.items())[:SEEN_TABLES]
		},
	}


class _Checked:
	"""One turn's steps, as they pass or fail this site's rules."""

	def __init__(self):
		self.steps = []
		self.skipped = []

	def skip(self, why):
		if why not in self.skipped:
			self.skipped.append(why)

	def add(self, step):
		if len(self.steps) < MAX_STEPS:
			self.steps.append(step)
		else:
			self.skip(_("That was more than can be typed in one go. The rest was left out."))


def _may_type(meta, field, levels, out):
	"""The field, if this person may type into it on this form. Says why not otherwise."""
	df = meta.get_field(field) if isinstance(field, str) else None
	if not df or field in NEVER_TYPED or df.fieldtype in NOT_TYPED:
		out.skip(_("{0} has no field {1} that can be typed into.").format(_(meta.name), field))
		return None
	if cint(df.hidden) or cint(df.read_only) or cint(df.permlevel) not in levels:
		out.skip(_("{0} cannot be changed here.").format(_(df.label or field)))
		return None
	return df


def _value(df, value, out):
	"""The value as it can be typed. None when it cannot."""
	if isinstance(value, bool):
		value = 1 if value else 0
	if value is None:
		value = ""
	if not isinstance(value, (str, int, float)):
		out.skip(_("{0} takes one plain value.").format(_(df.label or df.fieldname)))
		return None
	if isinstance(value, str):
		value = value[:MAX_TEXT]
	if df.fieldtype == "Link" and value and df.options:
		# The form would refuse it anyway, after the person had watched it
		# appear. Refused here, it is never shown as if it were true.
		if not frappe.db.exists(df.options, value):
			out.skip(_("{0} was not found under {1}.").format(value, _(df.options)))
			return None
	return value


def _fields(meta, values, levels, out, whole=False):
	"""{field: value} -> [(field, label, value)] for what may be typed.

	`whole` is for a table row: a row is typed complete or not at all. A line
	with a quantity and no item is worse than no line.
	"""
	kept = []
	for field, value in (values or {}).items() if isinstance(values, dict) else []:
		df = _may_type(meta, field, levels, out)
		value = _value(df, value, out) if df else None
		if value is None:
			if whole:
				return []
			continue
		kept.append((df.fieldname, df.label or df.fieldname, value, df.fieldtype != "Link"))
	# Who and what before how many and how much: choosing a customer or an item
	# is what makes the form fetch a price, and a price the person stated has to
	# land after that or it would be overwritten.
	kept.sort(key=lambda k: k[3])
	return [k[:3] for k in kept]


def _table(meta, table, levels, out):
	"""A table of this form the person may add to. Returns (field, child meta) or (None, None)."""
	df = meta.get_field(table) if isinstance(table, str) else None
	if not df or df.fieldtype != "Table" or not df.options:
		out.skip(_("{0} has no table {1}.").format(_(meta.name), table))
		return None, None
	if cint(df.hidden) or cint(df.read_only) or cint(df.permlevel) not in levels:
		out.skip(_("{0} cannot be changed here.").format(_(df.label or table)))
		return None, None
	return df, frappe.get_meta(df.options)


def _row(meta, table, values, levels, out):
	df, child = _table(meta, table, levels, out)
	if not df:
		return None
	# A child table's own fields are written at the level of the table.
	kept = _fields(child, values, set(range(10)), out, whole=True)
	if not kept:
		return None
	return {
		"table": df.fieldname,
		"label": df.label or df.fieldname,
		"values": [{"field": f, "label": label, "value": v} for f, label, v in kept],
	}


def _a_form_they_may_fill(doctype, out):
	"""The doctype's meta when a form of it may be typed into by this person."""
	if not isinstance(doctype, str) or not frappe.db.exists("DocType", doctype):
		out.skip(_("{0} is not a document type on this site.").format(doctype))
		return None
	meta = frappe.get_meta(doctype)
	if cint(meta.istable) or cint(meta.issingle):
		out.skip(_("{0} is not something that is filled in as a form of its own.").format(_(doctype)))
		return None
	return meta


def steps(plan):
	"""What the supplier asked to have typed, held to this site's rules.

	Returns {"steps": [...], "skipped": [...]}. Each step is one small thing the
	browser does to the open form: open a new one, set a field, add a row,
	change a row, remove a row. Nothing else is a step.
	"""
	out = _Checked()
	for part in plan if isinstance(plan, list) else []:
		if not isinstance(part, dict):
			continue
		meta = _a_form_they_may_fill(part.get("doctype"), out)
		if not meta:
			continue
		doctype = meta.name

		if part.get("op") == "new":
			if not frappe.has_permission(doctype, "create"):
				out.skip(_("You do not have permission to create a {0}.").format(_(doctype)))
				continue
			levels = set(meta.get_permlevel_access("write"))
			out.add({"op": "new", "doctype": doctype})
			for field, label, value in _fields(meta, part.get("values"), levels, out):
				out.add({"op": "set", "field": field, "label": label, "value": value})
			rows = part.get("rows") if isinstance(part.get("rows"), dict) else {}
			for table, given in rows.items():
				for values in given if isinstance(given, list) else []:
					row = _row(meta, table, values, levels, out)
					if row:
						out.add({"op": "row", **row})

		elif part.get("op") == "change":
			name = part.get("name") if isinstance(part.get("name"), str) else ""
			saved = bool(name) and frappe.db.exists(doctype, name)
			if saved:
				doc = frappe.get_doc(doctype, name)
				if cint(doc.docstatus) != 0 or not doc.has_permission("write"):
					out.skip(_("{0} {1} cannot be changed.").format(_(doctype), name))
					continue
			elif not frappe.has_permission(doctype, "create"):
				out.skip(_("You do not have permission to create a {0}.").format(_(doctype)))
				continue
			levels = set(meta.get_permlevel_access("write"))
			# Said with every step, so the browser types only into the form
			# this was meant for and not whichever one is open by then.
			on = {"doctype": doctype, "name": name}
			for field, label, value in _fields(meta, part.get("set"), levels, out):
				out.add({"op": "set", "field": field, "label": label, "value": value, "on": on})
			for change in part.get("set_rows") if isinstance(part.get("set_rows"), list) else []:
				if not isinstance(change, dict) or cint(change.get("row")) < 1:
					continue
				row = _row(meta, change.get("table"), change.get("values"), levels, out)
				if row:
					out.add({"op": "row_set", "row": cint(change.get("row")), "on": on, **row})
			# Highest row first, so removing one does not renumber the next.
			removes = [
				c
				for c in (part.get("remove_rows") if isinstance(part.get("remove_rows"), list) else [])
				if isinstance(c, dict) and cint(c.get("row")) >= 1
			]
			for change in sorted(removes, key=lambda c: -cint(c.get("row"))):
				df, _child = _table(meta, change.get("table"), levels, out)
				if df:
					out.add(
						{
							"op": "row_remove",
							"table": df.fieldname,
							"label": df.label or df.fieldname,
							"row": cint(change.get("row")),
							"on": on,
						}
					)
			adds = part.get("add_rows") if isinstance(part.get("add_rows"), dict) else {}
			for table, given in adds.items():
				for values in given if isinstance(given, list) else []:
					row = _row(meta, table, values, levels, out)
					if row:
						out.add({"op": "row", "on": on, **row})
	return {"steps": out.steps, "skipped": out.skipped[:8]}
