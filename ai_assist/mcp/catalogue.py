# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The tool list, fetched from the control plane and kept where it can be found.

Tools are defined upstream for the same reason the agents are, so this module is
mostly about not letting that choice hurt the customer. A connector is a thing
someone has already wired into Claude or ChatGPT and expects to keep working; if
its tool list vanished every time we were briefly unreachable, or every time
redis was flushed, the product would look broken on days when nothing is wrong.

So the list is stored on the site, not only cached: served from there while it is
a day old or less, refreshed in the background of a call once it is older, and
served stale without complaint if the refresh cannot reach us. Only a site that
has never once fetched a list has nothing to answer with, and that one says why.
"""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

SETTINGS = "AI Assist Settings"
CATALOGUE_TTL_HOURS = 24


class NoCatalogue(Exception):
	"""We have never been told what the tools are, and cannot ask right now."""


def _profile():
	"""The limits this site puts on its own connector, over and above permissions.

	Roles decide what a person may see. These decide what the connector may do
	with that person's permissions, which is a different question: an accountant
	who may post a journal entry at their desk can still be handed a connector
	that only reads.
	"""
	row = (
		# One read for all five fields. They come back as text, and are cast just below.
		frappe.db.get_value(  # nosemgrep: frappe-single-value-type-safety
			SETTINGS,
			SETTINGS,
			[
				"mcp_enabled",
				"mcp_read_only",
				"mcp_role",
				"mcp_doctypes",
				"mcp_rate_limit",
			],
			as_dict=True,
		)
		or {}
	)
	raw = (row.get("mcp_doctypes") or "").strip()
	return {
		"enabled": bool(cint(row.get("mcp_enabled"))),
		"read_only": bool(cint(row.get("mcp_read_only"))),
		"role": (row.get("mcp_role") or "").strip() or None,
		"doctypes": [d.strip() for d in raw.splitlines() if d.strip()],
		"rate_limit": cint(row.get("mcp_rate_limit")) or 0,
	}


def _stored():
	raw = frappe.db.get_single_value(SETTINGS, "mcp_catalogue", cache=False)
	if not raw:
		return None, None
	try:
		stored = json.loads(raw)
	except ValueError:
		return None, None
	# Written as a bare list before prompts existed; read either shape.
	if isinstance(stored, list):
		stored = {"tools": stored, "prompts": []}
	if not (stored or {}).get("tools"):
		return None, None
	return stored, frappe.db.get_single_value(SETTINGS, "mcp_catalogue_on", cache=False)


def _fresh(fetched_on):
	if not fetched_on:
		return False
	# tabSingles keeps everything as text, so this may arrive as a string.
	return get_datetime(fetched_on) > add_to_date(now_datetime(), hours=-CATALOGUE_TTL_HOURS)


def _store(fetched):
	frappe.db.set_single_value(
		SETTINGS,
		{
			"mcp_catalogue": json.dumps(fetched),
			"mcp_catalogue_on": now_datetime(),
		},
	)
	# The list is often fetched while answering a read, and Frappe does not save
	# what a read writes. Without this it would be fetched again on every call.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit


def catalogue(refresh=False):
	"""Everything the control plane publishes for this connector."""
	stored, fetched_on = _stored()
	if stored and not refresh and _fresh(fetched_on):
		return stored

	from ai_assist.ai import brain

	try:
		fetched = brain.mcp_catalogue()
	except Exception as e:
		if stored:
			# Stale beats empty. The tools have not changed under us; we just
			# could not confirm that, and the customer does not need to hear it.
			return stored
		raise NoCatalogue(str(e) or _("This site is not connected to AI Assist yet.")) from e

	if not (fetched or {}).get("tools"):
		if stored:
			return stored
		raise NoCatalogue(_("AI Assist has not published a tool list for this site."))

	_store(fetched)
	return fetched


def tools(refresh=False):
	"""The tools, with this site's own limits already applied.

	Filtering here rather than upstream, because what a tool is belongs to the
	product and who may use it belongs to the customer. We never add a tool the
	control plane did not publish; we only decline to offer one.
	"""
	rows = catalogue(refresh=refresh).get("tools") or []
	p = _profile()
	if p["read_only"]:
		rows = [t for t in rows if (t.get("annotations") or {}).get("readOnlyHint")]
	return rows


def prompts(refresh=False):
	return catalogue(refresh=refresh).get("prompts") or []
