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


# No type hints yet. Frappe enforces them per request, so they arrive as their own change.
@frappe.whitelist()  # nosemgrep: missing-argument-type-hint
def status_for(phone):
	"""Whether a number is on the list, for the contact form to say so."""
	frappe.only_for("System Manager")
	row = frappe.db.get_value(
		DOCTYPE,
		{"phone": digits(phone)},
		["name", "member_name", "user", "enabled", "allow_create"],
		as_dict=True,
	)
	return row or {}
