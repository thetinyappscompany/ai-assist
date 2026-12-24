# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""When a WhatsApp answer carries the document itself, as a PDF.

Someone who asks for an invoice wants the invoice. The answer upstream may ask
for a document to be sent with the reply, and that is all it may do: whether it
is printed is decided here, as the person the answer was built for, by the same
rules as the Print button. The text goes first, so the document is never the
only copy of anything, and a document that cannot go is said so in words
instead of being left as a promise.
"""

import base64
import unittest
from unittest import mock

import frappe
from frappe.tests import IntegrationTestCase

from ai_assist.ai import brain
from ai_assist.whatsapp import api as wa

ANSWER = "Here is invoice SINV-1."


def _one_page_pdf():
	"""A real PDF, small: a file kept on the site is checked to be one."""
	import io

	from pypdf import PdfWriter

	writer, out = PdfWriter(), io.BytesIO()
	writer.add_blank_page(width=200, height=200)
	writer.write(out)
	return out.getvalue()


PDF = _one_page_pdf()
OUTSIDER = "wa-doc-outsider@example.com"


class _Doc(dict):
	"""Stands in for a Frappe document."""

	def __getattr__(self, k):
		return self.get(k)


def _autoreply(attachments=(), reply=ANSWER, voice="Never"):
	"""Drive autoreply over one message and report what went out, in order."""
	seen = {"out": [], "asked_with": None}
	msg = _Doc(
		name="WAM-1",
		direction="Incoming",
		instance="sales",
		chat="CHAT-1",
		contact="919800000001",
		message_type="text",
		body="send me invoice SINV-1",
		from_number="919800000001",
	)
	inst = _Doc(name="sales", auto_reply=1, auto_reply_agent="analyst", voice_replies=voice)

	def _compose(m, agent, gate, attach=None, failed=None):
		seen["asked_with"] = attach
		if attach is not None:
			attach.extend(attachments)
		return reply

	with (
		mock.patch.object(
			wa.frappe,
			"get_doc",
			side_effect=lambda dt, *a, **k: msg if dt == "AI Assist WhatsApp Message" else inst,
		),
		mock.patch.object(wa, "_is_direct_chat", return_value=True),
		mock.patch.object(wa, "_was_group", return_value=False),
		mock.patch("ai_assist.ai.licence.check", return_value={"ok": True}),
		mock.patch("ai_assist.ai.telemetry.set_context"),
		mock.patch("ai_assist.ai.telemetry.clear_context"),
		mock.patch.object(
			wa,
			"_contact_gate",
			return_value={"blocked": False, "user": "Administrator", "allow_create": 0, "allow_build": 0},
		),
		mock.patch.object(wa, "_over_the_hourly_limit", return_value=False),
		mock.patch.object(wa, "_compose_reply", side_effect=_compose),
		mock.patch.object(wa, "_set_typing"),
		mock.patch.object(wa, "_send_voice", side_effect=lambda i, m, t, u: seen["out"].append(("voice", t))),
		mock.patch.object(wa, "_send_reply", side_effect=lambda i, m, t: seen["out"].append(("text", t))),
		mock.patch.object(
			wa,
			"_send_document",
			side_effect=lambda i, m, d, u: seen["out"].append(("document", d["name"], u)),
		),
	):
		wa.autoreply("WAM-1")
	return seen


def _doc(name):
	return {"doctype": "Sales Invoice", "name": name, "print_format": None}


class TestWhenADocumentGoesWithTheAnswer(unittest.TestCase):
	def test_the_text_goes_first_and_the_document_after_it(self):
		seen = _autoreply([_doc("SINV-1")])
		self.assertEqual(seen["out"], [("text", ANSWER), ("document", "SINV-1", "Administrator")])

	def test_it_is_printed_as_the_person_the_answer_was_for(self):
		seen = _autoreply([_doc("SINV-1")])
		self.assertEqual(seen["out"][1][2], "Administrator")

	def test_an_answer_with_no_document_sends_none(self):
		self.assertEqual(_autoreply()["out"], [("text", ANSWER)])

	def test_one_answer_carries_a_few_and_no_more(self):
		seen = _autoreply([_doc(f"SINV-{n}") for n in range(7)])
		self.assertEqual(len([o for o in seen["out"] if o[0] == "document"]), wa.MAX_ATTACHMENTS)

	def test_no_reply_means_no_document_either(self):
		self.assertEqual(_autoreply([_doc("SINV-1")], reply="")["out"], [])

	def test_a_spoken_answer_still_comes_last(self):
		seen = _autoreply([_doc("SINV-1")], voice="Always")
		self.assertEqual([o[0] for o in seen["out"]], ["text", "document", "voice"])

	def test_the_answer_is_asked_for_in_a_way_that_can_carry_one(self):
		self.assertEqual(_autoreply()["asked_with"], [])


class TestWhatIsAskedUpstream(unittest.TestCase):
	def _compose(self, attach, came_back=None):
		msg = _Doc(name="WAM-1", body="send me invoice SINV-1", contact="919800000001", chat="CHAT-1")
		out = {"reply": ANSWER, "attachments": came_back}
		with (
			mock.patch("ai_assist.ai.agent.run_agent", return_value=out) as run,
			mock.patch.object(wa, "_chat_history", return_value=[]),
			mock.patch.object(wa, "_agent_builds", return_value=False),
		):
			kwargs = {} if attach is False else {"attach": attach}
			reply = wa._compose_reply(msg, "analyst", {"allow_create": 0, "allow_build": 0}, **kwargs)
		return reply, run.call_args.kwargs

	def test_a_caller_that_can_send_a_file_says_so_and_gets_the_list(self):
		wanted = []
		reply, asked = self._compose(wanted, [_doc("SINV-1"), "not a document"])
		self.assertTrue(asked["can_attach"])
		self.assertEqual(wanted, [_doc("SINV-1")])
		self.assertEqual(reply, ANSWER)

	def test_a_caller_that_cannot_is_not_offered_one(self):
		_reply, asked = self._compose(False, [_doc("SINV-1")])
		self.assertFalse(asked["can_attach"])

	def test_the_flag_travels_as_a_fact_about_the_channel(self):
		with (
			mock.patch.object(brain, "register_user"),
			mock.patch.object(brain, "_call", return_value={"reply": "ok"}) as call,
		):
			brain.ask("hello", channel="WhatsApp", user="Administrator", can_attach=True)
			sent = frappe.parse_json(call.call_args.kwargs["payload"]["context"])
			self.assertEqual(sent["can_attach"], 1)
			brain.ask("hello", channel="Desk", user="Administrator")
			sent = frappe.parse_json(call.call_args.kwargs["payload"]["context"])
			self.assertEqual(sent["can_attach"], 0)


class TestWhatMayBePrinted(IntegrationTestCase):
	"""Decided here, as the person asking, whatever the answer asked for."""

	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		if not frappe.db.exists("User", OUTSIDER):
			frappe.get_doc(
				{"doctype": "User", "email": OUTSIDER, "first_name": "Outsider", "send_welcome_email": 0}
			).insert(ignore_permissions=True)
		cls.todo = frappe.get_doc(
			{"doctype": "ToDo", "description": "Send the quotation", "allocated_to": "Administrator"}
		).insert(ignore_permissions=True)

	def setUp(self):
		self.who = frappe.session.user

	def tearDown(self):
		frappe.set_user(self.who)

	def _print(self, as_user="Administrator", pdf=PDF, **wanted):
		wanted = {"doctype": "ToDo", "name": self.todo.name, **wanted}
		with mock.patch.object(wa.frappe, "get_print", return_value=pdf) as printer:
			try:
				return wa._print_as(wanted, as_user), printer
			finally:
				self.asked_as_after = frappe.session.user

	def test_someone_allowed_gets_the_pdf_named_after_the_document(self):
		(name, pdf), printer = self._print()
		self.assertEqual((name, pdf), (f"{self.todo.name}.pdf", PDF))
		self.assertTrue(printer.call_args.kwargs["as_pdf"])

	def test_whoever_ran_the_job_is_who_it_is_handed_back_to(self):
		self._print(as_user="Administrator")
		self.assertEqual(self.asked_as_after, self.who)
		with self.assertRaises(wa.CannotAttach):
			self._print(as_user=OUTSIDER)
		self.assertEqual(self.asked_as_after, self.who)

	def test_someone_who_may_not_see_it_is_refused_and_nothing_is_printed(self):
		with mock.patch.object(wa.frappe, "get_print", return_value=PDF) as printer:
			with self.assertRaises(wa.CannotAttach) as e:
				wa._print_as({"doctype": "ToDo", "name": self.todo.name}, OUTSIDER)
		self.assertIn("permission", str(e.exception))
		printer.assert_not_called()

	def test_a_document_that_is_not_there_is_said_so(self):
		for wanted in (
			{"name": "TODO-NOT-THERE"},
			{"doctype": "No Such DocType"},
			{"doctype": ""},
			{"name": ""},
		):
			with self.assertRaises(wa.CannotAttach, msg=wanted):
				self._print(**wanted)

	def test_a_settings_page_or_a_table_row_is_not_a_document_to_send(self):
		for doctype, name in (("Print Settings", "Print Settings"), ("DocField", "anything")):
			with self.assertRaises(wa.CannotAttach, msg=doctype):
				self._print(doctype=doctype, name=name)

	def test_a_draft_prints_only_where_the_site_prints_drafts(self):
		meta = frappe.get_meta("ToDo")
		submittable = mock.Mock(wraps=meta, istable=0, issingle=0, is_submittable=1)
		for allowed in (0, 1):
			settings = frappe._dict(allow_print_for_draft=allowed, allow_print_for_cancelled=0)
			with (
				mock.patch.object(wa.frappe, "get_meta", return_value=submittable),
				mock.patch.object(wa.frappe, "get_cached_doc", return_value=settings),
			):
				if allowed:
					self.assertEqual(self._print()[0][1], PDF)
				else:
					with self.assertRaises(wa.CannotAttach) as e:
						self._print()
					self.assertIn("draft", str(e.exception))

	def test_a_print_format_that_is_not_this_documents_is_ignored(self):
		_out, printer = self._print(print_format="No Such Format")
		self.assertIsNone(printer.call_args.kwargs["print_format"])

	def test_too_large_or_empty_is_not_sent(self):
		for pdf in (b"", b"x" * (wa.MAX_DOCUMENT_BYTES + 1)):
			with self.assertRaises(wa.CannotAttach):
				self._print(pdf=pdf)

	def test_a_name_with_a_slash_is_still_one_file_name(self):
		with (
			mock.patch.object(wa.frappe.db, "exists", return_value=True),
			mock.patch.object(wa.frappe, "get_doc", return_value=mock.Mock(docstatus=1)),
			mock.patch.object(wa.frappe, "get_print", return_value=PDF),
		):
			name, _pdf = wa._print_as({"doctype": "ToDo", "name": "SINV/2026/0001"}, "Administrator")
		self.assertEqual(name, "SINV-2026-0001.pdf")


class TestSendingIt(IntegrationTestCase):
	def setUp(self):
		self._clean()
		frappe.get_doc(
			{"doctype": "AI Assist WhatsApp Instance", "instance_id": "wa-doc-test", "label": "Document test"}
		).insert(ignore_permissions=True)
		self.inst = _Doc(name="wa-doc-test")
		self.msg = _Doc(name="WAM-IN", contact=None, chat=None, from_number="919800000001")
		self.said = []

	def tearDown(self):
		self._clean()
		frappe.db.commit()

	def _clean(self):
		for name in frappe.get_all(
			"AI Assist WhatsApp Message", filters={"instance": "wa-doc-test"}, pluck="name"
		):
			frappe.delete_doc("AI Assist WhatsApp Message", name, force=True, ignore_permissions=True)
		frappe.db.delete("AI Assist WhatsApp Instance", {"name": "wa-doc-test"})

	def _send(self, printed=("SINV-1.pdf", PDF), node=None):
		node = node or mock.Mock(return_value={"id": "WA-ID-1"})
		printer = (
			mock.Mock(side_effect=printed)
			if isinstance(printed, Exception)
			else mock.Mock(return_value=printed)
		)
		with (
			mock.patch.object(wa, "_print_as", printer),
			mock.patch.object(wa, "_node", node),
			mock.patch.object(wa, "_send_reply", side_effect=lambda i, m, t: self.said.append(t)),
			mock.patch.object(frappe, "get_doc", wraps=frappe.get_doc),
		):
			sent = wa._send_document(self.inst, self.msg, _doc("SINV-1"), "Administrator")
		rows = frappe.get_all(
			"AI Assist WhatsApp Message",
			filters={"instance": "wa-doc-test"},
			fields=[
				"name",
				"status",
				"message_type",
				"file_name",
				"media_mime",
				"media_url",
				"to_number",
				"error",
			],
		)
		return sent, node, rows

	def test_the_pdf_goes_to_the_node_as_a_document(self):
		sent, node, _rows = self._send()
		self.assertTrue(sent)
		action, instance, payload = node.call_args.args
		self.assertEqual((action, instance), ("send", "wa-doc-test"))
		self.assertEqual(
			{k: payload[k] for k in ("to", "type", "mime", "file_name")},
			{"to": "919800000001", "type": "document", "mime": "application/pdf", "file_name": "SINV-1.pdf"},
		)
		self.assertEqual(base64.b64decode(payload["doc_b64"]), PDF)
		self.assertEqual(self.said, [])

	def test_what_was_sent_is_kept_with_the_message_privately(self):
		_sent, _node, rows = self._send()
		self.assertEqual(len(rows), 1)
		row = rows[0]
		self.assertEqual(
			(row.status, row.message_type, row.file_name, row.media_mime),
			("Sent", "document", "SINV-1.pdf", "application/pdf"),
		)
		kept = frappe.get_doc(
			"File", {"attached_to_doctype": "AI Assist WhatsApp Message", "attached_to_name": row.name}
		)
		self.assertTrue(kept.is_private)
		self.assertTrue(kept.get_content().startswith(b"%PDF"))
		self.assertEqual(row.media_url, kept.file_url)

	def test_a_document_that_may_not_be_printed_is_said_so_and_nothing_is_sent(self):
		sent, node, rows = self._send(printed=wa.CannotAttach("You do not have permission to print it."))
		self.assertFalse(sent)
		node.assert_not_called()
		self.assertEqual(rows, [])
		self.assertEqual(self.said, ["You do not have permission to print it."])

	def test_a_printer_that_breaks_is_an_apology_not_a_traceback(self):
		sent, node, _rows = self._send(printed=OSError("wkhtmltopdf not found at /usr/bin"))
		self.assertFalse(sent)
		node.assert_not_called()
		self.assertEqual(len(self.said), 1)
		self.assertIn("could not make the PDF", self.said[0])
		self.assertNotIn("wkhtmltopdf", self.said[0])

	def test_a_node_that_refuses_is_recorded_and_the_person_is_told(self):
		refuses = mock.Mock(
			side_effect=frappe.ValidationError("Gateway error: this node sends text and audio")
		)
		sent, _node, rows = self._send(node=refuses)
		self.assertFalse(sent)
		self.assertEqual(rows[0].status, "Failed")
		self.assertIn("this node sends text and audio", rows[0].error)
		self.assertEqual(len(self.said), 1)
		self.assertIn("could not send the PDF", self.said[0])
