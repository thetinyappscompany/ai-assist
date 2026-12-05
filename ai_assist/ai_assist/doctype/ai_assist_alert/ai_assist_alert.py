# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Telling the right person on WhatsApp the moment something happens.

A large order is submitted, an invoice is cancelled, a new lead arrives. The
person who cares is rarely looking at that list when it happens, and is almost
always looking at WhatsApp. An alert is a rule that says: when this kind of
document is created, submitted or cancelled, tell these people.

No model is involved and no credits are spent. The message is the document's
own fields, put into a sentence.

What makes it safe to switch on:

Only the everyday business documents are watched: the ones named in this app's
hooks. Nothing is attached to every save on the site, so a site that never sets
up an alert, and every document outside that list, pays nothing for this.

Saving a document never waits for WhatsApp and never fails because of it. The
rule is looked up from a cache, and the sending happens afterwards in a job of
its own, only once the document has actually been saved.

A person is told only about a document they are allowed to open. The check is
made for each recipient with their own ERP user, at the moment of sending.

A flood stays a trickle. Each alert has an hourly ceiling, so importing five
thousand invoices does not become five thousand messages from a number that
WhatsApp would then ban.
"""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_fullname, get_url_to_form, now_datetime

from ai_assist import hooks, reach

DOCTYPE = "AI Assist Alert"
HANDLER = "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.on_event"

# The kinds of document an alert can be about: exactly the ones this app's
# hooks listen to. A rule about anything else would save and then never fire.
WATCHABLE = tuple(
	doctype for doctype, events in hooks.doc_events.items() if HANDLER in (events or {}).values()
)

# The framework's name for each moment, and ours.
EVENTS = {"after_insert": "Created", "on_submit": "Submitted", "on_cancel": "Cancelled"}
WORDS = {"Created": "created", "Submitted": "submitted", "Cancelled": "cancelled"}

NUMBERS = ("is more than", "is at least", "is less than", "is at most")
NUMERIC_TYPES = ("Currency", "Float", "Int", "Percent", "Check", "Rating", "Duration")
# What a condition can sensibly be written against.
PLAIN_TYPES = (*NUMERIC_TYPES, "Data", "Select", "Link", "Dynamic Link", "Small Text", "Date", "Read Only")

# Records this app writes about its own work. An alert about one of these would
# be an alert about an alert.
OWN_MODULES = ("Ai Assist", "WhatsApp")

MAX_PER_HOUR = 60

# A field named in a message of your own: {customer}, {grand_total}.
PLACEHOLDER = re.compile(r"\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}")
# What every document has, whatever its fields.
ALWAYS = ("name", "owner", "modified_by", "creation", "modified")
_CACHE = "ai_assist:alerts_watched"


class AIAssistAlert(Document):
	def validate(self):
		reach.only_a_person_may_change_this(_("An alert"))
		self.title = " ".join((self.title or "").split())[:80]
		meta = self._check_document()
		self._check_condition(meta)
		self._check_recipients()
		self._check_message(meta)
		self.max_per_hour = min(max(cint(self.max_per_hour) or 20, 1), MAX_PER_HOUR)

	def on_update(self):
		frappe.cache().delete_value(_CACHE)

	def on_trash(self):
		reach.only_a_person_may_change_this(_("An alert"))
		frappe.cache().delete_value(_CACHE)

	def _check_document(self):
		if not frappe.db.exists("DocType", self.document_type):
			frappe.throw(_("There is no document type called {0}.").format(self.document_type))
		if self.document_type not in WATCHABLE:
			frappe.throw(
				_(
					"Alerts cannot watch {0} yet. Choose one of the documents offered in the list, "
					"such as Sales Order, Sales Invoice, Payment Entry or Lead."
				).format(self.document_type)
			)
		meta = frappe.get_meta(self.document_type)
		if meta.istable or meta.issingle or meta.is_virtual:
			frappe.throw(_("{0} is not a document people create one at a time.").format(self.document_type))
		if meta.module in OWN_MODULES:
			frappe.throw(_("{0} is one of AI Assist's own records.").format(self.document_type))
		if self.event in ("Submitted", "Cancelled") and not meta.is_submittable:
			frappe.throw(_("{0} is never submitted. Choose Created instead.").format(self.document_type))
		return meta

	def _check_condition(self, meta):
		if not self.field:
			self.operator = self.value = None
			return
		df = meta.get_field(self.field)
		if not df or df.fieldtype not in PLAIN_TYPES:
			frappe.throw(_("{0} has no field {1} to compare.").format(self.document_type, self.field))
		if not self.operator:
			frappe.throw(_("Choose how {0} should compare.").format(df.label or self.field))
		self.value = (self.value or "").strip()
		if self.operator in NUMBERS:
			if df.fieldtype not in NUMERIC_TYPES:
				frappe.throw(_("{0} is not a number, so it cannot be more or less.").format(df.label))
			try:
				float(self.value.replace(",", ""))
			except ValueError:
				frappe.throw(_("Enter the amount as a number, for example 50000."))

	def _check_recipients(self):
		seen = set()
		for row in list(self.recipients or []):
			if row.member in seen:
				self.remove(row)
				continue
			seen.add(row.member)
			try:
				reach.member(row.member)
			except reach.CannotReach as e:
				frappe.throw(str(e))
		if not seen:
			frappe.throw(_("Choose who should be told."))

	def _check_message(self, meta):
		self.message = (self.message or "").strip()
		unknown = sorted(
			{f for f in PLACEHOLDER.findall(self.message) if f not in ALWAYS and not meta.has_field(f)}
		)
		if unknown:
			frappe.throw(
				_("{0} has no field called {1}. Use a field's name in braces, like {2}.").format(
					self.document_type, ", ".join(unknown), "{" + (meta.title_field or "name") + "}"
				)
			)


# ─── Noticing ─────────────────────────────────────────────────────────────────


def watched():
	"""{document type: {event: [alert names]}} for the alerts switched on."""
	cache = frappe.cache()
	found = cache.get_value(_CACHE)
	if found is None:
		found = {}
		for row in frappe.get_all(DOCTYPE, filters={"enabled": 1}, fields=["name", "document_type", "event"]):
			found.setdefault(row.document_type, {}).setdefault(row.event, []).append(row.name)
		cache.set_value(_CACHE, found, expires_in_sec=3600)
	return found


def on_event(doc, method=None):
	"""Called when one of the watched kinds of document is created, submitted or cancelled.

	It has to cost next to nothing and it must never be the reason a document
	fails to save, so it does one cached lookup and, for the rare document that
	a rule is about, queues the work for after the save.
	"""
	flags = frappe.flags
	if flags.in_install or flags.in_migrate or flags.in_patch or flags.in_import or flags.in_setup_wizard:
		return
	try:
		names = (watched().get(doc.doctype) or {}).get(EVENTS.get(method))
		for name in names or ():
			frappe.enqueue(
				"ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.deliver",
				queue="short",
				alert=name,
				doctype=doc.doctype,
				docname=doc.name,
				enqueue_after_commit=True,
			)
	except Exception:
		# Somebody's invoice is being saved. That is the thing that matters.
		pass


# ─── Deciding and saying ──────────────────────────────────────────────────────


def _number(value):
	return flt(str(value or 0).replace(",", ""))


def matches(alert, doc):
	"""Whether this document is one the alert is about."""
	if not alert.field:
		return True
	have, want, how = doc.get(alert.field), (alert.value or "").strip(), alert.operator
	if how in NUMBERS:
		a, b = _number(have), _number(want)
		return {
			"is more than": a > b,
			"is at least": a >= b,
			"is less than": a < b,
			"is at most": a <= b,
		}[how]
	df = frappe.get_meta(doc.doctype).get_field(alert.field)
	if df and df.fieldtype in NUMERIC_TYPES:
		same = _number(have) == _number(want)
	else:
		same = str(have if have is not None else "").strip().lower() == want.lower()
	if how == "equals":
		return same
	if how == "is not":
		return not same
	if how == "contains":
		return bool(want) and want.lower() in str(have or "").lower()
	return False


def _summary(alert, doc):
	"""The plain message: what happened, to what, how much, by whom, and a link."""
	meta = frappe.get_meta(doc.doctype)
	lines = [f"*{alert.title}*", f"{_(doc.doctype)} {doc.name} was {WORDS[alert.event]}."]
	title = doc.get(meta.title_field) if meta.title_field else None
	if title and str(title) != doc.name:
		lines.append(str(title))
	for field in ("grand_total", "paid_amount", "total"):
		if meta.has_field(field) and flt(doc.get(field)):
			lines.append(f"{meta.get_label(field)}: {doc.get_formatted(field)}")
			break
	who = doc.owner if alert.event == "Created" else doc.modified_by
	if who:
		lines.append(_("By {0}").format(get_fullname(who)))
	lines.append(get_url_to_form(doc.doctype, doc.name))
	return "\n".join(lines)


def _shown(doc, field):
	"""One field as a person would read it: an amount with its currency, a date as a date.

	The message is filled in by plain substitution. Nothing in it is run, so a
	message can name a field and can do nothing else.
	"""
	if field not in ALWAYS and not doc.meta.has_field(field):
		return "{" + field + "}"
	try:
		shown = doc.get_formatted(field) if doc.meta.has_field(field) else doc.get(field)
	except Exception:
		shown = doc.get(field)
	return frappe.utils.strip_html(str(shown if shown is not None else "")).strip()


def compose(alert, doc):
	"""What the alert says about this document."""
	if not (alert.message or "").strip():
		return _summary(alert, doc)
	body = PLACEHOLDER.sub(lambda found: _shown(doc, found.group(1)), alert.message).strip()
	return f"*{alert.title}*\n{body}\n{get_url_to_form(doc.doctype, doc.name)}"


def _room_this_hour(alert):
	"""Count one message against this alert's hour. False once it is full."""
	try:
		key = f"ai_assist:alert:{alert.name}:{now_datetime().strftime('%Y%m%d%H')}"
		cache = frappe.cache()
		used = cint(cache.get_value(key))
		if used >= (cint(alert.max_per_hour) or 20):
			return False
		cache.set_value(key, used + 1, expires_in_sec=3900)
	except Exception:
		pass
	return True


