# ai_assist/builder/engine.py
# Applying a change set, and taking it back.
#
# The usual way to make this safe is a sandbox copy of the whole site plus a
# side-by-side diff. We do not have a second site to work on, but we have
# something Frappe gives us for free: almost everything Builder touches IS a record. A Custom Field, a
# Workflow, a Notification, a Dashboard Chart are rows, not code. So a change set
# can be staged as inert rows, shown as a field-level diff, applied in one go,
# and taken back from the snapshot we kept of what was there before.
#
# What that buys, and what it does not: a revert restores metadata exactly. It
# cannot un-ring a bell. A Notification that already emailed, a Webhook that
# already posted, a deleted DocType's dropped table: those are gone. That is why
# the catalogue has risk classes and why anything that executes needs a human at
# a screen.

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

from ai_assist.builder import catalogue

# Fields every Frappe doc carries that say nothing about what the change did.
NOISE = (
	"modified",
	"modified_by",
	"creation",
	"owner",
	"idx",
	"docstatus",
	"_user_tags",
	"_comments",
	"_assign",
	"_liked_by",
)


def can_build(user=None):
	"""Who may change the ERP itself. Not the same question as who may ask."""
	user = user or frappe.session.user
	if user == "Administrator":
		return True
	roles = frappe.get_roles(user)
	return "System Manager" in roles or "AI Builder" in roles


def require_build_rights():
	if not can_build():
		frappe.throw(_("Only a System Manager can change how this ERP works."), frappe.PermissionError)


def settings():
	"""The site's own limits on Builder, read once."""
	s = frappe.get_cached_doc("AI Assist Settings")
	return {
		"enabled": bool(s.get("builder_enabled")),
		"allow_code": bool(s.get("builder_allow_code")),
		"whatsapp": bool(s.get("builder_whatsapp")),
	}


def ceiling(channel="Desk"):
	"""The riskiest class this channel may APPLY.

	Desk can read a diff, so a human there can approve a schema change. WhatsApp
	is a line of text on a phone: it may approve something that only adds a view,
	and nothing that rewrites how the ERP behaves. Code needs both a screen and
	the site having said yes to code at all.
	"""
	conf = settings()
	if str(channel or "Desk").strip().lower() in ("whatsapp", "sms"):
		return catalogue.SAFE if conf["whatsapp"] else None
	return catalogue.CODE if conf["allow_code"] else catalogue.CAREFUL


def _clean(doc):
	"""One document as plain data, with the bookkeeping fields dropped."""
	if doc is None:
		return None
	data = _plain(doc)
	out = {}
	for key, value in data.items():
		if key in NOISE or key.startswith("_"):
			continue
		if isinstance(value, list):
			out[key] = [
				{
					k: v
					for k, v in _plain(row).items()
					if k not in NOISE
					and not k.startswith("_")
					and k not in ("parent", "parentfield", "parenttype", "doctype")
				}
				for row in value
			]
		else:
			out[key] = value
	return out


def _plain(thing):
	"""A document or a row as a plain mapping.

	Asked by calling, not by looking: a row that is already plain data answers
	"yes" to having any attribute at all, and hands back nothing to call.
	"""
	as_dict = getattr(thing, "as_dict", None)
	return as_dict() if callable(as_dict) else dict(thing)


def _snapshot(doctype, name):
	if not name or not frappe.db.exists(doctype, name):
		return None
	return _clean(frappe.get_doc(doctype, name))


def _stored(step, field):
	raw = step.get(field)
	if raw in (None, ""):
		return None
	try:
		return json.loads(raw)
	except (TypeError, ValueError):
		return None


def _store(step, field, value):
	step.db_set(
		field, json.dumps(value, default=str, indent=1) if value is not None else None, update_modified=False
	)


# ─── the diff a human reads before saying yes ────────────────────────────────


