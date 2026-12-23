# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A form held for somebody who has no screen to see it on.

In the Desk a form fills in while the person watches and Save is their own
button. On WhatsApp there is no form to watch and no button, so the form is
held here, on this site, for the one person who asked for it. After every
change the whole of it is written back to them: who it is for, each line, and
the prices, taxes and totals this ERP worked out. Those figures come from this
site's own code and nowhere else. Nothing is saved while they read and correct.

It is saved when they say so, and only as it was last shown to them. A form
that changed in the same message is shown again instead: what a person agrees
to is what they have read. Saving is an ordinary insert, as the person who
asked, under this site's own permissions and validation, and it never submits.

What may go into the form is decided by ai_assist.live, the same checks as for
a form typed on a screen. Nothing here trusts what was asked for upstream.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt, now_datetime, strip_html, time_diff_in_seconds

from ai_assist import live

# How long a form waits to be saved. Past this it is forgotten, so that a "yes"
# an hour later cannot save something nobody is looking at any more.
TTL = 30 * 60
MAX_VALUES = 60
MAX_ROWS = 50
SHOWN_ROWS = 20
SHOWN_TEXT = 160
MAX_SHOWN = 2600
SAVEPOINT = "ai_assist_form_in_hand"

# What an ERPNext document offers for working itself out without being saved:
# defaults and prices first, then taxes and totals. Read-only work, the same
# the form does on a screen. A document without them is shown as it was typed.
WORKING = ("set_missing_values", "calculate_taxes_and_totals")
# A line of a table that is a thing, a quantity and perhaps a price.
ITEM_FIELDS = {"item_code", "item_name", "qty", "uom", "rate", "amount"}
NOT_ASKED_OF_A_ROW = {"parent", "parenttype", "parentfield", "idx", "name"}


def _key(holder):
	return f"ai_assist:form-in-hand:{holder}"


def get(holder, user):
	"""The form held for this person in this chat, or None.

	It belongs to one ERP user. If the number has since been given to somebody
	else, what the last person was filling in is not theirs to finish.
	"""
	try:
		# Read from where it is kept, every time. The cache also remembers,
		# for the length of one job, what it was last given for a key: asked
		# again before saving, it would hand back the form as it was before
		# the answer was thought about, and a change made meanwhile by the
		# person's next message would be saved over.
		form = frappe.cache().get_value(_key(holder), use_local_cache=False)
	except Exception:
		return None
	if not isinstance(form, dict) or not form.get("doctype"):
		return None
	if form.get("user") != user or not frappe.db.exists("DocType", form["doctype"]):
		drop(holder)
		return None
	if time_diff_in_seconds(now_datetime(), form.get("at") or now_datetime()) > TTL:
		drop(holder)
		return None
	form.setdefault("values", {})
	form.setdefault("rows", {})
	return form


def _put(holder, form):
	left = TTL - cint(time_diff_in_seconds(now_datetime(), form.get("at") or now_datetime()))
	frappe.cache().set_value(_key(holder), form, expires_in_sec=max(left, 60))


def drop(holder):
	try:
		frappe.cache().delete_value(_key(holder))
	except Exception:
		pass


def seen(form):
	"""What goes up with their message: that this chat holds forms, and the one in hand.

	`just_shown` says the last thing this person was sent was this form. Only
	then is a plain "yes" about the form. After any other answer it is not.
	"""
	out = {"held": 1}
	if form:
		out.update(
			live.seen(
				{
					"doctype": form["doctype"],
					"is_new": 1,
					"unsaved": 1,
					"docstatus": 0,
					"values": form["values"],
					"rows": form["rows"],
				}
			)
			or {}
		)
		out["just_shown"] = 1 if form.get("shown") else 0
	return out


def another_answer_went(holder, user):
	"""Something else was said to them since the form was shown."""
	form = get(holder, user)
	if form and form.get("shown"):
		form["shown"] = False
		_put(holder, form)


# ─── Changing it ──────────────────────────────────────────────────────────────