def deliver(alert, doctype, docname, test=False):
	"""Tell an alert's recipients about one document. Returns how many were told."""
	# The rule may have been deleted, or the document, since this was queued.
	if not frappe.db.exists(DOCTYPE, alert) or not frappe.db.exists(doctype, docname):
		return 0
	alert = frappe.get_doc(DOCTYPE, alert)
	if not (cint(alert.enabled) or test):
		return 0
	doc = frappe.get_doc(doctype, docname)
	if not test and not matches(alert, doc):
		return 0

	told, problem = 0, None
	try:
		text = compose(alert, doc)
	except Exception as e:
		alert.db_set("last_error", _("The message could not be written: {0}").format(str(e)[:300]))
		return 0
	if test:
		text = _("(A test of this alert)") + "\n" + text

	for row in alert.recipients:
		try:
			to = reach.member(row.member)
			# Each person hears only about what they could have opened themselves.
			if not frappe.has_permission(doctype, "read", doc=doc, user=to.user):
				problem = _("{0} may not open {1} {2}, so was not told.").format(
					to.member_name, _(doctype), docname
				)
				continue
			if not _room_this_hour(alert):
				problem = _("More than {0} in one hour. The rest were left unsent.").format(
					cint(alert.max_per_hour) or 20
				)
				break
			reach.send(to, text)
			told += 1
		except reach.CannotReach as e:
			problem = str(e)[:500]
		except Exception as e:
			frappe.log_error(title="AI Assist alert failed", message=frappe.get_traceback()[-3000:])
			problem = str(e)[:500]

	update = {"last_error": problem}
	if told:
		update.update(last_sent=now_datetime(), sent_count=cint(alert.sent_count) + told)
	alert.db_set(update, update_modified=False)
	return told


