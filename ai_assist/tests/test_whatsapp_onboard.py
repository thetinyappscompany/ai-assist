# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""WhatsApp for a whole team from one press, and what that press may not do.

It joins up three things that already had their own rules: the number, the
team list and the link. So these tests are about the joins. Nothing typed on a
screen chooses a phone number, a right or an email address except the
administrator's own number for themselves; nobody is emailed who is not on the
list, and nobody more than once an hour; it cannot be run with a key; and
looking at the plan changes nothing.
"""

from unittest import mock

import frappe
from frappe.utils import add_to_date, now_datetime

from ai_assist.tests.test_whatsapp_whitelist import ADMIN_ONLY, MEMBER, OTHER, USER, _Base
from ai_assist.whatsapp import onboard, shared
from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member import ai_assist_whatsapp_team_member as team

INSTANCE = "AI Assist WhatsApp Instance"
SHARED_NUMBER = "919900000000"
USING = {
	"available": True,
	"using": True,
	"number": SHARED_NUMBER,
	"status": "Connected",
	"join_code": "ACME-7Q2K",
	"joined": [],
	"reply_window_hours": 24,
}
AVAILABLE = dict(USING, using=False, number="", join_code="", status="")
NOTHING = dict(AVAILABLE, available=False)


class _Setup(_Base):
	"""An administrator (USER) with a number on their profile, and a reader (OTHER) with one."""

	def setUp(self):
		super().setUp()
		frappe.db.delete(INSTANCE)
		for target, value in (("_region", "IN"), ("_work_documents", ADMIN_ONLY)):
			self._patch(team, target, return_value=value)
		frappe.get_doc(
			{"doctype": "User", "email": OTHER, "first_name": "Second", "send_welcome_email": 0, "enabled": 1}
		).insert(ignore_permissions=True)
		frappe.get_doc("User", USER).add_roles("System Manager")
		frappe.get_doc("User", OTHER).add_roles("Report Manager")
		frappe.db.set_value("User", USER, "mobile_no", "98123 00001")
		frappe.db.set_value("User", OTHER, "mobile_no", "98123 00002")
		self.sent = self._patch(frappe, "sendmail")
		self._patch(onboard, "_can_email", return_value=True)
		self._patch("ai_assist.ai.enrol.already_connected", return_value=True)
		self._patch("ai_assist.whatsapp.api.qr_data_url", return_value="data:image/png;base64,QR")
		self.supplier = dict(USING)
		self._patch(shared, "_ask", side_effect=lambda action, proof=None: dict(self.supplier))
		frappe.set_user(USER)

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.delete(INSTANCE)
		super().tearDown()

	def _patch(self, target, name=None, **how):
		patch = mock.patch(target, **how) if name is None else mock.patch.object(target, name, **how)
		made = patch.start()
		self.addCleanup(patch.stop)
		return made

	def _shared_record(self):
		frappe.get_doc(
			{"doctype": INSTANCE, "label": "Shared number", "shared": 1, "enabled": 1, "auto_reply": 1}
		).insert(ignore_permissions=True)

	def _own_number(self, auto_reply=1):
		doc = frappe.get_doc(
			{"doctype": INSTANCE, "label": "Main", "enabled": 1, "auto_reply": auto_reply}
		).insert(ignore_permissions=True)
		frappe.db.set_value(INSTANCE, doc.name, {"status": "Connected", "phone_number": "919811111111"})
		return doc.name

	def emailed(self):
		return sorted(call.kwargs["recipients"][0] for call in self.sent.call_args_list)


class TestThePlanIsOnlyALook(_Setup):
	def test_it_names_the_number_the_people_and_changes_nothing(self):
		self.supplier = dict(AVAILABLE)
		plan = onboard.plan()
		self.assertEqual(plan["number"]["kind"], "shared_to_start")
		offered = {p["user"]: p for p in plan["people"]}
		self.assertEqual(set(offered), {USER, OTHER})
		self.assertTrue(offered[USER]["you"])
		self.assertEqual(offered[USER]["phone"], "+91 98123 00001")
		self.assertTrue(offered[USER]["can_give_tasks"])
		self.assertFalse(offered[OTHER]["can_give_tasks"])
		self.assertFalse(plan["me"]["needs_number"])
		# Looked at, not done.
		self.assertEqual(frappe.db.count(MEMBER), 0)
		self.assertEqual(frappe.db.count(INSTANCE), 0)
		self.sent.assert_not_called()

	def test_a_number_of_your_own_comes_before_the_shared_one(self):
		self._own_number()
		self.assertEqual(
			onboard.plan()["number"], {"kind": "own", "number": "+91 98111 11111", "answers": True}
		)

	def test_with_no_number_to_be_had_it_says_so(self):
		self.supplier = dict(NOTHING)
		self.assertEqual(onboard.plan()["number"]["kind"], "none")
		with mock.patch("ai_assist.whatsapp.api._direct", return_value=True):
			self.assertEqual(onboard.plan()["number"]["kind"], "none")

	def test_a_supplier_that_cannot_be_reached_reads_as_no_number_and_raises_nothing(self):
		said = len(frappe.local.message_log)
		with mock.patch.object(
			shared, "_ask", side_effect=lambda *a, **k: frappe.throw("could not be reached")
		):
			self.assertEqual(onboard.plan()["number"]["kind"], "none")
		# And no dialog is left waiting to pop up over the plan.
		self.assertEqual(len(frappe.local.message_log), said)

	def test_someone_with_no_number_on_their_profile_may_type_their_own(self):
		frappe.db.set_value("User", USER, "mobile_no", None)
		plan = onboard.plan()
		self.assertTrue(plan["me"]["needs_number"])
		self.assertNotIn(USER, {p["user"] for p in plan["people"]})

	def test_administrator_is_told_they_are_never_answered_on_a_phone(self):
		frappe.set_user("Administrator")
		me = onboard.plan()["me"]
		self.assertTrue(me["administrator"])
		self.assertFalse(me["needs_number"])

	def test_only_an_administrator_may_look_or_press(self):
		frappe.set_user(OTHER)
		for ask in (onboard.plan, onboard.run, onboard.progress, onboard.remind):
			self.assertRaises(frappe.PermissionError, ask)


class TestOnePress(_Setup):
	def test_it_starts_the_shared_number_adds_the_people_and_emails_them(self):
		self.supplier = dict(AVAILABLE)

		def start():
			self.supplier = dict(USING)
			self._shared_record()

		with mock.patch.object(shared, "start", side_effect=start) as started:
			out = onboard.run(users=[USER, OTHER])
		started.assert_called_once()
		self.assertEqual(sorted(out["added"]), ["Second", "Team"])
		self.assertEqual(out["skipped"], [])
		self.assertEqual((out["kind"], out["number"]), ("shared", "+91 99000 00000"))
		self.assertEqual(out["join_message"], "JOIN ACME-7Q2K")
		self.assertEqual(out["link"], "https://wa.me/919900000000?text=JOIN%20ACME-7Q2K")
		self.assertEqual(out["emailed"], 2)
		self.assertEqual(self.emailed(), [OTHER, USER])
		self.assertEqual([p["arrived"] for p in out["people"]], [False, False])
		self.assertTrue(all(p["emailed"] for p in out["people"]))

	def test_a_shared_number_already_in_use_is_not_started_again(self):
		self._shared_record()
		with mock.patch.object(shared, "start") as started:
			onboard.run(users=[OTHER])
		started.assert_not_called()

	def test_a_number_of_your_own_is_used_and_switched_on(self):
		name = self._own_number(auto_reply=0)
		with mock.patch.object(shared, "start") as started:
			out = onboard.run(users=[OTHER])
		started.assert_not_called()
		self.assertEqual(frappe.db.get_value(INSTANCE, name, "auto_reply"), 1)
		self.assertEqual((out["kind"], out["link"]), ("own", "https://wa.me/919811111111?text=Hi"))
		self.assertEqual(out["join_message"], "")

	def test_with_no_number_to_be_had_nobody_is_added_or_emailed(self):
		self.supplier = dict(NOTHING)
		self.assertRaises(frappe.ValidationError, onboard.run, users=[USER, OTHER])
		self.assertEqual(frappe.db.count(MEMBER), 0)
		self.sent.assert_not_called()

	def test_a_site_that_is_not_connected_is_told_to_connect_first(self):
		with mock.patch("ai_assist.ai.enrol.already_connected", return_value=False):
			self.assertRaises(frappe.ValidationError, onboard.run, users=[USER])
		self.assertEqual(frappe.db.count(MEMBER), 0)

	def test_it_cannot_be_run_with_a_key(self):
		"""The assistant, and anything else that arrives with a key, cannot add itself a number."""
		self._shared_record()
		frappe.local.request = frappe._dict(headers={"Authorization": "token abc:def"})
		try:
			for press in (lambda: onboard.run(users=[OTHER]), onboard.remind):
				self.assertRaises(frappe.PermissionError, press)
		finally:
			frappe.local.request = None
		self.assertEqual(frappe.db.count(MEMBER), 0)
		self.sent.assert_not_called()


class TestWhoIsAdded(_Setup):
	def setUp(self):
		super().setUp()
		self._shared_record()

	def test_only_the_people_ticked(self):
		out = onboard.run(users=[OTHER])
		self.assertEqual(out["added"], ["Second"])
		self.assertEqual(frappe.get_all(MEMBER, pluck="user"), [OTHER])

	def test_the_number_and_the_rights_are_read_here_not_taken_from_the_screen(self):
		onboard.run(users=[{"user": OTHER, "phone": "919999999999", "allow_create": 1}, OTHER])
		entry = frappe.get_doc(MEMBER, {"user": OTHER})
		self.assertEqual((entry.phone, entry.allow_create, entry.allow_build), ("919812300002", 0, 0))

	def test_someone_who_is_not_a_user_of_this_site_cannot_be_named_onto_the_list(self):
		out = onboard.run(users=["stranger@elsewhere.example", "Administrator", "Guest"])
		self.assertEqual(out["added"], [])
		self.assertEqual(frappe.db.count(MEMBER), 0)
		self.sent.assert_not_called()

	def test_building_is_never_handed_out_by_this(self):
		onboard.run(users=[USER, OTHER])
		self.assertEqual(set(frappe.get_all(MEMBER, pluck="allow_build")), {0})

	def test_the_administrator_may_type_their_own_number_for_themselves(self):
		frappe.db.set_value("User", USER, "mobile_no", None)
		out = onboard.run(users=[], my_number="+91 98123 00001")
		self.assertEqual(out["added"], ["Team"])
		entry = frappe.get_doc(MEMBER, {"user": USER})
		self.assertEqual((entry.phone, entry.user, entry.allow_build), ("919812300001", USER, 0))

	def test_a_typed_number_is_only_ever_for_the_person_typing_it(self):
		"""There is no way to say whose it is: it is theirs or it is nobody's."""
		frappe.db.set_value("User", USER, "mobile_no", None)
		onboard.run(users=[OTHER], my_number="98123 00001")
		by_user = dict(frappe.get_all(MEMBER, fields=["user", "phone"], as_list=True))
		self.assertEqual(by_user, {USER: "919812300001", OTHER: "919812300002"})

	def test_a_number_that_is_not_a_full_one_is_said_and_not_saved(self):
		frappe.db.set_value("User", USER, "mobile_no", None)
		out = onboard.run(users=[], my_number="12345")
		self.assertEqual(out["added"], [])
		self.assertIn("not a full WhatsApp number", out["skipped"][0]["why"])
		self.assertEqual(frappe.db.count(MEMBER), 0)

	def test_administrator_is_not_added_by_typing_a_number(self):
		frappe.set_user("Administrator")
		out = onboard.run(users=[], my_number="98123 00001")
		self.assertEqual(out["added"], [])
		self.assertEqual(frappe.db.count(MEMBER), 0)

	def test_someone_already_on_the_list_is_not_given_a_second_number(self):
		onboard.run(users=[USER])
		out = onboard.run(users=[], my_number="98123 00002")
		self.assertEqual(out["added"], [])
		self.assertEqual(frappe.db.count(MEMBER, {"user": USER}), 1)


