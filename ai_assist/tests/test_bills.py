# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A bill that matches the books is booked without the assistant.

The books here are a stand-in: a handful of suppliers, items and earlier bills
answered from memory in place of the database, because the app's own tests run
on a site with no accounting installed. What is held is the matching, and the
care taken around it:

- a supplier is found by name, with or without "Pvt. Ltd.", and never guessed
  between two;
- a line is booked the way the same line was booked before, or to the only
  item that supplier has ever been booked to, or to an item of that name;
- one line that is not found and the whole bill goes to the assistant, told
  what was found;
- what the bill says is only ever compared or typed as text;
- nothing is saved on a screen, and a draft is never submitted.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import api, bills, live

BLUE_DART = "Blue Dart Express Pvt. Ltd."


def _bill(**changes):
	read = {
		"doc_kind": "purchase_invoice",
		"party": "BLUE DART EXPRESS LIMITED",
		"party_role": "supplier",
		"bill_no": "BD/2026/118",
		"bill_date": "2026-12-10",
		"grand_total": 1180.0,
		"adds_up": True,
		"lines": [{"item": "Courier charges", "qty": 1, "rate": 1000.0, "hsn": "996812"}],
	}
	read.update(changes)
	return read


class _Books:
	"""Suppliers, items and earlier bills, answered the way the database would."""

	def __init__(self):
		self.suppliers = {"SUP-0001": BLUE_DART, "SUP-0002": "Sharma Stationers"}
		self.customers = {"CUST-0001": "Acme Traders"}
		self.items = {"COURIER": "Courier Service", "PAPER-A4": "A4 Paper", "PEN": "Pen"}
		# supplier -> the lines of their earlier bills, newest first
		self.earlier = {"SUP-0001": [("COURIER", "Courier Service", "Courier charges")]}
		self.asked = []

	@staticmethod
	def _is(value, wanted):
		if isinstance(wanted, tuple) and wanted[0] == "like":
			return wanted[1].strip("%").lower() in str(value).lower()
		return str(value).lower() == str(wanted).lower()

	def get_list(self, doctype, filters=None, fields=None, pluck=None, limit=None, order_by=None):
		filters = filters or {}
		self.asked.append((doctype, dict(filters)))
		if doctype in ("Supplier", "Customer"):
			rows = self.suppliers if doctype == "Supplier" else self.customers
			label = "supplier_name" if doctype == "Supplier" else "customer_name"
			out = [
				frappe._dict(name=name, label=said)
				for name, said in rows.items()
				if ("name" not in filters or self._is(name, filters["name"]))
				and (label not in filters or self._is(said, filters[label]))
			]
			return out[:limit]
		if doctype == "Item":
			return [
				code
				for code, said in self.items.items()
				if ("name" not in filters or self._is(code, filters["name"]))
				and ("item_name" not in filters or self._is(said, filters["item_name"]))
			][:limit]
		if doctype == "Purchase Invoice":
			return ["PINV-1"] if self.earlier.get(filters.get("supplier")) else []
		return []

	def lines_of(self, row_doctype, bills, doctype):
		party = next((f[1].get("supplier") for f in self.asked[::-1] if f[0] == "Purchase Invoice"), None)
		return [
			frappe._dict(item_code=code, item_name=name, description=f"<div>{said}</div>")
			for code, name, said in self.earlier.get(party, [])
		]


class _WithBooks(unittest.TestCase):
	def setUp(self):
		self.books = _Books()
		for target, name, how in (
			(bills, "_listed", {"side_effect": self.books.get_list}),
			(bills, "_lines_of", {"side_effect": self.books.lines_of}),
			(bills, "_may_create", {"return_value": True}),
			(bills, "_installed", {"return_value": True}),
			(bills, "_usable", {"side_effect": lambda kind, item: item in self.books.items}),
		):
			patch = mock.patch.object(target, name, **how)
			patch.start()
			self.addCleanup(patch.stop)


