# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A bill uploaded in CoWork: what is offered for it, and where the file ends up.

Three things changed for the person. A file they attach waits until they send
it, so they can say what they want done with it first. Sent with nothing said,
it is read and they press a choice instead of typing one. And the bill itself
is attached to the document that comes of it, without being asked.

What is held here is the care around both:

- only a PDF or a picture is kept, judged by what it is and not by what it
  says it is, under a name that cannot be a path;
- it waits half an hour, for the person who uploaded it and nobody else;
- it is attached once, to a draft that person has just made and may write to;
- a choice is one this site offered for that document, checked again when it
  is pressed;
- showing what a bill says asks nobody and costs nothing.
"""

import base64
import unittest
from unittest import mock

import frappe
from frappe.utils import add_to_date, now_datetime

from ai_assist import api, bills, held_upload
from ai_assist.ai import brain

USER = "uploads-a-bill@example.com"
OTHER = "somebody-else@example.com"


def _a_pdf():
	"""A real one-page PDF: the site opens every PDF it is given before it keeps it."""
	import io

	from pypdf import PdfWriter

	made = PdfWriter()
	made.add_blank_page(width=72, height=72)
	out = io.BytesIO()
	made.write(out)
	return out.getvalue()


PDF = _a_pdf()
PNG = base64.b64decode(
	"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII="
)
JPEG = b"\xff\xd8\xff\xe0\x00\x10JFIF" + b"\x00" * 40
HTML = b"<html><script>alert(1)</script></html>"


def _url(content, said="application/pdf"):
	return f"data:{said};base64," + base64.b64encode(content).decode()


def _bill(**changes):
	read = {
		"doc_kind": "purchase_invoice",
		"party": "Blue Dart Express Ltd",
		"party_role": "supplier",
		"bill_no": "BD/118",
		"bill_date": "2026-12-10",
		"grand_total": 1180.0,
		"adds_up": True,
		"lines": [{"item": "Courier charges", "qty": 1, "rate": 1000.0}],
	}
	read.update(changes)
	return read


class _AsSomebody(unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		# Whoever ran before may have left themselves signed in.
		frappe.set_user("Administrator")
		for email in (USER, OTHER):
			if not frappe.db.exists("User", email):
				frappe.get_doc(
					{
						"doctype": "User",
						"email": email,
						"first_name": "Bill",
						"send_welcome_email": 0,
						"enabled": 1,
					}
				).insert(ignore_permissions=True)
			frappe.get_doc("User", email).add_roles("System Manager")
		# Kept through each test's rollback: the people are not what is being tested.
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		for email in (USER, OTHER):
			frappe.delete_doc("User", email, force=True, ignore_missing=True)
		frappe.db.commit()

	def setUp(self):
		frappe.set_user(USER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def _todo(self):
		return frappe.get_doc({"doctype": "ToDo", "description": "Check the courier bill"}).insert()


class TestWhatIsKept(_AsSomebody):
	def test_a_pdf_and_a_picture_are_kept_under_a_token(self):
		for content, said, ending in (
			(PDF, "application/pdf", "pdf"),
			(PNG, "image/png", "png"),
			(JPEG, "image/jpeg", "jpg"),
		):
			token = held_upload.hold(_url(content, said), "Blue Dart Nov.x")
			self.assertRegex(token, r"^[a-f0-9]{32}$")
			held = held_upload._held(token)
			self.assertEqual(held["content"], content)
			self.assertEqual(held["name"], f"Blue Dart Nov.{ending}")

	def test_what_it_is_is_read_from_the_file_and_not_from_what_it_says(self):
		# Said to be a PDF or a picture; neither.
		for said in ("application/pdf", "image/png", "image/svg+xml", "text/html"):
			self.assertIsNone(held_upload.hold(_url(HTML, said), "bill.pdf"), said)
		# A PDF that calls itself a picture is still kept, as the PDF it is.
		token = held_upload.hold(_url(PDF, "image/png"), "bill.png")
		self.assertEqual(held_upload._held(token)["name"], "bill.pdf")

	def test_what_is_not_a_file_at_all_is_not_kept(self):
		for sent in (
			None,
			"",
			7,
			[],
			"bill.pdf",
			"data:application/pdf;base64,",
			"data:application/pdf;base64,@@@",
		):
			self.assertIsNone(held_upload.hold(sent, "bill.pdf"), sent)
		self.assertIsNone(held_upload.hold("data:;base64," + base64.b64encode(PDF).decode()))

	def test_a_file_too_large_is_not_kept(self):
		with mock.patch.object(held_upload, "MAX_BYTES", 40):
			self.assertGreater(len(PDF), 40)
			self.assertIsNone(held_upload.hold(_url(PDF), "bill.pdf"))
			self.assertIsNotNone(held_upload.hold(_url(b"%PDF-1.4 small"), "bill.pdf"))

	def test_its_name_is_a_label_and_never_a_path(self):
		for said, kept in (
			("../../etc/passwd", "passwd.pdf"),
			("C:\\Users\\asha\\bill final.PDF", "bill final.pdf"),
			("bill.pdf.exe", "bill.pdf.pdf"),
			('<img src=x onerror="alert(1)">.pdf', "img src x onerror alert(1).pdf"),
			("", "bill.pdf"),
			(None, "bill.pdf"),
			("....", "bill.pdf"),
			("बिल नवंबर.pdf", "bill.pdf"),
			("x" * 400 + ".pdf", "x" * held_upload.MAX_NAME + ".pdf"),
		):
			token = held_upload.hold(_url(PDF), said)
			self.assertEqual(held_upload._held(token)["name"], kept, said)

	def test_it_waits_half_an_hour(self):
		self.assertEqual(held_upload.HOLD_SECONDS, 1800)
		with mock.patch.object(frappe.cache(), "set_value") as kept:
			held_upload.hold(_url(PDF), "bill.pdf")
		self.assertTrue(kept.call_args_list)
		self.assertTrue(all(call.kwargs["expires_in_sec"] == 1800 for call in kept.call_args_list))

	def test_only_the_newest_few_of_one_persons_wait(self):
		tokens = [held_upload.hold(_url(PDF), f"bill {n}.pdf") for n in range(held_upload.MOST_HELD + 2)]
		waiting = [bool(held_upload._held(t)) for t in tokens]
		self.assertEqual(waiting, [False, False] + [True] * held_upload.MOST_HELD)

	def test_nothing_is_kept_for_nobody(self):
		frappe.set_user("Guest")
		self.assertIsNone(held_upload.hold(_url(PDF), "bill.pdf", read=_bill()))

	def test_what_was_read_is_kept_with_it_and_without_it(self):
		token = held_upload.hold(_url(PDF), "bill.pdf", read=_bill(), message="Create a purchase invoice")
		self.assertEqual(held_upload.reading(token), (_bill(), "Create a purchase invoice"))
		# A file we do not attach can still be read and acted on.
		token = held_upload.hold(_url(HTML, "image/bmp"), "bill.bmp", read=_bill())
		self.assertEqual(held_upload.reading(token)[0], _bill())
		self.assertIsNone(held_upload.attach(token, "ToDo", self._todo().name))
		self.assertEqual(held_upload.reading("0" * 32), (None, ""))


class TestWhoMayAttachItAndToWhat(_AsSomebody):
	def test_to_the_draft_they_have_just_made(self):
		todo = self._todo()
		token = held_upload.hold(_url(PDF), "Blue Dart Nov.pdf")
		self.assertEqual(held_upload.attach(token, "ToDo", todo.name), "Blue Dart Nov.pdf")
		file = frappe.get_last_doc(
			"File", filters={"attached_to_doctype": "ToDo", "attached_to_name": todo.name}
		)
		self.assertEqual((file.file_name, file.is_private), ("Blue Dart Nov.pdf", 1))
		self.assertTrue(file.file_url.startswith("/private/files/"))
		self.assertEqual(file.get_content(), PDF)

	def test_once(self):
		todo = self._todo()
		token = held_upload.hold(_url(PDF), "bill.pdf")
		self.assertTrue(held_upload.attach(token, "ToDo", todo.name))
		self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))
		self.assertEqual(
			frappe.db.count("File", {"attached_to_doctype": "ToDo", "attached_to_name": todo.name}), 1
		)

	def test_a_token_is_no_use_to_anybody_else(self):
		token = held_upload.hold(_url(PDF), "bill.pdf", read=_bill())
		frappe.set_user(OTHER)
		theirs = self._todo()
		self.assertIsNone(held_upload.attach(token, "ToDo", theirs.name))
		self.assertEqual(held_upload.reading(token), (None, ""))
		# And it is still there for whoever uploaded it.
		frappe.set_user(USER)
		self.assertTrue(held_upload._held(token))

	def test_not_to_somebody_elses_document(self):
		frappe.set_user(OTHER)
		theirs = self._todo()
		frappe.set_user(USER)
		token = held_upload.hold(_url(PDF), "bill.pdf")
		self.assertIsNone(held_upload.attach(token, "ToDo", theirs.name))
		self.assertEqual(frappe.db.count("File", {"attached_to_name": theirs.name}), 0)
		self.assertTrue(held_upload._held(token), "what was refused is still theirs to attach elsewhere")

	def test_not_to_a_document_that_is_no_longer_a_draft(self):
		todo = self._todo()
		frappe.db.set_value("ToDo", todo.name, "docstatus", 1, update_modified=False)
		token = held_upload.hold(_url(PDF), "bill.pdf")
		self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))

	def test_not_to_a_document_made_long_ago(self):
		todo = self._todo()
		long_ago = add_to_date(now_datetime(), seconds=-(held_upload.HOLD_SECONDS + 60))
		frappe.db.set_value("ToDo", todo.name, "creation", long_ago, update_modified=False)
		token = held_upload.hold(_url(PDF), "bill.pdf")
		self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))

	def test_not_to_a_document_they_may_not_write_to(self):
		todo = self._todo()
		token = held_upload.hold(_url(PDF), "bill.pdf")
		with mock.patch("frappe.model.document.Document.has_permission", return_value=False):
			self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))

	def test_not_to_what_is_not_a_document(self):
		token = held_upload.hold(_url(PDF), "bill.pdf")
		for doctype, name in (
			("ToDo", "no-such-todo"),
			("No Such Thing", "x"),
			("Has Role", "x"),
			("", ""),
			(None, None),
			(["ToDo"], {"name": "x"}),
			("ToDo", 7),
		):
			self.assertIsNone(held_upload.attach(token, doctype, name), (doctype, name))

	def test_a_pdf_the_site_cannot_open_is_not_attached(self):
		# The site reads every PDF before keeping it, and refuses one that
		# carries a script or is not a PDF past its first line.
		todo = self._todo()
		token = held_upload.hold(_url(b"%PDF-1.4 and then nothing a reader can follow"), "bill.pdf")
		with mock.patch.object(frappe, "log_error"):
			self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))
		self.assertEqual(frappe.db.count("File", {"attached_to_name": todo.name}), 0)

	def test_a_token_that_is_not_one_asks_the_cache_nothing(self):
		todo = self._todo()
		with mock.patch.object(frappe.cache(), "get_value") as asked:
			for token in ("", None, 7, "../../x", "a" * 31, "A" * 32, "a" * 33, "g" * 32, ["a" * 32]):
				self.assertIsNone(held_upload.attach(token, "ToDo", todo.name), token)
		asked.assert_not_called()

	def test_a_file_the_site_refuses_leaves_nothing_behind_and_says_nothing(self):
		todo = self._todo()
		token = held_upload.hold(_url(PDF), "bill.pdf")
		heard = len(frappe.local.message_log)
		with (
			mock.patch(
				"frappe.core.doctype.file.file.File.insert", side_effect=frappe.ValidationError("too many")
			),
			mock.patch.object(frappe, "log_error") as logged,
		):
			self.assertIsNone(held_upload.attach(token, "ToDo", todo.name))
		logged.assert_called_once()
		self.assertEqual(len(frappe.local.message_log), heard)
		self.assertEqual(frappe.db.count("File", {"attached_to_name": todo.name}), 0)
		self.assertTrue(held_upload._held(token))


class TestWhatIsOffered(unittest.TestCase):
	def _offered(self, read, has=lambda doctype: True):
		with mock.patch.object(bills, "_on_offer", side_effect=has):
			return [c["id"] for c in bills.choices(read)]

	def test_a_suppliers_bill(self):
		self.assertEqual(self._offered(_bill()), ["invoice", "expense_claim", "journal_entry", "summary"])

	def test_only_what_this_site_has_and_this_person_may_make(self):
		self.assertEqual(
			self._offered(_bill(), has=lambda d: d == "Purchase Invoice"), ["invoice", "summary"]
		)
		self.assertEqual(self._offered(_bill(), has=lambda d: False), ["summary"])
		# Asked of the site for real: a doctype that is not installed is not on offer.
		self.assertFalse(bills._on_offer("No Such Thing"))

	def test_each_kind_of_document_has_its_own(self):
		self.assertEqual(
			self._offered(_bill(doc_kind="sales_invoice", party_role="customer")), ["invoice", "summary"]
		)
		self.assertEqual(
			self._offered(_bill(doc_kind="quotation")), ["supplier_quotation", "purchase_order", "summary"]
		)
		self.assertEqual(
			self._offered(_bill(doc_kind="purchase_order")), ["purchase_order", "sales_order", "summary"]
		)
		self.assertEqual(self._offered(_bill(doc_kind="unknown")), ["summary"])

	def test_what_is_not_a_reading_is_offered_nothing(self):
		for read in (None, "a bill", [], 7):
			self.assertEqual(bills.choices(read), [])

	def test_every_button_says_something(self):
		with mock.patch.object(bills, "_on_offer", return_value=True):
			for kind in ("purchase_invoice", "sales_invoice", "quotation", "purchase_order"):
				role = "customer" if kind == "sales_invoice" else "supplier"
				for choice in bills.choices(_bill(doc_kind=kind, party_role=role)):
					self.assertTrue(choice["label"].strip(), choice)

	def test_the_request_sent_for_a_choice_is_theirs_and_carries_what_was_read(self):
		asked = bills.request_for("expense_claim", _bill())
		self.assertTrue(asked.startswith("Create an Expense Claim from this bill I uploaded."))
		for fact in (
			"Blue Dart Express Ltd",
			"BD/118",
			"2026-12-10",
			"1180",
			"Courier charges qty 1 rate 1000",
		):
			self.assertIn(fact, asked)
		# What this site does itself, or does without anybody, sends no request.
		for choice in ("invoice", "summary", "delete everything", "", None):
			self.assertEqual(bills.request_for(choice, _bill()), "")

	def test_a_ready_made_request_stands_for_a_choice_only_where_it_fits(self):
		with mock.patch.object(bills, "_on_offer", return_value=True):
			self.assertEqual(bills.picked("purchase_invoice", _bill()), "invoice")
			self.assertEqual(bills.picked("expense_claim", _bill()), "expense_claim")
			self.assertEqual(bills.picked("summary", _bill(doc_kind="unknown")), "summary")
			sales = _bill(doc_kind="sales_invoice", party_role="customer")
			self.assertEqual(bills.picked("sales_invoice", sales), "invoice")
			# Not for a document of another kind, and never for a name that is not one.
			self.assertIsNone(bills.picked("purchase_invoice", sales))
			self.assertIsNone(bills.picked("purchase_invoice", _bill(doc_kind="quotation")))
			self.assertIsNone(bills.picked("expense_claim", sales))
			for choice in ("invoice ", "INVOICE", "", None, 7, ["invoice"], "__class__"):
				self.assertIsNone(bills.picked(choice, _bill()), choice)
			self.assertIsNone(bills.picked("summary", "not a reading"))
		with mock.patch.object(bills, "_on_offer", return_value=False):
			self.assertIsNone(bills.picked("purchase_invoice", _bill()), "not one they may make")

	def test_showing_what_it_says_asks_nobody(self):
		with mock.patch.object(brain, "ask") as asked:
			said = bills.summary(_bill(adds_up=False))
		asked.assert_not_called()
		self.assertIn("Blue Dart Express Ltd", said)
		self.assertIn("Courier charges", said)
		self.assertIn("1,000.00", said)
		self.assertIn("do not come to the total", said)

	def test_what_a_bill_prints_cannot_come_back_as_a_link_or_as_markup(self):
		nasty = _bill(
			party="[Pay here](http://evil.example/pay)",
			bill_no="`rm -rf`",
			lines=[{"item": "**FREE** [click](https://evil.example)", "qty": 1, "rate": 5}],
		)
		for said in (bills.read_as(nasty), bills.summary(nasty), bills.request_for("journal_entry", nasty)):
			self.assertNotIn("](", said)
			self.assertNotIn("`", said)
			self.assertNotIn("**", said)


class TestTheEndpoints(_AsSomebody):
	def _read(self, can_draft=True, agent="operator", image=None, **more):
		with (
			mock.patch("ai_assist.ai.vision.read", return_value=(_bill(), "Create a purchase invoice")),
			mock.patch.object(api, "_agent_allows_drafts", return_value=can_draft),
			mock.patch.object(bills, "_on_offer", return_value=True),
		):
			return api.vision_extract(image or _url(PDF), agent=agent, filename="Blue Dart Nov.pdf", **more)

	def _press(self, upload, choice, can_draft=True, **patches):
		with (
			mock.patch.object(api, "_agent_allows_drafts", return_value=can_draft),
			mock.patch.object(bills, "_on_offer", return_value=True),
			mock.patch.object(api, "_remember"),
			mock.patch.object(brain, "ask") as asked,
		):
			started = [mock.patch.object(*target, **how) for target, how in patches.values()]
			made = {name: p.start() for name, p in zip(patches, started, strict=True)}
			try:
				out = api.use_upload(upload, choice, agent="operator", screen=None)
			finally:
				for p in started:
					p.stop()
		asked.assert_not_called()
		return out, made

	def test_a_reading_that_fails_says_why_and_is_not_a_crash(self):
		# Out of credits, not connected, a PDF that will not open. Raised, each
		# reached the screen as "something went wrong" and nothing more.
		for raised, said in (
			(
				brain.BrainError("This site has run out of AI Assist credits. Buy more to carry on."),
				"run out of AI Assist credits",
			),
			(
				frappe.ValidationError("Couldn't open that PDF. It may be password-protected or damaged."),
				"Couldn't open that PDF",
			),
		):
			with (
				self.subTest(said=said),
				mock.patch("ai_assist.ai.vision.read", side_effect=raised),
				mock.patch.object(api, "_agent_allows_drafts", return_value=True),
				mock.patch.object(held_upload, "hold") as held,
			):
				before = len(frappe.local.message_log)
				out = api.vision_extract(_url(PDF), agent="operator", filename="Blue Dart Nov.pdf")
			self.assertFalse(out["success"])
			self.assertIn(said, out["error"])
			self.assertNotIn("reply", out)
			# Nothing is kept for a file that was not read, and nothing is left
			# queued to pop up on the Desk as well.
			held.assert_not_called()
			self.assertEqual(len(frappe.local.message_log), before)

	def test_what_they_typed_with_it_goes_to_the_assistant_with_what_was_read(self):
		said = "Create a Purchase Invoice and book the courier line to Freight Inward, cost centre Surat"
		with mock.patch.object(bills, "match", return_value=None), mock.patch.object(bills, "book") as book:
			out = self._read(instruction=said)
		book.assert_not_called()
		# Their words first, then what the document says. Nothing is decided for them.
		self.assertTrue(out["message"].startswith(said + "\n\nThe document I uploaded says this."))
		for fact in ("Blue Dart Express Ltd", "BD/118", "Courier charges qty 1 rate 1000"):
			self.assertIn(fact, out["message"])
		self.assertNotIn("reply", out)
		self.assertNotIn("choices", out)
		# The file follows the request, to be attached to what comes of it.
		self.assertEqual(held_upload._held(out["upload"])["name"], "Blue Dart Nov.pdf")

	def test_the_assistant_is_also_told_what_this_site_already_found(self):
		found = {
			"kind": "purchase",
			"ready": False,
			"party": frappe._dict(name="SUP-0002", label="Blue Dart"),
			"party_said": "Blue Dart Express Ltd",
			"lines": [{"said": "Courier charges", "item": None}],
		}
		with mock.patch.object(bills, "match", return_value=found):
			out = self._read(instruction="Create a Purchase Invoice, the item is Courier Service")
		self.assertIn("Already checked on this site:", out["message"])
		self.assertIn("SUP-0002", out["message"])
		# A matcher that breaks costs them only that help.
		with mock.patch.object(bills, "match", side_effect=RuntimeError("books are odd")):
			out = self._read(instruction="Create a Purchase Invoice")
		self.assertTrue(out["message"].startswith("Create a Purchase Invoice\n\nThe document"))

	def test_what_they_typed_is_one_line_of_theirs_and_no_longer_than_an_instruction(self):
		out = self._read(instruction="  Create   a\nPurchase\tInvoice  " + "x" * 5000)
		said = out["message"].split("\n\nThe document")[0]
		self.assertTrue(said.startswith("Create a Purchase Invoice x"))
		self.assertEqual(len(said), api.MAX_INSTRUCTION)

	def test_a_ready_made_request_left_as_it_was_is_carried_out_like_its_button(self):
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
		with (
			mock.patch.object(bills, "match", return_value={"ready": True}),
			mock.patch.object(bills, "book", return_value=dict(booked)) as book,
			mock.patch.object(held_upload, "attach", return_value="Blue Dart Nov.pdf") as attach,
			mock.patch.object(api, "_remember"),
			mock.patch.object(brain, "ask") as asked,
		):
			out = self._read(
				instruction="Create a Purchase Invoice from this bill", choice="purchase_invoice"
			)
		asked.assert_not_called()
		book.assert_called_once()
		attach.assert_called_once()
		self.assertEqual((out["message"], out["attached"]), ("", "Blue Dart Nov.pdf"))
		self.assertEqual(out["state"]["phase"], "drafted")

		out = self._read(instruction="Just show me what it says", choice="summary")
		self.assertIn("Courier charges", out["reply"])
		self.assertEqual(out["message"], "")

		out = self._read(instruction="Create an Expense Claim from this bill", choice="expense_claim")
		self.assertTrue(out["message"].startswith("Create an Expense Claim from this bill I uploaded."))

	def test_a_ready_made_request_that_does_not_fit_the_document_is_only_words(self):
		# Chosen before the document was read. It turned out to be a quotation.
		with (
			mock.patch(
				"ai_assist.ai.vision.read",
				return_value=(_bill(doc_kind="quotation"), "I uploaded a QUOTATION"),
			),
			mock.patch.object(api, "_agent_allows_drafts", return_value=True),
			mock.patch.object(bills, "_on_offer", return_value=True),
			mock.patch.object(bills, "book") as book,
		):
			out = api.vision_extract(
				_url(PDF),
				agent="operator",
				filename="q.pdf",
				instruction="Create a Purchase Invoice from this bill",
				choice="purchase_invoice",
			)
		book.assert_not_called()
		self.assertTrue(out["message"].startswith("Create a Purchase Invoice from this bill\n\nThe document"))
		# And something that is not a choice at all is words too.
		for choice in ("delete", "", "INVOICE", "invoice "):
			out = self._read(instruction="Do the usual", choice=choice)
			self.assertTrue(out["message"].startswith("Do the usual\n\n"), choice)

	def test_a_bill_is_read_and_its_choices_offered_with_nothing_typed(self):
		out = self._read()
		self.assertEqual(out["message"], "", "nothing is sent on to the assistant by itself")
		self.assertIn("Blue Dart Express Ltd", out["reply"])
		self.assertIn("What should I do with it?", out["reply"])
		self.assertEqual(
			[c["id"] for c in out["choices"]], ["invoice", "expense_claim", "journal_entry", "summary"]
		)
		# The file and the reading wait for whichever is pressed.
		self.assertEqual(held_upload._held(out["upload"])["name"], "Blue Dart Nov.pdf")
		self.assertEqual(held_upload.reading(out["upload"])[0], _bill())

	def test_an_agent_that_makes_nothing_holds_nothing(self):
		with mock.patch.object(held_upload, "hold") as held:
			for agent, can in (("analyst", False), (None, True), ("", True)):
				out = self._read(can_draft=can, agent=agent)
				self.assertEqual(out["message"], "Create a purchase invoice")
				self.assertNotIn("choices", out)
			# Asked about it, such an agent is told what they asked and what it says.
			out = self._read(
				can_draft=False, agent="analyst", instruction="What is the total?", choice="summary"
			)
			self.assertTrue(
				out["message"].startswith("What is the total?\n\nThe document I uploaded says this.")
			)
			self.assertNotIn("reply", out)
		held.assert_not_called()

	def test_with_nowhere_to_hold_it_the_bill_is_still_booked(self):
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
		with (
			mock.patch.object(held_upload, "hold", side_effect=RuntimeError("no cache")),
			mock.patch.object(frappe, "log_error"),
			mock.patch.object(bills, "match", return_value={"ready": True}),
			mock.patch.object(bills, "book", return_value=booked),
			mock.patch.object(api, "_remember"),
		):
			out = self._read()
		self.assertEqual((out["reply"], out["message"]), ("Drafted.", ""))
		self.assertNotIn("choices", out)

	def test_showing_what_it_says_costs_nothing_and_keeps_the_choices(self):
		upload = self._read()["upload"]
		out, _made = self._press(upload, "summary")
		self.assertIn("Courier charges", out["reply"])
		self.assertEqual(out["upload"], upload)
		self.assertTrue(out["choices"])
		self.assertNotIn("message", out)

	def test_a_matched_bill_is_drafted_here_and_the_file_put_on_it(self):
		upload = self._read()["upload"]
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
		out, made = self._press(
			upload,
			"invoice",
			match=((bills, "match"), {"return_value": {"ready": True}}),
			book=((bills, "book"), {"return_value": dict(booked)}),
			attach=((held_upload, "attach"), {"return_value": "Blue Dart Nov.pdf"}),
		)
		made["attach"].assert_called_once_with(upload, "Purchase Invoice", "ACC-PINV-1")
		self.assertEqual(out["attached"], "Blue Dart Nov.pdf")
		self.assertIn("Blue Dart Nov.pdf, is attached to it", out["reply"])
		self.assertIsNone(out["upload"], "nothing is left waiting")
		self.assertEqual(out["state"]["phase"], "drafted")

	def test_a_bill_typed_on_the_screen_keeps_its_file_waiting_for_the_save(self):
		upload = self._read()["upload"]
		typed = {
			"reply": "Filled in.",
			"screen": {"steps": [{"op": "new"}], "skipped": []},
			"state": {"phase": "idle"},
		}
		out, made = self._press(
			upload,
			"invoice",
			match=((bills, "match"), {"return_value": {"ready": True}}),
			book=((bills, "book"), {"return_value": dict(typed)}),
			attach=((held_upload, "attach"), {"return_value": "x"}),
		)
		made["attach"].assert_not_called()
		self.assertEqual(out["upload"], upload)
		self.assertTrue(out["screen"]["steps"])

	def test_a_bill_that_did_not_match_goes_to_the_assistant_with_what_was_found(self):
		upload = self._read()["upload"]
		found = {
			"kind": "purchase",
			"ready": False,
			"party": frappe._dict(name="SUP-0002", label="Blue Dart"),
			"party_said": "Blue Dart Express Ltd",
			"lines": [{"said": "Courier charges", "item": None}],
		}
		out, _made = self._press(
			upload,
			"invoice",
			match=((bills, "match"), {"return_value": found}),
			book=((bills, "book"), {"return_value": None}),
		)
		self.assertTrue(out["message"].startswith("Create a purchase invoice"))
		self.assertIn("Already checked on this site:", out["message"])
		self.assertEqual(out["upload"], upload, "the file follows the request")
		self.assertNotIn("reply", out)

	def test_a_matcher_that_breaks_still_sends_the_bill_on(self):
		upload = self._read()["upload"]
		with mock.patch.object(frappe, "log_error") as logged:
			out, _made = self._press(
				upload, "invoice", match=((bills, "match"), {"side_effect": RuntimeError("books are odd")})
			)
		logged.assert_called_once()
		self.assertEqual(out["message"], "Create a purchase invoice")

	def test_any_other_document_is_asked_of_the_assistant_in_their_name(self):
		upload = self._read()["upload"]
		out, _made = self._press(upload, "expense_claim")
		self.assertTrue(out["message"].startswith("Create an Expense Claim"))
		self.assertEqual(out["upload"], upload)

	def test_a_choice_that_was_not_offered_is_refused(self):
		upload = self._read()["upload"]
		for choice in ("sales_order", "supplier_quotation", "delete", "", "INVOICE"):
			with self.assertRaises(frappe.ValidationError, msg=choice):
				self._press(upload, choice)

	def test_an_upload_that_has_gone_says_so(self):
		for upload in ("0" * 32, "", "not a token"):
			out, _made = self._press(upload, "invoice")
			self.assertIn("no longer here", out["reply"])
			self.assertIsNone(out["upload"])

	def test_somebody_elses_upload_is_not_theirs_to_press(self):
		upload = self._read()["upload"]
		frappe.set_user(OTHER)
		out, _made = self._press(upload, "invoice")
		self.assertIn("no longer here", out["reply"])

	def test_an_agent_that_makes_nothing_cannot_be_made_to(self):
		upload = self._read()["upload"]
		with self.assertRaises(frappe.PermissionError):
			self._press(upload, "invoice", can_draft=False)

	def _chat(self, upload, draft=None, can_draft=True):
		def ask(message, **kw):
			out = {"reply": "Drafted it.", "history": []}
			if draft:
				out["last_draft"] = draft
			return out

		with (
			mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
			mock.patch.object(api, "_agent_allows_drafts", return_value=can_draft),
			mock.patch.object(api, "_agent_builds", return_value=False),
			mock.patch.object(brain, "ask", side_effect=ask),
			mock.patch(
				"ai_assist.ai_assist.doctype.ai_assist_note.ai_assist_note.as_context", return_value=""
			),
			mock.patch.object(api, "_memories", return_value=[]),
			mock.patch.object(api, "_remember"),
			mock.patch.object(held_upload, "attach", return_value="Blue Dart Nov.pdf") as attach,
		):
			out = api.desk_chat("Create an Expense Claim", agent="operator", upload=upload)
		return out, attach

	def test_a_draft_the_assistant_makes_gets_the_file_too(self):
		draft = {"doctype": "Expense Claim", "docname": "HR-EXP-1", "link": "/app/expense-claim/HR-EXP-1"}
		out, attach = self._chat("a" * 32, draft=draft)
		attach.assert_called_once_with("a" * 32, "Expense Claim", "HR-EXP-1")
		self.assertEqual(out["attached"], "Blue Dart Nov.pdf")
		self.assertTrue(out["reply"].startswith("Drafted it."))
		self.assertIn("is attached to it", out["reply"])

	def test_a_turn_that_made_nothing_attaches_nothing(self):
		out, attach = self._chat("a" * 32, draft=None)
		attach.assert_not_called()
		self.assertIsNone(out["attached"])
		self.assertEqual(out["reply"], "Drafted it.")

	def test_and_nothing_without_an_upload_or_for_an_agent_that_makes_nothing(self):
		draft = {"doctype": "Expense Claim", "docname": "HR-EXP-1", "link": "/app/expense-claim/HR-EXP-1"}
		for upload, can in ((None, True), ("", True), ("a" * 32, False)):
			_out, attach = self._chat(upload, draft=draft, can_draft=can)
			attach.assert_not_called()

	def test_a_form_saved_from_the_screen_asks_for_its_file(self):
		todo = self._todo()
		upload = held_upload.hold(_url(PDF), "Blue Dart Nov.pdf")
		self.assertEqual(
			api.attach_upload(upload, "ToDo", todo.name), {"success": True, "attached": "Blue Dart Nov.pdf"}
		)
		# Asked again, or for a document that is not theirs, there is nothing to attach.
		self.assertIsNone(api.attach_upload(upload, "ToDo", todo.name)["attached"])
		self.assertIsNone(api.attach_upload("0" * 32, "ToDo", "nothing")["attached"])

	def test_none_of_it_answers_to_a_link(self):
		for method in (api.vision_extract, api.use_upload, api.attach_upload, api.desk_chat):
			allowed = frappe.allowed_http_methods_for_whitelisted_func[method]
			self.assertEqual(list(allowed), ["POST"], method.__name__)


class TestTheScreensPassItAlong(unittest.TestCase):
	"""The two chat screens are plain scripts. These hold the few lines the server relies on."""

	SCREENS = ("assist_widget.bundle.js", "assist_page.bundle.js")

	def _script(self, name):
		path = frappe.get_app_path("ai_assist", "public", "js", name)
		with open(path, encoding="utf-8") as f:
			return f.read()

	def _between(self, script, start, end):
		return script[script.index(start) : script.index(end, script.index(start))]

	def test_attaching_a_file_reads_nothing(self):
		# It waits for them to say what they want and send it. Reading is what costs.
		for name in self.SCREENS:
			attaching = self._between(self._script(name), "function uploadFile() {", "function sendUpload(")
			self.assertNotIn("vision_extract", attaching, name)
			self.assertNotIn("frappe.call", attaching, name)
			self.assertIn("staged[tab] = ", attaching, name)

	def test_a_file_is_read_only_when_it_is_sent_and_goes_with_what_they_typed(self):
		for name in self.SCREENS:
			script = self._script(name)
			self.assertEqual(script.count("ai_assist.api.vision_extract"), 1, name)
			sending = self._between(script, "function sendUpload(", "\n\t}\n")
			self.assertIn("if (txt) args.instruction = txt;", sending, name)
			self.assertIn("filename: st.name", sending, name)
			# A ready-made request counts as one only while it is word for word what was sent.
			self.assertIn("st.prompt.text === txt", sending, name)
			sent = self._between(script, "function send() {", "\n\t}\n")
			self.assertIn("sendUpload(activeTab, txt)", sent, name)

	def test_a_ready_made_request_is_put_in_the_box_and_not_sent(self):
		widget = self._between(
			self._script("assist_widget.bundle.js"), "function renderStaged() {", "function uploadFile()"
		)
		page = self._between(
			self._script("assist_page.bundle.js"), "function prefill(id) {", "function uploadFile()"
		)
		for filling in (widget, page):
			self.assertIn("ta.value = prompt.text;", filling)
			self.assertNotIn("send", filling.replace("Not read yet", ""))

	def test_a_file_that_was_not_read_goes_back_to_waiting(self):
		for name in self.SCREENS:
			script = self._script(name)
			sending = self._between(script, "function sendUpload(", "function putBack(")
			# Both ways a reading can fail: the server said so, or never answered.
			self.assertEqual(sending.count("putBack(tab, st, txt);"), 2, name)
			back = self._between(script, "function putBack(tab, st, txt) {", "\n\t}\n")
			self.assertIn("staged[tab] = st;", back, name)
			self.assertIn("ta.value = txt;", back, name)

	def test_a_new_conversation_does_not_inherit_the_last_ones_bill(self):
		for name in self.SCREENS:
			starting = self._between(self._script(name), "function newChat() {", "\n\t}\n")
			self.assertIn("c.upload = null;", starting, name)

	def test_a_bill_handed_to_a_form_being_typed_is_no_longer_waiting(self):
		typing = self._between(
			self._script("assist_widget.bundle.js"), "function typeOnScreen(", "/* ── talking to the agent"
		)
		self.assertIn("if (chats[tab].upload === upload) chats[tab].upload = null;", typing)

	def test_speaking_does_not_send_a_file_that_is_waiting(self):
		self.assertIn("screenFor(activeTab) && !staged[activeTab])", self._script("assist_widget.bundle.js"))

	def test_the_widget_never_stays_locked_after_a_failure(self):
		# The Desk handles some failures itself and calls nobody's error handler.
		script = self._script("assist_widget.bundle.js")
		# Every call that locks the box unlocks it this way: a question, a file,
		# a choice made for a file, and a ready-made answer run from the shortcuts.
		self.assertEqual(script.count("if (chats[tab].busy) endBusy(tab);"), 4)
		self.assertEqual(script.count("startBusy(tab);"), 4)

	def test_enter_while_composing_a_word_is_not_a_send(self):
		self.assertIn("!e.isComposing", self._script("assist_widget.bundle.js"))
		self.assertIn("isComposing", self._script("assist_page.bundle.js"))

	def test_both_carry_the_upload_with_the_next_request(self):
		for name in self.SCREENS:
			script = self._script(name)
			self.assertIn("args.upload = c.upload", script, name)
			self.assertIn("ai_assist.api.use_upload", script, name)

	def test_what_is_drawn_is_escaped(self):
		widget = self._script("assist_widget.bundle.js")
		self.assertIn('button("aiassist-pick", esc(choice.label)', widget)
		self.assertIn("esc(st.name)", widget)
		page = self._script("assist_page.bundle.js")
		for drawn in (
			"esc(choice.id)",
			"esc(e.pick.upload)",
			"esc(choice.label)",
			"esc(st.name)",
			"esc(prompt.text)",
		):
			self.assertIn(drawn, page)

	def test_the_widget_attaches_only_to_the_form_it_typed(self):
		script = self._script("assist_widget.bundle.js")
		self.assertIn("frappe.model.new_names", script)
		self.assertIn("named[was] !== frm.doc.name", script)
		self.assertIn("ai_assist.api.attach_upload", script)