class TestWhoIsEmailed(_Setup):
	def setUp(self):
		super().setUp()
		self._shared_record()

	def test_the_address_on_their_own_user_and_no_other(self):
		onboard.run(users=[OTHER])
		self.assertEqual(self.emailed(), [OTHER])
		sent = self.sent.call_args.kwargs
		self.assertEqual(sent["recipients"], [frappe.db.get_value("User", OTHER, "email")])
		self.assertEqual((sent["reference_doctype"], sent["reference_name"]), (MEMBER, "919812300002"))

	def test_what_the_email_says(self):
		onboard.run(users=[USER, OTHER])
		by_person = {c.kwargs["recipients"][0]: c.kwargs["message"] for c in self.sent.call_args_list}
		for body in by_person.values():
			self.assertIn("https://wa.me/919900000000?text=JOIN%20ACME-7Q2K", body)
			self.assertIn("JOIN ACME-7Q2K", body)
			self.assertIn("Who owes us money?", body)
			self.assertIn(onboard.shared_host(), body)
		# Only someone who may give tasks is told about asking for a document.
		self.assertIn("saved as a draft only when you reply save", by_person[USER])
		self.assertNotIn("saved as a draft", by_person[OTHER])

	def test_a_name_with_markup_in_it_is_written_as_text(self):
		frappe.db.set_value("User", OTHER, "first_name", "<img src=x onerror=alert(1)>")
		onboard.run(users=[OTHER])
		body = self.sent.call_args.kwargs["message"]
		self.assertNotIn("<img", body)
		self.assertIn("&lt;img", body)

	def test_nobody_is_emailed_when_the_box_is_unticked(self):
		out = onboard.run(users=[USER, OTHER], send_email=0)
		self.assertEqual(out["emailed"], 0)
		self.sent.assert_not_called()

	def test_nobody_is_emailed_twice_in_an_hour(self):
		onboard.run(users=[OTHER])
		self.assertEqual(onboard.remind()["emailed"], 0)
		self.assertEqual(self.sent.call_count, 1)
		frappe.db.set_value(
			MEMBER,
			"919812300002",
			"invited_on",
			add_to_date(now_datetime(), seconds=-(onboard.INVITE_EVERY_SECONDS + 60)),
		)
		self.assertEqual(onboard.remind()["emailed"], 1)
		self.assertEqual(self.sent.call_count, 2)

	def test_pressing_again_emails_only_whoever_is_new(self):
		onboard.run(users=[OTHER])
		frappe.db.set_value(
			MEMBER,
			"919812300002",
			"invited_on",
			add_to_date(now_datetime(), seconds=-(onboard.INVITE_EVERY_SECONDS + 60)),
		)
		self.sent.reset_mock()
		self.assertEqual(onboard.run(users=[USER])["emailed"], 1)
		self.assertEqual(self.emailed(), [USER])

	def test_someone_who_has_already_joined_is_not_emailed(self):
		self.supplier = dict(USING, joined=["919812300002"])
		out = onboard.run(users=[USER, OTHER])
		self.assertEqual(self.emailed(), [USER])
		self.assertEqual(
			{p["member_name"]: p["arrived"] for p in out["people"]}, {"Second": True, "Team": False}
		)
		self.assertEqual(out["arrived"], 1)

	def test_someone_paused_or_disabled_is_not_emailed(self):
		onboard.run(users=[USER, OTHER], send_email=0)
		frappe.db.set_value(MEMBER, "919812300002", "enabled", 0)
		frappe.db.set_value("User", USER, "enabled", 0)
		frappe.set_user("Administrator")
		self.assertEqual(onboard.remind()["emailed"], 0)
		self.sent.assert_not_called()

	def test_with_no_email_set_up_it_says_so_and_still_gives_the_link(self):
		with mock.patch.object(onboard, "_can_email", return_value=False):
			out = onboard.run(users=[OTHER])
		self.assertEqual(out["emailed"], 0)
		self.assertIn("Email is not set up", out["email_problem"])
		self.assertTrue(out["link"])
		self.sent.assert_not_called()

	def test_one_email_that_fails_does_not_stop_the_rest(self):
		def flaky(**kw):
			if kw["recipients"] == [OTHER]:
				raise RuntimeError("mail server said no")

		self.sent.side_effect = flaky
		with mock.patch.object(frappe, "log_error"):
			out = onboard.run(users=[USER, OTHER])
		self.assertEqual(out["emailed"], 1)
		emailed = {p["member_name"]: p["emailed"] for p in out["people"]}
		self.assertEqual(emailed, {"Second": False, "Team": True})


