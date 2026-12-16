# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Using the shared number instead of linking one of your own.

Linking a number takes a spare phone and a scan. The shared number takes
neither: it is one WhatsApp number the supplier keeps connected, and it answers
for every company that chooses it. Each person sends a join code to it once,
from their own phone, and from then on what they write there comes to this
site.

Nothing about who is answered changes. A message that arrives by the shared
number is treated like one that arrived on a linked number: the team list
decides whether the phone is answered at all, as which user, and what that
user may do. Joining only says which company a phone is writing to. It lets
nobody in.

Two things are different, and both are the price of sharing:

- It only replies. A message this site starts itself, a briefing or an alert,
  does not go out by the shared number. Those need a number of your own.
- It cannot be linked or disconnected from here. The supplier holds it.

On this site it is kept as a WhatsApp Instance with `shared` ticked, so the
inbox, the message log and the auto-reply settings are the ones every other
number has.
"""

import re
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import cint

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"
# The word a person sends in front of the code.
JOIN = "JOIN"


def instance_name():
	"""The shared number's record on this site while it is in use, or None."""
	return frappe.db.get_value(INSTANCE, {"shared": 1, "enabled": 1}, "name")


def is_shared(instance):
	return bool(instance and cint(frappe.db.get_value(INSTANCE, instance, "shared")))


def _digits(value):
	return "".join(c for c in str(value or "") if c.isdigit())


def join_link(number, code):
	"""A link that opens WhatsApp with the join message already typed."""
	number = _digits(number)
	if not number or not code:
		return ""
	return f"https://wa.me/{number}?text={quote(f'{JOIN} {code}')}"


def _ask(action, proof=None):
	from ai_assist.ai import brain
	from ai_assist.whatsapp import api as wa

	if wa._direct():
		frappe.throw(_("This site runs its own WhatsApp gateway, so it has no shared number to use."))
	asked = {"action": action}
	if proof:
		asked["proof"] = proof
	try:
		return _checked(brain._call("ai_assist_control.whatsapp.wa_shared", asked))
	except brain.BrainError as e:
		# Already phrased for the person reading it.
		frappe.throw(str(e))


def _start_with_proof():
	"""Ask to start, and let the supplier check that this site is where it says it is.

	People who join are told this site's address, so the supplier makes sure of
	it first. We hand over a value made up this moment. The supplier sends it
	to the address it delivers our messages to, and goes on only if the site
	there says the value is its own. Kept for two minutes and then gone.
	"""
	import secrets

	from ai_assist.ai import enrol

	proof = secrets.token_urlsafe(32)
	cache = frappe.cache()
	cache.set_value(enrol._PROOF, proof, expires_in_sec=enrol.PROOF_LIVES)
	try:
		return _ask("start", proof)
	finally:
		cache.delete_value(enrol._PROOF)


# What a status and a join code may look like. What the supplier sends is
# written to a record and drawn on a screen, so it is held to a shape first and
# anything else is treated as not there.
_STATUSES = ("Connected", "Pairing", "Disconnected")
_CODE = re.compile(r"^[A-Z0-9]{2,8}(-[A-Z0-9]{2,8})?$")


def _checked(found):
	"""The supplier's answer with every field held to the shape we expect."""
	found = found if isinstance(found, dict) else {}
	code = str(found.get("join_code") or "").strip().upper()
	status = found.get("status")
	joined = found.get("joined") if isinstance(found.get("joined"), list) else []
	return {
		"available": bool(found.get("available")),
		"using": bool(found.get("using")),
		"number": _digits(found.get("number"))[:15],
		"status": status if status in _STATUSES else "",
		"join_code": code if _CODE.match(code) else "",
		"joined": [_digits(p)[:15] for p in joined[:500] if _digits(p)],
		"reply_window_hours": cint(found.get("reply_window_hours")),
	}


def _keep(found):
	"""Write what the supplier said onto our record of the number."""
	name = frappe.db.get_value(INSTANCE, {"shared": 1}, "name")
	if not name:
		return None
	frappe.db.set_value(
		INSTANCE,
		name,
		{
			"status": found.get("status") or "Disconnected",
			"phone_number": _digits(found.get("number")) or None,
			"join_code": found.get("join_code") or None,
		},
	)
	return name


def _shown(found, name):
	"""What the screens draw: the number, how to join it, and who has."""
	from ai_assist.guide import _pretty
	from ai_assist.whatsapp.api import qr_data_url

	number = _digits(found.get("number"))
	code = found.get("join_code") or ""
	link = join_link(number, code)
	joined = {_digits(p) for p in found.get("joined") or []}
	team = [
		{"member_name": m.member_name or m.phone, "joined": _digits(m.phone) in joined}
		for m in frappe.get_all(
			MEMBER, filters={"enabled": 1}, fields=["member_name", "phone"], order_by="member_name asc"
		)
	]
	qr = ""
	if link:
		try:
			qr = qr_data_url(link)
		except Exception:
			qr = ""
	return {
		"available": bool(found.get("available")),
		"using": bool(found.get("using")),
		"instance": name or "",
		"connected": found.get("status") == "Connected",
		"number": _pretty(number),
		"join_code": code,
		"join_message": f"{JOIN} {code}" if code else "",
		"link": link,
		"qr": qr,
		"team": team,
		"reply_window_hours": cint(found.get("reply_window_hours")) or 24,
	}


@frappe.whitelist(methods=["POST"])
def state():
	"""Where this site stands with the shared number. Also refreshes our record of it."""
	frappe.only_for("System Manager")
	found = _ask("state")
	name = _keep(found) if found.get("using") else None
	return _shown(found, name)


@frappe.whitelist(methods=["POST"])
def start():
	"""Begin using the shared number. Makes its record here, answering with the assistant."""
	frappe.only_for("System Manager")
	from ai_assist.ai import enrol

	if not enrol.already_connected():
		frappe.throw(_("Connect this site to AI Assist first."))
	found = _start_with_proof()
	if not found.get("using"):
		frappe.throw(_("The shared number could not be started. Please try again."))

	name = frappe.db.get_value(INSTANCE, {"shared": 1}, "name")
	if name:
		frappe.db.set_value(INSTANCE, name, "enabled", 1)
	else:
		doc = frappe.new_doc(INSTANCE)
		doc.update({"label": _("Shared number"), "shared": 1, "enabled": 1, "auto_reply": 1})
		doc.insert()
	return _shown(found, _keep(found))


@frappe.whitelist(methods=["POST"])
def new_code():
	"""Replace the join code. People who have joined stay joined; the old link stops working."""
	frappe.only_for("System Manager")
	found = _ask("new_code")
	return _shown(found, _keep(found))


@frappe.whitelist(methods=["POST"])
def stop():
	"""Stop using the shared number. Everyone who joined is forgotten by the supplier."""
	frappe.only_for("System Manager")
	found = _ask("stop")
	name = frappe.db.get_value(INSTANCE, {"shared": 1}, "name")
	if name:
		frappe.db.set_value(
			INSTANCE,
			name,
			{"enabled": 0, "status": "Disconnected", "join_code": None, "phone_number": None},
		)
	return _shown(found, None)
