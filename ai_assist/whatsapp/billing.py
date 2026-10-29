"""Turn metered usage into a statement.

`ai.py` records what was consumed; this decides what it costs. The two are
kept apart on purpose — usage is a fact and must never be rewritten, whereas
a statement is a calculation that may legitimately be re-run against different
plan terms while you are still negotiating them.

Nothing here writes. There is no Invoice doctype yet, and inventing one before
anyone has agreed a plan would be guessing at a commercial shape. A statement
is computed on demand and shown; issuing it is the next decision, not this one.
"""

import frappe
from frappe import _
from frappe.utils import add_days, flt, getdate, now_datetime

# A message is billable when it actually left the gateway. Queued never went,
# Failed never arrived, and Incoming costs us nothing to receive — charging for
# any of those is the sort of line item that loses a customer's trust.
BILLABLE_MESSAGE_STATUSES = ("Sent", "Delivered", "Read")


def _period(from_date, to_date):
	to_date = getdate(to_date or now_datetime())
	from_date = getdate(from_date or add_days(to_date, -30))
	return from_date, to_date


def _plan_for(instance_name):
	plan_name = frappe.db.get_value("WhatsApp Instance", instance_name, "plan")
	if not plan_name:
		return None
	return frappe.db.get_value(
		"Gateway Plan",
		plan_name,
		[
			"name", "currency", "monthly_fee", "included_messages",
			"message_overage_rate", "included_ai_cost", "ai_markup_percent",
		],
		as_dict=True,
	)


@frappe.whitelist()
def statement(instance, from_date=None, to_date=None):
	"""What one tenant owes for a period, broken into lines.

	Returns the working, not just a total — every figure a customer might
	query (how many messages, which were excluded, what the allowance was) is
	in the response, because a bill you cannot explain is a bill you end up
	crediting.
	"""
	frappe.only_for("System Manager")
	from_date, to_date = _period(from_date, to_date)
	params = {"instance": instance, "from_date": from_date, "to_date": add_days(to_date, 1)}

	inst = frappe.db.get_value(
		"WhatsApp Instance", instance, ["name", "label", "billing_starts_on"], as_dict=True
	)
	if not inst:
		frappe.throw(_("Unknown instance."))

	placeholders = ", ".join(["%s"] * len(BILLABLE_MESSAGE_STATUSES))
	msg = frappe.db.sql(
		f"""SELECT
		      SUM(CASE WHEN direction = 'Outgoing' AND status IN ({placeholders})
		               THEN 1 ELSE 0 END) AS billable,
		      SUM(CASE WHEN direction = 'Outgoing' AND status = 'Failed'
		               THEN 1 ELSE 0 END) AS failed,
		      SUM(CASE WHEN direction = 'Incoming' THEN 1 ELSE 0 END) AS incoming,
		      COUNT(*) AS total
		    FROM `tabWhatsApp Message`
		    WHERE instance = %s AND creation >= %s AND creation < %s""",
		tuple(BILLABLE_MESSAGE_STATUSES) + (instance, from_date, add_days(to_date, 1)),
		as_dict=True,
	)[0]

	ai = frappe.db.sql(
		"""SELECT COUNT(*) AS calls,
		          COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
		          COALESCE(SUM(cost), 0) AS provider_cost,
		          SUM(CASE WHEN rated = 0 THEN 1 ELSE 0 END) AS unrated
		   FROM `tabAI Usage Event`
		   WHERE instance = %(instance)s
		     AND occurred_on >= %(from_date)s AND occurred_on < %(to_date)s""",
		params,
		as_dict=True,
	)[0]

	plan = _plan_for(instance)
	lines = []

	# A period wholly before billing starts is metered but not charged.
	not_yet_billable = bool(inst.billing_starts_on) and getdate(inst.billing_starts_on) > to_date

	if plan and not not_yet_billable:
		if flt(plan.monthly_fee):
			lines.append(
				{"label": "Subscription", "detail": plan.name,
				 "qty": 1, "rate": flt(plan.monthly_fee), "amount": flt(plan.monthly_fee)}
			)

		billable = int(msg.billable or 0)
		over = max(0, billable - int(plan.included_messages or 0))
		if over and flt(plan.message_overage_rate):
			lines.append({
				"label": "Messages over allowance",
				"detail": f"{billable} sent, {int(plan.included_messages or 0)} included",
				"qty": over, "rate": flt(plan.message_overage_rate),
				"amount": over * flt(plan.message_overage_rate),
			})

		# Markup applies to the whole provider cost; the allowance is then
		# deducted from the marked-up figure, so "included" means what the
		# customer sees rather than what we paid.
		marked_up = flt(ai.provider_cost) * (1 + flt(plan.ai_markup_percent) / 100.0)
		chargeable_ai = max(0.0, marked_up - flt(plan.included_ai_cost))
		if chargeable_ai:
			lines.append({
				"label": "AI usage over allowance",
				"detail": f"{int(ai.calls or 0)} calls, {int(ai.tokens or 0)} tokens",
				"qty": 1, "rate": chargeable_ai, "amount": chargeable_ai,
			})

	return {
		"instance": inst.name,
		"label": inst.label,
		"from_date": str(from_date),
		"to_date": str(to_date),
		"plan": plan,
		"not_yet_billable": not_yet_billable,
		"billing_starts_on": str(inst.billing_starts_on) if inst.billing_starts_on else None,
		"messages": msg,
		"ai": ai,
		"lines": lines,
		"total": sum(flt(l["amount"]) for l in lines),
		"currency": (plan or {}).get("currency") or "USD",
	}


