# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""WhatsApp for a whole team, from one press.

Getting a team onto WhatsApp used to be three screens: choose a number, add
each person to the list, then send everybody the link by hand. This is the same
three things done in one go by an administrator who has been shown, first, what
is about to happen:

- a number that answers. The site's own linked number if it has one, and
  otherwise the shared number, which needs nothing scanned;
- the team, added from their own user profiles, each with the number written
  there and the rights their roles amount to;
- an email to each of them with the link that opens the chat.

Then a list of who has arrived and who has not.

Nothing here decides anything new. The team list is still the only thing that
says whose phone is answered, an entry is still made only by a person at a
screen, and only the choice of people is taken from that screen: numbers,
rights and email addresses are read from this site's own records. The email
goes to nobody but the people on the list, at the address on their own user,
and at most once an hour each.
"""

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, escape_html, get_datetime, get_fullname, now_datetime

from ai_assist.whatsapp import shared
from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member import ai_assist_whatsapp_team_member as team

INSTANCE = "AI Assist WhatsApp Instance"
MEMBER = "AI Assist WhatsApp Team Member"

# How often one person may be emailed their link.
INVITE_EVERY_SECONDS = 3600

# The link in the email, drawn as a button.
_BUTTON = (
	'<p><a href="{0}" style="display:inline-block;padding:10px 18px;border-radius:8px;'
	'background:#25d366;color:#06301a;font-weight:600;text-decoration:none">{1}</a></p>'
)


def first_questions():
	"""What the email and the waiting list suggest asking first."""
	return [_("Today's activity"), _("Who owes us money?"), _("What is the stock of an item I name?")]


def _digits(value):
	return "".join(c for c in str(value or "") if c.isdigit())


def _only_a_person():
	"""The team list is changed by a person signed in, never through a key."""
	if team._arrived_with_a_key():
		frappe.throw(
			_("WhatsApp can only be set up by a person signed in to ERPNext."), frappe.PermissionError
		)


# ─── The number ───────────────────────────────────────────────────────────────


def _own_number():
	"""This site's own linked number, the answering one first, or None."""
	rows = frappe.get_all(
		INSTANCE,
		filters={"enabled": 1, "shared": 0, "status": "Connected"},
		fields=["name", "phone_number", "auto_reply"],
		order_by="auto_reply desc, creation asc",
	)
	return rows[0] if rows else None


def _shared_state():
	"""What the supplier says about the shared number, or None when it cannot be asked."""
	from ai_assist.whatsapp import api as wa

	if wa._direct():
		return None
	said = len(frappe.local.message_log)
	try:
		return shared._ask("state")
	except frappe.ValidationError:
		# Said to nobody: the caller says in its own words that there is none.
		del frappe.local.message_log[said:]
		return None


def _number_planned():
	"""Which number one press would use, before anything is started."""
	from ai_assist.guide import _pretty

	own = _own_number()
	if own:
		return {"kind": "own", "number": _pretty(own.phone_number), "answers": bool(cint(own.auto_reply))}
	found = _shared_state() or {}
	if found.get("using"):
		return {"kind": "shared", "number": _pretty(found.get("number"))}
	if found.get("available"):
		return {"kind": "shared_to_start", "number": ""}
	return {"kind": "none", "number": ""}


def _make_sure_of_a_number():
	"""A number that answers: this site's own, or the shared one, started if need be."""
	own = _own_number()
	if own:
		if not cint(own.auto_reply):
			doc = frappe.get_doc(INSTANCE, own.name)
			doc.auto_reply = 1
			doc.save()
		return
	found = _shared_state() or {}
	if found.get("using"):
		shared._keep(found)
		name = frappe.db.get_value(INSTANCE, {"shared": 1}, "name")
		if name:
			frappe.db.set_value(INSTANCE, name, "enabled", 1)
			return
	if not (found.get("available") or found.get("using")):
		frappe.throw(
			_("There is no shared number to use just now. Link your own number instead, with Link WhatsApp.")
		)
	shared.start()


def _number_now():
	"""The number in use, how to reach it, and which phones have arrived."""
	from ai_assist.guide import HELLO, _pretty
	from ai_assist.whatsapp.api import qr_data_url

	out = {"kind": "none", "number": "", "link": "", "qr": "", "join_message": "", "arrived": set()}
	own = _own_number()
	if own:
		digits = _digits(own.phone_number)
		out.update(kind="own", number=_pretty(digits), link=f"https://wa.me/{digits}?text={HELLO}")
		# On a number of your own there is nothing to join: somebody has
		# arrived once they have written to it.
		out["arrived"] = {_digits(p) for p in frappe.get_all("AI Assist WhatsApp Contact", pluck="phone")}
	else:
		found = _shared_state() or {}
		if found.get("using"):
			shared._keep(found)
			digits, code = _digits(found.get("number")), found.get("join_code") or ""
			out.update(
				kind="shared",
				number=_pretty(digits),
				link=shared.join_link(digits, code),
				join_message=f"{shared.JOIN} {code}" if code else "",
			)
			out["arrived"] = {_digits(p) for p in found.get("joined") or []}
	if out["link"]:
		try:
			out["qr"] = qr_data_url(out["link"])
		except Exception:
			out["qr"] = ""
	return out


