# ai_assist/ai/tools.py
# Agent tools. Reads run as the SESSION USER through frappe.get_list/get_doc, so
# Frappe permissions apply naturally. Writes create DRAFTS (docstatus 0) via
# doc.insert() — ERPNext's own validation/defaults run. There is NO submit tool:
# submitting is a separate, user-only API action (the approval gate).

import json

import frappe
from frappe.utils import flt, nowdate

MAX_RESULT_CHARS = 3000
MASTERS = {"Item", "Customer", "Supplier", "Lead", "Contact", "Address"}


def is_submittable(doctype):
	try:
		return bool(frappe.get_meta(doctype).is_submittable)
	except Exception:
		return doctype not in MASTERS


def _truncate(s, label="result too large"):
	if len(s) <= MAX_RESULT_CHARS:
		return s
	return s[:MAX_RESULT_CHARS] + f"\n... [TRUNCATED: {label}]"


def _err(msg):
	return json.dumps({"error": str(msg)[:400]})


def desk_link(doctype, name):
	return f"/app/{doctype.replace(' ', '-').lower()}/{name}"


# ─── Tool definitions (OpenAI dialect) ────────────────────────────────────────

READ_TOOLS = [
	{
		"type": "function",
		"function": {
			"name": "list_documents",
			"description": "List documents of a DocType with filters. ALWAYS pass a fields array.",
			"parameters": {
				"type": "object",
				"properties": {
					"doctype": {"type": "string"},
					"fields": {"type": "array", "items": {"type": "string"}},
					"filters": {"description": "Frappe filters, e.g. [[\"status\",\"=\",\"Overdue\"]]"},
					"order_by": {"type": "string"},
					"limit": {"type": "number"},
				},
				"required": ["doctype"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "get_document",
			"description": "Fetch one document by name (full field values incl. child tables).",
			"parameters": {
				"type": "object",
				"properties": {"doctype": {"type": "string"}, "name": {"type": "string"}},
				"required": ["doctype", "name"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "count_documents",
			"description": "Count documents matching filters.",
			"parameters": {
				"type": "object",
				"properties": {"doctype": {"type": "string"}, "filters": {}},
				"required": ["doctype"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "aggregate",
			"description": (
				"Sum and count matching documents in ONE call. The only correct way to "
				"answer 'what is the total/how much/how many' questions. NEVER add up or "
				"count rows from list_documents: that list is capped and will give a wrong "
				"total. Optionally group_by a field to get a breakdown (e.g. per customer)."
			),
			"parameters": {
				"type": "object",
				"properties": {
					"doctype": {"type": "string"},
					"filters": {"description": "Frappe filters, e.g. [[\"outstanding_amount\",\">\",0]]"},
					"sum_fields": {"type": "array", "items": {"type": "string"},
						"description": "Currency/number fields to total, e.g. [\"outstanding_amount\"]"},
					"group_by": {"type": "string", "description": "Optional field to break the total down by."},
					"limit": {"type": "number", "description": "Max groups to return (default 20)."},
				},
				"required": ["doctype"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "search_link",
			"description": "Fuzzy-search records by name/title (autocomplete). Use to resolve any name the user mentions to a real record.",
			"parameters": {
				"type": "object",
				"properties": {"doctype": {"type": "string"}, "text": {"type": "string"}},
				"required": ["doctype", "text"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "get_doctype_fields",
			"description": "Field schema of a DocType: names, types, required, options. Use before creating a document type you haven't created yet.",
			"parameters": {
				"type": "object",
				"properties": {"doctype": {"type": "string"}},
				"required": ["doctype"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "run_report",
			"description": "Run a standard report (Accounts Receivable, General Ledger, Stock Balance, Profit and Loss Statement, ...). Pass report filters like company / from_date / to_date.",
			"parameters": {
				"type": "object",
				"properties": {"report_name": {"type": "string"}, "filters": {"type": "object"}},
				"required": ["report_name"],
			},
		},
	},
]

NAV_TOOLS = [
	{
		"type": "function",
		"function": {
			"name": "navigate",
			"description": (
				"Navigate the user's ERPNext Desk. Use when the user asks to SHOW/OPEN/SEE records. "
				"Open the real list/form/report with filters applied. You can navigate AND answer "
				"with numbers in the same turn."
			),
			"parameters": {
				"type": "object",
				"properties": {
					"view": {"type": "string", "enum": ["list", "form", "report", "query-report", "new"]},
					"doctype": {"type": "string", "description": "DocType for list/form/new"},
					"name": {"type": "string", "description": "Document name (form view)"},
					"report": {"type": "string", "description": "Report name (query-report view)"},
					"filters": {
						"type": "object",
						"description": 'List filters, e.g. {"outstanding_amount": [">", 0], "status": "Overdue"}',
					},
				},
				"required": ["view"],
			},
		},
	},
]

WRITE_TOOLS = [
	{
		"type": "function",
		"function": {
			"name": "create_record",
			"description": (
				"Create a document. Transactions (invoices, payments, orders, stock entries...) are created as "
				"DRAFTS the user must submit; you cannot submit. Masters (Item/Customer/Supplier/Lead) are live "
				"on create. For item documents pass items:[{item_code,qty,rate}]. For Payment Entry pass "
				"payment_type, party_type, party, paid_amount, mode_of_payment. Accounts and invoice "
				"allocation are resolved automatically."
			),
			"parameters": {
				"type": "object",
				"properties": {"doctype": {"type": "string"}, "data": {"type": "object"}},
				"required": ["doctype", "data"],
			},
		},
	},
	{
		"type": "function",
		"function": {
			"name": "update_record",
			"description": "Update fields on an existing DRAFT document (docstatus 0). Cannot touch submitted documents.",
			"parameters": {
				"type": "object",
				"properties": {
					"doctype": {"type": "string"},
					"name": {"type": "string"},
					"data": {"type": "object"},
				},
				"required": ["doctype", "name", "data"],
			},
		},
	},
]


# ─── Payment Entry enrichment (accounts + FIFO allocation) ────────────────────

def _enrich_payment_entry(doc_dict):
	company = doc_dict.get("company") or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	doc_dict["company"] = company
	party_type = doc_dict.get("party_type") or "Customer"
	payment_type = doc_dict.get("payment_type") or ("Receive" if party_type == "Customer" else "Pay")
	doc_dict["party_type"], doc_dict["payment_type"] = party_type, payment_type
	amount = flt(doc_dict.get("paid_amount") or doc_dict.get("received_amount"))
	doc_dict.setdefault("posting_date", nowdate())

	# Bank/cash account from mode of payment; party account from ERPNext defaults.
	from erpnext.accounts.doctype.journal_entry.journal_entry import get_default_bank_cash_account
	from erpnext.accounts.party import get_party_account

	mop = doc_dict.get("mode_of_payment") or "Cash"
	doc_dict["mode_of_payment"] = mop
	bank = get_default_bank_cash_account(company, "Cash", mode_of_payment=mop, fetch_balance=False) or {}
	party_account = get_party_account(party_type, doc_dict.get("party"), company)
	if payment_type == "Receive":
		doc_dict["paid_from"] = party_account
		doc_dict["paid_to"] = bank.get("account")
	else:
		doc_dict["paid_from"] = bank.get("account")
		doc_dict["paid_to"] = party_account
	for f in ("paid_from", "paid_to"):
		if doc_dict.get(f):
			cur = frappe.db.get_value("Account", doc_dict[f], "account_currency")
			doc_dict[f + "_account_currency"] = cur
	doc_dict.setdefault("source_exchange_rate", 1)
	doc_dict.setdefault("target_exchange_rate", 1)
	doc_dict["paid_amount"] = amount
	doc_dict["received_amount"] = amount

	# FIFO allocation against outstanding invoices unless references already given.
	if not doc_dict.get("references") and not doc_dict.get("_on_account"):
		inv_dt = "Sales Invoice" if party_type == "Customer" else "Purchase Invoice"
		party_field = "customer" if party_type == "Customer" else "supplier"
		invoices = frappe.get_all(
			inv_dt,
			filters=[
				[party_field, "=", doc_dict.get("party")],
				["company", "=", company],
				["docstatus", "=", 1],
				["outstanding_amount", ">", 0],
			],
			fields=["name", "grand_total", "outstanding_amount"],
			order_by="due_date asc, posting_date asc",
			limit_page_length=20,
		)
		remaining, refs = amount, []
		for inv in invoices:
			if remaining <= 0.005:
				break
			alloc = min(remaining, flt(inv.outstanding_amount))
			refs.append(
				{
					"reference_doctype": inv_dt,
					"reference_name": inv.name,
					"total_amount": inv.grand_total,
					"outstanding_amount": inv.outstanding_amount,
					"allocated_amount": round(alloc, 2),
				}
			)
			remaining -= alloc
		if refs:
			doc_dict["references"] = refs
	doc_dict.pop("_on_account", None)
	return doc_dict


def _company_cost_center(company):
	return frappe.db.get_value("Company", company, "cost_center")


def _first_leaf(doctype):
	rows = frappe.get_all(doctype, filters={"is_group": 0}, pluck="name", order_by="creation asc", limit_page_length=1)
	return rows[0] if rows else None


def _enrich(doctype, data):
	"""Fill what a bare insert misses; ERPNext validation handles the rest."""
	company = data.get("company") or frappe.defaults.get_user_default("Company") or frappe.db.get_single_value("Global Defaults", "default_company")
	if doctype == "Payment Entry":
		return _enrich_payment_entry(data)
	if doctype in ("Sales Invoice", "Purchase Invoice", "Quotation", "Sales Order", "Purchase Order", "Delivery Note", "Purchase Receipt", "Stock Entry", "Material Request"):
		data.setdefault("company", company)
	if doctype in ("Sales Invoice", "Purchase Invoice") and company:
		cc = _company_cost_center(company)
		if cc:
			data.setdefault("cost_center", cc)
			for it in data.get("items") or []:
				it.setdefault("cost_center", cc)
	if doctype == "Item":
		data.setdefault("item_group", _first_leaf("Item Group") or "All Item Groups")
		data.setdefault("stock_uom", "Nos")
		if "item_code" not in data and data.get("item_name"):
			data["item_code"] = data["item_name"]
	if doctype == "Customer":
		data.setdefault("customer_group", _first_leaf("Customer Group"))
		data.setdefault("territory", _first_leaf("Territory"))
	if doctype == "Supplier":
		data.setdefault("supplier_group", _first_leaf("Supplier Group"))
	return data


# ─── Executor ─────────────────────────────────────────────────────────────────

def execute_tool(name, args, ctx):
	"""Run one tool call as the session user. Returns a string for the model.

	ctx: dict the agent shares per-conversation (records last_draft)."""
	try:
		if name == "list_documents":
			limit = min(int(args.get("limit") or 20), 50)
			rows = frappe.get_list(
				args["doctype"],
				fields=args.get("fields") or ["name"],
				filters=args.get("filters"),
				order_by=args.get("order_by") or "modified desc",
				limit_page_length=limit,
			)
			# The warning goes FIRST: long results get tail-truncated, so a note
			# after the rows would be cut off in exactly the case that needs it.
			out = {}
			if len(rows) == limit:
				# Without this the model reports the page size as the answer — "50
				# invoices are outstanding" when there are 300. It must be told the
				# list was cut off and where the real number comes from.
				out["truncated"] = True
				out["note"] = (
					f"Cut off at the {limit}-row limit. There are MORE matches. "
					"This is NOT a count. Call aggregate for totals or counts."
				)
			out["returned"] = len(rows)
			out["data"] = rows
			return _truncate(json.dumps(out, default=str, indent=1))

		if name == "get_document":
			doc = frappe.get_doc(args["doctype"], args["name"])
			doc.check_permission("read")
			return _truncate(json.dumps(doc.as_dict(), default=str, indent=1), "use list_documents with fields for less data")

		if name == "count_documents":
			n = frappe.db.count(args["doctype"], args.get("filters"))
			# db.count bypasses row-level perms; keep it for aggregates but verify read perm.
			if not frappe.has_permission(args["doctype"], "read"):
				return _err("no permission")
			return json.dumps({"count": n})

		if name == "aggregate":
			from ai_assist.engine import agg as _agg

			doctype = args["doctype"]
			if not frappe.has_permission(doctype, "read"):
				return _err("no permission")
			filters = args.get("filters")
			sums = args.get("sum_fields") or []
			if args.get("group_by"):
				rows = _agg.group(doctype, filters, args["group_by"],
					sums[0] if sums else None, limit=min(int(args.get("limit") or 20), 50))
				return _truncate(json.dumps({"group_by": args["group_by"], "data": rows}, default=str, indent=1))
			count, totals = _agg.agg(doctype, filters, sums)
			return json.dumps({"count": count, "totals": totals}, default=str)

		if name == "search_link":
			from frappe.desk.search import search_link as _sl

			res = _sl(args["doctype"], args.get("text") or "", page_length=10)
			return json.dumps(res, default=str)

		if name == "get_doctype_fields":
			meta = frappe.get_meta(args["doctype"])
			fields = [
				{
					"fieldname": f.fieldname,
					"fieldtype": f.fieldtype,
					"label": f.label,
					**({"reqd": 1} if f.reqd else {}),
					**({"options": f.options} if f.options else {}),
				}
				for f in meta.fields
				if f.fieldtype not in ("Section Break", "Column Break", "Tab Break", "HTML", "Fold")
			]
			return _truncate(
				json.dumps(
					{
						"doctype": args["doctype"],
						"is_submittable": bool(meta.is_submittable),
						"required": [f["fieldname"] for f in fields if f.get("reqd")],
						"fields": fields,
					},
					indent=1,
				),
				"focus on required",
			)

		if name == "run_report":
			from frappe.desk.query_report import run as run_query_report

			res = run_query_report(args["report_name"], filters=args.get("filters") or {}, ignore_prepared_report=True)
			out = {"columns": [c.get("label") for c in res.get("columns", [])], "rows": (res.get("result") or [])[:20]}
			return _truncate(json.dumps(out, default=str))

		if name == "create_record":
			doctype = args["doctype"]
			allowed = ctx.get("allowed_doctypes")
			if allowed and doctype not in allowed:
				return _err(
					f"This agent may only create: {', '.join(allowed)}. "
					f"Tell the user to switch to the Operator agent to create a {doctype}."
				)
			data = _enrich(doctype, dict(args.get("data") or {}))
			data["doctype"] = doctype
			doc = frappe.get_doc(data)
			doc.insert()  # permission-checked; stays docstatus 0
			link = desk_link(doctype, doc.name)
			draft = is_submittable(doctype)
			if draft:
				ctx["last_draft"] = {"doctype": doctype, "docname": doc.name, "link": link}
			# Always take the user to what was just created (the Desk widget executes this).
			ctx.setdefault("actions", []).append({"type": "form", "doctype": doctype, "name": doc.name})
			total = doc.get("grand_total") or doc.get("paid_amount") or None
			return json.dumps(
				{
					"success": True,
					"doctype": doctype,
					"name": doc.name,
					"link": link,
					"is_draft": draft,
					**({"grand_total": flt(total)} if total else {}),
					"note": "DRAFT created. The user must review and submit. Do NOT claim it is submitted."
					if draft
					else "Master record created (live).",
				}
			)

		if name == "update_record":
			doc = frappe.get_doc(args["doctype"], args["name"])
			if int(doc.docstatus) != 0:
				return _err(f"{args['name']} is submitted. Submitted documents can't be edited.")
			doc.check_permission("write")
			for k, v in (args.get("data") or {}).items():
				doc.set(k, v)
			doc.save()
			return json.dumps({"success": True, "name": doc.name, "link": desk_link(args["doctype"], doc.name)})

		if name == "navigate":
			action = {
				"type": args.get("view") or "list",
				"doctype": args.get("doctype"),
				"name": args.get("name"),
				"report": args.get("report"),
				"filters": args.get("filters") or {},
			}
			ctx.setdefault("actions", []).append(action)
			return json.dumps({"success": True, "note": "Navigation queued. The Desk will open it."})

		return _err(f"unknown tool {name}")
	except frappe.PermissionError:
		return _err("You don't have permission for that.")
	except Exception as e:
		frappe.db.rollback()
		return _err(frappe.get_traceback().splitlines()[-1] if frappe.conf.developer_mode else str(e))
