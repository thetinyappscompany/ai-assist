# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The welcome guide: what it tells whom, and what its buttons may do.

The page is drawn from one answer, and that answer goes to anyone who can sign
in. So the tests are about what must never be in it for the wrong person: the
balance, the size of the team, the company's WhatsApp number. And about the one
button that changes something, linking a number, which has to stay with the
people who run the site and must not leave a second half-made number behind
every time it is pressed.
"""

import json
import os
import unittest
from unittest import mock

import frappe

from ai_assist import guide
from ai_assist.ai import enrol
from ai_assist.whatsapp import api as wa

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"
STAFF = "guide-staff@example.com"
OTHER = "guide-other@example.com"
PHONE = "919812377001"
NUMBER = "919812377000"
APP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _clean():
	frappe.db.delete(MEMBER, {"phone": PHONE})
	frappe.db.delete(INSTANCE, {"label": ("like", "Guide test%")})
	for user in (STAFF, OTHER):
		frappe.db.delete("DefaultValue", {"parent": user, "defkey": guide.SEEN})
		frappe.db.delete("User", {"name": user})
	frappe.db.delete("DefaultValue", {"parent": "Administrator", "defkey": guide.SEEN})


def _user(email):
	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": "Guide", "send_welcome_email": 0, "enabled": 1}
	)
	doc.append("roles", {"role": "Sales User"})
	doc.insert(ignore_permissions=True)


def _number(status="Connected", auto_reply=1):
	return frappe.get_doc(
		{
			"doctype": INSTANCE,
			"label": "Guide test number",
			"enabled": 1,
			"auto_reply": auto_reply,
			"status": status,
			"phone_number": NUMBER if status == "Connected" else None,
		}
	).insert(ignore_permissions=True)


def _on_the_list(user=STAFF, enabled=1):
	return frappe.get_doc(
		{"doctype": MEMBER, "member_name": "Guide", "phone": PHONE, "user": user, "enabled": enabled}
	).insert(ignore_permissions=True)


class _Base(unittest.TestCase):
	def setUp(self):
		self._request = getattr(frappe.local, "request", None)
		self._who = frappe.session.user
		frappe.local.request = None
		frappe.set_user("Administrator")
		_clean()
		_user(STAFF)
		_user(OTHER)
		# Numbers other tests left behind would answer for this one.
		frappe.db.sql("update `tabAI Assist WhatsApp Instance` set enabled = 0")
		self._connected = mock.patch.object(enrol, "already_connected", return_value=True)
		self._connected.start()

	def tearDown(self):
		self._connected.stop()
		frappe.set_user("Administrator")
		frappe.db.rollback()
		_clean()
		frappe.db.commit()
		frappe.clear_cache()
		frappe.local.request = self._request
		frappe.set_user(self._who)


class TestWhatTheGuideTellsWhom(_Base):
	def test_someone_who_runs_the_site_sees_the_setup(self):
		_number()
		_on_the_list()
		out = guide.state()
		self.assertTrue(out["admin"])
		self.assertTrue(out["service"]["connected"])
		self.assertIn("credits", out["service"])
		self.assertTrue(out["whatsapp"]["linked"])
		self.assertTrue(out["whatsapp"]["replies"])
		self.assertEqual(out["whatsapp"]["team"], frappe.db.count(MEMBER, {"enabled": 1}))
		self.assertTrue(out["whatsapp"]["instance"])
		self.assertEqual(out["whatsapp"]["number"], "+91 98123 77000")

	def test_everyone_else_is_not_told_the_balance_or_the_team(self):
		_number()
		frappe.set_user(OTHER)
		out = guide.state()
		self.assertFalse(out["admin"])
		self.assertNotIn("credits", out["service"])
		self.assertNotIn("team", out["whatsapp"])
		self.assertNotIn("instance", out["whatsapp"])
		self.assertEqual(out["features"], {"builder": False, "connector": False})

	def test_the_number_goes_only_to_people_on_its_list(self):
		_number()
		_on_the_list(STAFF)

		frappe.set_user(OTHER)
		out = guide.state()["whatsapp"]
		self.assertFalse(out["on_team"])
		self.assertEqual((out["number"], out["link"], out["qr"]), ("", "", ""))
		self.assertNotIn(NUMBER, json.dumps(out))

		frappe.set_user(STAFF)
		out = guide.state()["whatsapp"]
		self.assertTrue(out["on_team"])
		self.assertEqual(out["number"], "+91 98123 77000")
		self.assertEqual(out["link"], f"https://wa.me/{NUMBER}?text=Hi")
		self.assertTrue(out["qr"].startswith("data:image/"))

	def test_a_switched_off_entry_is_not_on_the_list(self):
		_number()
		_on_the_list(STAFF, enabled=0)
		frappe.set_user(STAFF)
		out = guide.state()["whatsapp"]
		self.assertFalse(out["on_team"])
		self.assertEqual(out["number"], "")

	def test_a_number_that_is_not_linked_is_not_called_linked(self):
		_number(status="Disconnected")
		out = guide.state()["whatsapp"]
		self.assertFalse(out["linked"])
		self.assertFalse(out["replies"])
		self.assertEqual(out["number"], "")

	def test_a_linked_number_that_does_not_answer_is_said_to_be_silent(self):
		_number(auto_reply=0)
		out = guide.state()["whatsapp"]
		self.assertTrue(out["linked"])
		self.assertFalse(out["replies"])

	def test_nothing_secret_is_in_the_answer(self):
		doc = _number()
		_on_the_list(STAFF)
		secrets = [doc.api_key, doc.get_password("api_secret"), doc.get_password("webhook_secret")]
		for user in ("Administrator", STAFF, OTHER):
			frappe.set_user(user)
			text = json.dumps(guide.state())
			for secret in secrets:
				self.assertNotIn(secret, text)
			for word in ("token", "secret", "api_key", "password"):
				self.assertNotIn(word, text.lower())

	def test_a_site_that_is_not_connected_says_so(self):
		enrol.already_connected.return_value = False
		out = guide.state()["service"]
		self.assertFalse(out["connected"])
		self.assertFalse(out["ok"])
		self.assertEqual(out["reason"], "not_configured")

	def test_a_visitor_is_told_nothing(self):
		frappe.set_user("Guest")
		self.assertRaises(frappe.AuthenticationError, guide.state)
		self.assertRaises(frappe.AuthenticationError, guide.seen)

	def test_numbers_are_shown_the_way_people_write_them(self):
		self.assertEqual(guide._pretty("919876543210"), "+91 98765 43210")
		self.assertEqual(guide._pretty("6591230001"), "+6591230001")
		self.assertEqual(guide._pretty("91 98765-43210"), "+91 98765 43210")
		self.assertEqual(guide._pretty(None), "")


class TestTheGuideOpensItselfOnce(_Base):
	def test_seen_is_kept_per_person(self):
		frappe.set_user(STAFF)
		self.assertFalse(guide.state()["seen"])
		guide.seen()
		self.assertTrue(guide.state()["seen"])
		self.assertTrue(guide.seen_by(STAFF))
		self.assertFalse(guide.seen_by(OTHER))

	def test_the_desk_is_told_who_has_seen_it(self):
		frappe.set_user(STAFF)
		boot = frappe._dict()
		guide.boot(boot)
		# Whether to offer them Builder goes with it: the tab is drawn from this.
		self.assertEqual(boot.ai_assist_guide, {"seen": False, "admin": False, "can_build": False})

		guide.seen()
		boot = frappe._dict()
		guide.boot(boot)
		self.assertTrue(boot.ai_assist_guide["seen"])

		frappe.set_user("Administrator")
		boot = frappe._dict()
		guide.boot(boot)
		self.assertEqual((boot.ai_assist_guide["seen"], boot.ai_assist_guide["admin"]), (False, True))

	def test_the_desk_loads_whatever_goes_wrong_here(self):
		boot = frappe._dict()
		with mock.patch.object(guide, "seen_by", side_effect=RuntimeError("down")):
			guide.boot(boot)
		self.assertNotIn("ai_assist_guide", boot)

	def test_a_visitor_is_offered_nothing(self):
		frappe.set_user("Guest")
		boot = frappe._dict()
		guide.boot(boot)
		self.assertNotIn("ai_assist_guide", boot)


class TestLinkingANumberFromTheGuide(_Base):
	def _pair(self):
		return mock.patch.object(
			wa, "pair", return_value={"qr": "code", "qr_image": "data:image/png;base64,AAAA"}
		)

	def _made_here(self):
		return frappe.get_all(INSTANCE, filters={"enabled": 1}, fields=["name", "auto_reply", "label"])

	def test_only_someone_who_runs_the_site_may(self):
		frappe.set_user(STAFF)
		with self._pair() as pair:
			self.assertRaises(frappe.PermissionError, guide.link_whatsapp)
			self.assertRaises(frappe.PermissionError, guide.whatsapp_linked, "anything")
			self.assertRaises(frappe.PermissionError, guide.answer_with_ai, "anything")
		pair.assert_not_called()
		self.assertEqual(self._made_here(), [])

	def test_not_before_the_site_is_connected(self):
		enrol.already_connected.return_value = False
		with self._pair() as pair:
			self.assertRaises(frappe.ValidationError, guide.link_whatsapp)
		pair.assert_not_called()
		self.assertEqual(self._made_here(), [])

	def test_the_first_press_makes_one_number_that_answers(self):
		with self._pair() as pair:
			with mock.patch.object(frappe.defaults, "get_user_default", return_value="Guide test company"):
				out = guide.link_whatsapp()
		rows = self._made_here()
		self.assertEqual(len(rows), 1)
		self.assertEqual(rows[0].auto_reply, 1)
		self.assertEqual(rows[0].label, "Guide test company")
		pair.assert_called_once_with(rows[0].name)
		self.assertEqual(out["instance"], rows[0].name)
		self.assertFalse(out["connected"])
		self.assertTrue(out["qr_image"].startswith("data:image/"))

	def test_pressing_again_does_not_make_a_second_number(self):
		doc = _number(status="Disconnected")
		with self._pair() as pair:
			first = guide.link_whatsapp()
			second = guide.link_whatsapp()
		self.assertEqual(len(self._made_here()), 1)
		self.assertEqual((first["instance"], second["instance"]), (doc.name, doc.name))
		self.assertEqual(pair.call_count, 2)

	def test_a_number_already_linked_is_left_alone(self):
		doc = _number()
		with self._pair() as pair:
			out = guide.link_whatsapp()
		pair.assert_not_called()
		self.assertEqual(out, {"instance": doc.name, "connected": True, "number": "+91 98123 77000"})

	def test_the_window_learns_when_the_scan_went_through(self):
		doc = _number(status="Disconnected")
		self.assertEqual(guide.whatsapp_linked(doc.name), {"connected": False, "number": ""})
		frappe.db.set_value(INSTANCE, doc.name, {"status": "Connected", "phone_number": NUMBER})
		self.assertEqual(guide.whatsapp_linked(doc.name), {"connected": True, "number": "+91 98123 77000"})

	def test_a_silent_number_can_be_switched_on(self):
		doc = _number(auto_reply=0)
		guide.answer_with_ai(doc.name)
		self.assertEqual(frappe.db.get_value(INSTANCE, doc.name, "auto_reply"), 1)


class TestTheGuideCanBeFound(unittest.TestCase):
	def _read(self, *parts):
		with open(os.path.join(APP, *parts)) as f:
			return json.load(f)

	def test_every_desk_user_may_open_it(self):
		page = self._read("ai_assist", "page", "ai_assist_guide", "ai_assist_guide.json")
		self.assertEqual(page["name"], "ai-assist-guide")
		self.assertEqual(page["roles"], [])

	def test_it_is_the_first_thing_in_the_menu(self):
		# Shipped twice: one file for each way a Desk reads an app's menu.
		for parts in (
			("ai_assist", "sidebar", "ai_assist", "ai_assist.json"),
			("workspace_sidebar", "ai_assist.json"),
		):
			first = self._read(*parts)["items"][0]
			self.assertEqual((first["link_type"], first["link_to"]), ("Page", "ai-assist-guide"), parts)

	def test_both_menus_list_the_same_things(self):
		new = self._read("ai_assist", "sidebar", "ai_assist", "ai_assist.json")["items"]
		old = self._read("workspace_sidebar", "ai_assist.json")["items"]
		self.assertEqual([i["label"] for i in new], [i["label"] for i in old])

	def test_briefings_alerts_and_notes_are_in_the_menu_and_on_the_guide(self):
		wanted = {
			"Briefings": "AI Assist Briefing",
			"Alerts": "AI Assist Alert",
			"Business Notes": "AI Assist Note",
		}
		for parts in (
			("ai_assist", "sidebar", "ai_assist", "ai_assist.json"),
			("workspace_sidebar", "ai_assist.json"),
		):
			listed = {i["label"]: i.get("link_to") for i in self._read(*parts)["items"]}
			for label, doctype in wanted.items():
				self.assertEqual(listed.get(label), doctype, parts)
		with open(
			os.path.join(APP, "ai_assist", "page", "ai_assist_guide", "ai_assist_guide.js"), encoding="utf-8"
		) as f:
			page = f.read()
		for doctype in wanted.values():
			self.assertIn(f'frappe.set_route("List", "{doctype}")', page)
