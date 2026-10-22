# ai_assist/ai/enrol.py
# Getting this site a key without a person copying one.
#
# Two things the customer never sees: the address this talks to, and the key it
# comes back with. The address is part of the install, not a question. The key
# is collected, stored and used without anyone reading it, so nobody can paste
# it into the wrong field, lose it, or mail it to themselves.
#
# All that is left to ask for is who to contact and, if the supplier issues
# them, a short enrolment code.
#
# Enrolment runs once. If a key is already stored this does nothing, because
# re-enrolling a working site is never what anyone meant to do.

import frappe
from frappe import _
from frappe.utils import cint

TIMEOUT = 30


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
	s = frappe.get_cached_doc("AI Assist Settings")
	return bool(s.get_password("control_token", raise_exception=False))


def _configured():
	"""Has whoever installed the app pointed this site at anything yet?

	The page needs to know, because with no address there is nothing to offer
	beyond telling someone the install is unfinished. It does not need to know
	what the address is.
	"""
	return bool(_server_url())


@frappe.whitelist()
def status(recheck=0):
	"""Everything the setup page draws itself from.

	Deliberately returns no key, no token and no server address. The page tells
	someone whether this site is connected and working. Which machine answers
	for it, and with what credential, is ours.
	"""
	if not frappe.has_permission("AI Assist Settings", "read"):
		frappe.throw(_("Not permitted."), frappe.PermissionError)

	from ai_assist.ai import licence

	s = frappe.get_cached_doc("AI Assist Settings")
	connected = already_connected()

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
	}


@frappe.whitelist(methods=["POST"])
def connect(enrol_key=None, email=None, company_name=None):
	"""Ask the licence server for this site's key and store it."""
	if not frappe.has_permission("AI Assist Settings", "write"):
		frappe.throw(_("Only an administrator can connect this site."),
		             frappe.PermissionError)

	if already_connected():
		return {"ok": True, "already": True,
		        "message": _("This site is already connected.")}

	# The address comes from the install. It is deliberately not a parameter:
	# a caller that could choose it could point enrolment at a server of their
	# own, and it is not a choice anyone has reason to make.
	url = _server_url()
	if not url:
		frappe.throw(_("AI Assist is not finished installing on this site. "
		               "Ask your supplier to complete the setup."))

	import requests

	payload = {
		"site": frappe.local.site,
		"base_url": _base_url(),
		"email": email or frappe.session.user,
		"company_name": company_name or frappe.defaults.get_user_default("Company"),
		"enrol_key": enrol_key,
	}
	try:
		r = requests.post(f"{url}/api/method/erpera_admin.api.enrol",
		                  json=payload, timeout=TIMEOUT)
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
	frappe.db.commit()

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
