# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The list of people this site's WhatsApp numbers take work from.

On WhatsApp a phone number is the whole of the sign-in, so the question "whose
number is this, and what may they ask for" deserves one place to be answered and
one place to be checked. This is it. A number on this list is answered as the
ERP user named beside it, with that user's permissions. A number that is not on
it gets the holding text and nothing else, however it phrases the question.

Three things are true of this list that are not true of an ordinary record.

A number can be added before it has ever written to us. The setting used to
live on the contact, and a contact only exists once somebody messages, so
giving a new colleague access meant asking them to say hello first.

The assistant cannot edit it. Every way the assistant reaches this site arrives
with a key in a header, and a change that arrives that way is refused. Who the
assistant obeys is decided by a person at a screen, or it is not decided.

Every change is kept. Adding a number is granting access to the books, and the
day somebody asks who did that, the answer should be in the document's own
history.

The person's user is where an entry starts. Their number is usually on their
user profile already, so it is offered from there rather than typed again, and
whether they start out able to give tasks is read from their roles. The user is
the only record asked: it is the one the person and the administrators keep,
and the one whose roles decide what is seen and created anyway. Both are only
ever offered. A number becomes part of this list when a person at a screen
saves it, never because it was written on a profile.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

DOCTYPE = "AI Assist WhatsApp Team Member"

# The shortest and longest a full international number can be (E.164).
MIN_DIGITS, MAX_DIGITS = 8, 15


def digits(value):
	"""A number as WhatsApp reports it: digits only, no leading zeros.

	People type "+91 98765-43210", "0091 98765 43210" and "(91) 9876543210" and
	mean the same number. WhatsApp reports it as 919876543210.
	"""
	return "".join(c for c in str(value or "") if c.isdigit()).lstrip("0")


def member_for(phone):
	"""The active whitelist entry for a number, or None.

	Exact match only. Matching on the last few digits would be friendlier to a
	number typed without its country code and would also answer the wrong
	person, in another country, with the same last ten digits.
	"""
	number = digits(phone)
	if not number:
		return None
	return frappe.db.get_value(
		DOCTYPE,
		{"phone": number, "enabled": 1},
		["name", "member_name", "user", "allow_create", "allow_build", "speaks"],
		as_dict=True,
	)


def _region():
	"""This site's own country, as the two letters a phone number is read with."""
	try:
		from frappe.geo.country_info import get_country_info

		country = frappe.db.get_single_value("System Settings", "country")
		return ((get_country_info(country) or {}).get("code") or "").upper() or None
	except Exception:
		return None


def full_number(raw, region=None):
	"""A number as someone wrote it on a record, as WhatsApp would report it.

	A profile says "98765 43210" and means a number in this site's own country;
	WhatsApp reports 919876543210. Guessing the country code by sticking digits
	on the front gets other countries wrong, so the number is read the way a
	phone would read it, and one that is not a real number anywhere is None.
	"""
	import phonenumbers

	text = str(raw or "").strip()
	if not text:
		return None
	if text.startswith("00"):
		text = "+" + text[2:]
	try:
		parsed = phonenumbers.parse(text, None if text.startswith("+") else region)
		if not phonenumbers.is_valid_number(parsed):
			return None
		return digits(phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164))
	except Exception:
		return None


def numbers_on_record(users):
	"""For each of these users, the mobile number on their own user profile.

	Returns {user: phone}, with phone None when a number is written there but
	cannot be read as a full one. Someone with nothing written is left out.
	"""
	users = [u for u in users if u]
	if not users:
		return {}
	region = _region()
	return {
		row.name: full_number(row.mobile_no, region)
		for row in frappe.get_all("User", filters={"name": ("in", users)}, fields=["name", "mobile_no"])
		if (row.mobile_no or "").strip()
	}


# Roles everybody has. They say nothing about what a person does.
EVERYONES_ROLES = {"All", "Guest", "Desk User"}


def _work_documents():
	"""The business documents this app knows by name, that this site has.

	To-dos are left out: everybody may add one, so being able to says nothing
	about a person's role.
	"""
	from ai_assist import hooks

	named = [doctype for doctype in hooks.doc_events if doctype not in ("*", "ToDo")]
	return frappe.get_all("DocType", filters={"name": ("in", named), "istable": 0}, pluck="name")


