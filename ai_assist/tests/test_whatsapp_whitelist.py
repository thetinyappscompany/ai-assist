# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The team whitelist: whose WhatsApp number the assistant takes work from.

It is one short list and it is the whole of the sign-in for a channel that has
no other. So the tests are about the ways a list like that goes quietly wrong:
a number typed in a form WhatsApp never reports, an entry that looks active and
answers nobody, the assistant being talked into adding a number to it, and an
upgrade that takes away access people were relying on or hands out access they
were never given.
"""

import json
import unittest
from unittest import mock

import frappe

from ai_assist.mcp import execute
from ai_assist.patches.v1_0 import whatsapp_team_whitelist as carry_over
from ai_assist.whatsapp import api as wa
from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member import ai_assist_whatsapp_team_member as team

MEMBER = "AI Assist WhatsApp Team Member"
USER = "wa-team@example.com"
OTHER = "wa-team-two@example.com"
NUMBERS = ("919812300001", "919812300002", "9812300001", "6591230001")


def _clean():
	for phone in NUMBERS:
		frappe.db.delete(MEMBER, {"phone": phone})
		frappe.db.delete("AI Assist WhatsApp Contact", {"phone": phone})
	frappe.db.delete("User", {"name": ("in", (USER, OTHER))})


def _user(enabled=1):
	frappe.get_doc(
		{"doctype": "User", "email": USER, "first_name": "Team", "send_welcome_email": 0, "enabled": enabled}
	).insert(ignore_permissions=True)


def _entry(**over):
	doc = {"doctype": MEMBER, "member_name": "Asha", "phone": "+91 98123-00001", "user": USER}
	doc.update(over)
	return frappe.get_doc(doc)


class _Base(unittest.TestCase):
	def setUp(self):
		# Other tests leave a request and a signed-in user behind them. This one
		# is about who may change the list, so it starts from a known person at
		# a screen: an administrator, with no key in any header.
		self._request = getattr(frappe.local, "request", None)
		self._who = frappe.session.user
		frappe.local.request = None
		frappe.set_user("Administrator")
		_clean()
		_user()

	def tearDown(self):
		frappe.db.rollback()
		_clean()
		frappe.db.commit()
		frappe.local.request = self._request
		frappe.set_user(self._who)


class TestANumberIsStoredTheWayWhatsAppReportsIt(_Base):
	def test_however_it_is_typed(self):
		for typed in ("+91 98123-00001", "0091 98123 00001", "(91) 9812300001", "919812300001"):
			self.assertEqual(team.digits(typed), "919812300001", typed)

	def test_the_entry_is_named_by_its_number(self):
		doc = _entry().insert()
		self.assertEqual((doc.name, doc.phone), ("919812300001", "919812300001"))

	def test_the_same_number_cannot_be_two_people(self):
		_entry().insert()
		with self.assertRaises(frappe.DuplicateEntryError):
			_entry(member_name="Somebody else", phone="919812300001").insert()

	def test_one_person_may_have_two_numbers(self):
		_entry().insert()
		_entry(phone="919812300002").insert()
		self.assertEqual(frappe.db.count(MEMBER, {"user": USER}), 2)

	def test_something_that_is_not_a_number_is_refused(self):
		for bad in ("", "12345", "call me", "1" * 16):
			with self.assertRaises(frappe.ValidationError, msg=repr(bad)):
				_entry(phone=bad).insert()

	def test_a_number_missing_its_country_code_is_caught_when_we_can_tell(self):
		# They have written to us from 919812300001. Someone adds 9812300001.
		# Saved as typed it would never match, and would look fine on the list.
		frappe.get_doc({"doctype": "AI Assist WhatsApp Contact", "phone": "919812300001"}).insert(
			ignore_permissions=True
		)
		with self.assertRaises(frappe.ValidationError) as caught:
			_entry(phone="98123 00001").insert()
		self.assertIn("919812300001", str(caught.exception))

	def test_a_number_that_has_never_written_can_still_be_added(self):
		# The point of a list: access can be given before the first message.
		self.assertTrue(_entry(phone="65 9123 0001").insert().name)


class TestWhoAnEntryMayActAs(_Base):
	def test_an_ordinary_enabled_user(self):
		self.assertEqual(_entry().insert().user, USER)

	def test_not_guest(self):
		with self.assertRaises(frappe.ValidationError):
			_entry(user="Guest").insert()

	def test_not_administrator(self):
		# On WhatsApp the only thing in front of that account would be a phone.
		with self.assertRaises(frappe.ValidationError):
			_entry(user="Administrator").insert()

	def test_not_a_disabled_user(self):
		frappe.db.set_value("User", USER, "enabled", 0)
		with self.assertRaises(frappe.ValidationError):
			_entry().insert()

	def test_an_entry_already_there_can_still_be_paused(self):
		# Disabling the user later must not make the entry impossible to edit,
		# least of all to switch off.
		doc = _entry().insert()
		frappe.db.set_value("User", USER, "enabled", 0)
		doc.enabled = 0
		doc.save()
		self.assertEqual(frappe.db.get_value(MEMBER, doc.name, "enabled"), 0)

	def test_new_entries_can_give_tasks_and_cannot_build(self):
		doc = frappe.new_doc(MEMBER)
		self.assertEqual((doc.enabled, doc.allow_create, doc.allow_build), (1, 1, 0))


class _KeyedRequest:
	"""A request the way the assistant makes one: with a key in a header."""

	method = "POST"

	def __init__(self, value):
		self.headers = {"Authorization": value}


class TestTheAssistantCannotEditTheList(_Base):
	"""Who the assistant obeys is decided by a person at a screen."""

	def test_a_person_signed_in_may_add_change_and_remove(self):
		doc = _entry().insert()
		doc.allow_create = 0
		doc.save()
		doc.delete()
		self.assertFalse(frappe.db.exists(MEMBER, "919812300001"))

	def test_a_request_carrying_an_api_key_may_not_add(self):
		for header in ("token abc:def", "Bearer eyJhbGciOi", "Basic YWJjOmRlZg=="):
			frappe.local.request = _KeyedRequest(header)
			with self.assertRaises(frappe.PermissionError, msg=header):
				_entry().insert()
		frappe.local.request = None
		self.assertFalse(frappe.db.exists(MEMBER, "919812300001"))

	def test_nor_change_nor_remove(self):
		doc = _entry(allow_create=0).insert()
		frappe.local.request = _KeyedRequest("token abc:def")
		doc.allow_create = 1
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		with self.assertRaises(frappe.PermissionError):
			doc.delete()
		frappe.local.request = None
		self.assertEqual(frappe.db.get_value(MEMBER, doc.name, "allow_create"), 0)

	def test_the_connector_refuses_before_it_gets_that_far(self):
		for tool in ("create_record", "update_record"):
			text, failed = execute.run(
				tool,
				{
					"doctype": MEMBER,
					"name": "919812300001",
					"data": {"member_name": "Me", "phone": "919812300001", "user": USER},
				},
			)
			self.assertTrue(failed, tool)
			self.assertIn("may not", json.loads(text)["error"])

	def test_builder_has_no_way_to_name_it(self):
		from ai_assist.builder import catalogue

		self.assertNotIn(MEMBER, catalogue.TARGETS)


class TestWhatTheAssistantIsTold(_Base):
	"""The entry's two boxes become the only two things this site can say."""

	def _ask(self, gate):
		sent = {}

		def run_agent(text, history, **kw):
			sent.update(kw)
			return {"reply": "ok"}

		msg = frappe._dict(name="WAM-1", body="create a task", contact="C-1", chat="CHAT-1")
		with (
			mock.patch("ai_assist.ai.agent.run_agent", side_effect=run_agent),
			mock.patch.object(wa, "_chat_history", return_value=[]),
			mock.patch.object(wa, "_agent_builds", return_value=False),
		):
			wa._compose_reply(msg, "operator", gate)
		return sent

	def test_can_give_tasks_means_drafts_are_not_denied(self):
		sent = self._ask({"allow_create": True, "allow_build": False})
		self.assertEqual((sent["deny_drafts"], sent["deny_build"]), (False, True))

	def test_questions_only_means_they_are(self):
		sent = self._ask({"allow_create": False, "allow_build": False})
		self.assertEqual((sent["deny_drafts"], sent["deny_build"]), (True, True))

	def test_nothing_this_site_sends_can_grant_a_right(self):
		# Both flags only ever take something away. There is no third.
		sent = self._ask({"allow_create": True, "allow_build": True})
		self.assertEqual(
			{k for k in sent if k.startswith(("allow_", "deny_", "grant_"))},
			{"allow_instant", "deny_drafts", "deny_build"},
		)


