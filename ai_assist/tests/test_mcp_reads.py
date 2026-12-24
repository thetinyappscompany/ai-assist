# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""What the connector reads, and how much of it.

The connector runs on the customer's own site as the person who signed in to
it, and the promise is that it shows that person nothing the Desk would not.
Four ways it used to show more, or show it wrongly, are held here.

- A count was a count of the whole table. It told somebody how many documents
  there were of the ones they may not see, and, one filter at a time, what was
  written in them.
- A document came back with every field, including the ones kept to a few
  roles: a costing rate, a margin, a salary.
- A breakdown returned whichever groups came first and ranked those, so "the
  ten biggest debtors" on a site with three hundred customers was ten
  arbitrary ones.
- A report came back as its first twenty rows. The total row and the summary,
  which are what the question was about, are at the end.

And a connector an administrator limited to a few document types stayed
limited only while it was asked by name: a report, or a field that follows a
link, reached the rest.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist import mcp
from ai_assist.mcp import catalogue, execute

RATES = "Connector Rate Card"
CLERK = "reads-through-the-connector@example.com"
ROLE = "Connector Reads Clerk"
BASE_PROFILE = {"enabled": True, "read_only": False, "role": None, "doctypes": [], "rate_limit": 0}


def _run(tool, **args):
	text, failed = execute.run(tool, args)
	return json.loads(text), failed