def rights_from_roles(user, documents=None):
	"""What this person's own roles amount to, for their entry to start from.

	Someone whose roles let them create documents at their desk starts out able
	to give tasks; someone who can only read starts out asking questions only.
	It is where the entry starts and not a second set of permissions: what is
	seen and created is decided by the roles themselves, on every message.
	"""
	from ai_assist.builder.engine import can_build

	documents = _work_documents() if documents is None else documents
	creates = any(True for doctype in documents if frappe.has_permission(doctype, "create", user=user))
	return {
		"roles": sorted(set(frappe.get_roles(user)) - EVERYONES_ROLES),
		# A site with none of those documents gives nothing to judge by, and the
		# person's roles still limit whatever they ask for.
		"can_give_tasks": bool(creates or not documents),
		"can_build": bool(can_build(user)),
	}


def _arrived_with_a_key():
	"""True when this request was authenticated by a key rather than a login.

	The assistant reads and writes this site with an API key, and the connector
	for Claude and ChatGPT with a bearer token. Both travel in an Authorization
	header. A person at the Desk has a session cookie and no such header.
	"""
	request = getattr(frappe.local, "request", None)
	headers = getattr(request, "headers", None)
	try:
		return bool(headers and headers.get("Authorization"))
	except Exception:
		return False


def as_whatsapp_reports(raw):
	"""A number as somebody typed it, in the digits WhatsApp will report for it.

	The commonest mistake is leaving the country code off. "98765 43210" is ten
	digits and looks complete, is saved, and never matches: WhatsApp reports
	919876543210, the person gets silence, and the list shows them as added.
	So a number that is not a whole international one, and is a real number in
	this site's own country, is given that country's code. Anything else is
	left exactly as it was typed.
	"""
	typed = digits(raw)
	if not typed or full_number("+" + typed):
		return typed
	return full_number(str(raw or ""), _region()) or typed


class AIAssistWhatsAppTeamMember(Document):
	def autoname(self):
		self.phone = as_whatsapp_reports(self.phone)
		self.name = self.phone

	def validate(self):
		self._only_a_person_may_change_this()
		self._check_number()
		self._check_user()

	def on_trash(self):
		self._only_a_person_may_change_this()

	def _only_a_person_may_change_this(self):
		if _arrived_with_a_key():
			frappe.throw(
				_(
					"The WhatsApp team whitelist can only be changed by a person signed in to "
					"ERPNext. It cannot be changed through the assistant or an API key."
				),
				frappe.PermissionError,
			)

	def _check_number(self):
		self.phone = digits(self.phone)
		if not (MIN_DIGITS <= len(self.phone) <= MAX_DIGITS):
			frappe.throw(
				_("Enter the full WhatsApp number with its country code, for example 91 98765 43210.")
			)
		if not self.is_new():
			return
		self._not_the_number_that_answers()
		# The commonest mistake is leaving the country code off. If somebody has
		# already written to us from a number that ends in these digits, say so,
		# because an entry that never matches looks exactly like one that works.
		seen = frappe.get_all(
			"AI Assist WhatsApp Contact",
			filters={"phone": ("like", "%" + self.phone), "name": ("!=", self.phone)},
			pluck="phone",
			limit=3,
		)
		if seen and not frappe.db.exists("AI Assist WhatsApp Contact", {"phone": self.phone}):
			frappe.throw(
				_(
					"No message has come from {0}, but one has come from {1}. "
					"Numbers need the country code. Did you mean that one?"
				).format(self.phone, ", ".join(seen))
			)

	def _not_the_number_that_answers(self):
		"""A phone cannot ask itself.

		Somebody who linked the business WhatsApp on their only phone and then
		adds that same number as their own is never answered: what the linked
		phone sends is its own message, not one that arrived.
		"""
		try:
			linked = {
				digits(number)
				for number in frappe.get_all(
					"AI Assist WhatsApp Instance", filters={"shared": 0}, pluck="phone_number"
				)
				if number
			}
		except Exception:
			return
		if self.phone in linked:
			frappe.throw(
				_(
					"{0} is the number AI Assist answers from, so it cannot also be the number "
					"that asks. Add the person's own WhatsApp number, on another phone, or use "
					"the shared number instead of linking this one."
				).format(self.phone)
			)

	def _check_user(self):
		user = (self.user or "").strip()
		# Carried over from the old per-contact setting: kept as it was, so an
		# upgrade never takes away access somebody is relying on.
		if self.flags.carried_over:
			return
		if user == "Guest":
			frappe.throw(_("Guest is nobody. Choose the person's own user."))
		changed = self.is_new() or self.has_value_changed("user")
		if changed and user == "Administrator":
			frappe.throw(
				_(
					"Administrator can do everything on this site, and on WhatsApp the only "
					"thing standing in front of it would be a phone. Give this person their "
					"own user with the roles their work needs."
				)
			)
		if changed and not cint(frappe.db.get_value("User", user, "enabled")):
			frappe.throw(
				_("{0} is disabled, so this number would not be answered. Enable the user first.").format(
					user
				)
			)