def diff(build):
	"""Field-level before and after for every step, for the review screen.

	A create shows what will exist. An update shows only the fields that move,
	because a form with eighty fields and two changes is not a review, it is a
	wall.
	"""
	out = []
	for step in build.steps:
		payload = catalogue.parse(step.payload)
		before = _stored(step, "before")
		if before is None and step.action in ("Update", "Delete"):
			before = _snapshot(step.target_doctype, step.target_name)
		row = {
			"idx": step.idx,
			"action": step.action,
			"doctype": step.target_doctype,
			"name": step.target_name,
			"note": step.note,
			"risk": step.risk,
			"state": step.state,
			"changes": [],
		}
		if step.action == "Create":
			row["changes"] = [
				{"field": k, "from": None, "to": v} for k, v in sorted(payload.items()) if k != "doctype"
			]
		elif step.action == "Delete":
			row["changes"] = [
				{"field": k, "from": v, "to": None}
				for k, v in sorted((before or {}).items())
				if k not in ("doctype", "name")
			]
		else:
			for key in sorted(payload):
				was = (before or {}).get(key)
				now = payload[key]
				if json.dumps(was, default=str, sort_keys=True) != json.dumps(
					now, default=str, sort_keys=True
				):
					row["changes"].append({"field": key, "from": was, "to": now})
		out.append(row)
	return out


def summarise(build):
	"""One line per step, in words rather than JSON. This is what goes to
	WhatsApp, where there is no screen to render a diff on."""
	lines = []
	for step in build.steps:
		verb = {"Create": "add", "Update": "change", "Delete": "remove"}[step.action]
		what = step.target_doctype
		if step.target_name:
			what += f" {step.target_name}"
		lines.append(f"{step.idx}. {step.note or (verb + ' ' + what)}")
	return "\n".join(lines)


# ─── doing it ────────────────────────────────────────────────────────────────


def _apply_step(step):
	"""One step, forward. Records what was there first so it can be undone."""
	payload = catalogue.parse(step.payload)
	catalogue.check(step.action, step.target_doctype, step.target_name, payload)

	if step.action == "Create":
		_store(step, "before", None)
		doc = frappe.get_doc({**payload, "doctype": step.target_doctype})
		doc.insert()
		step.db_set("target_name", doc.name, update_modified=False)
		return doc.name

	before = _snapshot(step.target_doctype, step.target_name)
	if before is None:
		frappe.throw(_("{0} {1} is not there any more.").format(step.target_doctype, step.target_name))
	_store(step, "before", before)

	if step.action == "Delete":
		frappe.delete_doc(step.target_doctype, step.target_name)
		return step.target_name

	doc = frappe.get_doc(step.target_doctype, step.target_name)
	doc.update(payload)
	doc.save()
	return doc.name


def _revert_step(step):
	"""One step, backward, from the snapshot taken when it was applied."""
	before = _stored(step, "before")

	if step.action == "Create":
		if step.target_name and frappe.db.exists(step.target_doctype, step.target_name):
			frappe.delete_doc(step.target_doctype, step.target_name, force=True)
		return

	if step.action == "Delete":
		if before and not frappe.db.exists(step.target_doctype, step.target_name):
			frappe.get_doc({**before, "doctype": step.target_doctype}).insert(set_name=step.target_name)
		return

	if before and frappe.db.exists(step.target_doctype, step.target_name):
		doc = frappe.get_doc(step.target_doctype, step.target_name)
		# Only the fields this step moved: anything else that changed since was
		# somebody else's work and is not ours to undo.
		doc.update({k: _as_new_rows(before.get(k)) for k in catalogue.parse(step.payload)})
		doc.save()


def _as_new_rows(value):
	"""A table from a snapshot, as rows to be put in rather than rows to be found.

	The snapshot remembers each row by the name it had. The step that is being
	undone replaced those rows, so the names are gone. Given back with them,
	every row would be treated as one that exists: the rows the step added are
	removed, nothing is found to update, and the table is left empty. A
	workflow undone that way has no transitions and nobody can approve anything.
	"""
	if not isinstance(value, list):
		return value
	return [{k: v for k, v in row.items() if k != "name"} if isinstance(row, dict) else row for row in value]