# ─── The people ───────────────────────────────────────────────────────────────


def _me():
	"""The administrator pressing the button, as someone who may want adding too."""
	user = frappe.session.user
	entry = frappe.db.get_value(MEMBER, {"user": user}, "name")
	return {
		"user": user,
		"name": get_fullname(user) or user,
		# Administrator can do everything, so it is never answered on a phone.
		"administrator": user == "Administrator",
		"on_list": bool(entry),
	}


def _add_me(my_number, skipped):
	"""Add the person pressing the button, with a number they typed for themselves."""
	user = frappe.session.user
	if user in ("Administrator", "Guest") or frappe.db.exists(MEMBER, {"user": user}):
		return None
	name = get_fullname(user) or user
	phone = team.full_number(my_number, team._region())
	if not phone:
		skipped.append(
			{
				"member_name": name,
				"why": _("{0} is not a full WhatsApp number. Write it with the country code.").format(
					my_number
				),
			}
		)
		return None
	said = len(frappe.local.message_log)
	try:
		doc = frappe.get_doc(
			{
				"doctype": MEMBER,
				"member_name": name,
				"phone": phone,
				"user": user,
				"allow_create": cint(team.rights_from_roles(user)["can_give_tasks"]),
				"allow_build": 0,
				"notes": _("Added by themselves when setting up WhatsApp."),
			}
		).insert()
	except frappe.PermissionError:
		raise
	except frappe.ValidationError as e:
		del frappe.local.message_log[said:]
		skipped.append({"member_name": name, "why": str(e)})
		return None
	return doc.member_name


# ─── The email ────────────────────────────────────────────────────────────────


def _can_email():
	try:
		from frappe.email.doctype.email_account.email_account import EmailAccount

		return bool(EmailAccount.find_outgoing())
	except Exception:
		return False


def _invited_lately(member):
	on = member.get("invited_on")
	return bool(on and get_datetime(on) > add_to_date(now_datetime(), seconds=-INVITE_EVERY_SECONDS))


def _email_body(member, number, by):
	"""The email one person gets. Every name in it is escaped; the link is ours."""
	from ai_assist.guide import _pretty

	company = frappe.defaults.get_global_default("company") or frappe.local.site
	first = frappe.db.get_value("User", member.user, "first_name") or member.member_name
	host = shared_host()
	lines = [
		"<p>{0}</p>".format(_("Hi {0},").format(escape_html(first))),
		"<p>{0}</p>".format(
			_(
				"{0} has set up WhatsApp for {1}'s ERP. You can now ask it questions from your phone, {2}, by text or by voice note."
			).format(escape_html(by), escape_html(company), escape_html(_pretty(member.phone)))
		),
		_BUTTON.format(escape_html(number["link"]), _("Open WhatsApp")),
	]
	if number["kind"] == "shared":
		lines.append(
			"<p>{0}</p>".format(
				_(
					"WhatsApp opens with a short message already typed: <b>{0}</b>. Send it once. The reply names this ERP's address, {1}. Check that it does before you ask anything."
				).format(escape_html(number["join_message"]), escape_html(host))
			)
		)
	else:
		lines.append(
			"<p>{0}</p>".format(_("It opens a chat with {0}. Say hi.").format(escape_html(number["number"])))
		)
	lines.append("<p>{0}</p>".format(_("Then just ask. For example:")))
	lines.append("<ul>" + "".join(f"<li>{escape_html(q)}</li>" for q in first_questions()) + "</ul>")
	lines.append(
		"<p>{0}</p>".format(
			_(
				"Send <b>menu</b> at any time for a short list of things to ask. You reply with a number instead of typing."
			)
		)
	)
	if cint(member.allow_create):
		lines.append(
			"<p>{0}</p>".format(
				_(
					"You can also ask for a document, such as a sales order. It is shown to you first, and saved as a draft only when you reply save."
				)
			)
		)
	lines.append(
		"<p>{0}</p>".format(
			_(
				"It answers only from this phone number, with your own ERPNext permissions. If your number changes, tell {0}."
			).format(escape_html(by))
		)
	)
	return "\n".join(lines)


def shared_host():
	"""This site's address without the scheme, as people are shown it."""
	from urllib.parse import urlparse

	return urlparse(frappe.utils.get_url()).netloc or frappe.local.site


