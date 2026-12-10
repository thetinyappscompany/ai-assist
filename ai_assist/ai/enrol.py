# ai_assist/ai/enrol.py
# Getting this site a key without a person copying one.
#
# Two things the customer never sees: the address this talks to, and the key it
# comes back with. The address is part of the install, not a question. The key
# is collected, stored and used without anyone reading it, so nobody can paste
# it into the wrong field, lose it, or mail it to themselves.
#
# All that is left to ask for is who to contact.
#
# Enrolment runs once. If a key is already stored this does nothing, because
# re-enrolling a working site is never what anyone meant to do.

import frappe
from frappe import _
from frappe.utils import cint

from ai_assist import sealed

TIMEOUT = 30
# Longer than any key that is issued, short enough that a pasted page is refused.
MAX_KEY = 200


def _server_url():
	"""Where to enrol. Part of the install, never typed by the customer."""
	from ai_assist.ai.control import server_url

	return server_url()


def _base_url():
	try:
		return frappe.utils.get_url()
	except Exception:
		return None


def already_connected():
	from ai_assist.ai import licence

	return bool(sealed.read(*licence.SETTINGS_KEY))


def _configured():
	"""Has whoever installed the app pointed this site at anything yet?

	The page needs to know, because with no address there is nothing to offer
	beyond telling someone the install is unfinished. It does not need to know
	what the address is.
	"""
	return bool(_server_url())


@frappe.whitelist()
def status(recheck: int | str = 0):
	"""Everything the setup page draws itself from.

	Deliberately returns no key, no token and no server address. The page tells
	someone whether this site is connected and working. Which machine answers
	for it, and with what credential, is ours.
	"""
	if not frappe.has_permission("AI Assist Settings", "read"):
		frappe.throw(_("Not permitted."), frappe.PermissionError)

	from ai_assist.ai import licence

	connected = already_connected()

	# Not the same as never connected: the site has an account, and has lost the
	# key to it by being restored or moved. The page offers a way back in.
	key_lost = not connected and licence.key_unreadable()

	state = {}
	if connected:
		# A fresh look costs one round trip, so it is asked for rather than
		# assumed. Right after connecting the cache is empty anyway.
		state = licence.check(force=bool(cint(recheck))) or {}

	# Read after the check, not before: a successful check writes this, and a
	# page that has just confirmed the licence should not report "not yet".
	last_confirmed = frappe.db.get_single_value("AI Assist Settings", "licence_ok_at")

	# An unset Datetime can come back as year 1 rather than as nothing, and a
	# page that prints it tells someone this site was confirmed in 0001.
	if last_confirmed and str(last_confirmed)[:4] in ("0000", "0001"):
		last_confirmed = None

	return {
		"site": frappe.local.site,
		"base_url": _base_url(),
		"configured": _configured(),
		"connected": connected,
		"key_lost": key_lost,
		"last_confirmed": last_confirmed,
		"licence": {
			"ok": bool(state.get("ok")),
			"reason": state.get("reason"),
			"message": state.get("message"),
			"plan": state.get("plan"),
			"seats": state.get("seats"),
			"valid_until": state.get("valid_until"),
			"credits": state.get("credits"),
			"credits_low": state.get("credits_low"),
			"credits_valid_upto": state.get("credits_valid_upto"),
		},
		"defaults": {
			"email": frappe.session.user if frappe.session.user != "Administrator" else "",
			"company_name": frappe.defaults.get_user_default("Company") or "",
		},
		"can_connect": frappe.has_permission("AI Assist Settings", "write"),
		"access": _access_state() if connected else {"status": "Not connected"},
	}


@frappe.whitelist(methods=["POST"])
def use_key(key: str | None = None):
	"""Take the key this site was already issued, for a site that has lost it.

	A site restored from a backup or moved to another server cannot read the
	key it saved, and the licence server will not register the same site twice.
	The key is still good: the supplier can read it out, and this is where it
	goes back in. It is checked against the licence server before it is kept,
	so a key for some other site, or a typing mistake, changes nothing.
	"""
	if not frappe.has_permission("AI Assist Settings", "write"):
		frappe.throw(_("Only an administrator can connect this site."), frappe.PermissionError)

	from ai_assist.ai import licence

	key = (key or "").strip()
	if not key or len(key) > MAX_KEY or any(ch.isspace() for ch in key):
		frappe.throw(_("Paste the key exactly as it was given to you, with nothing before or after it."))
	if not _server_url():
		frappe.throw(
			_("AI Assist is not finished installing on this site. Ask your supplier to complete the setup.")
		)

	# A site whose key works keeps it. This is a way back in, not a way to move
	# a working site onto somebody else's account.
	if already_connected() and (licence.check(force=True) or {}).get("reason") != "invalid_key":
		return {"ok": True, "already": True, "message": _("This site is already connected.")}

	site = frappe.db.get_single_value("AI Assist Settings", "control_site") or frappe.local.site
	try:
		state = licence.ask(site, key)
	except Exception:
		frappe.throw(_("Could not reach the licence server to check that key. Try again in a minute."))
	if state.get("reason") == "invalid_key":
		frappe.throw(_("That is not the key for {0}. Ask your supplier for this site's key.").format(site))

	s = frappe.get_doc("AI Assist Settings")
	s.control_site = site
	s.control_token = key
	s.save(ignore_permissions=True)
	licence.clear_cache()

	# As with connecting: the key is never sent back.
	return {
		"ok": True,
		"working": bool(state.get("ok")),
		"message": _("This site is connected again. Its plan and credits are as they were."),
	}


