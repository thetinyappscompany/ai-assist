# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Alerts: a WhatsApp message when a document is created, submitted or cancelled.

The hook behind this listens to a named list of business documents and to
nothing else, so the first thing tested is that it stays out of the way: no
catch-all, no rule no work, a broken rule no failed save. After that it is
about who is told. A rule names people, and a
rule cannot be allowed to show somebody a document they could not open, or to
turn a bulk import into a flood from a number WhatsApp would then ban.
"""

import unittest
from unittest import mock

import frappe

from ai_assist import hooks, reach
from ai_assist.ai_assist.doctype.ai_assist_alert import ai_assist_alert as alerts
from ai_assist.tests import reaching
from ai_assist.tests.reaching import CLERK_PHONE, MANAGER, MANAGER_PHONE

DOCTYPE = "AI Assist Alert"
ORDER = "Alert Test Order"
DELIVER = "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.deliver"


def _order_doctype():
	"""A submittable document only a System Manager may open."""
	if frappe.db.exists("DocType", ORDER):
		return
	frappe.get_doc(
		{
			"doctype": "DocType",
			"name": ORDER,
			"module": "Custom",
			"custom": 1,
			"is_submittable": 1,
			"autoname": "hash",
			"title_field": "customer",
			"fields": [
				{"fieldname": "customer", "fieldtype": "Data", "label": "Customer"},
				{"fieldname": "grand_total", "fieldtype": "Currency", "label": "Grand Total"},
				{"fieldname": "territory", "fieldtype": "Data", "label": "Territory"},
			],
			"permissions": [
				{
					"role": "System Manager",
					"read": 1,
					"write": 1,
					"create": 1,
					"submit": 1,
					"cancel": 1,
					"delete": 1,
				}
			],
		}
	).insert(ignore_permissions=True)


def _order(**over):
	doc = {"doctype": ORDER, "customer": "Asha Traders", "grand_total": 75000, "territory": "West"}
	doc.update(over)
	return frappe.get_doc(doc).insert(ignore_permissions=True)


def _alert(to=(MANAGER_PHONE,), **over):
	doc = {
		"doctype": DOCTYPE,
		"title": "Large order",
		"document_type": ORDER,
		"event": "Submitted",
		"recipients": [{"member": phone} for phone in to],
	}
	doc.update(over)
	return frappe.get_doc(doc)


class _Base(reaching.Base, unittest.TestCase):
	@classmethod
	def setUpClass(cls):
		frappe.set_user("Administrator")
		_order_doctype()
		frappe.db.commit()

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		frappe.db.delete(ORDER)
		frappe.delete_doc("DocType", ORDER, force=True, ignore_permissions=True)
		frappe.db.commit()

	def setUp(self):
		super().setUp()
		reaching.number()
		# The test's own order stands in for a Sales Order: it is put on the list
		# of watched documents, and hooked the way the listed ones are, for the
		# length of one test.
		listed = mock.patch.object(alerts, "WATCHABLE", (*alerts.WATCHABLE, ORDER))
		listed.start()
		self.addCleanup(listed.stop)
		frappe.local.doc_events_hooks = None
		frappe.get_doc_hooks()[ORDER] = {moment: [alerts.HANDLER] for moment in alerts.EVENTS}
		self.addCleanup(setattr, frappe.local, "doc_events_hooks", None)

	def tearDown(self):
		frappe.db.rollback()
		frappe.db.delete(ORDER)
		super().tearDown()


class TestSettingOneUp(_Base):
	def test_a_plain_rule_saves(self):
		doc = _alert().insert()
		self.assertEqual((doc.max_per_hour, doc.event), (20, "Submitted"))

	def test_a_document_that_is_never_submitted_cannot_be_waited_on(self):
		self.assertRaises(frappe.ValidationError, _alert(document_type="ToDo", event="Submitted").insert)
		_alert(document_type="ToDo", event="Created").insert()

	def test_only_the_documents_the_hooks_listen_to_can_be_chosen(self):
		# A rule about anything else would save, and then never say a word.
		for unheard in ("Note", "Role", "File"):
			with self.subTest(document=unheard):
				self.assertNotIn(unheard, alerts.WATCHABLE)
				with self.assertRaises(frappe.ValidationError) as refused:
					_alert(document_type=unheard, event="Created").insert()
				self.assertIn("cannot watch", str(refused.exception))

	def test_the_form_is_offered_the_listed_documents_this_site_has(self):
		frappe.set_user(MANAGER)
		offered = alerts.watchable()
		self.assertIn("ToDo", offered)
		self.assertIn(ORDER, offered)
		self.assertLessEqual(set(offered), set(alerts.WATCHABLE))
		for name in offered:
			self.assertTrue(frappe.db.exists("DocType", name), name)
		frappe.set_user(reaching.CLERK)
		self.assertRaises(frappe.PermissionError, alerts.watchable)

	def test_it_cannot_watch_its_own_records_or_rows_of_a_table(self):
		for bad in (
			"AI Assist WhatsApp Message",
			"AI Call Log",
			"AI Assist Alert Recipient",
			"System Settings",
		):
			with self.subTest(document=bad):
				self.assertRaises(frappe.ValidationError, _alert(document_type=bad, event="Created").insert)

	def test_a_condition_needs_a_real_field_and_a_number_where_it_compares_one(self):
		self.assertRaises(
			frappe.ValidationError, _alert(field="no_such", operator="equals", value="x").insert
		)
		self.assertRaises(frappe.ValidationError, _alert(field="grand_total", value="5").insert)
		self.assertRaises(
			frappe.ValidationError,
			_alert(field="grand_total", operator="is more than", value="a lot").insert,
		)
		self.assertRaises(
			frappe.ValidationError, _alert(field="customer", operator="is more than", value="5").insert
		)
		_alert(field="grand_total", operator="is more than", value="50,000").insert()

	def test_somebody_has_to_be_told_and_each_only_once(self):
		self.assertRaises(frappe.ValidationError, _alert(to=()).insert)
		doc = _alert(to=(MANAGER_PHONE, MANAGER_PHONE, CLERK_PHONE)).insert()
		self.assertEqual([r.member for r in doc.recipients], [MANAGER_PHONE, CLERK_PHONE])

	def test_only_people_who_can_be_answered_may_be_named(self):
		frappe.db.set_value("AI Assist WhatsApp Team Member", CLERK_PHONE, "enabled", 0)
		self.assertRaises(frappe.ValidationError, _alert(to=(CLERK_PHONE,)).insert)

	def test_a_message_naming_a_field_the_document_does_not_have_is_refused(self):
		self.assertRaises(frappe.ValidationError, _alert(message="{customer} in {teritory}").insert)
		_alert(message="{customer} in {territory}, entered by {owner}").insert()

	def test_the_hourly_ceiling_has_a_ceiling(self):
		self.assertEqual(_alert(max_per_hour=5000).insert().max_per_hour, alerts.MAX_PER_HOUR)

	def test_the_assistant_cannot_set_one_up_for_itself(self):
		frappe.local.request = frappe._dict(headers={"Authorization": "token abc:def"})
		self.assertRaises(frappe.PermissionError, _alert().insert)
		frappe.local.request = None
		doc = _alert().insert()
		frappe.local.request = frappe._dict(headers={"Authorization": "Bearer xyz"})
		self.assertRaises(frappe.PermissionError, doc.save)
		self.assertRaises(frappe.PermissionError, doc.delete)


class TestWhatIsListenedTo(unittest.TestCase):
	"""The hooks name each kind of document. Nothing is attached to every save."""

	def test_no_hook_is_attached_to_every_document(self):
		self.assertNotIn("*", hooks.doc_events)
		for doctype in hooks.doc_events:
			self.assertIsInstance(doctype, str)
			self.assertNotIn("*", doctype)

	def test_each_listed_document_is_heard_at_all_three_moments(self):
		self.assertGreater(len(alerts.WATCHABLE), 20)
		for doctype in ("Sales Order", "Sales Invoice", "Purchase Order", "Payment Entry", "Lead", "ToDo"):
			self.assertIn(doctype, alerts.WATCHABLE)
		for doctype in alerts.WATCHABLE:
			with self.subTest(document=doctype):
				self.assertEqual(
					hooks.doc_events[doctype], {moment: alerts.HANDLER for moment in alerts.EVENTS}
				)

	def test_none_of_this_apps_own_records_is_on_the_list(self):
		own = set(frappe.get_all("DocType", filters={"module": ("in", alerts.OWN_MODULES)}, pluck="name"))
		self.assertEqual(own & set(alerts.WATCHABLE), set())


class TestNoticing(_Base):
	def test_a_listed_document_reaches_the_rule_through_the_real_hook(self):
		rule = _alert(document_type="ToDo", event="Created", title="New task").insert()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			todo = frappe.get_doc({"doctype": "ToDo", "description": "Ring Asha Traders"}).insert()
			frappe.get_doc({"doctype": "Note", "title": "Not listened to"}).insert()
		queued = [c.kwargs for c in enqueue.call_args_list if c.args and c.args[0] == DELIVER]
		self.assertEqual(
			[(kw["alert"], kw["doctype"], kw["docname"]) for kw in queued],
			[(rule.name, "ToDo", todo.name)],
		)

	def test_a_site_with_no_rules_does_no_work(self):
		with mock.patch.object(frappe, "enqueue") as enqueue:
			order = _order()
			order.submit()
		enqueue.assert_not_called()
		self.assertEqual(alerts.watched(), {})

	def test_the_matching_moment_queues_the_message_for_after_the_save(self):
		rule = _alert().insert()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			order = _order()
			created = [c for c in enqueue.call_args_list if c.args and c.args[0] == DELIVER]
			order.submit()
			submitted = [c for c in enqueue.call_args_list if c.args and c.args[0] == DELIVER]
		self.assertEqual(created, [])
		self.assertEqual(len(submitted), 1)
		kw = submitted[0].kwargs
		self.assertEqual((kw["alert"], kw["doctype"], kw["docname"]), (rule.name, ORDER, order.name))
		self.assertTrue(kw["enqueue_after_commit"])

	def test_each_moment_is_its_own_rule(self):
		_alert(event="Created", title="New order").insert()
		_alert(event="Cancelled", title="Order cancelled").insert()
		with mock.patch.object(frappe, "enqueue") as enqueue:
			order = _order()
			order.submit()
			order.cancel()
		queued = [c for c in enqueue.call_args_list if c.args and c.args[0] == DELIVER]
		self.assertEqual(len(queued), 2)

	def test_switching_a_rule_off_stops_it_at_once(self):
		rule = _alert().insert()
		self.assertIn(ORDER, alerts.watched())
		rule.enabled = 0
		rule.save()
		self.assertNotIn(ORDER, alerts.watched())
		rule.enabled = 1
		rule.save()
		rule.delete()
		self.assertNotIn(ORDER, alerts.watched())

	def test_a_bulk_import_and_a_migration_are_not_news(self):
		_alert(event="Created").insert()
		for flag in ("in_import", "in_migrate", "in_install", "in_patch"):
			frappe.flags[flag] = True
			try:
				with mock.patch.object(frappe, "enqueue") as enqueue:
					_order()
				self.assertEqual(
					[c for c in enqueue.call_args_list if c.args and c.args[0] == DELIVER], [], flag
				)
			finally:
				frappe.flags[flag] = False

	def test_a_broken_lookup_never_stops_the_document_being_saved(self):
		_alert(event="Created").insert()
		with mock.patch.object(alerts, "watched", side_effect=Exception("cache is down")):
			order = _order()
		self.assertTrue(frappe.db.exists(ORDER, order.name))


class TestWhichDocumentsCount(_Base):
	def _counts(self, order, **rule):
		return alerts.matches(_alert(**rule), order)

	def test_no_condition_means_every_one(self):
		self.assertTrue(self._counts(_order()))

	def test_amounts_compare_as_numbers(self):
		order = _order(grand_total=75000)
		for operator, value, expected in (
			("is more than", "50000", True),
			("is more than", "75000", False),
			("is at least", "75,000", True),
			("is less than", "75000", False),
			("is at most", "75000", True),
			("equals", "75000.00", True),
			("is not", "75000", False),
		):
			with self.subTest(operator=operator, value=value):
				self.assertEqual(
					self._counts(order, field="grand_total", operator=operator, value=value), expected
				)

	def test_words_compare_without_minding_capitals(self):
		order = _order(territory="West")
		self.assertTrue(self._counts(order, field="territory", operator="equals", value="west"))
		self.assertFalse(self._counts(order, field="territory", operator="equals", value="East"))
		self.assertTrue(self._counts(order, field="territory", operator="is not", value="East"))
		self.assertTrue(self._counts(order, field="customer", operator="contains", value="traders"))
		self.assertFalse(self._counts(order, field="customer", operator="contains", value="exports"))


class TestTelling(_Base):
	def test_the_plain_message_says_what_happened_how_much_by_whom_with_a_link(self):
		rule = _alert().insert()
		order = _order()
		order.submit()
		with reaching.phones() as sent:
			told = alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual(told, 1)
		number, text = sent[0]
		self.assertEqual(number, MANAGER_PHONE)
		lines = text.split("\n")
		self.assertEqual(lines[0], "*Large order*")
		self.assertEqual(lines[1], f"{ORDER} {order.name} was submitted.")
		self.assertIn("Asha Traders", lines)
		self.assertTrue(any(line.startswith("Grand Total:") and "75,000" in line for line in lines))
		self.assertTrue(lines[-1].endswith(f"/{order.name}"))

	def test_a_message_of_your_own_is_filled_in_from_the_document(self):
		rule = _alert(message="{customer} in { territory } ordered {grand_total}. Ref {name}").insert()
		order = _order()
		with reaching.phones() as sent:
			alerts.deliver(rule.name, ORDER, order.name)
		text = sent[0][1]
		self.assertTrue(text.startswith("*Large order*\nAsha Traders in West ordered "))
		self.assertIn("75,000", text)
		self.assertIn(f"Ref {order.name}", text)

	def test_a_message_is_filled_in_and_never_run(self):
		# Whatever a document holds is text. Nothing typed into a customer's
		# name, or into the message, is ever evaluated.
		rule = _alert(message="{customer} says {{ 7 * 7 }} and {% if 1 %}x{% endif %}").insert()
		order = _order(customer="{{ frappe.session.user }} {territory}")
		with reaching.phones() as sent:
			alerts.deliver(rule.name, ORDER, order.name)
		self.assertIn(
			"{{ frappe.session.user }} {territory} says {{ 7 * 7 }} and {% if 1 %}x{% endif %}", sent[0][1]
		)

	def test_a_document_that_does_not_meet_the_condition_is_not_news(self):
		rule = _alert(field="grand_total", operator="is more than", value="100000").insert()
		small, large = _order(grand_total=75000), _order(grand_total=250000)
		with reaching.phones() as sent:
			self.assertEqual(alerts.deliver(rule.name, ORDER, small.name), 0)
			self.assertEqual(alerts.deliver(rule.name, ORDER, large.name), 1)
		self.assertEqual(len(sent), 1)

	def test_a_person_is_not_told_about_a_document_they_could_not_open(self):
		rule = _alert(to=(MANAGER_PHONE, CLERK_PHONE)).insert()
		order = _order()
		with reaching.phones() as sent:
			told = alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual(told, 1)
		self.assertEqual([number for number, _text in sent], [MANAGER_PHONE])
		self.assertIn("Kiran may not open", frappe.db.get_value(DOCTYPE, rule.name, "last_error"))

	def test_someone_who_has_left_is_skipped_and_the_others_still_hear(self):
		rule = _alert(to=(CLERK_PHONE, MANAGER_PHONE)).insert()
		frappe.db.set_value("AI Assist WhatsApp Team Member", CLERK_PHONE, "enabled", 0)
		order = _order()
		with reaching.phones() as sent:
			alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual([number for number, _text in sent], [MANAGER_PHONE])

	def test_a_flood_stops_at_the_hourly_ceiling(self):
		rule = _alert(event="Created", max_per_hour=3).insert()
		orders = [_order(customer=f"Customer {n}") for n in range(6)]
		with reaching.phones() as sent:
			for order in orders:
				alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual(len(sent), 3)
		rule.reload()
		self.assertEqual(rule.sent_count, 3)
		self.assertIn("More than 3 in one hour", rule.last_error)

	def test_and_the_whole_site_has_a_ceiling_of_its_own(self):
		rule = _alert(event="Created", max_per_hour=60).insert()
		order = _order()
		with mock.patch.object(reach, "PER_HOUR", 2), reaching.phones() as sent:
			for _n in range(5):
				alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual(len(sent), 2)

	def test_a_rule_switched_off_or_a_document_since_deleted_sends_nothing(self):
		rule = _alert().insert()
		order = _order()
		with reaching.phones() as sent:
			self.assertEqual(alerts.deliver(rule.name, ORDER, "no-such-order"), 0)
			self.assertEqual(alerts.deliver("a-rule-since-deleted", ORDER, order.name), 0)
			rule.db_set("enabled", 0)
			self.assertEqual(alerts.deliver(rule.name, ORDER, order.name), 0)
		self.assertEqual(sent, [])

	def test_what_was_sent_is_kept_in_the_inbox(self):
		rule = _alert().insert()
		order = _order()
		with reaching.phones():
			alerts.deliver(rule.name, ORDER, order.name)
		kept = frappe.get_all(
			"AI Assist WhatsApp Message",
			filters={"to_number": MANAGER_PHONE, "direction": "Outgoing"},
			fields=["status", "body", "wa_message_id"],
		)
		self.assertEqual(len(kept), 1)
		self.assertEqual((kept[0].status, kept[0].wa_message_id), ("Sent", "wamid-1"))

	def test_whatsapp_being_down_is_written_on_the_rule(self):
		rule = _alert().insert()
		order = _order()
		with reaching.phones(fail=Exception("session closed")) as sent:
			told = alerts.deliver(rule.name, ORDER, order.name)
		self.assertEqual((told, sent), (0, []))
		self.assertIn("session closed", frappe.db.get_value(DOCTYPE, rule.name, "last_error"))


class TestTheFormsButtons(_Base):
	def test_a_test_is_sent_about_the_newest_document_and_says_it_is_a_test(self):
		rule = _alert(field="grand_total", operator="is more than", value="999999").insert()
		_order(customer="Older")
		newest = _order(customer="Newest")
		frappe.db.set_value(ORDER, newest.name, "creation", "2099-01-01 00:00:00")
		with reaching.phones() as sent:
			out = alerts.send_test(rule.name)
		self.assertEqual((out["told"], out["about"]), (1, newest.name))
		self.assertTrue(sent[0][1].startswith("(A test of this alert)\n*Large order*"))

	def test_with_nothing_to_test_on_it_says_so(self):
		rule = _alert().insert()
		with reaching.phones() as sent:
			self.assertRaises(frappe.ValidationError, alerts.send_test, rule.name)
		self.assertEqual(sent, [])

	def test_the_buttons_are_for_people_who_run_the_site(self):
		rule = _alert().insert()
		_order()
		frappe.set_user(reaching.CLERK)
		with reaching.phones() as sent:
			self.assertRaises(frappe.PermissionError, alerts.send_test, rule.name)
			self.assertRaises(frappe.PermissionError, alerts.fields_for, ORDER)
		self.assertEqual(sent, [])

	def test_the_fields_offered_are_ones_a_condition_can_use(self):
		frappe.set_user(MANAGER)
		offered = {f["value"] for f in alerts.fields_for(ORDER)}
		self.assertLessEqual({"customer", "grand_total", "territory"}, offered)
		self.assertNotIn("docstatus", offered)
		self.assertEqual(alerts.fields_for("No Such Document"), [])