def _invite(number, again=False):
	"""Email the link to people on the list who have not arrived. Returns (sent, problem).

	Pressing the button emails each person once, however often it is pressed.
	Only asking for it (`again`) writes to somebody a second time, and then
	no more than once an hour.
	"""
	if not number["link"]:
		return 0, ""
	if not _can_email():
		return 0, _("Email is not set up on this site, so send them the link yourself.")
	by = get_fullname(frappe.session.user) or frappe.session.user
	company = frappe.defaults.get_global_default("company") or frappe.local.site
	sent = 0
	for member in frappe.get_all(
		MEMBER,
		filters={"enabled": 1},
		fields=["name", "member_name", "phone", "user", "allow_create", "invited_on"],
	):
		if _digits(member.phone) in number["arrived"]:
			continue
		if _invited_lately(member) if again else member.invited_on:
			continue
		# The address on their own user and no other. Nothing typed on a
		# screen ever chooses who is written to.
		address = frappe.db.get_value("User", {"name": member.user, "enabled": 1}, "email")
		if not address:
			continue
		try:
			frappe.sendmail(
				recipients=[address],
				subject=_("Ask {0}'s ERP on WhatsApp").format(company),
				message=_email_body(member, number, by),
				reference_doctype=MEMBER,
				reference_name=member.name,
			)
		except Exception:
			frappe.log_error(title="WhatsApp invitation not sent", message=frappe.get_traceback()[:2000])
			continue
		frappe.db.set_value(MEMBER, member.name, "invited_on", now_datetime(), update_modified=False)
		sent += 1
	return sent, ""


# ─── What the screen asks ─────────────────────────────────────────────────────


def _waiting_list(number):
	rows = frappe.get_all(
		MEMBER,
		filters={"enabled": 1},
		fields=["name", "member_name", "phone", "user", "invited_on"],
		order_by="member_name asc",
	)
	people = [
		{
			"member_name": m.member_name or m.phone,
			"arrived": _digits(m.phone) in number["arrived"],
			"emailed": bool(m.invited_on),
			"you": m.user == frappe.session.user,
		}
		for m in rows
	]
	return {
		"kind": number["kind"],
		"number": number["number"],
		"link": number["link"],
		"qr": number["qr"],
		"join_message": number["join_message"],
		"people": people,
		"arrived": sum(1 for p in people if p["arrived"]),
		"can_email": _can_email(),
		"first_questions": first_questions(),
	}


@frappe.whitelist(methods=["POST"])
def plan():
	"""What one press would do, for the administrator about to press it. Changes nothing."""
	frappe.only_for("System Manager")
	from ai_assist.ai import enrol
	from ai_assist.guide import _pretty

	ready, without = team._not_on_the_list()
	me = _me()
	for person in ready:
		person["you"] = person["user"] == me["user"]
		person["phone"] = _pretty(person["phone"])
	# Somebody with no number on their profile can type their own, for themselves.
	me["needs_number"] = not (me["administrator"] or me["on_list"] or any(p["you"] for p in ready))
	return {
		"connected": bool(enrol.already_connected()),
		"number": _number_planned(),
		"me": me,
		"people": ready,
		"without_a_number": without,
		"on_list": frappe.db.count(MEMBER, {"enabled": 1}),
		"can_email": _can_email(),
	}


@frappe.whitelist(methods=["POST"])
def run(users: str | list | None = None, my_number: str | None = None, send_email: int | str = 1):
	"""Do it: a number that answers, the chosen people on the list, and their links sent.

	Only who was ticked, and a number the administrator typed for themselves,
	come from the screen. Everything else is read again here.
	"""
	frappe.only_for("System Manager")
	_only_a_person()
	from ai_assist.ai import enrol

	if not enrol.already_connected():
		frappe.throw(_("Connect this site to AI Assist first."))

	_make_sure_of_a_number()

	skipped = []
	added = []
	mine = _add_me(my_number, skipped) if (my_number or "").strip() else None
	if mine:
		added.append(mine)
	done = team.add_people(users or [])
	added += done["added"]
	skipped += done["skipped"]

	number = _number_now()
	sent, problem = _invite(number) if cint(send_email) else (0, "")
	return {
		"added": added,
		"skipped": skipped,
		"emailed": sent,
		"email_problem": problem,
		**_waiting_list(number),
	}


@frappe.whitelist(methods=["POST"])
def progress():
	"""Who has arrived, for the waiting list to redraw itself."""
	frappe.only_for("System Manager")
	return _waiting_list(_number_now())


@frappe.whitelist(methods=["POST"])
def remind():
	"""Email the link again to those who have not arrived. Once an hour each at most."""
	frappe.only_for("System Manager")
	_only_a_person()
	number = _number_now()
	sent, problem = _invite(number, again=True)
	return {"emailed": sent, "email_problem": problem, **_waiting_list(number)}