def _apply(form, user, steps, notes):
	"""Carry checked steps into the form in hand. Returns (form, changed, replaced)."""
	changed, replaced, begun = False, None, False

	def note(why):
		if why not in notes:
			notes.append(why)

	for step in steps:
		op = step.get("op")
		if op == "new":
			if form and not begun and (form["values"] or form["rows"]):
				replaced = form["doctype"]
			form = {"doctype": step["doctype"], "user": user, "values": {}, "rows": {}}
			changed = begun = True
			continue
		on = step.get("on")
		if on is not None and (not form or on.get("doctype") != form["doctype"] or on.get("name")):
			note(_("The form that was for is no longer waiting here."))
			continue
		if not form:
			continue
		if op == "set":
			if step["field"] not in form["values"] and len(form["values"]) >= MAX_VALUES:
				note(_("That is more than one form holds here. The rest was left out."))
				continue
			form["values"][step["field"]] = step["value"]
			changed = True
			continue
		rows = form["rows"].setdefault(step.get("table"), [])
		values = {v["field"]: v["value"] for v in step.get("values") or []}
		if op == "row":
			if len(rows) >= MAX_ROWS:
				note(_("That is more lines than one form holds here. The rest was left out."))
				continue
			rows.append(values)
			changed = True
		elif op in ("row_set", "row_remove"):
			at = cint(step.get("row"))
			if not (1 <= at <= len(rows)):
				note(_("{0} has no line {1}.").format(_(step.get("label") or step.get("table")), at))
				continue
			if op == "row_set":
				rows[at - 1].update(values)
			else:
				del rows[at - 1]
			changed = True
	if form:
		form["rows"] = {table: rows for table, rows in form["rows"].items() if rows}
	return form, changed, replaced


# ─── Working it out and showing it ────────────────────────────────────────────


def _build(form):
	"""The document as a new one of this site, with this person's defaults."""
	doc = frappe.new_doc(form["doctype"])
	for field, value in form["values"].items():
		doc.set(field, value)
	for table, rows in form["rows"].items():
		doc.set(table, [])
		for row in rows:
			doc.append(table, dict(row))
	doc.docstatus = 0
	return doc


def _worked_out(form):
	"""The document with what this ERP fills in by itself, and nothing saved.

	Whatever the working touches is rolled back, and a document that cannot be
	worked out is still shown, as it was typed.
	"""
	doc = _build(form)
	frappe.db.savepoint(SAVEPOINT)
	try:
		for step in WORKING:
			work = getattr(doc, step, None)
			if callable(work):
				try:
					work()
				except Exception:
					# Half a form cannot always be priced. It is shown anyway.
					pass
	finally:
		frappe.db.rollback(save_point=SAVEPOINT)
		frappe.clear_messages()
	return doc


def _plain(text, limit=SHOWN_TEXT):
	return " ".join(strip_html(str(text if text is not None else "")).split())[:limit]


def _number(value):
	value = flt(value)
	return str(int(value)) if value == int(value) else f"{value:g}"


def _shown_value(doc, df, parent=None):
	value = doc.get(df.fieldname)
	if df.fieldtype == "Check":
		return _("Yes") if cint(value) else _("No")
	if df.fieldtype in ("Int", "Float", "Percent"):
		return _number(value)
	if df.fieldtype == "Link" and value and df.options:
		title = _title(df.options, value)
		return _plain(f"{title} ({value})" if title else value)
	try:
		return _plain(doc.get_formatted(df.fieldname, parent) if parent else doc.get_formatted(df.fieldname))
	except Exception:
		return _plain(value)


def _title(doctype, name):
	"""What a linked record is called, when this person may read it."""
	try:
		field = frappe.get_meta(doctype).title_field
		if not field or field == "name" or not frappe.has_permission(doctype, "read", name):
			return ""
		title = frappe.db.get_value(doctype, name, field)
		return "" if not title or str(title) == str(name) else str(title)
	except Exception:
		return ""


def _money(row, field, doc):
	try:
		return _plain(row.get_formatted(field, doc))
	except Exception:
		return _number(row.get(field))


def _line(doc, row, typed):
	"""One row of a table, as one line of a message."""
	meta = frappe.get_meta(row.doctype)
	parts = []
	said_already = set()
	if meta.get_field("qty") and (meta.get_field("item_code") or meta.get_field("item_name")):
		code, name = row.get("item_code"), row.get("item_name")
		what = name or code or ""
		if code and name and str(code) != str(name):
			what = f"{name} ({code})"
		line = f"{_plain(what)} × {_number(row.get('qty'))}"  # noqa: RUF001
		if row.get("uom"):
			line += f" {_plain(row.get('uom'), 20)}"
		if (
			meta.get_field("rate")
			and meta.get_field("amount")
			and (flt(row.get("rate")) or flt(row.get("amount")))
		):
			line += f" @ {_money(row, 'rate', doc)} = {_money(row, 'amount', doc)}"
		parts.append(line)
		said_already = ITEM_FIELDS
	for df in meta.fields:
		if (
			df.fieldname in typed
			and df.fieldname not in said_already
			and row.get(df.fieldname) not in (None, "")
		):
			parts.append(f"{_(df.label or df.fieldname)}: {_shown_value(row, df, doc)}")
	return ", ".join(parts)