class TestWhoItIsFrom(_WithBooks):
	def test_the_name_on_the_bill_with_or_without_its_suffix(self):
		for said in (
			BLUE_DART,
			"blue dart express pvt ltd",
			"BLUE DART EXPRESS LIMITED",
			"M/s Blue Dart Express",
		):
			found = bills.match(_bill(party=said))
			self.assertEqual(found["party"].name, "SUP-0001", said)

	def test_the_record_s_own_id_is_a_name_too(self):
		self.assertEqual(bills.match(_bill(party="SUP-0002"))["party"].name, "SUP-0002")

	def test_two_that_could_both_be_meant_are_not_chosen_between(self):
		self.books.suppliers["SUP-0009"] = "Blue Dart Express Ltd"
		found = bills.match(_bill())
		self.assertIsNone(found["party"])
		self.assertFalse(found["ready"])

	def test_a_name_that_only_shares_a_word_is_not_a_match(self):
		for said in ("Blue Star Ltd", "Dart Logistics", "Blue Dart Aviation Ltd", ""):
			self.assertIsNone(bills.match(_bill(party=said))["party"], said)

	def test_only_records_that_are_open_are_looked_at(self):
		bills.match(_bill())
		looked = [f for doctype, f in self.books.asked if doctype == "Supplier"]
		self.assertTrue(looked)
		self.assertTrue(all(f.get("disabled") == 0 for f in looked))

	def test_a_bill_we_issued_is_matched_to_a_customer(self):
		found = bills.match(_bill(doc_kind="sales_invoice", party="Acme Traders", party_role="customer"))
		self.assertEqual((found["doctype"], found["party"].name), ("Sales Invoice", "CUST-0001"))
		self.assertEqual(found["part"]["values"], {"customer": "CUST-0001"})


class TestWhatEachLineIs(_WithBooks):
	def test_the_same_line_as_on_their_last_bill(self):
		found = bills.match(_bill())
		self.assertEqual([(l["item"], l["how"]) for l in found["lines"]], [("COURIER", "same_line")])
		self.assertTrue(found["ready"])

	def test_a_supplier_only_ever_booked_to_one_item(self):
		found = bills.match(_bill(lines=[{"item": "Freight Dec consignment 4471", "qty": 2, "rate": 450}]))
		self.assertEqual([(l["item"], l["how"]) for l in found["lines"]], [("COURIER", "only_item")])
		self.assertTrue(found["ready"])

	def test_a_supplier_booked_to_several_items_is_not_guessed_at(self):
		self.books.earlier["SUP-0002"] = [("PAPER-A4", "A4 Paper", "A4 Paper"), ("PEN", "Pen", "Pen")]
		found = bills.match(
			_bill(party="Sharma Stationers", lines=[{"item": "Office sundries", "qty": 1, "rate": 300}])
		)
		self.assertEqual(found["lines"][0]["item"], None)
		self.assertFalse(found["ready"])

	def test_an_item_of_exactly_that_name(self):
		found = bills.match(
			_bill(party="Sharma Stationers", lines=[{"item": "a4 paper", "qty": 5, "rate": 240}])
		)
		self.assertEqual([(l["item"], l["how"]) for l in found["lines"]], [("PAPER-A4", "named")])

	def test_an_item_that_has_since_been_switched_off_is_not_used(self):
		del self.books.items["COURIER"]
		self.assertFalse(bills.match(_bill())["ready"])

	def test_one_line_not_found_and_the_bill_is_not_ready(self):
		found = bills.match(
			_bill(
				party="Sharma Stationers",
				lines=[
					{"item": "A4 Paper", "qty": 5, "rate": 240},
					{"item": "Stapler", "qty": 1, "rate": 180},
				],
			)
		)
		self.assertEqual([l["item"] for l in found["lines"]], ["PAPER-A4", None])
		self.assertFalse(found["ready"])

	def test_a_bill_with_no_lines_is_not_ready(self):
		self.assertFalse(bills.match(_bill(lines=[]))["ready"])

	def test_lines_that_are_not_lines_are_left_out(self):
		found = bills.match(
			_bill(
				lines=[
					"Courier charges",
					{"item": "", "qty": 1, "rate": 10},
					{"item": "Courier charges", "qty": -1, "rate": 10},
					{"item": "Courier charges", "qty": 1, "rate": -5},
					{"item": "Courier charges", "qty": "x", "rate": "1000"},
				]
			)
		)
		self.assertEqual([(l["qty"], l["rate"]) for l in found["lines"]], [(1.0, 1000.0)])

	def test_no_more_lines_than_a_form_can_take(self):
		lines = [{"item": "Courier charges", "qty": 1, "rate": 1} for _ in range(bills.MAX_LINES + 40)]
		self.assertEqual(len(bills.match(_bill(lines=lines))["lines"]), bills.MAX_LINES)


