# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""What the AI cost, grouped the way the questions actually get asked.

The raw log answers "what happened on this call"; nobody can read a month of it.
This answers the two questions that matter: who is using it, and what are we
paying. Grouping by turn as well as by call matters because one question can
cost several roundtrips — a per-call average flatters the real cost per question.
"""

import frappe
from frappe import _

from ai_assist.install import OPERATOR_ROLE


def _is_operator():
	"""Only we see which vendor answered and what it cost us."""
	return OPERATOR_ROLE in frappe.get_roles()


def execute(filters=None):
	filters = frappe._dict(filters or {})
	return get_columns(filters), get_data(filters)


def get_columns(filters):
	group = filters.get("group_by") or "User"
	operator = _is_operator()
	first = {
		"User": {
			"fieldname": "grp",
			"label": _("User"),
			"fieldtype": "Link",
			"options": "User",
			"width": 220,
		},
		"Model": {"fieldname": "grp", "label": _("Model"), "fieldtype": "Data", "width": 220},
		"Channel": {"fieldname": "grp", "label": _("Channel"), "fieldtype": "Data", "width": 140},
		"Day": {"fieldname": "grp", "label": _("Day"), "fieldtype": "Date", "width": 120},
		"Agent": {"fieldname": "grp", "label": _("Agent"), "fieldtype": "Data", "width": 160},
	}[group]
	cols = [
		first,
		{"fieldname": "turns", "label": _("Questions"), "fieldtype": "Int", "width": 100},
		{"fieldname": "calls", "label": _("Calls"), "fieldtype": "Int", "width": 90},
		{"fieldname": "failed", "label": _("Failed"), "fieldtype": "Int", "width": 90},
		{
			"fieldname": "credits",
			"label": _("Credits Used"),
			"fieldtype": "Float",
			"precision": 2,
			"width": 120,
		},
		{"fieldname": "avg_ms", "label": _("Avg Call (ms)"), "fieldtype": "Int", "width": 120},
	]
	if operator:
		# Tokens are how we buy, not how the customer pays: theirs is credits.
		cols[-1:-1] = [
			{"fieldname": "input_tokens", "label": _("Input Tokens"), "fieldtype": "Int", "width": 120},
			{"fieldname": "output_tokens", "label": _("Output Tokens"), "fieldtype": "Int", "width": 130},
			{"fieldname": "cost", "label": _("Cost"), "fieldtype": "Float", "precision": 6, "width": 110},
			{
				"fieldname": "cost_per_turn",
				"label": _("Cost / Question"),
				"fieldtype": "Float",
				"precision": 6,
				"width": 130,
			},
		]
		cols.append({"fieldname": "unrated", "label": _("Unpriced Calls"), "fieldtype": "Int", "width": 130})
	return cols


GROUP_SQL = {
	"User": "user",
	"Model": "model",
	"Channel": "channel",
	"Day": "date(occurred_on)",
	"Agent": "agent",
}


def get_data(filters):
	requested = filters.get("group_by") or "User"
	if requested == "Model" and not _is_operator():
		# Grouping by model names the vendor even with the cost column gone.
		frappe.throw(_("Not permitted to group by model."))
	group = GROUP_SQL[requested]
	where, values = ["1=1"], {}
	if filters.get("from_date"):
		where.append("occurred_on >= %(from_date)s")
		values["from_date"] = filters.from_date
	if filters.get("to_date"):
		where.append("occurred_on < date_add(%(to_date)s, interval 1 day)")
		values["to_date"] = filters.to_date
	# Filtering by model or provider would name the vendor by elimination.
	for f in ("user", "channel") + (("model", "provider") if _is_operator() else ()):
		if filters.get(f):
			where.append(f"`{f}` = %({f})s")
			values[f] = filters.get(f)

	# Only column names from GROUP_SQL and the fixed list above are interpolated. Every value is bound.
	rows = frappe.db.sql(  # nosemgrep: frappe-sql-format-injection
		f"""
		select
			{group} as grp,
			count(distinct coalesce(correlation_id, name)) as turns,
			count(*) as calls,
			sum(case when status = 'Failed' then 1 else 0 end) as failed,
			sum(input_tokens) as input_tokens,
			sum(output_tokens) as output_tokens,
			sum(credits_used) as credits,
			sum(cost) as cost,
			avg(duration_ms) as avg_ms,
			sum(case when rated = 0 then 1 else 0 end) as unrated
		from `tabAI Call Log`
		where {" and ".join(where)}
		group by {group}
		order by cost desc, calls desc
		""",
		values,
		as_dict=True,
	)
	for r in rows:
		# Cost per question, not per call: one question can cost several
		# roundtrips, and the per-call figure makes the product look cheaper
		# than it is.
		r["cost_per_turn"] = round((r.cost or 0) / r.turns, 6) if r.turns else 0
		r["avg_ms"] = int(r.avg_ms or 0)
		if not _is_operator():
			for k in ("input_tokens", "output_tokens", "cost", "cost_per_turn", "unrated"):
				r.pop(k, None)
	return rows
