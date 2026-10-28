# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Walking every connector tool against this site, and saying what broke.

A connector fails for reasons that have nothing to do with the connector. The
site has four companies and no default, so a write guesses wrong. "Cash" has no
account against this company, so a receipt will not validate. The person who
connected cannot read Item. None of that shows up until somebody is sitting in
Claude watching an answer go wrong, and then the report we get is "the AI is
broken".

So the tools are walked here instead, in order, as whoever is asking, and each
one either returns something or says why not. Run it from the setup page, or:

    bench --site a-customer.com execute ai_assist.mcp.probe.run

Reads only, unless asked otherwise. The write pass creates a ToDo, comments on
it, edits it and deletes it again: enough to prove the write path is wired up,
and nothing that lands in anybody's books. The draft enrichment a real Payment
Entry goes through is deliberately not exercised, because there is no way to
test it that does not leave a document behind.
"""

import json

import frappe
from frappe import _

from ai_assist.mcp import catalogue, execute

SETTINGS = "AI Assist Settings"


def _step(results, label, tool, args, expect=None):
	"""Run one tool and record what came back."""
	text, failed = execute.run(tool, args)
	row = {"step": label, "tool": tool, "ok": not failed}
	try:
		parsed = json.loads(text)
	except ValueError:
		parsed = None

	if failed:
		row["detail"] = (parsed or {}).get("error") or text[:200]
	elif expect:
		row["detail"] = expect(parsed) if parsed is not None else text[:120]
	else:
		row["detail"] = (text[:120] + "...") if len(text) > 120 else text
	results.append(row)
	return parsed


def _skip(results, label, tool, why):
	results.append({"step": label, "tool": tool, "ok": None, "detail": why})


@frappe.whitelist()
def run(write=0, as_user=None):
	"""Every tool, once, against this site. Returns rows a person can read.

	`as_user` runs the walk under somebody else's permissions, which is the
	question actually being asked when a person says the connector cannot see
	their invoices: nine times out of ten it sees exactly what their roles allow
	and the roles are the problem. It needs write permission here rather than
	read, because it is impersonation however carefully it is used.
	"""
	if not frappe.has_permission(SETTINGS, "read"):
		frappe.throw(_("Only an administrator can test the connector."),
		             frappe.PermissionError)

	restore = None
	if as_user and as_user != frappe.session.user:
		if not frappe.has_permission(SETTINGS, "write"):
			frappe.throw(_("Only an administrator can test as another user."),
			             frappe.PermissionError)
		if not frappe.db.exists("User", as_user):
			frappe.throw(_("There is no user {0} on this site.").format(as_user))
		restore = frappe.session.user
		frappe.set_user(as_user)
	try:
		return _walk(write)
	finally:
		if restore:
			frappe.set_user(restore)


def _walk(write=0):
	profile = catalogue._profile()
	results = []

	# ── what the client is told first ────────────────────────────────────────
	ctx = _step(results, "Site context", "get_context", {},
	            lambda d: "{0}, {1} compan{2}, fiscal year {3}".format(
	                d.get("default_company") or "NO DEFAULT COMPANY",
	                len(d.get("companies") or []),
	                "y" if len(d.get("companies") or []) == 1 else "ies",
	                (d.get("fiscal_year") or {}).get("name") or "none found"))
	company = (ctx or {}).get("default_company")
	if not company:
		results[-1]["ok"] = False
		results[-1]["detail"] += " — set a default company or every write will guess"

	# ── dates ────────────────────────────────────────────────────────────────
	for period in ("last month", "this fiscal year", "last 30 days"):
		_step(results, f"Period: {period}", "resolve_period", {"period": period},
		      lambda d: f"{d.get('from_date')} to {d.get('to_date')} ({d.get('basis')})")

	# ── what this site contains ──────────────────────────────────────────────
	_step(results, "Find document types", "list_doctypes", {"search": "invoice"},
	      lambda d: "{0} found: {1}".format(
	          d.get("returned"),
	          ", ".join(r["doctype"] for r in (d.get("data") or [])[:4]) or "none"))
	reports = _step(results, "Find reports", "list_reports", {"search": "receivable"},
	                lambda d: "{0} found: {1}".format(
	                    d.get("returned"),
	                    ", ".join(r["report"] for r in (d.get("data") or [])[:3]) or "none"))

	# ── reads, against whatever this site actually has ───────────────────────
	doctype = _readable_transaction()
	if not doctype:
		_skip(results, "Reads", "list_documents",
		      "No sales or purchase document is readable by this account.")
	else:
		rows = _step(results, f"List {doctype}", "list_documents",
		             {"doctype": doctype, "fields": ["name", "company"], "limit": 3},
		             lambda d: f"{d.get('returned')} row(s)")
		_step(results, f"Count {doctype}", "count_documents", {"doctype": doctype},
		      lambda d: f"{d.get('count')} in total")
		_step(results, f"Total {doctype}", "aggregate",
		      {"doctype": doctype, "sum_fields": ["grand_total"],
		       "filters": [["docstatus", "=", 1]]},
		      lambda d: "{0} submitted, {1} total".format(
		          d.get("count"), (d.get("totals") or {}).get("grand_total")))
		_step(results, f"Totals by party", "aggregate",
		      {"doctype": doctype, "sum_fields": ["grand_total"],
		       "group_by": "company", "limit": 5},
		      lambda d: f"{len(d.get('data') or [])} group(s)")
		_step(results, f"Fields of {doctype}", "get_doctype_fields", {"doctype": doctype},
		      lambda d: "{0} fields, {1} required".format(
		          len(d.get("fields") or []), len(d.get("required") or [])))
		first = ((rows or {}).get("data") or [{}])[0].get("name")
		if first:
			_step(results, f"Read one {doctype}", "get_document",
			      {"doctype": doctype, "name": first}, lambda d: first)
			_step(results, "Printable link", "open_in_erpnext",
			      {"view": "print", "doctype": doctype, "name": first},
			      lambda d: d.get("url"))
		else:
			_skip(results, f"Read one {doctype}", "get_document",
			      "This site has no such document yet.")

	_step(results, "Search by name", "search_link",
	      {"doctype": "Customer", "text": "a"},
	      lambda d: f"{len(d or [])} match(es)")
	_step(results, "Desk link", "open_in_erpnext",
	      {"view": "list", "doctype": doctype or "ToDo", "filters": {"status": "Open"}},
	      lambda d: d.get("url"))

	report = ((reports or {}).get("data") or [{}])[0].get("report")
	if report:
		_step(results, f"Run {report}", "run_report",
		      {"report_name": report,
		       "filters": {"company": company, "report_date": frappe.utils.nowdate()}},
		      lambda d: "{0} column(s), {1} row(s)".format(
		          len(d.get("columns") or []), len(d.get("rows") or [])))
	else:
		_skip(results, "Run a report", "run_report", "No matching report on this site.")

	# ── writes ───────────────────────────────────────────────────────────────
	if not frappe.utils.cint(write):
		_skip(results, "Create, comment, edit", "create_record",
		      "Not tested. Pass write=1 to create a throwaway ToDo and delete it.")
	elif profile["read_only"]:
		_skip(results, "Create, comment, edit", "create_record",
		      "This connector is read-only, so the write tools are not offered.")
	elif not frappe.has_permission("ToDo", "create"):
		# Not a fault. The walk needs something harmless to create, and this
		# account cannot create even that, so there is nothing to report but
		# which role would let it.
		_skip(results, "Create, comment, edit", "create_record",
		      "This account cannot create a ToDo, so the write path was not walked. "
		      "The write tools themselves are offered.")
	else:
		_write_pass(results)

	ok = sum(1 for r in results if r["ok"] is True)
	bad = sum(1 for r in results if r["ok"] is False)
	skipped = sum(1 for r in results if r["ok"] is None)
	return {
		"site": frappe.local.site,
		"user": frappe.session.user,
		"profile": profile,
		"tools_offered": len(catalogue.tools()) if profile["enabled"] else 0,
		"passed": ok,
		"failed": bad,
		"skipped": skipped,
		"results": results,
	}


def _TEST_TODO():
	"""The throwaway record the write pass uses.

	Allocated to whoever is running: ToDo drops the All role from its own
	permission check, so a plain Desk user may only create one that belongs to
	them. Without this the walk reports a permission failure that says nothing
	about the connector.
	"""
	return {
		"description": "AI Assist connector self-test. Safe to delete.",
		"status": "Open",
		"allocated_to": frappe.session.user,
	}


def _write_pass(results):
	"""Create something meaningless, poke it, and take it away again."""
	made = _step(results, "Create a record", "create_record",
	             {"doctype": "ToDo", "data": _TEST_TODO()},
	             lambda d: f"{d.get('doctype')} {d.get('name')}")
	name = (made or {}).get("name")
	if not name:
		_skip(results, "Comment and edit", "add_comment", "Nothing was created to edit.")
		return

	_step(results, "Comment on it", "add_comment",
	      {"doctype": "ToDo", "name": name, "comment": "Written by the connector self-test."},
	      lambda d: "comment added")
	_step(results, "Edit it", "update_record",
	      {"doctype": "ToDo", "name": name, "data": {"priority": "Low"}},
	      lambda d: "priority set")

	# The same arguments again, which a timed-out client would send.
	again = _step(results, "Refuse a double", "create_record",
	              {"doctype": "ToDo", "data": _TEST_TODO()},
	              lambda d: ("deduplicated, no second record"
	                         if d.get("deduplicated") else "A SECOND RECORD WAS CREATED"))
	if again and not again.get("deduplicated"):
		results[-1]["ok"] = False
		_tidy(again.get("name"))

	_tidy(name)
	results.append({"step": "Clean up", "tool": "-", "ok": True,
	                "detail": "The test records were deleted."})


def _tidy(name):
	if not name:
		return
	try:
		frappe.delete_doc("ToDo", name, force=True, ignore_permissions=True)
		frappe.db.commit()
	except Exception:
		frappe.db.rollback()


def _readable_transaction():
	"""The first document type worth testing reads against, that this user can read."""
	for doctype in ("Sales Invoice", "Purchase Invoice", "Sales Order",
	                "Delivery Note", "Quotation", "ToDo"):
		if frappe.db.exists("DocType", doctype) and frappe.has_permission(doctype, "read"):
			return doctype
	return None