@frappe.whitelist()
def billing_overview(from_date=None, to_date=None):
	"""Every instance's position for a period, in a fixed number of queries.

	Deliberately NOT a loop calling statement() per instance: that grows one
	round trip per tenant and is the exact shape that has bitten this codebase
	before. Three aggregates are grouped in SQL and joined in Python, so adding
	tenants costs rows, not queries. `statement()` stays the detailed,
	explainable view for one tenant.
	"""
	frappe.only_for("System Manager")
	from_date, to_date = _period(from_date, to_date)
	params = {"from_date": from_date, "to_date": add_days(to_date, 1)}

	instances = frappe.get_all(
		"WhatsApp Instance",
		fields=["name", "label", "plan", "billing_starts_on"],
		order_by="name",
	)
	if not instances:
		return {"from_date": str(from_date), "to_date": str(to_date),
		        "rows": [], "grand_total": 0, "unplanned": []}

	placeholders = ", ".join(["%s"] * len(BILLABLE_MESSAGE_STATUSES))
	msg_rows = frappe.db.sql(
		f"""SELECT instance,
		           SUM(CASE WHEN direction = 'Outgoing' AND status IN ({placeholders})
		                    THEN 1 ELSE 0 END) AS billable
		    FROM `tabWhatsApp Message`
		    WHERE creation >= %s AND creation < %s
		    GROUP BY instance""",
		tuple(BILLABLE_MESSAGE_STATUSES) + (from_date, add_days(to_date, 1)),
		as_dict=True,
	)
	msgs = {r.instance: r for r in msg_rows}

	ai_rows = frappe.db.sql(
		"""SELECT instance, COUNT(*) AS calls,
		          COALESCE(SUM(cost), 0) AS provider_cost
		   FROM `tabAI Usage Event`
		   WHERE occurred_on >= %(from_date)s AND occurred_on < %(to_date)s
		   GROUP BY instance""",
		params,
		as_dict=True,
	)
	ais = {r.instance: r for r in ai_rows}

	plans = {
		p.name: p
		for p in frappe.get_all(
			"Gateway Plan",
			fields=[
				"name", "currency", "monthly_fee", "included_messages",
				"message_overage_rate", "included_ai_cost", "ai_markup_percent",
			],
		)
	}

	rows = []
	for inst in instances:
		plan = plans.get(inst.plan)
		m = msgs.get(inst.name) or {}
		a = ais.get(inst.name) or {}
		billable = int(m.get("billable") or 0)
		provider_cost = flt(a.get("provider_cost"))

		not_yet = bool(inst.billing_starts_on) and getdate(inst.billing_starts_on) > to_date
		total = 0.0
		if plan and not not_yet:
			total += flt(plan.monthly_fee)
			over = max(0, billable - int(plan.included_messages or 0))
			total += over * flt(plan.message_overage_rate)
			marked_up = provider_cost * (1 + flt(plan.ai_markup_percent) / 100.0)
			total += max(0.0, marked_up - flt(plan.included_ai_cost))

		rows.append({
			"instance": inst.name,
			"label": inst.label,
			"plan": plan,
			"not_yet_billable": not_yet,
			"messages": {"billable": billable},
			"ai": {"calls": int(a.get("calls") or 0), "provider_cost": provider_cost},
			"total": total,
			"currency": (plan or {}).get("currency") or "USD",
		})

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"rows": rows,
		"grand_total": sum(flt(r["total"]) for r in rows),
		"unplanned": [r["instance"] for r in rows if not r["plan"]],
	}
