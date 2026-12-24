# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The welcome guide: what its page needs to draw itself for whoever is looking.

The guide is one page for two readers. Somebody who runs the site sees what is
left to set up, each step with its own button. Everybody else sees what the
assistant can do for them and where to find it. Both are told the truth about
this site as it is right now: every tick on the page is a fact read here.

Nothing a person may not otherwise see is returned. The balance and the size
of the team go to administrators only. The WhatsApp number goes to
administrators and to the people on its whitelist, who have it in their phones
already. No key, token or address is returned to anyone.
"""

import frappe
from frappe import _
from frappe.utils import cint, flt

# Kept on the user, so the guide opens itself once per person and never again.
SEEN = "ai_assist_guide_seen"

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"

# What the guide's "say hello" link types into the chat for you.
HELLO = "Hi"


def _is_admin():
	return bool(frappe.has_permission("AI Assist Settings", "write"))


def seen_by(user=None):
	return bool(cint(frappe.defaults.get_user_default(SEEN, user or frappe.session.user)))


def _service(admin):
	"""Is this site connected and able to answer? Never raises, never waits long."""
	from ai_assist.ai import enrol, licence

	connected = bool(enrol.already_connected())
	state = {}
	if connected:
		try:
			# The cached answer: the guide must open at once, and the setup page
			# is where a fresh look is asked for.
			state = licence.check() or {}
		except Exception:
			state = {}
	out = {
		"connected": connected,
		"ok": bool(state.get("ok")),
		"reason": state.get("reason")
		if connected
		else ("key_unreadable" if licence.key_unreadable() else "not_configured"),
	}
	if admin:
		credits = state.get("credits")
		out["credits"] = None if credits is None else flt(credits)
	return out


def _pretty(number):
	"""919876543210 -> +91 98765 43210. Anything unexpected is shown as it is."""
	digits = "".join(c for c in str(number or "") if c.isdigit())
	if not digits:
		return ""
	if len(digits) == 12 and digits.startswith("91"):
		return f"+91 {digits[2:7]} {digits[7:]}"
	return "+" + digits


def _whatsapp(user, admin):
	out = {"linked": False, "replies": False, "number": "", "link": "", "qr": "", "on_team": False}
	if not frappe.db.exists("DocType", INSTANCE):
		out["available"] = False
		return out
	out["available"] = True

	# A number of the company's own comes before the shared one: it is the one
	# with their name on it, and the only one a briefing or an alert can use.
	rows = frappe.get_all(
		INSTANCE,
		filters={"enabled": 1},
		fields=["name", "status", "phone_number", "auto_reply", "shared", "join_code"],
		order_by="shared asc, creation asc",
	)
	linked = [r for r in rows if r.status == "Connected"]
	answering = [r for r in linked if cint(r.auto_reply)]
	number = (answering or linked or [frappe._dict()])[0]
	out["shared"] = bool(cint(number.get("shared")))

	me = frappe.db.get_value(MEMBER, {"user": user, "enabled": 1}, ["name", "allow_create"], as_dict=True)
	out["linked"] = bool(linked)
	out["replies"] = bool(answering)
	out["on_team"] = bool(me)
	out["can_give_tasks"] = bool(me and cint(me.allow_create))

	digits = "".join(c for c in str(number.get("phone_number") or "") if c.isdigit())
	if digits and (admin or me):
		out["number"] = _pretty(digits)
		out["link"] = f"https://wa.me/{digits}?text={HELLO}"
		if out["shared"]:
			# The shared number does not know a phone until it has joined, so
			# the link types the join message, not a greeting.
			from ai_assist.whatsapp import shared

			out["link"] = shared.join_link(digits, number.get("join_code")) or out["link"]
		try:
			from ai_assist.whatsapp.api import qr_data_url

			out["qr"] = qr_data_url(out["link"])
		except Exception:
			out["qr"] = ""

	if admin:
		out["instance"] = number.get("name") or (rows[0].name if rows else "")
		out["team"] = frappe.db.count(MEMBER, {"enabled": 1})
	return out


def _asked(user):
	"""Has this person had an answer yet? Read from the site's own call log."""
	if not frappe.db.exists("DocType", "AI Call Log"):
		return {"desk": False, "whatsapp": False}
	seen = lambda channel: bool(  # noqa: E731
		frappe.db.exists("AI Call Log", {"user": user, "channel": channel, "status": "Success"})
	)
	return {"desk": seen("Desk"), "whatsapp": seen("WhatsApp")}