class TestAnUpgradeKeepsWhatPeopleHad(_Base):
	"""The old boxes on each contact become entries, with the same rights."""

	COLUMNS = (
		"ai_enabled int(1) default 0",
		"ai_user varchar(140)",
		"allow_create int(1) default 0",
		"allow_build int(1) default 0",
	)

	def setUp(self):
		super().setUp()
		# A site upgrading from the release before still has the old columns.
		self.added = []
		for column in self.COLUMNS:
			name = column.split()[0]
			if not frappe.db.has_column("AI Assist WhatsApp Contact", name):
				frappe.db.sql_ddl(f"alter table `tabAI Assist WhatsApp Contact` add column {column}")
				self.added.append(name)
		self._columns_changed()

	def tearDown(self):
		for name in self.added:
			frappe.db.sql_ddl(f"alter table `tabAI Assist WhatsApp Contact` drop column {name}")
		self._columns_changed()
		super().tearDown()

	def _columns_changed(self):
		# The list of a table's columns is remembered. A column added or dropped
		# here, behind the framework's back, is not seen until that is forgotten:
		# on a site that never had the old columns the patch found none and left.
		if self.added:
			frappe.client_cache.delete_value("table_columns::tabAI Assist WhatsApp Contact")

	def _old_contact(self, phone, user, enabled=1, create=0, build=0, name="Asha"):
		frappe.get_doc({"doctype": "AI Assist WhatsApp Contact", "phone": phone, "full_name": name}).insert(
			ignore_permissions=True
		)
		frappe.db.sql(
			"""update `tabAI Assist WhatsApp Contact` set ai_enabled=%s, ai_user=%s, allow_create=%s,
			   allow_build=%s where phone=%s""",
			(enabled, user, create, build, phone),
		)

	def test_someone_who_was_answered_still_is_with_the_same_rights(self):
		self._old_contact("919812300001", USER, create=1)
		self._old_contact("919812300002", USER, create=0)
		carry_over.execute()
		one = frappe.db.get_value(
			MEMBER, "919812300001", ["user", "enabled", "allow_create", "allow_build", "member_name"]
		)
		two = frappe.db.get_value(
			MEMBER, "919812300002", ["user", "enabled", "allow_create", "allow_build", "member_name"]
		)
		self.assertEqual(one, (USER, 1, 1, 0, "Asha"))
		self.assertEqual(two, (USER, 1, 0, 0, "Asha"), "no right is handed out by an upgrade")

	def test_someone_who_was_not_answered_is_not_added(self):
		self._old_contact("919812300001", USER, enabled=0)
		self._old_contact("919812300002", "", enabled=1)
		carry_over.execute()
		self.assertFalse(frappe.db.exists(MEMBER, "919812300001"))
		self.assertFalse(frappe.db.exists(MEMBER, "919812300002"))

	def test_an_administrator_mapping_is_kept_not_broken(self):
		# The form refuses it today. A site already relying on it keeps it.
		self._old_contact("919812300001", "Administrator", create=1)
		carry_over.execute()
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300001", "user"), "Administrator")

	def test_running_it_twice_changes_nothing(self):
		self._old_contact("919812300001", USER, create=1)
		carry_over.execute()
		frappe.db.set_value(MEMBER, "919812300001", "allow_create", 0)
		carry_over.execute()
		self.assertEqual(frappe.db.count(MEMBER, {"phone": "919812300001"}), 1)
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300001", "allow_create"), 0)

	def test_the_carried_over_number_is_then_answered(self):
		self._old_contact("919812300001", USER, create=1)
		carry_over.execute()
		gate = wa._contact_gate("919812300001")
		self.assertEqual((gate["user"], gate["allow_create"]), (USER, True))


