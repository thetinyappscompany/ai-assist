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

The number itself is usually on record already, on the person's user profile or
their employee record, so it is offered from there rather than typed again. It
is only ever offered. A number becomes part of this list when a person at a
screen saves it, never because it was written on some other record: anyone who
may edit an employee could otherwise hand themselves somebody else's access by
putting their own phone on that employee.
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

DOCTYPE = "WhatsApp Team Member"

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
	"""For each of these users, the mobile number this site already holds.

	The user's own profile is asked first, because the person keeps that one
	themselves. Their employee record is the fallback, for the many sites where
	phone numbers are kept by HR and the profile is left empty.

	Returns {user: {"phone", "source"}}, with phone None when a number is
	written down but cannot be read as a full one.
	"""
	users = [u for u in users if u]
	if not users:
		return {}
	region = _region()
	found = {}

	def take(user, raw, source):
		if not (raw or "").strip() or (found.get(user) or {}).get("phone"):
			return
		found[user] = {"phone": full_number(raw, region), "source": source}

	for row in frappe.get_all("User", filters={"name": ("in", users)}, fields=["name", "mobile_no"]):
		take(row.name, row.mobile_no, "User")
	if frappe.db.exists("DocType", "Employee"):
		for row in frappe.get_all(
			"Employee",
			filters={"user_id": ("in", users), "status": "Active"},
			fields=["user_id", "cell_number"],
			order_by="creation asc",
		):
			take(row.user_id, row.cell_number, "Employee")
	return found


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


class WhatsAppTeamMember(Document):
	def autoname(self):
		self.phone = digits(self.phone)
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
		# The commonest mistake is leaving the country code off. If somebody has
		# already written to us from a number that ends in these digits, say so,
		# because an entry that never matches looks exactly like one that works.
		seen = frappe.get_all(
			"WhatsApp Contact",
			filters={"phone": ("like", "%" + self.phone), "name": ("!=", self.phone)},
			pluck="phone",
			limit=3,
		)
		if seen and not frappe.db.exists("WhatsApp Contact", {"phone": self.phone}):
			frappe.throw(
				_(
					"No message has come from {0}, but one has come from {1}. "
					"Numbers need the country code. Did you mean that one?"
				).format(self.phone, ", ".join(seen))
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
	on_record = numbers_on_record([user]).get(user) or {}
	phone = on_record.get("phone")
	return {
		"member_name": frappe.db.get_value("User", user, "full_name") or "",
		"phone": phone or "",
		"source": on_record.get("source") or "",
		# Written down, but not a number WhatsApp could ever report.
		"unreadable": bool(on_record and not phone),
		"taken_by": (frappe.db.get_value(DOCTYPE, {"phone": phone}, "member_name") or "") if phone else "",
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
	on_record = numbers_on_record([p.name for p in people])
	ready, without = [], []
	for person in people:
		found = on_record.get(person.name) or {}
		phone = found.get("phone")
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
				"source": found.get("source"),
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
def add_people(users: str | list, allow_create: int | str = 0):
	"""Add the chosen people, each with the number this site holds for them.

	Only the choice of people is taken from the screen. The numbers are read
	again here, so what is saved is what is on record and not what a page said.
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
					"allow_create": cint(allow_create),
					"allow_build": 0,
					"notes": _("Number taken from the employee record.")
					if person["source"] == "Employee"
					else _("Number taken from the user profile."),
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