class _WithRateCards(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		if not frappe.db.exists("Role", ROLE):
			frappe.get_doc({"doctype": "Role", "role_name": ROLE, "desk_access": 1}).insert(
				ignore_permissions=True
			)
		if not frappe.db.exists("DocType", RATES):
			frappe.get_doc(
				{
					"doctype": "DocType",
					"name": RATES,
					"module": "Custom",
					"custom": 1,
					"autoname": "hash",
					"fields": [
						{"fieldname": "customer", "fieldtype": "Data", "label": "Customer"},
						{"fieldname": "amount", "fieldtype": "Currency", "label": "Amount"},
						# Kept to the people who set prices.
						{"fieldname": "margin", "fieldtype": "Percent", "label": "Margin", "permlevel": 1},
					],
					"permissions": [
						{"role": "System Manager", "read": 1, "write": 1, "create": 1, "delete": 1},
						{"role": "System Manager", "read": 1, "write": 1, "permlevel": 1},
						# Their own cards only, and never the margin.
						{"role": ROLE, "read": 1, "write": 1, "create": 1, "delete": 0, "if_owner": 1},
					],
				}
			).insert(ignore_permissions=True)
		if not frappe.db.exists("User", CLERK):
			frappe.get_doc(
				{
					"doctype": "User",
					"email": CLERK,
					"first_name": "Clerk",
					"send_welcome_email": 0,
					"enabled": 1,
				}
			).insert(ignore_permissions=True)
		frappe.get_doc("User", CLERK).add_roles(ROLE)
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		frappe.db.delete(RATES)
		frappe.delete_doc("DocType", RATES, force=True, ignore_permissions=True)
		frappe.delete_doc("User", CLERK, force=True, ignore_missing=True)
		frappe.delete_doc("Role", ROLE, force=True, ignore_missing=True)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.delete(RATES)
		for customer, amount, margin in (("Asha", 100, 40), ("Asha", 300, 45), ("Ramesh", 900, 12)):
			frappe.get_doc(
				{"doctype": RATES, "customer": customer, "amount": amount, "margin": margin}
			).insert()
		frappe.set_user(CLERK)
		self.own = frappe.get_doc({"doctype": RATES, "customer": "Suresh", "amount": 50}).insert()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()


class TestACountIsOfWhatTheyMaySee(_WithRateCards):
	def test_somebody_who_sees_only_their_own_counts_only_their_own(self):
		out, failed = _run("count_documents", doctype=RATES)
		self.assertFalse(failed)
		self.assertEqual(out, {"count": 1})

	def test_a_filter_cannot_be_used_to_feel_for_what_is_in_the_others(self):
		out, _failed = _run("count_documents", doctype=RATES, filters={"customer": "Ramesh"})
		self.assertEqual(out, {"count": 0})

	def test_somebody_who_sees_them_all_counts_them_all(self):
		frappe.set_user("Administrator")
		self.assertEqual(_run("count_documents", doctype=RATES)[0], {"count": 4})
		self.assertEqual(
			_run("count_documents", doctype=RATES, filters={"customer": "Asha"})[0], {"count": 2}
		)

	def test_it_never_counts_the_table_directly(self):
		with mock.patch.object(frappe.db, "count") as counted:
			_run("count_documents", doctype=RATES)
		counted.assert_not_called()


class TestADocumentComesWithTheFieldsTheyMayRead(_WithRateCards):
	def test_a_field_kept_to_a_few_roles_is_left_out(self):
		frappe.set_user("Administrator")
		frappe.db.set_value(RATES, self.own.name, "margin", 33)
		frappe.set_user(CLERK)
		out, failed = _run("get_document", doctype=RATES, name=self.own.name)
		self.assertFalse(failed)
		self.assertEqual(out["customer"], "Suresh")
		self.assertFalse(out.get("margin"))

	def test_somebody_who_may_read_it_still_does(self):
		frappe.set_user("Administrator")
		frappe.db.set_value(RATES, self.own.name, "margin", 33)
		out, _failed = _run("get_document", doctype=RATES, name=self.own.name)
		self.assertEqual(out["margin"], 33)

	def test_somebody_elses_document_is_still_refused(self):
		frappe.set_user("Administrator")
		theirs = frappe.get_all(RATES, filters={"customer": "Ramesh"}, pluck="name")[0]
		frappe.set_user(CLERK)
		_out, failed = _run("get_document", doctype=RATES, name=theirs)
		self.assertTrue(failed)


class TestABreakdownIsTheLargestGroups(_WithRateCards):
	def setUp(self):
		super().setUp()
		frappe.set_user("Administrator")

	def test_the_groups_are_ordered_before_they_are_cut(self):
		# Two groups allowed, three there: the two largest, largest first.
		out, _failed = _run("aggregate", doctype=RATES, sum_fields=["amount"], group_by="customer", limit=2)
		self.assertEqual([row["customer"] for row in out["data"]], ["Ramesh", "Asha"])
		self.assertEqual([row["amount"] for row in out["data"]], [900.0, 400.0])

	def test_it_says_when_there_are_more_groups_than_it_gave(self):
		out, _failed = _run("aggregate", doctype=RATES, sum_fields=["amount"], group_by="customer", limit=2)
		self.assertTrue(out["truncated"])
		self.assertIn("largest groups", out["note"])
		# The note comes before the rows, because a long answer is cut at the end.
		self.assertLess(list(out).index("note"), list(out).index("data"))
		whole, _failed = _run(
			"aggregate", doctype=RATES, sum_fields=["amount"], group_by="customer", limit=20
		)
		self.assertNotIn("truncated", whole)

	def test_with_nothing_to_add_up_they_are_ordered_by_how_many(self):
		out, _failed = _run("aggregate", doctype=RATES, group_by="customer", limit=1)
		self.assertEqual(out["data"][0]["customer"], "Asha")
		self.assertEqual(out["data"][0]["_count"], 2)

	def test_the_query_itself_is_asked_for_the_order(self):
		with mock.patch.object(frappe, "get_list", return_value=[]) as listed:
			execute._aggregate(RATES, sum_fields=["amount"], group_by="customer", limit=5)
			self.assertEqual(listed.call_args.kwargs["order_by"], "amount desc")
			execute._aggregate(RATES, group_by="customer", limit=5)
			self.assertEqual(listed.call_args.kwargs["order_by"], "_count desc")
			execute._aggregate(RATES, sum_fields=["amount"])
			self.assertIsNone(listed.call_args.kwargs["order_by"])


class TestAReportLeadsWithItsTotals(unittest.TestCase):
	def _told(self, **result):
		return execute._report_as_told("Profit and Loss Statement", result)

	def test_the_total_row_and_the_summary_come_before_the_rows(self):
		rows = [[f"Account {n}", n] for n in range(30)] + [["Total", 435]]
		out = self._told(
			columns=[{"label": "Account"}, {"label": "Amount"}],
			result=rows,
			add_total_row=1,
			report_summary=[{"label": "Net Profit", "value": 1250.5, "indicator": "Green"}],
		)
		self.assertEqual(out["total_row"], ["Total", 435])
		self.assertEqual(out["summary"], [{"label": "Net Profit", "value": 1250.5}])
		self.assertEqual(out["total_rows"], 30)
		self.assertEqual(len(out["rows"]), execute.REPORT_ROWS)
		self.assertNotIn(["Total", 435], out["rows"])
		self.assertTrue(out["truncated"])
		order = list(out)
		for first in ("summary", "total_row", "total_rows", "note"):
			self.assertLess(order.index(first), order.index("rows"), first)

	def test_a_long_report_with_no_totals_says_not_to_add_up_what_is_shown(self):
		out = self._told(columns=["Account:Data:200"], result=[[n] for n in range(25)])
		self.assertTrue(out["truncated"])
		self.assertIn("do not total them", out["note"])
		self.assertEqual(out["columns"], ["Account"])
		self.assertNotIn("total_row", out)

	def test_a_short_report_is_given_whole_and_says_nothing(self):
		out = self._told(columns=[{"label": "Account"}], result=[["Sales"], ["Total"]], add_total_row=1)
		self.assertEqual(out["rows"], [["Sales"]])
		self.assertEqual(out["total_row"], ["Total"])
		self.assertNotIn("truncated", out)

	def test_an_empty_report_is_an_empty_report(self):
		self.assertEqual(self._told()["rows"], [])
		self.assertEqual(execute._report_as_told("X", None)["total_rows"], 0)


class TestALimitedConnectorStaysLimited(unittest.TestCase):
	def _limited(self, tool, **args):
		with mock.patch.object(
			catalogue,
			"_profile",
			return_value=dict(BASE_PROFILE, doctypes=["Sales Invoice", "Payment Entry"]),
		):
			return mcp._limited_doctype(args, tool=tool)

	def test_a_report_about_another_document_type_is_not_run(self):
		with mock.patch.object(frappe.db, "get_value", return_value="GL Entry"):
			self.assertIn("General Ledger", self._limited("run_report", report_name="General Ledger"))
		with mock.patch.object(frappe.db, "get_value", return_value="Sales Invoice"):
			self.assertIsNone(self._limited("run_report", report_name="Sales Register"))
		# A report about nothing in particular, or one that is not there.
		with mock.patch.object(frappe.db, "get_value", return_value=None):
			self.assertIsNotNone(self._limited("run_report", report_name="Anything"))
		self.assertIsNotNone(self._limited("run_report"))

	def test_reports_are_listed_only_for_a_type_on_the_list(self):
		self.assertIsNotNone(self._limited("list_reports"))
		self.assertIsNotNone(self._limited("list_reports", doctype="GL Entry"))
		self.assertIsNone(self._limited("list_reports", doctype="Sales Invoice"))

	def test_a_field_may_not_follow_a_link_or_read_the_rows(self):
		for reaching in (
			{"fields": ["name", "customer.territory"]},
			{"fields": ["name", "items.item_code"]},
			{"fields": ["name", "`tabSales Invoice Item`.item_code"]},
			{"fields": [{"SUM": "items.amount", "as": "x"}]},
			{"order_by": "`tabCustomer`.creation desc"},
			{"group_by": "customer.territory"},
			{"sum_fields": ["items.amount"]},
			{"filters": {"customer.territory": "West"}},
			{"filters": [["Sales Invoice Item", "item_code", "=", "Sugar"]]},
			{"filters": [["customer.territory", "=", "West"]]},
			{"filters": '{"customer.territory": "West"}'},
			{"filters": "not json at all"},
		):
			with self.subTest(reaching=reaching):
				self.assertIsNotNone(self._limited("list_documents", doctype="Sales Invoice", **reaching))

	def test_its_own_fields_are_untouched(self):
		for plain in (
			{"fields": ["name", "customer", "grand_total"]},
			{"fields": [{"SUM": "grand_total", "as": "total"}]},
			{"order_by": "posting_date desc"},
			{"group_by": "customer", "sum_fields": ["grand_total"]},
			# A dot in what is looked for is not a dot in where it is looked.
			{"filters": {"customer": "Acme Co. Ltd.", "contact_email": "a.b@example.com"}},
			{"filters": [["customer", "like", "%Co.%"]]},
			{"filters": [["Sales Invoice", "customer", "=", "Acme Co."]]},
			{"filters": '{"customer": "Acme Co."}'},
			{"filters": ""},
		):
			with self.subTest(plain=plain):
				self.assertIsNone(self._limited("list_documents", doctype="Sales Invoice", **plain))

	def test_a_connector_with_no_list_is_not_narrowed_by_any_of_this(self):
		with mock.patch.object(catalogue, "_profile", return_value=dict(BASE_PROFILE)):
			self.assertIsNone(mcp._limited_doctype({"report_name": "General Ledger"}, tool="run_report"))
			self.assertIsNone(mcp._limited_doctype({}, tool="list_reports"))
			self.assertIsNone(
				mcp._limited_doctype(
					{"doctype": "Sales Invoice", "fields": ["customer.territory"]}, tool="list_documents"
				)
			)


class TestWhatTheConnectorMayNotTouch(unittest.TestCase):
	def test_who_may_see_and_do_what_is_not_writable(self):
		for doctype in (
			"Custom DocPerm",
			"DocPerm",
			"DocShare",
			"User Permission",
			"Workflow",
			"Module Profile",
		):
			with self.subTest(doctype=doctype):
				self.assertIn(doctype, execute.NO_WRITE_DOCTYPES)

	def test_what_sends_things_out_or_runs_what_is_written_in_it_is_not_writable(self):
		for doctype in (
			"System Settings",
			"Notification",
			"Auto Email Report",
			"Email Template",
			"Print Format",
			"Report",
			"Web Page",
			"Web Form",
			"Scheduled Job Type",
		):
			with self.subTest(doctype=doctype):
				self.assertIn(doctype, execute.NO_WRITE_DOCTYPES)

	def test_records_that_keep_other_things_secrets_are_not_readable(self):
		for doctype in ("Webhook Request Log", "Deleted Document", "Integration Request"):
			with self.subTest(doctype=doctype), self.assertRaises(PermissionError):
				execute._doctype({"doctype": doctype})

	def test_a_refused_write_asks_the_site_nothing(self):
		for tool in ("create_record", "update_record"):
			with self.subTest(tool=tool), mock.patch.object(frappe, "get_doc") as made:
				_out, failed = execute.run(
					tool, {"doctype": "Custom DocPerm", "name": "x", "data": {"role": "All"}}
				)
				self.assertTrue(failed)
				made.assert_not_called()
