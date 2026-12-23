# ai_assist/reach.py
# Writing to somebody on WhatsApp first, rather than answering them.
#
# Everything else this app sends on WhatsApp is a reply: a person on the team
# asked, and the answer goes back to the number that asked. A briefing or an
# alert is the other way round, and that is a different kind of risk. WhatsApp
# bans numbers that look like bulk senders, and a site that messages whoever a
# rule names has become a way to leak the books one message at a time.
#
# So there is one door for it, and it is narrow on purpose:
#
#   - it writes only to numbers on the team whitelist, whose entry is switched
#     on and whose ERP user is still enabled;
#   - it sends only from a number this site has linked and that is connected;
#   - it stops at a fixed number of messages an hour for the whole site,
#     however many rules ask for more.
#
# What may be said to each person is the caller's business, and both callers
# decide it with that person's own permissions.

import frappe
from frappe import _
from frappe.utils import cint, now_datetime

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"

# For the whole site, across every briefing and alert. A team reads a handful
# of these a day; a number that sends hundreds an hour gets banned.
PER_HOUR = 60

# What one WhatsApp message comfortably carries.
MAX_CHARS = 3000


class CannotReach(Exception):
	"""Why a message was not sent, in words meant for whoever set it up."""


def changed_with_a_key():
	"""True when this request was signed in with a key rather than by a person.

	The assistant, and the connector for outside assistants, reach this site
	with a key in a header. Rules that send messages on their own are set up by
	a person at a screen, the same as the team whitelist they send to.
	"""
	from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member import (
		_arrived_with_a_key,
	)

	return _arrived_with_a_key()


def only_a_person_may_change_this(what):
	if changed_with_a_key():
		frappe.throw(
			_(
				"{0} can only be set up by a person signed in to ERPNext. "
				"It cannot be changed through the assistant or an API key."
			).format(what),
			frappe.PermissionError,
		)


def member(name):
	"""A team member who can be written to: {name, member_name, phone, user}.

	Raises CannotReach, saying which of the three things is missing.
	"""
	row = frappe.db.get_value(MEMBER, name, ["name", "member_name", "phone", "user", "enabled"], as_dict=True)
	if not row:
		raise CannotReach(_("{0} is no longer on the WhatsApp team list.").format(name))
	who = row.member_name or row.phone
	if not cint(row.enabled):
		raise CannotReach(_("{0} is paused on the WhatsApp team list.").format(who))
	user = (row.user or "").strip()
	if not user or user == "Guest" or not cint(frappe.db.get_value("User", user, "enabled")):
		raise CannotReach(_("{0} has no enabled ERP user, so there is nobody to answer as.").format(who))
	return frappe._dict(name=row.name, member_name=who, phone=row.phone, user=user)


def instance():
	"""The linked number to send from. Raises CannotReach when there is none."""
	rows = frappe.get_all(
		INSTANCE,
		filters={"enabled": 1},
		fields=["name", "status", "auto_reply", "shared"],
		order_by="auto_reply desc, creation asc",
	)
	own = [row for row in rows if not cint(row.shared)]
	for row in own:
		if row.status == "Connected":
			return row.name
	if rows and not own:
		# The shared number answers people who write to it and does nothing
		# else. A message this site starts has to leave by a number of its own.
		raise CannotReach(
			_(
				"Briefings and alerts need a WhatsApp number of your own. "
				"The shared number only replies to people who write to it."
			)
		)
	if rows:
		raise CannotReach(_("The company WhatsApp number is not connected just now."))
	raise CannotReach(_("No WhatsApp number is linked to this site yet."))


def room_this_hour():
	"""Raise CannotReach when this hour's messages are already used up.

	Counts nothing. It is asked before a question is paid for, so that an
	answer which could not then be sent is never bought in the first place.
	"""
	try:
		used = cint(frappe.cache().get_value(f"ai_assist:reach:{now_datetime().strftime('%Y%m%d%H')}"))
	except Exception:
		return
	if used >= PER_HOUR:
		raise CannotReach(
			_("This site has already sent {0} messages of its own this hour, which is the limit.").format(
				PER_HOUR
			)
		)


def _within_the_hour():
	"""Count this message against the hour. False once the site is past the line."""
	try:
		key = f"ai_assist:reach:{now_datetime().strftime('%Y%m%d%H')}"
		cache = frappe.cache()
		used = cint(cache.get_value(key))
		if used >= PER_HOUR:
			return False
		cache.set_value(key, used + 1, expires_in_sec=3900)
	except Exception:
		# A cache that is down must not stop a message; the gateway has its own cap.
		pass
	return True


def send(to, text):
	"""Send one text to a team member. Returns the AI Assist WhatsApp Message's name.

	`to` is what `member()` returned. Raises CannotReach when it did not go.
	"""
	from ai_assist.whatsapp import api as wa

	text = (text or "").strip()[:MAX_CHARS]
	if not text:
		raise CannotReach(_("There was nothing to send."))
	inst = instance()
	if not _within_the_hour():
		raise CannotReach(
			_("This site has already sent {0} messages of its own this hour, which is the limit.").format(
				PER_HOUR
			)
		)

	contact, chat = wa._resolve_inbox(inst, to.phone, push_name=to.member_name)
	out = frappe.get_doc(
		{
			"doctype": "AI Assist WhatsApp Message",
			"instance": inst,
			"contact": contact,
			"chat": chat,
			"direction": "Outgoing",
			"status": "Queued",
			"to_number": to.phone,
			"message_type": "text",
			"body": text,
		}
	).insert(ignore_permissions=True)
	try:
		res = wa._node("send", inst, {"to": to.phone, "type": "text", "text": text})
	except Exception as e:
		out.db_set({"status": "Failed", "error": str(e)[:500]})
		raise CannotReach(_("WhatsApp did not take the message: {0}").format(str(e)[:200])) from e
	out.db_set({"status": "Sent", "wa_message_id": (res or {}).get("id")})
	if chat:
		frappe.db.set_value(
			"AI Assist WhatsApp Chat", chat, {"last_message": text[:140], "last_message_on": now_datetime()}
		)
	return out.name
