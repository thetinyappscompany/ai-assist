# ai_assist/engine/agg.py
# Aggregate helpers on frappe.qb (v16 forbids string SQL functions in get_all fields).
# Used for counts/sums/group-bys; row listings still go through frappe.get_list so
# document-level permissions keep applying there.

import frappe
from frappe.query_builder import DocType
from frappe.query_builder.functions import Count, Sum
from frappe.utils import flt


def _apply_filters(q, t, filters):
	for f in filters or []:
		if isinstance(f, (list, tuple)):
			if len(f) == 4:  # [doctype, field, op, value]
				_, field, op, value = f
			else:
				field, op, value = f
		else:
			continue
		col = t[field]
		op = (op or "=").lower()
		if op == "=":
			q = q.where(col == value)
		elif op == "!=":
			q = q.where(col != value)
		elif op == ">":
			q = q.where(col > value)
		elif op == "<":
			q = q.where(col < value)
		elif op == ">=":
			q = q.where(col >= value)
		elif op == "<=":
			q = q.where(col <= value)
		elif op == "in":
			q = q.where(col.isin(list(value)))
		elif op == "not in":
			q = q.where(col.notin(list(value)))
		elif op == "like":
			q = q.where(col.like(value))
	return q


def agg(doctype, filters, sum_fields):
	"""(count, {field: sum}) over doctype+filters."""
	t = DocType(doctype)
	q = frappe.qb.from_(t).select(Count(t.name).as_("_c"))
	for f in sum_fields or []:
		q = q.select(Sum(t[f]).as_(f))
	q = _apply_filters(q, t, filters)
	rows = q.run(as_dict=True)
	row = rows[0] if rows else {}
	return int(row.get("_c") or 0), {f: flt(row.get(f)) for f in (sum_fields or [])}


def group(doctype, filters, group_field, agg_field=None, limit=20, order_desc=True):
	"""Rows of {label, _count, total?} grouped by group_field (sorted in Python —
	ordering by a SQL alias is dialect-fiddly and group counts are small)."""
	t = DocType(doctype)
	q = frappe.qb.from_(t).select(t[group_field].as_("label"), Count(t.name).as_("_count"))
	if agg_field:
		q = q.select(Sum(t[agg_field]).as_("total"))
	q = _apply_filters(q, t, filters).groupby(t[group_field]).limit(500)
	rows = q.run(as_dict=True)
	key = (lambda r: flt(r.get("total"))) if agg_field else (lambda r: r.get("_count") or 0)
	rows.sort(key=key, reverse=order_desc)
	return rows[:limit]


def daily(doctype, filters, date_field, amt_field, limit=400):
	"""Rows of {day, total} grouped by date_field."""
	t = DocType(doctype)
	q = (
		frappe.qb.from_(t)
		.select(t[date_field].as_("day"), Sum(t[amt_field]).as_("total"))
	)
	q = _apply_filters(q, t, filters).groupby(t[date_field]).orderby(t[date_field]).limit(limit)
	return q.run(as_dict=True)
