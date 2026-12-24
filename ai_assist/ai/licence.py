# ai_assist/ai/licence.py
# Every model call passes through here first.
#
# The key a customer pastes into AI Assist Settings is issued by us, and this
# module is what makes it mean something: no valid key, no model call, on any
# channel. Two things shape the design.
#
# First, our licence server must not become their uptime. A positive answer is
# cached, and if we are simply unreachable the site keeps working for a grace
# window. Only an explicit "no" from us stops it.
#
# Second, the operator has to be told something they can act on, so failures
# carry a sentence meant for a human, not a traceback.

import frappe
from frappe.utils import add_to_date, cint, now_datetime

from ai_assist import sealed

# Where this site keeps the key it was issued.
SETTINGS_KEY = ("AI Assist Settings", "AI Assist Settings", "control_token")

OK_TTL = 3600  # re-check an accepted key about hourly
DENY_TTL = 300  # re-check a refusal sooner, so a fix lands quickly
DEFAULT_GRACE_HOURS = 72
# Short on purpose: this sits in front of the user's first question after a
# worker restart, so a slow licence server must not read as a hung chatbot.
TIMEOUT = 6

_CACHE_KEY = "ai_assist:licence"

# Nobody pastes a key any more, so neither message asks for one. Each names
# the one thing that will actually fix it.
NO_KEY_MESSAGE = (
	"AI Assist is not set up on this site yet. An administrator can finish it on the Setup & Status page."
)
# The site was restored from a backup or moved to another server. What it saved
# is still there and can no longer be read, so it has to be given its key again.
KEY_UNREADABLE_MESSAGE = (
	"This site was restored or moved, and AI Assist has lost its connection. "
	"It is reconnecting by itself. Try again in a minute. If this message stays, "
	"an administrator can reconnect it on the Setup & Status page."
)
UNREACHABLE_MESSAGE = (
	"AI Assist could not confirm its licence and the grace period has run out. "
	"Ask your administrator to check this server's internet access."
)


class LicenceError(frappe.ValidationError):
	"""Raised when this site may not make a model call."""


def key_unreadable():
	"""True when this site holds a key it can no longer read.

	That is a site restored from a backup, or moved, without the encryption key
	it had before. It is not the same as a site that was never connected, and
	the difference matters to whoever has to fix it: this one already has an
	account, with a plan and credits on it, and only needs its key back.
	"""
	return sealed.unreadable(*SETTINGS_KEY)


def _conf():
	"""Where to check, and with what.

	The customer only ever supplies the key. The server address comes from
	site_config, which we set when the site is provisioned, so a customer is
	never asked for a URL they have no way of knowing.
	"""
	try:
		s = frappe.get_cached_doc("AI Assist Settings")
	except Exception:
		return None
	from ai_assist.ai.control import server_url

	url = server_url()
	token = sealed.read(*SETTINGS_KEY)
	if not url or not token:
		return None
	return {"url": url, "site": s.get("control_site") or frappe.local.site, "token": token}


def ask(site, token):
	"""What the licence server says about this site and this key. Raises if it cannot be asked."""
	import requests

	from ai_assist.ai.control import server_url

	# In the body, not in the address. An address is written into the access
	# log of every server and proxy it passes, and this is asked every hour:
	# the key that spends this site's credits would sit in those logs in clear.
	r = requests.post(
		f"{server_url()}/api/method/ai_assist_control.api.verify",
		json={"site": site, "token": token},
		timeout=TIMEOUT,
	)
	r.raise_for_status()
	state = (r.json() or {}).get("message") or {}
	if not isinstance(state, dict) or "ok" not in state:
		raise ValueError("unexpected response")
	return state


def _remember_ok():
	"""Anchor the grace window.

	Deliberately does not commit. This runs inside providers.chat(), which can
	itself be inside a half-built draft document; committing here would persist
	that caller's partial work. Riding the request's own transaction is enough,
	and losing the anchor on a rollback costs nothing but an earlier re-check.
	"""
	frappe.db.set_single_value("AI Assist Settings", "licence_ok_at", now_datetime())


def _within_grace(hours):
	"""True when we recently had a yes, so a network blip is survivable."""
	last = frappe.db.get_single_value("AI Assist Settings", "licence_ok_at")
	if not last:
		return False
	return now_datetime() <= add_to_date(last, hours=cint(hours) or DEFAULT_GRACE_HOURS)


def check(force=False):
	"""Return the licence state as a dict. Never raises."""
	# Under the test runner, skip the round trip. Otherwise every unit test that
	# touches a model path quietly depends on the licence server being up, which
	# makes the suite fail for reasons that have nothing to do with the code.
	# in_test is set by the runner and is not reachable from a request.
	if getattr(frappe.flags, "in_test", False):
		return {"ok": True, "reason": "test", "message": None}

	cache = frappe.cache()
	if not force:
		cached = cache.get_value(_CACHE_KEY)
		if cached:
			return cached

	c = _conf()
	if not c:
		if key_unreadable():
			state = {"ok": False, "reason": "key_unreadable", "message": KEY_UNREADABLE_MESSAGE}
			# Somebody has just asked something and been told no. Start getting
			# the key back, so that the next time they ask the answer is yes.
			try:
				from ai_assist.ai import enrol

				enrol.reconnect_soon()
			except Exception:
				pass
		else:
			state = {"ok": False, "reason": "not_configured", "message": NO_KEY_MESSAGE}
		cache.set_value(_CACHE_KEY, state, expires_in_sec=DENY_TTL)
		return state

	try:
		state = ask(c["site"], c["token"])
	except Exception:
		# We could not reach our own server. That is our problem, not the
		# customer's, so fall back to the grace window rather than going dark.
		hours = DEFAULT_GRACE_HOURS
		if _within_grace(hours):
			state = {"ok": True, "reason": "grace", "message": None}
			cache.set_value(_CACHE_KEY, state, expires_in_sec=DENY_TTL)
			return state
		state = {"ok": False, "reason": "unreachable", "message": UNREACHABLE_MESSAGE}
		cache.set_value(_CACHE_KEY, state, expires_in_sec=DENY_TTL)
		return state

	if state.get("ok"):
		try:
			_remember_ok()
		except Exception:
			pass
		cache.set_value(_CACHE_KEY, state, expires_in_sec=OK_TTL)
	else:
		cache.set_value(_CACHE_KEY, state, expires_in_sec=DENY_TTL)
	return state


def ensure():
	"""Raise LicenceError unless this site may make a model call."""
	state = check()
	if not state.get("ok"):
		raise LicenceError(state.get("message") or NO_KEY_MESSAGE)
	return state


def message_for(exc):
	"""The sentence to show a person for a licence failure."""
	text = str(exc) if exc else ""
	return text or NO_KEY_MESSAGE


def clear_cache():
	frappe.cache().delete_value(_CACHE_KEY)


@frappe.whitelist()
def portal_url():
	"""Where the operator goes to generate a key for this site.

	The licence server's address is not something a customer should have to
	know, but the page they get their own key from is, so this one address is
	readable from the Desk. It is a configured value rather than a derived one
	because the portal and the licence endpoint need not share a hostname.
	"""
	from ai_assist.ai.control import portal_url

	return portal_url()