class TestWhatIsTyped(_WithBooks):
	def test_the_form_that_would_be_filled(self):
		part = bills.match(_bill())["part"]
		self.assertEqual((part["op"], part["doctype"]), ("new", "Purchase Invoice"))
		self.assertEqual(
			part["values"], {"supplier": "SUP-0001", "bill_no": "BD/2026/118", "bill_date": "2026-12-10"}
		)
		self.assertEqual(
			part["rows"]["items"],
			[{"item_code": "COURIER", "qty": 1.0, "rate": 1000.0, "description": "Courier charges"}],
		)

	def test_what_a_bill_calls_a_line_is_typed_as_text(self):
		found = bills.match(_bill(lines=[{"item": '<img src=x onerror="alert(1)">', "qty": 1, "rate": 5}]))
		said = found["part"]["rows"]["items"][0]["description"]
		self.assertNotIn("<", said)
		self.assertIn("&lt;img", said)

	def test_a_date_that_is_not_one_and_a_long_number_do_not_reach_the_form(self):
		part = bills.match(_bill(bill_date="10th of never", bill_no="9" * 500))["part"]
		self.assertNotIn("bill_date", part["values"])
		self.assertEqual(len(part["values"]["bill_no"]), 60)

	def test_nothing_in_it_saves_or_submits(self):
		part = bills.match(
			_bill(docstatus=1, lines=[{"item": "Courier charges", "qty": 1, "rate": 1, "docstatus": 1}])
		)["part"]
		self.assertNotIn("docstatus", part["values"])
		self.assertNotIn("docstatus", part["rows"]["items"][0])


class TestWhatIsNotAnInvoiceHere(_WithBooks):
	def test_a_quotation_an_order_and_what_could_not_be_told(self):
		for kind in bills.NOT_AN_INVOICE:
			self.assertIsNone(bills.match(_bill(doc_kind=kind)), kind)
		for read in (None, "a bill", [], 7):
			self.assertIsNone(bills.match(read))

	def test_someone_who_may_not_create_one(self):
		with mock.patch.object(bills, "_may_create", return_value=False):
			self.assertIsNone(bills.match(_bill()))

	def test_a_site_with_no_accounting_installed(self):
		with mock.patch.object(bills, "_installed", return_value=False):
			self.assertIsNone(bills.match(_bill()))


def _typed(rows=1, skipped=()):
	return {
		"steps": [
			{"op": "new", "doctype": "Purchase Invoice"},
			{"op": "set", "field": "supplier", "label": "Supplier", "value": "SUP-0001"},
			*[{"op": "row", "table": "items", "label": "Items", "values": []} for _ in range(rows)],
		],
		"skipped": list(skipped),
	}