@frappe.whitelist()
def state():
	"""Everything the guide draws itself from, for the person asking."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Please sign in."), frappe.AuthenticationError)

	admin = _is_admin()
	settings = frappe.get_cached_doc("AI Assist Settings")
	return {
		"first_name": frappe.db.get_value("User", user, "first_name") or "",
		"company": frappe.defaults.get_user_default("Company") or "",
		"admin": admin,
		"seen": seen_by(user),
		"service": _service(admin),
		"whatsapp": _whatsapp(user, admin),
		"asked": _asked(user),
		"features": {
			"builder": bool(admin and cint(settings.get("builder_enabled"))),
			"connector": bool(admin and cint(settings.get("mcp_enabled"))),
		},
	}


@frappe.whitelist(methods=["POST"])
def seen():
	"""This person has been shown the guide. It will not open itself for them again."""
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in."), frappe.AuthenticationError)
	frappe.defaults.set_user_default(SEEN, 1)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def link_whatsapp():
	"""Start linking this site's WhatsApp number, and return the code to scan.

	One button instead of three screens. The number's record is made here if
	there is none, with the assistant switched on to answer it, because someone
	linking a number from the guide wants exactly that. It still answers nobody
	until a person is added to the team list.
	"""
	frappe.only_for("System Manager")
	from ai_assist.ai import enrol
	from ai_assist.whatsapp import api as wa

	if not enrol.already_connected():
		frappe.throw(_("Connect this site to AI Assist first. That is step 1."))

	# Linking is always about a number of the company's own. A site already on
	# the shared number can still link one, and then has both.
	rows = frappe.get_all(
		INSTANCE,
		filters={"enabled": 1, "shared": 0},
		fields=["name", "status", "phone_number"],
		order_by="creation asc",
	)
	connected = [r for r in rows if r.status == "Connected"]
	if connected:
		return {
			"instance": connected[0].name,
			"connected": True,
			"number": _pretty(connected[0].phone_number),
		}

	if rows:
		name = rows[0].name
	else:
		company = frappe.defaults.get_user_default("Company") or frappe.defaults.get_global_default("company")
		doc = frappe.get_doc(
			{
				"doctype": INSTANCE,
				"label": company or _("Main number"),
				"enabled": 1,
				"auto_reply": 1,
			}
		).insert()
		name = doc.name

	res = wa.pair(name) or {}
	return {
		"instance": name,
		"connected": False,
		"qr_image": res.get("qr_image") or "",
	}


@frappe.whitelist()
def whatsapp_linked(instance: str):
	"""Has the scan gone through? What the linking window asks while it waits."""
	frappe.only_for("System Manager")
	row = frappe.db.get_value(INSTANCE, instance, ["status", "phone_number"], as_dict=True) or {}
	return {"connected": row.get("status") == "Connected", "number": _pretty(row.get("phone_number"))}


@frappe.whitelist(methods=["POST"])
def answer_with_ai(instance: str):
	"""Switch the assistant on for a linked number that has it off."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(INSTANCE, instance)
	if not cint(doc.auto_reply):
		doc.auto_reply = 1
		doc.save()
	return {"ok": True}


def _can_build():
	"""Whether to offer this person the Builder tab. What they may build is checked again each time."""
	try:
		from ai_assist.api import _can_build as may

		return bool(may())
	except Exception:
		return False


def boot(bootinfo):
	"""Tell the Desk whether to offer this person the guide. One small fact."""
	try:
		if frappe.session.user == "Guest":
			return
		bootinfo.ai_assist_guide = {"seen": seen_by(), "admin": _is_admin(), "can_build": _can_build()}
	except Exception:
		# The Desk must load whatever happens here.
		pass
