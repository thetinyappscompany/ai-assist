# ai_assist/ai/control.py
# Where this site's supplier lives.
#
# One answer, in one place. It used to be worked out in four, and one of those
# four forgot to look in site config, so a site pinned by its install reported
# itself unconfigured. Resolution order is install, then the stored field, then
# what the app ships with.
#
# This is deliberately not a question the customer is asked. They install an
# app; they should not also have to know the address of the machine that
# licenses it.

import frappe

# What the app ships with, so a fresh install works before anyone configures
# anything. Override per bench or per site with "ai_assist_control_url" in
# site config; that always wins.
#
# https, not http: the site token travels on every call, and a customer's
# bench may sit on any network between here and there.
DEFAULT_URL = "https://aiassistcontrol.thetinyappscompany.com"


def server_url():
	"""The licence server, as a bare origin with no trailing slash."""
	url = (frappe.conf.get("ai_assist_control_url") or "").strip()
	if not url:
		try:
			s = frappe.get_cached_doc("AI Assist Settings")
			url = (s.get("control_url") or "").strip()
		except Exception:
			url = ""
	return (url or DEFAULT_URL).rstrip("/")


def portal_url():
	"""The page a customer buys credits and reads their account on.

	Configured rather than derived, because the portal and the licence endpoint
	need not share a hostname.
	"""
	url = (frappe.conf.get("ai_assist_portal_url") or "").strip().rstrip("/")
	return url or f"{server_url()}/account"
