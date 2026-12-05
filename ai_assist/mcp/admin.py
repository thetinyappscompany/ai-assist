# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Turning the connector on, and telling an admin what to paste where.

Switching it on is three checkboxes and a URL, and the only reason this module
exists is that two of those checkboxes are in Frappe's own OAuth Settings, where
nobody would think to look for an AI feature.

It ships off. A connector is a door into a company's books that answers to
whoever holds a token, so it opens when somebody decides to open it, not because
they installed an app that happened to include it.
"""

import frappe
from frappe import _

SETTINGS = "AI Assist Settings"
ENDPOINT = "/api/method/ai_assist.mcp.serve"

# What a client needs in order to find the authorisation server on its own.
# Frappe serves all three; they are only switched off by default.
OAUTH_FLAGS = (
	"show_protected_resource_metadata",
	"show_auth_server_metadata",
	"enable_dynamic_client_registration",
)


def _require_admin():
	# The same gate the setup page already uses to decide what to draw, so the
	# button is never offered to somebody the server will then refuse.
	if not frappe.has_permission(SETTINGS, "write"):
		frappe.throw(_("Only an administrator can change the connector."), frappe.PermissionError)


def _state():
	from ai_assist.mcp import catalogue

	missing = [f for f in OAUTH_FLAGS if not frappe.db.get_single_value("OAuth Settings", f)]
	profile = catalogue._profile()

	tools = None
	if profile["enabled"]:
		try:
			tools = len(catalogue.tools())
		except Exception:
			tools = None

	return {
		"enabled": profile["enabled"],
		"url": frappe.utils.get_url(ENDPOINT),
		"discovery": frappe.utils.get_url("/.well-known/oauth-protected-resource"),
		"oauth_ready": not missing,
		"oauth_missing": missing,
		"catalogue_on": frappe.db.get_single_value(SETTINGS, "mcp_catalogue_on"),
		"tools": tools,
		"limits": _limits(profile),
		"calls_today": _calls_today(),
	}


def _limits(profile):
	"""The profile in words, for a card rather than a form."""
	out = []
	if profile["read_only"]:
		out.append(_("Reads only; nothing can be created or changed"))
	if profile["role"]:
		out.append(_("Only holders of {0}").format(profile["role"]))
	if profile["doctypes"]:
		out.append(_("Limited to {0}").format(", ".join(profile["doctypes"])))
	if profile["rate_limit"]:
		out.append(_("Up to {0} calls an hour per person").format(profile["rate_limit"]))
	if not out:
		out.append(_("No limits beyond each person's own permissions"))
	return out


def _calls_today():
	"""How much the connector was used today, which is the question an admin asks."""
	try:
		return frappe.db.count(
			"AI Call Log",
			{
				"channel": "MCP",
				"occurred_on": (">=", frappe.utils.get_datetime(frappe.utils.today() + " 00:00:00")),
			},
		)
	except Exception:
		return None


@frappe.whitelist()
def state():
	"""Where the connector stands, for the setup page to draw."""
	_require_admin()
	return _state()


@frappe.whitelist(methods=["POST"])
def set_enabled(enabled: int | str = 1):
	"""Open or close the door.

	Opening it also switches on Frappe's OAuth discovery, because a connector
	whose metadata is hidden cannot be added to Claude at all: the client's first
	request is for that document, and a 404 there ends the conversation. Closing
	the door leaves those flags alone, since other integrations on this site may
	by now depend on them.
	"""
	_require_admin()
	on = bool(frappe.utils.cint(enabled))

	if on:
		frappe.db.set_single_value("OAuth Settings", dict.fromkeys(OAUTH_FLAGS, 1))
	frappe.db.set_single_value(SETTINGS, "mcp_enabled", 1 if on else 0)
	# Saved before the caches are dropped, so that a worker refilling its cache
	# in that moment reads the new switch and not the old one.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	frappe.clear_cache()

	out = _state()
	if on:
		# Fetched now rather than on the first call, so that a connector added
		# to Claude in the next minute has a tool list waiting for it, and so
		# that an admin finds out here if this site cannot reach us.
		from ai_assist.mcp import catalogue

		try:
			out["tools"] = len(catalogue.tools(refresh=True))
		except Exception as e:
			out["warning"] = str(e)
	return out