def _access_state():
	"""Whether the control plane can read this site, as it sees it.

	Asked of the other side rather than inferred from here, because what
	matters is not that we sent a key, it is that the key works when used.
	"""
	from ai_assist.ai import brain

	try:
		out = brain.state() or {}
	except Exception:
		return {"status": "Unknown"}
	return {
		"status": out.get("status") or "Not connected",
		"base_url": out.get("base_url"),
		"last_checked": out.get("last_checked"),
		"error": out.get("error"),
		"users": out.get("users_registered") or 0,
	}


@frappe.whitelist(methods=["POST"])
def grant_access(base_url: str | None = None, api_key: str | None = None, api_secret: str | None = None):
	"""Let the control plane read and write this site, as this site's users.

	It answers questions about this site's data, so it has to be able to read
	this site. A key is the only way Frappe offers to do that from outside, so
	one is issued here and sent up, the way a database password is given to the
	thing that must query the database.

	Left blank, the pair is minted for whoever is doing the setup and becomes
	the site default: the credential used when there is no signed-in person,
	such as a WhatsApp message. Everyone else gets their own, issued the first
	time they ask something, so an answer never carries more permission than
	the person asking.
	"""
	if not frappe.has_permission("AI Assist Settings", "write"):
		frappe.throw(_("Only an administrator can do this."), frappe.PermissionError)
	if not already_connected():
		frappe.throw(_("Connect this site first."))

	from ai_assist.ai import brain

	if not (api_key and api_secret):
		api_key, api_secret = brain._keypair(frappe.session.user)
	out = brain.connect(base_url=base_url or _base_url(), api_key=api_key, api_secret=api_secret)
	# The registration flag is per user and now stale for this one.
	brain.forget_user()
	return out


@frappe.whitelist(methods=["POST"])
def connect(email: str | None = None, company_name: str | None = None):
	"""Ask the licence server for this site's key and store it."""
	if not frappe.has_permission("AI Assist Settings", "write"):
		frappe.throw(_("Only an administrator can connect this site."), frappe.PermissionError)

	if already_connected():
		return {"ok": True, "already": True, "message": _("This site is already connected.")}

	# The address comes from the install. It is deliberately not a parameter:
	# a caller that could choose it could point enrolment at a server of their
	# own, and it is not a choice anyone has reason to make.
	url = _server_url()
	if not url:
		frappe.throw(
			_("AI Assist is not finished installing on this site. Ask your supplier to complete the setup.")
		)

	import requests

	payload = {
		"site": frappe.local.site,
		"base_url": _base_url(),
		"email": email or frappe.session.user,
		"company_name": company_name or frappe.defaults.get_user_default("Company"),
	}
	try:
		r = requests.post(f"{url}/api/method/ai_assist_control.api.enrol", json=payload, timeout=TIMEOUT)
	except Exception:
		frappe.throw(_("Could not reach the licence server at {0}.").format(url))

	try:
		body = r.json()
	except ValueError:
		body = {}

	if not r.ok:
		msg = _("The licence server refused to register this site.")
		import json as _json

		for raw in _json.loads(body.get("_server_messages") or "[]"):
			try:
				msg = _json.loads(raw).get("message") or msg
			except Exception:
				pass
		frappe.throw(msg)

	out = body.get("message") or {}
	token = out.get("token")
	if not token:
		frappe.throw(_("The licence server did not return a key."))

	s = frappe.get_doc("AI Assist Settings")
	s.control_site = out.get("site") or frappe.local.site
	s.control_token = token
	s.save(ignore_permissions=True)
	# The licence server has already issued this key and will not issue it
	# twice, so it is kept whatever happens in the rest of the request.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit

	# Whatever refusal was cached a moment ago is now out of date.
	from ai_assist.ai import licence

	licence.clear_cache()

	# Deliberately returns no key. There is nothing a person needs to do with
	# it, and a key on screen is a key in a screenshot.
	return {
		"ok": True,
		"already": False,
		"site": s.control_site,
		"plan": out.get("plan"),
		"valid_until": out.get("valid_until"),
		"trial_credits": out.get("trial_credits"),
		"pending_approval": out.get("pending_approval"),
		"message": out.get("message") or _("This site is connected."),
	}