@frappe.whitelist()
def status_for(phone: str):
	"""Whether a number is on the list, for the contact form to say so."""
	frappe.only_for("System Manager")
	row = frappe.db.get_value(
		DOCTYPE,
		{"phone": digits(phone)},
		["name", "member_name", "user", "enabled", "allow_create"],
		as_dict=True,
	)
	return row or {}


@frappe.whitelist()
def details_for(user: str):
	"""What this site already knows about a person, to fill a new entry with."""
	frappe.only_for("System Manager")
	if not frappe.db.exists("User", user):
		return {}
	on_profile = numbers_on_record([user])
	phone = on_profile.get(user)
	return {
		"member_name": frappe.db.get_value("User", user, "full_name") or "",
		"phone": phone or "",
		# Written down, but not a number WhatsApp could ever report.
		"unreadable": user in on_profile and not phone,
		"taken_by": (frappe.db.get_value(DOCTYPE, {"phone": phone}, "member_name") or "") if phone else "",
		**rights_from_roles(user),
	}


def _not_on_the_list():
	"""Enabled Desk users who have no entry yet, split by whether we hold a number."""
	listed_users = set(frappe.get_all(DOCTYPE, pluck="user"))
	listed_numbers = set(frappe.get_all(DOCTYPE, pluck="phone"))
	people = frappe.get_all(
		"User",
		filters={
			"enabled": 1,
			"user_type": "System User",
			"name": ("not in", ["Administrator", "Guest", *listed_users]),
		},
		fields=["name", "full_name"],
		order_by="full_name asc",
	)
	on_profile = numbers_on_record([p.name for p in people])
	documents = _work_documents()
	ready, without = [], []
	for person in people:
		phone = on_profile.get(person.name)
		if not phone or phone in listed_numbers:
			without.append(person.full_name or person.name)
			continue
		# Two people sharing one number cannot both be answered on it.
		listed_numbers.add(phone)
		ready.append(
			{
				"user": person.name,
				"member_name": person.full_name or person.name,
				"phone": phone,
				"can_give_tasks": rights_from_roles(person.name, documents)["can_give_tasks"],
			}
		)
	return ready, without


@frappe.whitelist()
def people_to_add():
	"""Who could be added in one go, for an administrator to choose from."""
	frappe.only_for("System Manager")
	ready, without = _not_on_the_list()
	return {"ready": ready, "without_a_number": without}


@frappe.whitelist(methods=["POST"])
def add_people(users: str | list):
	"""Add the chosen people, each with the number and the rights on record.

	Only the choice of people is taken from the screen. Their numbers and what
	their roles allow are read again here, so what is saved is what is on
	record and not what a page said.
	"""
	frappe.only_for("System Manager")
	chosen = {user for user in (frappe.parse_json(users) or []) if isinstance(user, str)}
	ready, _without = _not_on_the_list()
	added, skipped = [], []
	for person in ready:
		if person["user"] not in chosen:
			continue
		said = len(frappe.local.message_log)
		try:
			frappe.get_doc(
				{
					"doctype": DOCTYPE,
					"member_name": person["member_name"],
					"phone": person["phone"],
					"user": person["user"],
					"allow_create": cint(person["can_give_tasks"]),
					# Changing how the ERP works is never handed out in bulk.
					"allow_build": 0,
					"notes": _("Number and rights taken from the user profile."),
				}
			).insert()
			added.append(person["member_name"])
		except frappe.PermissionError:
			raise
		except frappe.ValidationError as e:
			# One person's entry being refused should not lose the others, and
			# its reason belongs in the summary, not in a dialog of its own.
			del frappe.local.message_log[said:]
			skipped.append({"member_name": person["member_name"], "why": str(e)})
	return {"added": added, "skipped": skipped}
