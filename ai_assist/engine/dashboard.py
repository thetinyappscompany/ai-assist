# ai_assist/engine/dashboard.py
# Dashboard data: today's activity snapshot + business trends. Output shapes mirror
# the Node app's alert-engine.getTodaySummary and dashboard-engine.getDashboardTrends
# so the existing UI renders unchanged.

from datetime import timedelta

import frappe
from frappe.utils import add_days, flt, getdate, nowdate


def _base(filters, company):
	f = list(filters)
	if company:
		f.append(["company", "=", company])
	return f


def _count_sum(doctype, filters, sum_field=None):
	from ai_assist.engine.agg import agg as _qb_agg

	try:
		c, sums = _qb_agg(doctype, filters, [sum_field] if sum_field else [])
		return {"count": c, "total": sums.get(sum_field, 0.0) if sum_field else 0.0}
	except Exception:
		return {"count": 0, "total": 0.0}


def today_summary(company=None):
	t = nowdate()
	return {
		"sales_invoices": _count_sum(
			"Sales Invoice", _base([["docstatus", "=", 1], ["posting_date", "=", t]], company), "grand_total"
		),
		"payments_received": _count_sum(
			"Payment Entry",
			_base([["docstatus", "=", 1], ["posting_date", "=", t], ["payment_type", "=", "Receive"]], company),
			"paid_amount",
		),
		"purchase_orders": _count_sum(
			"Purchase Order", _base([["docstatus", "=", 1], ["transaction_date", "=", t]], company), "grand_total"
		),
		"stock_entries": _count_sum(
			"Stock Entry", _base([["docstatus", "=", 1], ["posting_date", "=", t]], company)
		),
		"new_leads": _count_sum("Lead", [["creation", ">=", f"{t} 00:00:00"]]),
	}


def _daily_trend(doctype, date_field, amt_field, start, company):
	from ai_assist.engine.agg import daily

	rows = daily(doctype, _base([["docstatus", "=", 1], [date_field, ">=", start]], company),
		date_field, amt_field)
	return {str(r["day"]): flt(r["total"]) for r in rows}


def get_dashboard_trends(company=None, days=30):
	days = max(7, min(int(days or 30), 90))
	start = add_days(nowdate(), -days)

	sales_by_day = _daily_trend("Sales Invoice", "posting_date", "grand_total", start, company)
	purch_by_day = _daily_trend("Purchase Invoice", "posting_date", "grand_total", start, company)

	labels, sales, purchase = [], [], []
	d = getdate(start)
	end = getdate(nowdate())
	while d <= end:
		key = str(d)
		labels.append(d.strftime("%d %b"))
		sales.append(sales_by_day.get(key, 0))
		purchase.append(purch_by_day.get(key, 0))
		d = d + timedelta(days=1)

	sales_total = sum(sales)
	purchase_total = sum(purchase)

	# AR aging buckets on outstanding invoices
	t = getdate(nowdate())
	buckets = [("0–30", 0, 30), ("31–60", 31, 60), ("61–90", 61, 90), ("90+", 91, 100000)]
	aging_totals = []
	for _, lo, hi in buckets:
		f = _base(
			[["docstatus", "=", 1], ["outstanding_amount", ">", 0],
				["due_date", "<=", str(t - timedelta(days=lo))],
				["due_date", ">", str(t - timedelta(days=hi + 1))]],
			company,
		)
		from ai_assist.engine.agg import agg as _qb_agg

		_, sums = _qb_agg("Sales Invoice", f, ["outstanding_amount"])
		aging_totals.append(sums["outstanding_amount"])

	from ai_assist.engine.agg import group as _qb_group

	top = _qb_group("Sales Invoice", _base([["docstatus", "=", 1], ["posting_date", ">=", start]], company),
		"customer", "grand_total", limit=5)

	return {
		"window": days,
		"sales_trend": {"labels": labels, "sales": sales, "purchase": purchase},
		"totals": {
			"sales": sales_total,
			"purchase": purchase_total,
			"net": sales_total - purchase_total,
			"receivables": sum(aging_totals),
		},
		"ar_aging": {"labels": [b[0] for b in buckets], "totals": aging_totals},
		"top_customers": [{"label": r["label"], "total": flt(r["total"])} for r in top],
	}