def _not_filled_in(doc):
	"""Labels of what this ERP marks as required and is still empty."""
	missing = []
	try:
		for field, _why in doc._get_missing_mandatory_fields():
			df = doc.meta.get_field(field)
			missing.append(_(df.label or field) if df else field)
		for row in doc.get_all_children():
			for field, _why in row._get_missing_mandatory_fields():
				if field in NOT_ASKED_OF_A_ROW:
					continue
				df = row.meta.get_field(field)
				label = _(df.label or field) if df else field
				missing.append(_("{0} (line {1})").format(label, row.idx))
	except Exception:
		return []
	return list(dict.fromkeys(missing))[:6]


def _totals(doc):
	meta = doc.meta
	if not meta.get_field("grand_total") or not doc.get("items"):
		return []
	lines = []
	extra = [
		f for f in ("total_taxes_and_charges", "discount_amount") if meta.get_field(f) and flt(doc.get(f))
	]
	if extra and meta.get_field("total"):
		lines.append(f"{_(meta.get_field('total').label)}: {_plain(doc.get_formatted('total'))}")
	for field in extra:
		lines.append(f"{_(meta.get_field(field).label)}: {_plain(doc.get_formatted(field))}")
	lines.append(f"*{_(meta.get_field('grand_total').label)}: {_plain(doc.get_formatted('grand_total'))}*")
	return lines


def _shown(form, doc):
	"""The form as a message: what was asked for, and what this ERP made of it."""
	meta = doc.meta
	lines = ["*{0}* · {1}".format(_(form["doctype"]), _("not saved"))]
	for df in meta.fields:
		if df.fieldname in form["values"] and doc.get(df.fieldname) not in (None, ""):
			lines.append(f"{_(df.label or df.fieldname)}: {_shown_value(doc, df)}")
	for table, typed_rows in form["rows"].items():
		df = meta.get_field(table)
		rows = doc.get(table) or []
		if not df or not rows:
			continue
		lines += ["", f"*{_(df.label or table)}*"]
		for at, row in enumerate(rows[:SHOWN_ROWS], 1):
			typed = typed_rows[at - 1] if at <= len(typed_rows) else {}
			lines.append(f"{at}. {_line(doc, row, typed)}")
		if len(rows) > SHOWN_ROWS:
			lines.append(_("… and {0} more lines").format(len(rows) - SHOWN_ROWS))
	totals = _totals(doc)
	if totals:
		lines += ["", *totals]
	return "\n".join(lines)[:MAX_SHOWN]


def _as_typed(form):
	"""The form as it was asked for, when this ERP could not work it out to show it."""
	meta = frappe.get_meta(form["doctype"])
	lines = ["*{0}* · {1}".format(_(form["doctype"]), _("not saved"))]
	for field, value in form["values"].items():
		df = meta.get_field(field)
		lines.append(f"{_(df.label or field) if df else field}: {_plain(value)}")
	for table, rows in form["rows"].items():
		df = meta.get_field(table)
		lines += ["", f"*{_(df.label or table) if df else table}*"]
		for at, row in enumerate(rows[:SHOWN_ROWS], 1):
			lines.append(f"{at}. " + ", ".join(f"{f}: {_plain(v)}" for f, v in row.items()))
	return "\n".join(lines)[:MAX_SHOWN]


def _show(form, notes, said="", replaced=None, asked_to_save=False):
	parts = []
	if said:
		parts.append(said)
	if replaced:
		parts.append(_("The {0} you had not saved was dropped.").format(_(replaced)))
	try:
		doc = _worked_out(form)
		parts.append(_shown(form, doc))
		missing = _not_filled_in(doc)
	except Exception:
		# Shown as it was typed is better than not shown. Saving it will still
		# be this ERP's own save, with every check it makes.
		frappe.log_error(
			title="A form in hand could not be worked out", message=frappe.get_traceback()[:2000]
		)
		parts.append(_as_typed(form))
		missing = []
	after = []
	if missing:
		after.append(_("Not filled in yet: {0}").format(", ".join(missing)))
	if notes:
		after.append(_("Left out: {0}").format(" ".join(notes)))
	if after:
		parts.append("\n".join(after))
	kept_as = _("as a draft") if cint(frappe.get_meta(form["doctype"]).is_submittable) else _("in your ERP")
	if asked_to_save:
		parts.append(
			_(
				"It has just changed, so I have not saved it. Check it, then reply *save* to keep it {0}."
			).format(kept_as)
		)
	else:
		parts.append(
			_("Reply *save* to keep it {0}, tell me what to change, or reply *drop* to forget it.").format(
				kept_as
			)
		)
	return "\n\n".join(parts)