# A document only an administrator's role may create, standing in for the
# invoices and orders of a site that has them.
ADMIN_ONLY = ["Role"]


class TestAnEntryStartsFromThePersonsUser(_Base):
	"""Nobody should type what the user record already says, or be answered for it."""

	def setUp(self):
		super().setUp()
		for target, value in (("_region", "IN"), ("_work_documents", ADMIN_ONLY)):
			patch = mock.patch.object(team, target, return_value=value)
			patch.start()
			self.addCleanup(patch.stop)

	def _mobile(self, number, user=USER):
		frappe.db.set_value("User", user, "mobile_no", number)

	def test_a_number_is_read_the_way_whatsapp_reports_it(self):
		for written in ("98123 00001", "+91-9812300001", "0091 98123 00001", "919812300001", "098123-00001"):
			self.assertEqual(team.full_number(written, "IN"), "919812300001", written)
		self.assertEqual(team.full_number("+65 9123 0001", "IN"), "6591230001", "another country's number")

	def test_something_that_is_not_a_full_number_is_not_guessed_at(self):
		for written in ("", None, "12345", "extension 204", "98123 00001 / 98123 00002"):
			self.assertIsNone(team.full_number(written, "IN"), written)
		self.assertIsNone(team.full_number("98123 00001", None), "no country to read it in")

	def test_choosing_a_person_offers_their_profile_number_and_name(self):
		self._mobile("98123 00001")
		found = team.details_for(USER)
		self.assertEqual((found["phone"], found["member_name"]), ("919812300001", "Team"))
		self.assertFalse(found["unreadable"])

	def test_the_user_is_the_only_record_asked(self):
		asked = []
		real = frappe.get_all

		def get_all(doctype, *args, **kwargs):
			asked.append(doctype)
			return real(doctype, *args, **kwargs)

		with mock.patch.object(team.frappe, "get_all", get_all):
			team.details_for(USER)
			team.people_to_add()
		self.assertEqual(set(asked) - {"User", MEMBER}, set())

	def test_someone_with_no_number_is_offered_none(self):
		found = team.details_for(USER)
		self.assertEqual((found["phone"], found["unreadable"]), ("", False))

	def test_a_number_that_cannot_be_read_is_said_to_be_so(self):
		self._mobile("12345")
		found = team.details_for(USER)
		self.assertEqual(found["phone"], "")
		self.assertTrue(found["unreadable"])

	def test_it_says_when_that_number_is_somebody_elses_entry(self):
		_entry().insert()
		self._mobile("98123 00001")
		self.assertEqual(team.details_for(USER)["taken_by"], "Asha")

	def test_a_number_on_a_profile_answers_nobody_until_it_is_saved(self):
		self._mobile("98123 00001")
		self.assertIsNone(team.member_for("919812300001"))

	def test_their_roles_are_named_without_the_ones_everybody_has(self):
		frappe.get_doc("User", USER).add_roles("Report Manager")
		roles = team.details_for(USER)["roles"]
		self.assertIn("Report Manager", roles)
		self.assertFalse(team.EVERYONES_ROLES & set(roles))

	def test_roles_that_create_documents_start_with_tasks(self):
		frappe.get_doc("User", USER).add_roles("System Manager")
		self.assertTrue(team.details_for(USER)["can_give_tasks"])

	def test_roles_that_only_read_start_with_questions_only(self):
		frappe.get_doc("User", USER).add_roles("Report Manager")
		self.assertFalse(team.details_for(USER)["can_give_tasks"])

	def test_a_site_with_none_of_those_documents_leaves_it_to_the_roles(self):
		self.assertTrue(team.rights_from_roles(USER, documents=[])["can_give_tasks"])

	def test_changing_the_erp_needs_the_role_for_it(self):
		self.assertFalse(team.details_for(USER)["can_build"])
		frappe.get_doc("User", USER).add_roles("System Manager")
		self.assertTrue(team.details_for(USER)["can_build"])

	def test_only_an_administrator_is_told_anybodys_number_or_roles(self):
		self._mobile("98123 00001")
		frappe.set_user(USER)
		for ask in (lambda: team.details_for(USER), team.people_to_add, lambda: team.add_people([USER])):
			with self.assertRaises(frappe.PermissionError):
				ask()