class TestBookingIt(_WithBooks):
	def test_on_a_screen_it_is_typed_and_nothing_is_saved(self):
		with (
			mock.patch.object(live, "steps", return_value=_typed()) as steps,
			mock.patch.object(bills, "_draft") as draft,
		):
			out = bills.book(bills.match(_bill()), screen={})
		draft.assert_not_called()
		self.assertEqual(steps.call_args.args[0][0]["doctype"], "Purchase Invoice")
		self.assertEqual(out["screen"], _typed())
		self.assertEqual(out["state"], {"phase": "idle"})
		self.assertIn("Nothing is saved", out["reply"])
		self.assertIn("BD/2026/118", out["reply"])
		self.assertIn("as on their last bill", out["reply"])

	def test_a_form_this_site_would_only_half_fill_is_left_to_the_assistant(self):
		found = bills.match(_bill())
		for typed in (
			_typed(rows=0),
			_typed(skipped=["Supplier cannot be changed here."]),
			{"steps": [], "skipped": []},
		):
			with mock.patch.object(live, "steps", return_value=typed):
				self.assertIsNone(bills.book(found, screen={}))

	def test_with_no_screen_a_draft_is_made_and_not_submitted(self):
		doc = frappe._dict(doctype="Purchase Invoice", name="ACC-PINV-2026-00007", docstatus=0)
		with mock.patch.object(bills, "_draft", return_value=doc), mock.patch.object(live, "steps") as steps:
			out = bills.book(bills.match(_bill()), screen=None)
		steps.assert_not_called()
		self.assertEqual(
			out["state"],
			{
				"phase": "drafted",
				"draft": {
					"doctype": "Purchase Invoice",
					"docname": "ACC-PINV-2026-00007",
					"link": "/app/purchase-invoice/ACC-PINV-2026-00007",
				},
			},
		)
		self.assertEqual(out["actions"], [{"type": "form", "doctype": "Purchase Invoice", "name": doc.name}])
		self.assertIn("not submitted", out["reply"])
		# The draft has no total here and the bill says 1,180: that is said.
		self.assertIn("usually tax", out["reply"])

	def test_a_draft_that_comes_to_what_the_bill_says_has_nothing_to_add(self):
		doc = frappe._dict(doctype="Purchase Invoice", name="ACC-PINV-1", docstatus=0, grand_total=1180.0)
		with mock.patch.object(bills, "_draft", return_value=doc):
			out = bills.book(bills.match(_bill()), screen=None)
		self.assertNotIn("usually tax", out["reply"])
		self.assertNotIn("Check", out["reply"])

	def test_a_draft_the_site_refuses_is_left_to_the_assistant(self):
		with mock.patch.object(bills, "_draft", return_value=None):
			self.assertIsNone(bills.book(bills.match(_bill()), screen=None))

	def test_a_bill_that_did_not_all_match_is_never_booked(self):
		found = bills.match(_bill(party="Somebody New Ltd"))
		with mock.patch.object(live, "steps") as steps, mock.patch.object(bills, "_draft") as draft:
			self.assertIsNone(bills.book(found, screen={}))
			self.assertIsNone(bills.book(found, screen=None))
			self.assertIsNone(bills.book(None, screen=None))
		steps.assert_not_called()
		draft.assert_not_called()

	def test_a_reading_that_does_not_add_up_is_said(self):
		with mock.patch.object(live, "steps", return_value=_typed()):
			out = bills.book(bills.match(_bill(adds_up=False)), screen={})
		self.assertIn("do not come to the total", out["reply"])

	def test_the_assistant_is_told_what_was_found(self):
		found = bills.match(
			_bill(
				party="Sharma Stationers",
				lines=[
					{"item": "A4 Paper", "qty": 5, "rate": 240},
					{"item": "Stapler", "qty": 1, "rate": 180},
				],
			)
		)
		told = bills.already_found(found)
		self.assertIn("SUP-0002", told)
		self.assertIn("PAPER-A4", told)
		self.assertIn("No item is named “Stapler”", told)
		self.assertIn("No Supplier", bills.already_found(bills.match(_bill(party="Somebody New Ltd"))))
		self.assertEqual(bills.already_found(None), "")