# ─── Saving it ────────────────────────────────────────────────────────────────


def _saving(holder):
	return frappe.cache().make_key(f"ai_assist:form-saving:{holder}")


def _first_to_save(holder):
	"""True for one caller at a time, so "save" sent twice saves once."""
	try:
		# One step that both asks and takes, which set_value cannot do. The key
		# is made by make_key, so it is this site's own and no other site's.
		cache, key = frappe.cache(), _saving(holder)  # nosemgrep: frappe-cache-breaks-multitenancy
		return bool(cache.set(key, 1, nx=True, ex=60))
	except Exception:
		return True


def _done_saving(holder):
	try:
		frappe.cache().delete(_saving(holder))
	except Exception:
		pass


def _why_not(error):
	"""Why this ERP refused, in its own words, as plain text."""
	said = []
	try:
		for message in frappe.get_message_log():
			text = message.get("message") if isinstance(message, dict) else message
			if text:
				said.append(_plain(text, 300))
	except Exception:
		pass
	frappe.clear_messages()
	if isinstance(error, frappe.PermissionError):
		return _("You do not have permission to save this.")
	return (said[-1] if said else "") or _plain(error, 300) or _("It gave no reason.")


def _keep(holder, user):
	"""Save the form in hand as the person asking. Never submits."""
	if not _first_to_save(holder):
		return _("That is already being saved.")
	try:
		# Read again now that nobody else can be saving it: a second "save"
		# that was waiting finds the form gone, not a second copy to make.
		form = get(holder, user)
		if not form:
			return _("That has been saved already.")
		return _insert(holder, form)
	finally:
		_done_saving(holder)


def _insert(holder, form):
	doc = _build(form)
	frappe.db.savepoint(SAVEPOINT)
	try:
		doc.insert()
	except Exception as e:
		frappe.db.rollback(save_point=SAVEPOINT)
		if isinstance(e, frappe.MandatoryError):
			missing = _not_filled_in(_worked_out(form))
			why = _("Not filled in yet: {0}").format(", ".join(missing)) if missing else _why_not(e)
			frappe.clear_messages()
		else:
			why = _why_not(e)
		form["shown"] = True
		_put(holder, form)
		refused = _("Your ERP would not save it: {0}").format(why)
		still_here = _("It is still here. Tell me what to change, or reply *drop* to forget it.")
		return f"{refused}\n\n{still_here}"
	frappe.clear_messages()
	drop(holder)
	what = "*{0} {1}*".format(_(doc.doctype), doc.name)
	if doc.meta.get_field("grand_total") and doc.get("items"):
		what += " · " + _plain(doc.get_formatted("grand_total"))
	if cint(doc.meta.is_submittable):
		return _(
			"Saved {0} as a draft. It is not submitted: someone opens it in ERPNext and submits it."
		).format(what)
	return _("Saved {0}.").format(what)


# ─── One turn ─────────────────────────────────────────────────────────────────


def answer(holder, user, plan, said=""):
	"""What the supplier asked to be done with the form, done under this site's rules.

	Returns the message for the person. `said` is anything the answer itself
	had to say, and is kept in front of the form.
	"""
	parts = [p for p in plan if isinstance(p, dict)] if isinstance(plan, list) else []
	asked = {p.get("op") for p in parts}
	form = get(holder, user)
	had_one = bool(form)

	typed = live.steps([p for p in parts if p.get("op") in ("new", "change")])
	notes = list(typed["skipped"])
	form, changed, replaced = _apply(form, user, typed["steps"], notes)

	if changed and form:
		form["shown"] = True
		form["at"] = now_datetime()
		_put(holder, form)
		return _show(form, notes, said=said, replaced=replaced, asked_to_save="keep" in asked)

	# Nothing was typed, so there is nothing these were left out of.
	left_out = " ".join(notes)
	if not had_one:
		return "\n\n".join(p for p in (said, left_out) if p) or _(
			"There is no form waiting here. Tell me what you would like made."
		)
	if "drop" in asked:
		drop(holder)
		return _("Dropped the {0}. Nothing was saved.").format(_(form["doctype"]))
	if "keep" in asked:
		return _keep(holder, user)
	return "\n\n".join(p for p in (said, left_out) if p) or _("Nothing was changed.")