def apply_build(name, channel="Desk"):
	"""Apply a whole change set, or none of it.

	Frappe runs DDL outside the transaction, so a half-applied set cannot be
	rolled back by the database. It is rolled back the same way a human would:
	by undoing the steps that did land, newest first, from the snapshot each one
	kept of what it replaced.
	"""
	require_build_rights()
	build = frappe.get_doc("AI Build", name)
	conf = settings()
	if not conf["enabled"]:
		frappe.throw(_("Builder is switched off for this site."))
	if build.status not in ("Ready", "Failed"):
		frappe.throw(_("This change is {0}, so there is nothing to apply.").format(build.status))
	if not build.steps:
		frappe.throw(_("This change has no steps."))

	# What the steps are now, not what they were when the change was staged:
	# a step can be edited in between.
	risk = catalogue.worst(
		[build.risk]
		+ [
			catalogue.risk_of(step.action, step.target_doctype, catalogue.parse(step.payload))
			for step in build.steps
		]
	)
	allowed = ceiling(channel)
	if allowed is None:
		frappe.throw(_("Changes cannot be approved over WhatsApp on this site."))
	from ai_assist import reach

	if reach.changed_with_a_key() and not catalogue.at_most(risk, catalogue.SAFE):
		# The assistant, or a connector, is asking. Wherever it says the person
		# is, it is not a person at a screen reading what will move. It may
		# apply what only adds a way of looking at things, and nothing else.
		frappe.throw(
			_(
				"This one changes how the ERP works, so it has to be approved on screen "
				"where you can see exactly what moves. Open the change and press Apply."
			),
			frappe.PermissionError,
		)
	if not catalogue.at_most(risk, allowed):
		if str(channel).strip().lower() == "whatsapp":
			frappe.throw(
				_(
					"This one changes how the ERP works, so it has to be approved "
					"on screen where you can see exactly what moves."
				)
			)
		frappe.throw(_("This change includes code, and code is switched off for this site."))

	done = []
	for step in build.steps:
		if step.state == "Applied":
			done.append(step)
			continue
		try:
			_apply_step(step)
		except Exception as e:
			frappe.db.rollback()
			for prior in reversed(done):
				try:
					_revert_step(prior)
					prior.db_set("state", "Reverted", update_modified=False)
				except Exception:
					frappe.log_error(
						title="AI Build rollback failed",
						message=f"{build.name} step {prior.idx}: {frappe.get_traceback()}",
					)
			step.db_set({"state": "Failed", "error": str(e)[:500]}, update_modified=False)
			build.db_set({"status": "Failed", "error": str(e)[:500]}, update_modified=False)
			# The error below rolls the request back; what failed and why is kept.
			frappe.db.commit()
			frappe.clear_cache()
			raise
		step.db_set({"state": "Applied", "error": None}, update_modified=False)
		# Committed step by step on purpose. A Custom Field writes DDL, which no
		# rollback undoes, so the transaction is not what makes this safe: the
		# snapshot is. Committing as we go means every step that landed is
		# durable AND has its `before` saved, which is exactly what the undo
		# below reads. Rolling back instead would erase the snapshots of the
		# steps we still have to take back.
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
		done.append(step)

	build.db_set(
		{
			"status": "Applied",
			"error": None,
			"applied_by": frappe.session.user,
			"applied_on": now_datetime(),
			"applied_from": channel,
		},
		update_modified=False,
	)
	# The change is live by now (new fields are DDL, which no rollback undoes),
	# so the record that says so is saved before the caches are dropped: another
	# worker refilling its cache must read the new state, not the old one.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	# A new field or workflow is invisible until the caches holding the old
	# meta are dropped.
	frappe.clear_cache()
	return {"ok": True, "name": build.name, "status": "Applied", "steps": len(build.steps)}


def revert_build(name):
	"""Put everything back the way it was before this change set."""
	require_build_rights()
	build = frappe.get_doc("AI Build", name)
	if build.status != "Applied":
		frappe.throw(_("Only an applied change can be taken back."))
	failures = []
	for step in reversed(build.steps):
		if step.state != "Applied":
			continue
		try:
			_revert_step(step)
			step.db_set("state", "Reverted", update_modified=False)
		except Exception as e:
			failures.append(f"{step.idx}: {str(e)[:200]}")
			step.db_set({"state": "Failed", "error": str(e)[:500]}, update_modified=False)
	build.db_set(
		{
			"status": "Failed" if failures else "Reverted",
			"error": "; ".join(failures)[:500] or None,
			"reverted_on": now_datetime(),
		},
		update_modified=False,
	)
	# What was put back stays put back. The throw below, when part of it could
	# not be, would otherwise roll away the record of the steps that were.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	frappe.clear_cache()
	if failures:
		frappe.throw(_("Some of it could not be put back: {0}").format("; ".join(failures)))
	return {"ok": True, "name": build.name, "status": "Reverted"}


def discard_build(name):
	"""Throw away a change nobody applied. Nothing to undo, nothing was done."""
	require_build_rights()
	build = frappe.get_doc("AI Build", name)
	if build.status == "Applied":
		frappe.throw(_("That one is live. Take it back instead of discarding it."))
	build.db_set("status", "Discarded", update_modified=False)
	return {"ok": True, "name": build.name, "status": "Discarded"}
