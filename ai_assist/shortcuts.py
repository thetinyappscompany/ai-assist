# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Shortcuts: what a person asks often, one press away.

Three kinds are offered together, on the Desk and on the full page.

Their own, which they saved from something they had typed. The company's,
which an administrator saved for everybody. And the ready-made ones this app
has always had: the quick answers by department and the quick entries, which
were only ever shown on the full page.

Everything here is text that ends up in the box as the person's own words.
Nothing is asked of the assistant from this file.
"""

import frappe
from frappe import _
from frappe.utils import cint

from ai_assist.ai_assist.doctype.ai_assist_shortcut.ai_assist_shortcut import (
	LABEL_MAX,
	PLACES,
	PROMPT_MAX,
	has_blanks,
	may_share,
	one_line,
	tidy,
)

SHORTCUT = "AI Assist Shortcut"

# How many one person may keep, and how many may be kept for everybody. A list
# to pick from stops being quicker than typing well before this.
MINE_MAX = 30
SHARED_MAX = 30

_FIELDS = ["name", "label", "prompt", "used_in", "shared", "user"]


def _shown(row, user):
	return {
		"name": row.name,
		"label": row.label,
		"prompt": row.prompt,
		"used_in": row.used_in if row.used_in in PLACES else PLACES[0],
		"shared": cint(row.shared),
		# Whether this person may change or remove it.
		"mine": bool(row.user == user and not cint(row.shared)),
		"blanks": has_blanks(row.prompt),
	}


def saved(user=None):
	"""This person's own shortcuts, then the ones kept for everybody."""
	user = user or frappe.session.user
	try:
		own = frappe.get_all(
			SHORTCUT,
			filters={"user": user, "shared": 0},
			fields=_FIELDS,
			order_by="modified desc",
			limit=MINE_MAX,
		)
		everybody = frappe.get_all(
			SHORTCUT, filters={"shared": 1}, fields=_FIELDS, order_by="label asc", limit=SHARED_MAX
		)
	except Exception:
		# Before the first migrate there is no table yet. The assistant works without.
		return []
	return [_shown(row, user) for row in [*own, *everybody]]


def _limits():
	return {"label": LABEL_MAX, "prompt": PROMPT_MAX, "mine": MINE_MAX, "shared": SHARED_MAX}


@frappe.whitelist(methods=["POST"])
def listing():
	"""Everything the shortcuts list shows this person, in one call."""
	from ai_assist import api

	api.only_staff()
	departments, _labels, problem = api.quick_departments()
	return {
		"saved": saved(),
		"departments": departments,
		"tasks": api.quick_entries(),
		"catalog_error": problem,
		"can_share": may_share(),
		"limits": _limits(),
	}


def _count(filters):
	return frappe.db.count(SHORTCUT, filters)


@frappe.whitelist(methods=["POST"])
def save(
	label: str | None = None,
	prompt: str | None = None,
	used_in: str | None = None,
	shared: int | str = 0,
	name: str | None = None,
):
	"""Keep a shortcut, or change one. Returns the list as it now is."""
	from ai_assist import api

	api.only_staff()
	user = frappe.session.user
	shared = 1 if cint(shared) else 0
	if shared and not may_share():
		frappe.throw(_("Only an administrator can share a shortcut with everyone."), frappe.PermissionError)

	label, prompt = one_line(label, LABEL_MAX), tidy(prompt, PROMPT_MAX)
	if not prompt:
		frappe.throw(_("Type what the shortcut should ask first."))
	if not label:
		# Named after what it asks, so that saving is one press.
		label = one_line(prompt, LABEL_MAX)
	used_in = used_in if used_in in PLACES else PLACES[0]

	if name:
		doc = _one_they_may_change(name)
	else:
		if shared and _count({"shared": 1}) >= SHARED_MAX:
			frappe.throw(
				_("There are already {0} shortcuts for everyone. Remove one first.").format(SHARED_MAX)
			)
		if not shared and _count({"user": user, "shared": 0}) >= MINE_MAX:
			frappe.throw(_("You already have {0} shortcuts. Remove one first.").format(MINE_MAX))
		doc = frappe.new_doc(SHORTCUT)
		doc.user = user
	doc.update({"label": label, "prompt": prompt, "used_in": used_in, "shared": shared})
	# Who may keep what is decided above, by whose it is. The doctype itself is
	# open only to administrators, so that the Desk list is theirs alone.
	doc.save(ignore_permissions=True)
	return {"saved": saved(), "name": doc.name}


def _one_they_may_change(name):
	"""The shortcut of that name, if it is this person's to change. Refuses otherwise."""
	row = frappe.db.get_value(SHORTCUT, str(name or ""), ["name", "user", "shared"], as_dict=True)
	# Said the same way whether it is missing or somebody else's: which
	# shortcuts other people keep is not this person's to find out.
	if not row or not (
		(row.user == frappe.session.user and not cint(row.shared)) or (cint(row.shared) and may_share())
	):
		frappe.throw(_("That shortcut is not yours to change."), frappe.PermissionError)
	return frappe.get_doc(SHORTCUT, row.name)


@frappe.whitelist(methods=["POST"])
def remove(name: str | None = None):
	"""Remove one of their own, or one kept for everybody if they run the site."""
	from ai_assist import api

	api.only_staff()
	doc = _one_they_may_change(name)
	frappe.delete_doc(SHORTCUT, doc.name, ignore_permissions=True)
	return {"saved": saved()}