# ─── For the form ─────────────────────────────────────────────────────────────


@frappe.whitelist()
def watchable():
	"""The kinds of document an alert can be about, of those this site has."""
	frappe.only_for("System Manager")
	return sorted(frappe.get_all("DocType", filters={"name": ("in", WATCHABLE)}, pluck="name"))


@frappe.whitelist()
def fields_for(doctype: str):
	"""The fields of a document type a condition can be written against."""
	frappe.only_for("System Manager")
	if not frappe.db.exists("DocType", doctype):
		return []
	return [
		{"value": df.fieldname, "label": f"{_(df.label)} ({df.fieldname})"}
		for df in frappe.get_meta(doctype).fields
		if df.fieldtype in PLAIN_TYPES and df.label and not df.hidden
	]


@frappe.whitelist(methods=["POST"])
def send_test(name: str):
	"""Send this alert once about the newest document of its kind."""
	frappe.only_for("System Manager")
	reach.only_a_person_may_change_this(_("An alert"))
	alert = frappe.get_doc(DOCTYPE, name)
	newest = frappe.get_all(alert.document_type, order_by="creation desc", limit=1, pluck="name")
	if not newest:
		frappe.throw(_("There is no {0} yet to test with.").format(_(alert.document_type)))
	told = deliver(alert.name, alert.document_type, newest[0], test=True)
	problem = frappe.db.get_value(DOCTYPE, alert.name, "last_error")
	return {"told": told, "about": newest[0], "problem": problem}
