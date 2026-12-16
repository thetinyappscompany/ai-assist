# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""What the tests of briefings and alerts share: a linked number, a team, a
stand-in for the gateway that records what would have gone to a phone."""

import contextlib
from unittest import mock

import frappe

from ai_assist.whatsapp import api as wa

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"
LABEL = "Reach test number"

MANAGER = "reach-manager@example.com"
MANAGER_PHONE = "919812388001"
CLERK = "reach-clerk@example.com"
CLERK_PHONE = "919812388002"
PHONES = (MANAGER_PHONE, CLERK_PHONE)


def clean():
	for doctype in ("AI Assist Briefing", "AI Assist Alert", "AI Assist Note"):
		for name in frappe.get_all(doctype, pluck="name"):
			frappe.delete_doc(doctype, name, force=True, ignore_permissions=True)
	frappe.db.delete("AI Assist WhatsApp Message", {"to_number": ("in", PHONES)})
	frappe.db.delete("AI Assist WhatsApp Chat", {"contact": ("in", PHONES)})
	frappe.db.delete("AI Assist WhatsApp Contact", {"phone": ("in", PHONES)})
	frappe.db.delete(MEMBER, {"phone": ("in", PHONES)})
	frappe.db.delete(INSTANCE, {"label": LABEL})
	for user in (MANAGER, CLERK):
		frappe.db.delete("Has Role", {"parent": user})
		frappe.db.delete("User", {"name": user})
	# The hourly counters, so one test's messages do not use up the next one's hour.
	frappe.cache().delete_keys("ai_assist:reach:")
	frappe.cache().delete_keys("ai_assist:alert:")
	frappe.cache().delete_value("ai_assist:alerts_watched")
	frappe.cache().delete_value("ai_assist:business_notes")


def user(email, roles=()):
	doc = frappe.get_doc(
		{"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0}
	)
	for role in roles:
		doc.append("roles", {"role": role})
	return doc.insert(ignore_permissions=True)


def number(status="Connected"):
	return frappe.get_doc(
		{"doctype": INSTANCE, "label": LABEL, "enabled": 1, "auto_reply": 1, "status": status}
	).insert(ignore_permissions=True)


def team():
	"""A manager who runs the site and a clerk with no roles at all."""
	user(MANAGER, roles=("System Manager",))
	user(CLERK)
	for name, phone, who in (("Meera", MANAGER_PHONE, MANAGER), ("Kiran", CLERK_PHONE, CLERK)):
		frappe.get_doc({"doctype": MEMBER, "member_name": name, "phone": phone, "user": who}).insert(
			ignore_permissions=True
		)


@contextlib.contextmanager
def phones(fail=None):
	"""Stand in for the gateway. Yields the list of (number, text) that went out."""
	sent = []

	def _node(action, instance=None, payload=None, method="POST"):
		if fail:
			raise fail
		sent.append((payload["to"], payload["text"]))
		return {"id": f"wamid-{len(sent)}"}

	with mock.patch.object(wa, "_node", side_effect=_node):
		yield sent


class Base:
	"""setUp and tearDown for a test that sends. Mixed in before unittest.TestCase."""

	def setUp(self):
		self._request = getattr(frappe.local, "request", None)
		self._who = frappe.session.user
		frappe.local.request = None
		frappe.set_user("Administrator")
		frappe.db.sql("update `tabAI Assist WhatsApp Instance` set enabled = 0")
		clean()
		team()

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()
		clean()
		frappe.db.commit()
		frappe.local.request = self._request
		frappe.set_user(self._who)
