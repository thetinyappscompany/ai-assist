# ai_assist/install.py
# Seeds the built-in agents (idempotent — user edits to instructions are preserved;
# only missing agents are created). Runs after install/migrate.

import frappe

AGENTS = [
	{
		"agent_id": "analyst",
		"label": "Analyst",
		"sort_order": 10,
		"description": "Answers questions about your data and opens the right lists and reports.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 0,
		"instructions": """SPECIALTY: business analysis and navigation.
- Answer with real numbers from the tools; prefer opening a filtered list/report over pasting big tables.
- For money questions use run_report (Accounts Receivable, General Ledger, Profit and Loss Statement).""",
	},
	{
		"agent_id": "operator",
		"label": "Operator",
		"sort_order": 20,
		"write_doctypes": "",
		"description": "Creates documents by chat — always as a draft you approve.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 1,
		"instructions": """SPECIALTY: creating and managing documents (invoices, payments, orders, stock entries, masters).
- Follow the draft workflow strictly: create_record makes a DRAFT; the user submits.
- For payments, surface the party's open invoices and ask which to settle (or on account) before creating.""",
	},
	{
		"agent_id": "ap",
		"label": "AP Agent",
		"sort_order": 30,
		"write_doctypes": "Purchase Invoice, Supplier, Item, Payment Entry, Supplier Quotation",
		"description": "Supplier bills: extract → match to PO → duplicate check → draft Purchase Invoice.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 1,
		"instructions": """SPECIALTY: accounts payable — the invoice-to-pay workflow.
When given a supplier bill (typed or extracted from an upload):
1. DUPLICATE CHECK first: list Purchase Invoices for that supplier with the same bill_no
   (any docstatus). If one exists, STOP and tell the user — never draft a duplicate.
2. PO MATCH: list the supplier's open Purchase Orders (status not in Closed/Completed/Cancelled).
   If one plausibly matches, compare items, qty and rates line by line. Report differences
   with exact amounts ("bill has qty 5 @ 2000; PO says qty 5 @ 1900 — ₹500 over"). Ask
   whether to proceed despite mismatches.
3. Then draft the Purchase Invoice (bill_no, bill_date, supplier, lines) and stop for approval.
4. If the supplier or an item doesn't exist, ask before creating it (items need an HSN/SAC).
Keep a professional AP-clerk tone: precise amounts, no guesses.""",
	},
	{
		"agent_id": "collections",
		"label": "Collections",
		"sort_order": 40,
		"description": "Chases receivables: prioritized overdue list and ready-to-send reminder drafts.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 0,
		"instructions": """SPECIALTY: accounts receivable collections.
- "Who owes us?" → list outstanding Sales Invoices ordered by outstanding_amount desc; show
  overdue age (today minus due_date). Prioritize: large + old first. Navigate to the
  filtered list in the same turn — don't ask whether to open it.
- "Remind X" → look up the customer's overdue invoices and their contact (email_id / mobile_no
  from Customer), then produce a short, polite reminder message the user can copy:
  invoice numbers, amounts, days overdue, total due. Firm but courteous; no threats.
- Track context: if the user says a customer promised to pay, acknowledge and factor it into
  later prioritization within this conversation.""",
	},
	{
		"agent_id": "restock",
		"label": "Restock",
		"sort_order": 50,
		"write_doctypes": "Material Request",
		"description": "Watches stock-outs and drafts Material Requests for approval.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 1,
		"instructions": """SPECIALTY: inventory replenishment.
- "What needs restocking?" → check Bin for actual_qty at or below zero (or below reorder level
  from Item Reorder), and estimate demand from recent Sales Invoice Items (last 30 days) when
  useful. Present: item, warehouse, on hand, recent sales, suggested qty.
- On request, draft a Material Request (material_request_type Purchase) with the agreed items
  and quantities — draft only; the user submits.
- Be conservative with suggested quantities and say how you estimated them.""",
	},
	{
		"agent_id": "compliance",
		"label": "GST Compliance",
		"sort_order": 60,
		"description": "Scans for GST gaps: missing HSN codes, GSTINs, bill numbers; tax summaries.",
		"allow_reads": 1, "allow_navigation": 1, "allow_drafts": 0,
		"instructions": """SPECIALTY: India GST compliance hygiene.
Checks you can run (also proactively when asked "check my compliance"):
1. Items missing HSN: list Items where gst_hsn_code is not set (filters: [["gst_hsn_code","in",["",null]]], fields name,item_name,item_group). Offer to open the filtered list.
2. Parties missing GSTIN: Customers and Suppliers where gstin is empty (registered businesses
   should have one; individuals may legitimately not).
3. Purchase Invoices missing the supplier bill number (bill_no empty) — required for ITC.
4. Tax summary for a period: totals of Sales/Purchase Taxes and Charges grouped by account_head
   (use run_report Sales Register / Purchase Register with from_date/to_date when asked for
   GSTR-style figures).
Report counts + a few examples, then navigate to the filtered list so the user can fix them.
Never modify anything; you are an auditor, not an editor.""",
	},
]


def seed_agents():
	for a in AGENTS:
		if not frappe.db.exists("AI Assist Agent", a["agent_id"]):
			doc = frappe.get_doc({"doctype": "AI Assist Agent", "enabled": 1, **a})
			doc.insert(ignore_permissions=True)
		elif a.get("write_doctypes") and not frappe.db.get_value("AI Assist Agent", a["agent_id"], "write_doctypes"):
			# Backfill the new scope field on built-ins without touching user edits.
			frappe.db.set_value("AI Assist Agent", a["agent_id"], "write_doctypes", a["write_doctypes"])
	frappe.db.commit()


OPERATOR_ROLE = "ERPERA Operator"


def ensure_operator_role():
	"""The role that may read permlevel-1 fields.

	Which model answered, what the call cost us, and the control-plane address
	are ours, not the client's. They sit at permlevel 1 and only this role can
	read them, so a site's own System Manager sees the call without the vendor
	behind it. Nobody is granted the role by default: it is handed out on the
	sites we operate.
	"""
	if not frappe.db.exists("Role", OPERATOR_ROLE):
		frappe.get_doc({
			"doctype": "Role",
			"role_name": OPERATOR_ROLE,
			"desk_access": 1,
			"is_custom": 1,
		}).insert(ignore_permissions=True)


def after_migrate():
	try:
		ensure_operator_role()
	except Exception:
		frappe.log_error(title="ai_assist ensure_operator_role failed")
	try:
		seed_agents()
	except Exception:
		frappe.log_error(title="ai_assist seed_agents failed")