class TestADraftIsOnlyEverADraft(unittest.TestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_a_kind_of_document_this_site_does_not_have_is_not_installed(self):
		self.assertFalse(bills._installed({"doctype": "No Such Thing", "party": "ToDo", "row": "ToDo"}))
		self.assertTrue(bills._installed({"doctype": "ToDo", "party": "ToDo", "row": "ToDo"}))

	def _found(self, **values):
		return {"part": {"doctype": "ToDo", "values": values, "rows": {"items": []}}}

	def test_what_the_site_refuses_leaves_nothing_behind_and_says_nothing(self):
		before = frappe.db.count("ToDo")
		heard = len(frappe.local.message_log)
		self.assertIsNone(bills._draft(self._found()))
		self.assertEqual(frappe.db.count("ToDo"), before)
		self.assertEqual(len(frappe.local.message_log), heard)

	def test_what_it_takes_is_saved_as_the_person_and_left_open(self):
		doc = bills._draft(self._found(description="Check the courier bill"))
		self.assertEqual((doc.doctype, doc.docstatus, doc.owner), ("ToDo", 0, frappe.session.user))


class TestTheUploadEndpoint(unittest.TestCase):
	def _upload(self, can_draft=True, found=None, booked=None, agent="operator", screen=None, match=None):
		with (
			mock.patch("ai_assist.ai.vision.read", return_value=(_bill(), "Create a purchase invoice")),
			mock.patch.object(api, "_agent_allows_drafts", return_value=can_draft),
			mock.patch.object(bills, "match", **(match or {"return_value": found})) as matched,
			mock.patch.object(bills, "book", return_value=booked) as book,
			mock.patch.object(api, "_remember") as remembered,
			mock.patch.object(frappe, "log_error") as logged,
		):
			out = api.vision_extract("data:image/png;base64,AAAA", agent=agent, screen=screen)
		return out, matched, book, remembered, logged

	def test_an_agent_that_may_not_draft_gets_the_reading_and_nothing_else(self):
		for agent, can in (("analyst", False), (None, True), ("", True)):
			out, matched, _book, _r, _l = self._upload(can_draft=can, agent=agent)
			matched.assert_not_called()
			self.assertEqual(out["message"], "Create a purchase invoice")
			self.assertNotIn("reply", out)

	def test_a_bill_that_was_booked_is_not_sent_on_to_the_assistant(self):
		booked = {"reply": "Read the bill.", "screen": _typed(), "state": {"phase": "idle"}, "actions": []}
		out, _m, book, remembered, _l = self._upload(
			found={"ready": True}, booked=booked, screen='{"doctype": "ToDo"}'
		)
		self.assertEqual((out["message"], out["reply"]), ("", "Read the bill."))
		self.assertEqual(out["screen"], _typed())
		# What the browser said was open reached the matcher as a screen, not as text.
		self.assertIsInstance(book.call_args.kwargs["screen"], dict)
		remembered.assert_not_called()

	def test_with_no_screen_there_is_none_to_type_on(self):
		for screen in (None, "", "not json", "[]", '"a string"'):
			_out, _m, book, _r, _l = self._upload(found=None, booked=None, screen=screen)
			self.assertIsNone(book.call_args.kwargs["screen"], screen)

	def test_a_draft_is_remembered_like_any_other(self):
		draft = {
			"doctype": "Purchase Invoice",
			"docname": "ACC-PINV-1",
			"link": "/app/purchase-invoice/ACC-PINV-1",
		}
		booked = {
			"reply": "Drafted.",
			"screen": None,
			"state": {"phase": "drafted", "draft": draft},
			"draft": draft,
		}
		_out, _m, _b, remembered, _l = self._upload(found={"ready": True}, booked=booked)
		self.assertIn("ACC-PINV-1", remembered.call_args.args[1])

	def test_a_bill_that_did_not_match_goes_on_with_what_was_found(self):
		found = {
			"kind": "purchase",
			"party": frappe._dict(name="SUP-0002", label="Sharma Stationers"),
			"party_said": "Sharma Stationers",
			"lines": [{"said": "Stapler", "item": None}],
		}
		out, _m, _b, _r, _l = self._upload(found=found, booked=None)
		self.assertTrue(out["message"].startswith("Create a purchase invoice"))
		self.assertIn("Already checked on this site:", out["message"])
		self.assertIn("SUP-0002", out["message"])
		self.assertNotIn("reply", out)

	def test_a_matcher_that_breaks_never_stops_a_bill_being_booked(self):
		out, _m, _b, _r, logged = self._upload(match={"side_effect": RuntimeError("books are odd")})
		self.assertEqual(out["message"], "Create a purchase invoice")
		self.assertNotIn("reply", out)
		logged.assert_called_once()