class TestTheWaitingList(_Setup):
	def setUp(self):
		super().setUp()
		self._shared_record()
		onboard.run(users=[USER, OTHER], send_email=0)

	def test_it_follows_who_has_joined(self):
		self.assertEqual(onboard.progress()["arrived"], 0)
		self.supplier = dict(USING, joined=["919812300001", "919999999999"])
		now = onboard.progress()
		self.assertEqual(now["arrived"], 1)
		by_name = {p["member_name"]: p for p in now["people"]}
		self.assertTrue(by_name["Team"]["arrived"] and by_name["Team"]["you"])
		self.assertFalse(by_name["Second"]["arrived"])

	def test_it_shows_no_phone_number_but_the_one_to_write_to(self):
		"""Names and ticks. The team's numbers are on the list, for whoever may open it."""
		flat = frappe.as_json(onboard.progress())
		self.assertNotIn("9812300001", flat)
		self.assertNotIn("9812300002", flat)

	def test_on_a_number_of_your_own_arriving_means_having_written(self):
		frappe.db.delete(INSTANCE)
		self._own_number()
		self.assertEqual(onboard.progress()["arrived"], 0)
		frappe.get_doc({"doctype": "AI Assist WhatsApp Contact", "phone": "919812300002"}).insert(
			ignore_permissions=True
		)
		now = onboard.progress()
		self.assertEqual((now["kind"], now["arrived"]), ("own", 1))

	def test_looking_emails_nobody(self):
		onboard.progress()
		self.sent.assert_not_called()
