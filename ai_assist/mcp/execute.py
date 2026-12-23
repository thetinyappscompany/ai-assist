# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Running one connector tool call, here, as the person who authorised it.

This is the only part of the connector that touches data, and it runs in-process
on the site that owns the data: `frappe.get_list` and `doc.insert()`, under the
session the bearer token opened. So Frappe's permissions, user permissions and
role-level field hiding all apply without us asking for them, and a connector
can never see more than its owner can see in the Desk.

Two things are deliberate and should survive any later edit.

There is no submit branch. Not a gated one, not one behind a permission: the
dispatcher below has no path to `doc.submit()` at all. The catalogue this
executor reads comes down from the control plane and is cached on a site where
the customer is Administrator, so if the guarantee lived in that list it would
not be a guarantee. It lives here.

And two small deny lists stand in front of Frappe's permissions rather than
behind them. Their job is not to stop a determined Administrator, who can do all
of this in the Desk anyway. It is to stop a model wandering into this site's own
credentials, or into the doctypes that run code, on its way to answering a
question about invoices.
"""

import hashlib
import json
import re

import frappe
from frappe import _
from frappe.utils import cint, flt, getdate, nowdate

# Generous next to the 3,000 the agent gets: there, the budget is a small
# model's context and our token bill. Here the client brought its own model and
# pays for its own tokens, so the only reason to truncate is to keep one answer
# from being a database dump.
MAX_RESULT_CHARS = 12000

MASTERS = {"Item", "Customer", "Supplier", "Lead", "Contact", "Address"}

# This site's plumbing and other people's passwords. Never read, never written,
# whoever is asking.
SECRET_DOCTYPES = {
	"AI Assist Settings",
	"Connected App",
	"Email Account",
	"OAuth Authorization Code",
	"OAuth Bearer Token",
	"OAuth Client",
	"Social Login Key",
	"Token Cache",
	"User Social Login",
	"Webhook",
	# Records that keep other things' secrets in plain sight: the headers a
	# webhook was sent with, what a payment gateway was told, and whole
	# documents as they were when somebody deleted them.
	"Deleted Document",
	"Integration Request",
	"Webhook Request Log",
}

# Code, schema and identity: the things a connector could use to widen its own
# reach. Readable, because knowing a user's name is ordinary; not writable.
NO_WRITE_DOCTYPES = SECRET_DOCTYPES | {
	"Client Script",
	"Custom Field",
	"Custom Role",
	"DocType",
	"Property Setter",
	"Role",
	"Role Profile",
	"Server Script",
	"User",
	# Who may see and do what. A connector that could write these could give
	# itself, or anybody, the run of the site.
	"Custom DocPerm",
	"DocPerm",
	"DocShare",
	"Module Profile",
	"User Permission",
	"User Type",
	"Workflow",
	# Settings for the whole site, and records that send things out of it or
	# run what is written in them.
	"Auto Email Report",
	"Email Template",
	"Notification",
	"Print Format",
	"Report",
	"Scheduled Job Type",
	"System Settings",
	"Web Form",
	"Web Page",
	"Web Template",
	# Who the assistant takes work from over WhatsApp. An assistant that could
	# add a number to that list could let anyone in.
	"AI Assist WhatsApp Team Member",
}


def _longest_list(payload):
	"""The top-level key holding the most rows, which is what to shed first."""
	best, rows = None, []
	for key, value in payload.items():
		if isinstance(value, list) and len(value) > len(rows):
			best, rows = key, value
	return best, rows


def _fit(payload, hint=None):
	"""Serialise, and if it is too big make it smaller rather than cut it in half.

	A JSON string chopped at a character count is no longer JSON. The model is
	then holding half an object, and it either invents the rest or says it could
	not read the answer; a client trying to total the figures itself gets
	nothing. Dropping whole rows, and saying how many, leaves something that
	still parses and still tells the truth about what is missing.
	"""
	payload = dict(payload) if isinstance(payload, dict) else {"data": payload}
	dropped = 0
	while True:
		text = json.dumps(payload, default=str, indent=1)
		if len(text) <= MAX_RESULT_CHARS:
			return text

		key, rows = _longest_list(payload)
		if not key or len(rows) <= 1:
			return json.dumps(
				{
					"error": "That answer is too large to return.",
					"hint": hint or "Ask for fewer fields, or a narrower filter.",
				}
			)
		keep = max(1, int(len(rows) * 0.7))
		dropped += len(rows) - keep
		payload[key] = rows[:keep]
		payload["truncated"] = True
		payload["note"] = f"{dropped} of the {key} were left out to fit inside one answer. " + (
			hint or "Narrow the request if you need the rest."
		)


def _err(msg):
	return json.dumps({"error": str(msg)[:400]})


def desk_link(doctype, name):
	return f"/app/{doctype.replace(' ', '-').lower()}/{name}"


def is_submittable(doctype):
	try:
		return bool(frappe.get_meta(doctype).is_submittable)
	except Exception:
		return doctype not in MASTERS


# `args` is the arguments object of a tool call, named the way the protocol names it.
def _doctype(args):  # nosemgrep: overusing-args
	dt = (args.get("doctype") or "").strip()
	if not dt:
		raise ValueError(_("doctype is required."))
	if dt in SECRET_DOCTYPES:
		raise PermissionError(
			_("{0} holds credentials and is not available through the connector.").format(dt)
		)
	return dt


# ─── Aggregation ──────────────────────────────────────────────────────────────


def _aggregate(doctype, filters=None, sum_fields=None, group_by=None, limit=20):
	"""A total, a count, or a breakdown, in one query.

	The functions go up in dict form because v16 rejects "sum(x)" as a string in
	SELECT. order_by rejects a function the same way, but takes the name a
	function was given, which is how the groups are ordered. Both of those are
	also true of the REST path the agent uses, so the two channels agree on what
	a total is.
	"""
	sums = [f for f in (sum_fields or []) if f]
	fields = ([group_by] if group_by else []) + [{"COUNT": "*", "as": "_count"}]
	fields += [{"SUM": f, "as": f} for f in sums]
	# Which groups come back is decided before the limit, so they are ordered
	# in the query itself, by the figure they will be ranked on. Ordered only
	# afterwards, a site with more groups than the limit got an arbitrary few
	# of them, ranked, and presented as the largest.
	key = sums[0] if sums else "_count"
	rows = (
		frappe.get_list(
			doctype,
			fields=fields,
			filters=filters,
			group_by=group_by,
			order_by=f"{key} desc" if group_by else None,
			limit_page_length=(limit if group_by else 1),
		)
		or []
	)
	if group_by and rows:
		rows.sort(key=lambda r: abs(flt(r.get(key))), reverse=True)
	return rows


# ─── A report, as it is told ──────────────────────────────────────────────────

REPORT_ROWS = 20


def _column_label(column):
	if isinstance(column, dict):
		return column.get("label") or column.get("fieldname")
	# The older form: "Label:Type/Options:Width".
	return str(column or "").split(":")[0]


def _report_as_told(report_name, res):
	"""A report's result in the order that survives being cut short.

	A long report is shortened, and what is shortened is the end. The figures
	most questions are about are at the end too: the total row, and the
	summary a report such as Profit and Loss puts beside its chart. So those
	go first, then how many rows there are and how many are shown, and only
	then the rows.
	"""
	res = res or {}
	rows = list(res.get("result") or [])
	out = {"report": report_name, "columns": [_column_label(c) for c in res.get("columns") or []]}
	summary = [
		{"label": s.get("label"), "value": s.get("value")}
		for s in (res.get("report_summary") or [])
		if isinstance(s, dict) and s.get("label")
	]
	if summary:
		out["summary"] = summary
	total = None
	if res.get("add_total_row") and rows:
		total = rows.pop()
		out["total_row"] = total
	out["total_rows"] = len(rows)
	if len(rows) > REPORT_ROWS:
		out["truncated"] = True
		out["note"] = (
			f"Only the first {REPORT_ROWS} of {len(rows)} rows are shown. "
			"The summary and the total row above cover all of them."
			if (summary or total is not None)
			else f"Only the first {REPORT_ROWS} of {len(rows)} rows are shown, so do not total them. "
			"Filter the report down, or use aggregate for a figure."
		)
	out["rows"] = rows[:REPORT_ROWS]
	return out


# ─── What a bare insert misses ────────────────────────────────────────────────


def _default_company(given=None):
	return (
		given
		or frappe.defaults.get_user_default("Company")
		or frappe.db.get_single_value("Global Defaults", "default_company")
	)


def _first_leaf(doctype):
	rows = frappe.get_all(
		doctype, filters={"is_group": 0}, pluck="name", order_by="creation asc", limit_page_length=1
	)
	return rows[0] if rows else None


def _enrich_payment_entry(data):
	"""Accounts resolved and invoices allocated, or the draft is unusable.

	A Payment Entry inserted with nothing but party and amount has no bank
	account and no party account, so it fails validation or posts to the wrong
	ledger. Working those out is the part of this product a generic ERPNext tool
	does not do, and it is why "draft a receipt" produces something a person can
	actually look at and submit.
	"""
	from erpnext.accounts.doctype.journal_entry.journal_entry import get_default_bank_cash_account
	from erpnext.accounts.party import get_party_account

	company = _default_company(data.get("company"))
	data["company"] = company
	party_type = data.get("party_type") or "Customer"
	payment_type = data.get("payment_type") or ("Receive" if party_type == "Customer" else "Pay")
	data["party_type"], data["payment_type"] = party_type, payment_type
	amount = flt(data.get("paid_amount") or data.get("received_amount"))
	data.setdefault("posting_date", nowdate())

	mop = data.get("mode_of_payment") or "Cash"
	data["mode_of_payment"] = mop
	bank = get_default_bank_cash_account(company, "Cash", mode_of_payment=mop, fetch_balance=False) or {}
	party_account = get_party_account(party_type, data.get("party"), company)
	if payment_type == "Receive":
		data["paid_from"], data["paid_to"] = party_account, bank.get("account")
	else:
		data["paid_from"], data["paid_to"] = bank.get("account"), party_account
	for f in ("paid_from", "paid_to"):
		if data.get(f):
			data[f + "_account_currency"] = frappe.db.get_value("Account", data[f], "account_currency")
	data.setdefault("source_exchange_rate", 1)
	data.setdefault("target_exchange_rate", 1)
	data["paid_amount"] = amount
	data["received_amount"] = amount

	# Oldest due first, which is what a person doing this by hand would do.
	if not data.get("references") and not data.get("_on_account"):
		inv_dt = "Sales Invoice" if party_type == "Customer" else "Purchase Invoice"
		party_field = "customer" if party_type == "Customer" else "supplier"
		invoices = frappe.get_all(
			inv_dt,
			filters=[
				[party_field, "=", data.get("party")],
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
			data["references"] = refs
	data.pop("_on_account", None)
	return data


def _enrich(doctype, data):
	"""Fill what a bare insert misses; ERPNext validation handles the rest."""
	if doctype == "Payment Entry":
		return _enrich_payment_entry(data)

	company = _default_company(data.get("company"))
	if doctype in (
		"Sales Invoice",
		"Purchase Invoice",
		"Quotation",
		"Sales Order",
		"Purchase Order",
		"Delivery Note",
		"Purchase Receipt",
		"Stock Entry",
		"Material Request",
	):
		data.setdefault("company", company)
	if doctype in ("Sales Invoice", "Purchase Invoice") and company:
		cc = frappe.db.get_value("Company", company, "cost_center")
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


def _clean(data):
	"""Strip what a caller must not set.

	`docstatus` is the one that matters: a model that has read enough ERPNext
	documentation knows a 1 there means submitted, and there is no reason to find
	out whether Frappe would honour it on insert.
	"""
	out = {
		k: v
		for k, v in (data or {}).items()
		if k
		not in (
			"docstatus",
			"doctype",
			"name",
			"owner",
			"__islocal",
			"__unsaved",
			"parent",
			"parenttype",
			"parentfield",
		)
	}
	return out


# ─── Telling the client where it is ───────────────────────────────────────────


def _context():
	"""The answers a client would otherwise guess at.

	The agent is handed all of this in a system prompt. A client inside somebody
	else's product is handed none of it, and the two things it then gets wrong
	are the company, on a site that has four of them, and the year, on a site
	whose year starts in April. Both are silent: the numbers come back confident
	and belong to the wrong set of books.
	"""
	user = frappe.session.user
	who = frappe.db.get_value("User", user, ["full_name", "time_zone", "language"], as_dict=True) or {}

	# get_list, not get_all: a user restricted to one company should be told
	# about one company.
	companies = (
		frappe.get_list(
			"Company",
			fields=["name", "default_currency", "country"],
			order_by="name asc",
			limit_page_length=0,
		)
		or []
	)
	default_company = _default_company()
	if not default_company and len(companies) == 1:
		default_company = companies[0]["name"]

	out = {
		"user": user,
		"full_name": who.get("full_name"),
		"timezone": who.get("time_zone") or frappe.db.get_single_value("System Settings", "time_zone"),
		"today": str(getdate()),
		"default_company": default_company or None,
		"companies": companies,
		"currency": (
			frappe.db.get_value("Company", default_company, "default_currency") if default_company else None
		),
		"number_format": frappe.db.get_single_value("System Settings", "number_format"),
		"date_format": frappe.db.get_single_value("System Settings", "date_format"),
		"roles": [r for r in frappe.get_roles(user) if r not in ("All", "Guest")],
	}

	if (out["number_format"] or "").startswith("#,##,"):
		out["number_note"] = (
			"Figures are grouped the Indian way, so write 14,82,650 rather than "
			"1,482,650, and lakh and crore are the natural words for them."
		)

	try:
		from erpnext.accounts.utils import get_fiscal_year

		name, start, end = get_fiscal_year(getdate(), company=default_company or None)[:3]
		out["fiscal_year"] = {"name": name, "from_date": str(start), "to_date": str(end)}
	except Exception:
		out["fiscal_year"] = None

	out["apps"] = [a for a in frappe.get_installed_apps() if a not in ("frappe",)]
	return out


# ─── Periods, as this site counts them ────────────────────────────────────────

_REL = re.compile(r"^last\s+(\d+)\s+(day|days|week|weeks|month|months|year|years)$")


def _fiscal(offset=0, company=None):
	"""The financial year, or the one before it, as this site keeps them.

	The year before is worked out from the current year's own dates rather than
	by asking which year contains a date twelve months ago. Sites accumulate
	overlapping Fiscal Year records, demo ones and short ones among them, and
	that question has more than one true answer: on the site this was written
	against it answered "the 2025 calendar year" for a business whose year runs
	April to March. Subtracting a year from a year you have already identified
	cannot drift like that. The name is then looked up by its start date, and
	left out rather than guessed if nothing matches.
	"""
	from erpnext.accounts.utils import get_fiscal_year

	name, start, end = get_fiscal_year(getdate(), company=company or None)[:3]
	start, end = getdate(start), getdate(end)
	if not offset:
		return name, start, end

	start = getdate(frappe.utils.add_to_date(start, years=offset))
	end = getdate(frappe.utils.add_to_date(end, years=offset))
	named = frappe.db.get_value("Fiscal Year", {"year_start_date": start, "year_end_date": end}, "name")
	return named or f"{start.year}-{end.year}", start, end


def _period(period, company=None):
	"""Two dates, and what they were worked out from.

	The fiscal cases are the reason this exists. Everything else defers to
	Frappe, which already knows what "last quarter" means in a calendar.
	"""
	raw = (period or "").strip().lower().replace("financial", "fiscal")
	raw = re.sub(r"\s+", " ", raw)
	today = getdate()

	if raw in ("this fiscal year", "current fiscal year", "fiscal year", "fy", "this fy"):
		name, start, end = _fiscal(0, company)
		return start, end, f"fiscal year {name}"
	if raw in ("last fiscal year", "previous fiscal year", "last fy"):
		name, start, end = _fiscal(-1, company)
		return start, end, f"fiscal year {name}"
	if raw in ("fiscal year to date", "fiscal ytd", "year to date", "ytd"):
		name, start, _end = _fiscal(0, company)
		return start, today, f"fiscal year {name} so far"
	if raw in ("month to date", "mtd"):
		return frappe.utils.get_first_day(today), today, "this month so far"
	if raw in ("quarter to date", "qtd"):
		return frappe.utils.get_quarter_start(today), today, "this quarter so far"

	m = _REL.match(raw)
	if m:
		n, unit = int(m.group(1)), m.group(2).rstrip("s")
		kw = {unit + "s": -n}
		return frappe.utils.add_to_date(today, **kw), today, f"the {n} {unit}s to today"

	span = frappe.utils.get_timespan_date_range(raw)
	if span:
		return getdate(span[0]), getdate(span[1]), raw
	raise ValueError(
		_(
			"I do not know the period {0}. Try today, yesterday, this week, last week, "
			"this month, last month, this quarter, last quarter, this year, last year, "
			"this fiscal year, last fiscal year, year to date, or 'last 30 days'."
		).format(period)
	)


# ─── What this site contains ──────────────────────────────────────────────────


def _list_doctypes(search=None, module=None, limit=40):
	filters = [["istable", "=", 0]]
	if module:
		filters.append(["module", "=", module])
	if search:
		filters.append(["name", "like", f"%{search}%"])

	rows = frappe.get_all(
		"DocType",
		filters=filters,
		fields=["name", "module", "is_submittable", "issingle"],
		order_by="name asc",
		limit_page_length=max(limit * 6, 120),
	)

	out = []
	for r in rows:
		if r.name in SECRET_DOCTYPES or not frappe.has_permission(r.name, "read"):
			continue
		out.append(
			{
				"doctype": r.name,
				"module": r.module,
				**({"is_submittable": 1} if r.is_submittable else {}),
				**({"single": 1} if r.issingle else {}),
			}
		)
		if len(out) >= limit:
			break
	return out


_FIELDNAME = re.compile(r"""fieldname\s*:\s*["']([a-z0-9_]+)["']""", re.I)


def _report_filters(report):
	"""The filter fieldnames a report asks for, read from the report's own script.

	Best effort on purpose. A query report declares its filters in JavaScript, so
	there is no server-side list to look up; this reads the names out of that
	declaration. A name list is enough to stop the model inventing `start_date`
	for a report that wants `from_date`, which is the mistake it actually makes.
	"""
	try:
		from frappe.desk.query_report import get_script

		script = (get_script(report) or {}).get("script") or ""
	except Exception:
		return None
	names, seen = [], set()
	for m in _FIELDNAME.finditer(script):
		n = m.group(1)
		if n not in seen:
			seen.add(n)
			names.append(n)
	return names or None


def _list_reports(search=None, doctype=None, limit=30):
	filters = [["disabled", "=", 0]]
	if doctype:
		filters.append(["ref_doctype", "=", doctype])
	if search:
		filters.append(["name", "like", f"%{search}%"])

	rows = frappe.get_all(
		"Report",
		filters=filters,
		fields=["name", "report_type", "ref_doctype", "module"],
		order_by="name asc",
		limit_page_length=max(limit * 3, 60),
	)

	out = []
	for r in rows:
		if r.ref_doctype and not frappe.has_permission(r.ref_doctype, "read"):
			continue
		out.append({"report": r.name, "type": r.report_type, "on": r.ref_doctype, "module": r.module})
		if len(out) >= limit:
			break

	# Reading a report's script is a file read each, so only do it once the
	# caller has narrowed down to a handful.
	if len(out) <= 10:
		for row in out:
			got = _report_filters(row["report"])
			if got:
				row["filters"] = got
	return out


# ─── Not creating the same draft twice ────────────────────────────────────────

DEDUPE_WINDOW = 60


def _dedupe_key(name, args):
	blob = json.dumps({"tool": name, "args": args}, sort_keys=True, default=str)
	digest = hashlib.sha256(blob.encode()).hexdigest()[:24]
	return f"ai_assist:mcp:once:{frappe.session.user}:{digest}"


def _already_created(key):
	try:
		return frappe.cache().get_value(key)
	except Exception:
		return None


def _remember_created(key, payload):
	try:
		frappe.cache().set_value(key, payload, expires_in_sec=DEDUPE_WINDOW)
	except Exception:
		pass


# ─── The dispatcher ───────────────────────────────────────────────────────────


def run(name, args):
	"""Run one tool. Returns (text, failed) for the client to read.

	A tool that fails answers with an error in its own result rather than a
	protocol error, because the client's model can act on "that doctype has no
	such field" and cannot act on a broken transport.
	"""
	args = args or {}
	try:
		if name == "get_context":
			return json.dumps(_context(), default=str, indent=1), False

		if name == "resolve_period":
			start, end, basis = _period(args.get("period"), args.get("company"))
			return json.dumps(
				{
					"period": args.get("period"),
					"from_date": str(start),
					"to_date": str(end),
					"days": (end - start).days + 1,
					"basis": basis,
					"note": "Filter with Between on these two dates, inclusive of both.",
				}
			), False

		if name == "list_doctypes":
			rows = _list_doctypes(
				args.get("search"), args.get("module"), min(cint(args.get("limit") or 40), 100)
			)
			return _fit(
				{"returned": len(rows), "data": rows}, "Search for a word instead of listing everything."
			), False

		if name == "list_reports":
			rows = _list_reports(
				args.get("search"), args.get("doctype"), min(cint(args.get("limit") or 30), 60)
			)
			out = {"returned": len(rows), "data": rows}
			if len(rows) > 10:
				out["note"] = (
					"Filters are only read for ten reports or fewer. Search again for the one you want."
				)
			return _fit(out, "Search for a word instead of listing everything."), False

		if name == "list_documents":
			doctype = _doctype(args)
			limit = min(cint(args.get("limit") or 20), 100)
			rows = frappe.get_list(
				doctype,
				fields=args.get("fields") or ["name"],
				filters=args.get("filters"),
				order_by=args.get("order_by") or "modified desc",
				limit_page_length=limit,
			)
			# The warning goes FIRST: long results get tail-truncated, so a note
			# after the rows would be cut off in exactly the case that needs it.
			out = {}
			if len(rows) == limit:
				out["truncated"] = True
				out["note"] = (
					f"Cut off at the {limit}-row limit. There are MORE matches. "
					"This is NOT a count. Call aggregate for totals or counts."
				)
			out["returned"] = len(rows)
			out["data"] = rows
			return _fit(out, "Ask for fewer fields or a lower limit."), False

		if name == "get_document":
			doctype = _doctype(args)
			doc = frappe.get_doc(doctype, args["name"])
			doc.check_permission("read")
			# Reading a document is not reading every field in it: a rate, a
			# margin or a salary can be kept to a few roles, on the document
			# and on its rows. The Desk leaves those out, and so does this.
			doc.apply_fieldlevel_read_permissions()
			return _fit(doc.as_dict(), "Use list_documents with named fields for less data."), False

		if name == "count_documents":
			doctype = _doctype(args)
			if not frappe.has_permission(doctype, "read"):
				return _err(_("You do not have permission to read {0}.").format(doctype)), True
			# Counted as a list is listed: only the documents this person may
			# see. A plain count of the table would tell them how many there
			# are of the ones they may not, and, one filter at a time, what is
			# written in them.
			counted = _aggregate(doctype, filters=args.get("filters"))
			return json.dumps({"count": cint((counted[0] if counted else {}).get("_count"))}), False

		if name == "aggregate":
			doctype = _doctype(args)
			sums = [f for f in (args.get("sum_fields") or []) if f]
			rows = _aggregate(
				doctype,
				filters=args.get("filters"),
				sum_fields=sums,
				group_by=args.get("group_by"),
				limit=min(cint(args.get("limit") or 20), 50),
			)
			if args.get("group_by"):
				limit = min(cint(args.get("limit") or 20), 50)
				out = {"group_by": args["group_by"]}
				if len(rows) == limit:
					out["truncated"] = True
					out["note"] = (
						f"These are the {limit} largest groups. There are more, so do not "
						"add these up and call it the total: call aggregate without group_by."
					)
				out["data"] = rows
				return _fit(out, "Lower the limit to see fewer groups."), False
			row = rows[0] if rows else {}
			return json.dumps(
				{
					"count": cint(row.get("_count")),
					"totals": {f: flt(row.get(f)) for f in sums},
				},
				default=str,
			), False

		if name == "search_link":
			from frappe.desk.search import search_link as _search_link

			doctype = _doctype(args)
			res = _search_link(doctype, args.get("text") or "", page_length=10) or []
			return _fit({"returned": len(res), "data": res}), False

		if name == "get_doctype_fields":
			doctype = _doctype(args)
			meta = frappe.get_meta(doctype)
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
			return _fit(
				{
					"doctype": doctype,
					"is_submittable": bool(meta.is_submittable),
					"required": [f["fieldname"] for f in fields if f.get("reqd")],
					"fields": fields,
				},
				"The required fields are listed separately; start with those.",
			), False

		if name == "run_report":
			from frappe.desk.query_report import run as run_query_report

			res = run_query_report(
				args["report_name"], filters=args.get("filters") or {}, ignore_prepared_report=True
			)
			return _fit(
				_report_as_told(args["report_name"], res),
				"Filter the report down, or read the figures from aggregate.",
			), False

		if name == "open_in_erpnext":
			return json.dumps({"url": _desk_url(args)}), False

		if name == "create_record":
			doctype = _doctype(args)
			if doctype in NO_WRITE_DOCTYPES:
				return _err(_("The connector may not create {0}.").format(doctype)), True
			# A client that times out and retries would otherwise leave two
			# identical drafts behind, and the person reading the books gets to
			# work out which is real. Same user, same tool, same arguments,
			# inside a minute: hand back what was made the first time.
			once = _dedupe_key(name, args)
			seen = _already_created(once)
			if seen:
				return json.dumps(
					dict(
						seen,
						deduplicated=True,
						note=(
							"An identical request moments ago created this. Nothing new was "
							"created. Show the user this document rather than making another."
						),
					)
				), False

			data = _enrich(doctype, _clean(args.get("data")))
			data["doctype"] = doctype
			doc = frappe.get_doc(data)
			doc.insert()  # permission-checked; stays docstatus 0
			draft = is_submittable(doctype)
			total = doc.get("grand_total") or doc.get("paid_amount") or None
			made = {
				"success": True,
				"doctype": doctype,
				"name": doc.name,
				"url": frappe.utils.get_url(desk_link(doctype, doc.name)),
				"is_draft": draft,
				**({"grand_total": flt(total)} if total else {}),
			}
			_remember_created(once, made)
			return json.dumps(
				dict(
					made,
					note=(
						"DRAFT created. The user must open it and submit it themselves. "
						"Do NOT tell them it is submitted; you have no tool that can submit."
					)
					if draft
					else "Master record created (live).",
				),
				default=str,
			), False

		if name == "update_record":
			doctype = _doctype(args)
			if doctype in NO_WRITE_DOCTYPES:
				return _err(_("The connector may not change {0}.").format(doctype)), True
			doc = frappe.get_doc(doctype, args["name"])
			if cint(doc.docstatus) != 0:
				return _err(
					_("{0} is submitted. Submitted documents cannot be edited.").format(args["name"])
				), True
			doc.check_permission("write")
			for k, v in _clean(args.get("data")).items():
				doc.set(k, v)
			doc.save()
			return json.dumps(
				{
					"success": True,
					"name": doc.name,
					"url": frappe.utils.get_url(desk_link(doctype, doc.name)),
				}
			), False

		if name == "add_comment":
			doctype = _doctype(args)
			text = (args.get("comment") or "").strip()
			if not text:
				return _err(_("There is no comment to add.")), True
			doc = frappe.get_doc(doctype, args["name"])
			doc.check_permission("read")
			doc.add_comment("Comment", text)
			return json.dumps(
				{
					"success": True,
					"doctype": doctype,
					"name": doc.name,
					"url": frappe.utils.get_url(desk_link(doctype, doc.name)),
					"note": "Comment added to the timeline. No field on the document changed.",
				}
			), False

		# Reached only if the catalogue grew a name this dispatcher has never
		# heard of. Including, and this is the point, "submit_record".
		return _err(_("This connector has no tool called {0}.").format(name)), True

	except frappe.PermissionError:
		return _err(_("You do not have permission for that.")), True
	except PermissionError as e:
		return _err(e), True
	except Exception as e:
		frappe.db.rollback()
		if frappe.conf.developer_mode:
			return _err(frappe.get_traceback().splitlines()[-1]), True
		return _err(e), True


def _desk_url(wanted):
	"""An absolute link into the Desk, filters and all."""
	from urllib.parse import quote

	view = (wanted.get("view") or "list").strip()
	doctype = (wanted.get("doctype") or "").strip()
	slug = doctype.replace(" ", "-").lower()

	if view == "form" and doctype and wanted.get("name"):
		return frappe.utils.get_url(f"/app/{slug}/{quote(str(wanted['name']), safe='')}")
	if view == "print" and doctype and wanted.get("name"):
		# The printable copy, which is what someone means when they ask for the
		# invoice itself rather than the record behind it.
		path = (
			f"/printview?doctype={quote(doctype)}&name={quote(str(wanted['name']))}&format=&no_letterhead=0"
		)
		if wanted.get("print_format"):
			path = path.replace("format=", "format=" + quote(str(wanted["print_format"])))
		return frappe.utils.get_url(path)
	if view == "new" and doctype:
		return frappe.utils.get_url(f"/app/{slug}/new")
	if view in ("report", "query-report") and wanted.get("report"):
		path = f"/app/query-report/{quote(str(wanted['report']), safe='')}"
		return frappe.utils.get_url(path + _query(wanted.get("filters")))
	if not doctype:
		raise ValueError(_("doctype is required for that view."))
	return frappe.utils.get_url(f"/app/{slug}" + _query(wanted.get("filters")))


def _query(filters):
	"""Desk list filters, in the querystring form the list view reads."""
	from urllib.parse import urlencode

	pairs = []
	for field, value in (filters or {}).items():
		if isinstance(value, (list, tuple)) and len(value) == 2:
			op, val = value
			if isinstance(val, (list, tuple)):
				val = ",".join(str(v) for v in val)
			pairs.append((field, f'["{op}","{val}"]'))
		else:
			pairs.append((field, value))
	return ("?" + urlencode(pairs)) if pairs else ""