class TestTheListOfDocumentsThatCountAsWork(unittest.TestCase):
	def test_a_to_do_is_not_one_of_them(self):
		# Everybody may add a to-do, so it would make everyone a task giver.
		self.assertNotIn("ToDo", team._work_documents())


class TestAddingTheTeamInOneGo(_Base):
	def setUp(self):
		super().setUp()
		for target, value in (("_region", "IN"), ("_work_documents", ADMIN_ONLY)):
			patch = mock.patch.object(team, target, return_value=value)
			patch.start()
			self.addCleanup(patch.stop)
		frappe.get_doc(
			{"doctype": "User", "email": OTHER, "first_name": "Second", "send_welcome_email": 0, "enabled": 1}
		).insert(ignore_permissions=True)
		# USER administers; OTHER only reads.
		frappe.get_doc("User", USER).add_roles("System Manager")
		frappe.get_doc("User", OTHER).add_roles("Report Manager")
		frappe.db.set_value("User", USER, "mobile_no", "98123 00001")

	def _offered(self):
		return {p["user"]: p for p in team.people_to_add()["ready"]}

	def test_people_with_a_number_are_offered_and_the_rest_are_named(self):
		out = team.people_to_add()
		offered = {p["user"]: p["phone"] for p in out["ready"]}
		self.assertEqual(offered.get(USER), "919812300001")
		self.assertNotIn(OTHER, offered)
		self.assertIn("Second", out["without_a_number"])

	def test_each_is_offered_with_what_their_own_roles_allow(self):
		frappe.db.set_value("User", OTHER, "mobile_no", "98123 00002")
		offered = self._offered()
		self.assertTrue(offered[USER]["can_give_tasks"])
		self.assertFalse(offered[OTHER]["can_give_tasks"])

	def test_administrator_and_guest_are_never_offered(self):
		frappe.db.set_value("User", "Administrator", "mobile_no", "98123 00002")
		self.addCleanup(frappe.db.set_value, "User", "Administrator", "mobile_no", None)
		self.assertFalse({"Administrator", "Guest"} & set(self._offered()))

	def test_a_disabled_user_is_not_offered(self):
		frappe.db.set_value("User", USER, "enabled", 0)
		self.assertNotIn(USER, self._offered())

	def test_a_portal_user_is_not_offered(self):
		frappe.db.set_value("User", USER, "user_type", "Website User")
		self.assertNotIn(USER, self._offered())

	def test_someone_already_on_the_list_is_not_offered_again(self):
		_entry(phone="+91 98123 00002").insert()
		self.assertNotIn(USER, self._offered())

	def test_two_people_sharing_a_number_are_not_both_offered(self):
		with mock.patch.object(
			team, "numbers_on_record", return_value={USER: "919812300001", OTHER: "919812300001"}
		):
			out = team.people_to_add()
		self.assertEqual([p["phone"] for p in out["ready"]].count("919812300001"), 1)

	def test_only_the_people_chosen_are_added(self):
		frappe.db.set_value("User", OTHER, "mobile_no", "98123 00002")
		out = team.add_people(json.dumps([OTHER]))
		self.assertEqual(out["added"], ["Second"])
		self.assertTrue(frappe.db.exists(MEMBER, "919812300002"))
		self.assertFalse(frappe.db.exists(MEMBER, "919812300001"))

	def test_what_they_may_do_is_what_their_roles_allow(self):
		frappe.db.set_value("User", OTHER, "mobile_no", "98123 00002")
		team.add_people([USER, OTHER])
		fields = ["user", "enabled", "allow_create"]
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300001", fields), (USER, 1, 1))
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300002", fields), (OTHER, 1, 0))

	def test_changing_the_erp_is_never_handed_out_in_bulk(self):
		# Not even to someone whose role would let them.
		team.add_people([USER])
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300001", "allow_build"), 0)

	def test_the_page_names_people_and_nothing_else(self):
		# It has no way to name a number, or a right.
		for extra in ({"phone": "6591230001"}, {"allow_create": 1}, {"allow_build": 1}):
			with self.assertRaises(TypeError, msg=extra):
				team.add_people([OTHER], **extra)
		team.add_people([{"user": USER, "phone": "6591230001", "allow_build": 1}, USER])
		self.assertFalse(frappe.db.exists(MEMBER, "6591230001"))
		self.assertEqual(frappe.db.get_value(MEMBER, "919812300001", "allow_build"), 0)

	def test_someone_not_offered_cannot_be_added_by_naming_them(self):
		out = team.add_people(["Administrator", OTHER, "nobody@example.com"])
		self.assertEqual(out["added"], [])
		self.assertEqual(frappe.db.count(MEMBER, {"user": ("in", ("Administrator", OTHER))}), 0)

	def test_the_assistant_cannot_use_it_to_add_anyone(self):
		frappe.local.request = _KeyedRequest("token abc:def")
		with self.assertRaises(frappe.PermissionError):
			team.add_people([USER])
		frappe.local.request = None
		self.assertFalse(frappe.db.exists(MEMBER, "919812300001"))

	def test_one_entry_being_refused_does_not_lose_the_others(self):
		frappe.db.set_value("User", OTHER, "mobile_no", "98123 00002")
		real = team.AIAssistWhatsAppTeamMember._check_user

		def refuse_one(doc):
			if doc.user == USER:
				frappe.throw("Not this one.")
			return real(doc)

		with mock.patch.object(team.AIAssistWhatsAppTeamMember, "_check_user", refuse_one):
			out = team.add_people([USER, OTHER])
		self.assertEqual(out["added"], ["Second"])
		self.assertEqual([(s["member_name"], s["why"]) for s in out["skipped"]], [("Team", "Not this one.")])
		self.assertNotIn("Not this one.", str(frappe.local.message_log), "no dialog of its own")

	def test_adding_changes_nothing_when_followed_as_a_link(self):
		self.assertEqual(list(frappe.allowed_http_methods_for_whitelisted_func[team.add_people]), ["POST"])
