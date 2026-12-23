# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A question that asks itself, and sends the answer to somebody's WhatsApp.

Most of what a manager asks the books is the same question every morning: what
sold yesterday, what is overdue, what ran out. A briefing is that question
written down once, with a time beside it. When the time comes the assistant
answers it and sends the answer to the person named, on the app they already
have open.

Four things keep it honest.

It is answered as the person it is sent to, with their permissions and no one
else's. Two people sent the same briefing get the figures each of them could
have looked up, and nothing more.

It only reads. A briefing can never draft a document or change the ERP, however
its question is worded: both rights are refused before the question leaves.

It never sends twice. The next time is moved forward before the work starts, so
a worker that dies half way, or two that start together, cannot repeat it.

And it does not answer the past. A briefing that was due while the site was
down is marked missed, not sent hours late as though it were news.
"""

from datetime import datetime, timedelta

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, flt, get_datetime, get_time, now_datetime

from ai_assist import reach
from ai_assist.acting import acting_as

DOCTYPE = "AI Assist Briefing"

WEEKDAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
MAX_QUESTION = 500
# How late a briefing may still go out. Past this it is old news.
MAX_LATE = timedelta(hours=3)


def _falls_on(doc, day):
	how = doc.frequency
	if how == "Monday To Friday":
		return day.weekday() < 5
	if how == "Monday To Saturday":
		return day.weekday() < 6
	if how == "Every Week":
		return WEEKDAYS[day.weekday()] == (doc.weekday or "Monday")
	if how == "Every Month":
		return day.day == (cint(doc.day_of_month) or 1)
	return True


def next_after(doc, after):
	"""The first moment this briefing is due that is later than `after`."""
	at = get_time(str(doc.send_at or "09:00:00"))
	day = after.date()
	# Forty days reaches the same day of next month from anywhere in this one.
	for _unused in range(40):
		due = datetime.combine(day, at)
		if due > after and _falls_on(doc, day):
			return due
		day += timedelta(days=1)
	return None


class AIAssistBriefing(Document):
	def validate(self):
		reach.only_a_person_may_change_this(_("A briefing"))
		self.title = " ".join((self.title or "").split())[:80]
		self.question = (self.question or "").strip()
		if not self.question:
			frappe.throw(_("Write the question this briefing should ask."))
		if len(self.question) > MAX_QUESTION:
			frappe.throw(_("Keep the question to {0} characters.").format(MAX_QUESTION))
		if self.frequency == "Every Month" and not (1 <= cint(self.day_of_month) <= 28):
			frappe.throw(_("Choose a day from 1 to 28, so that it exists in every month."))
		if self.frequency == "Every Week" and self.weekday not in WEEKDAYS:
			frappe.throw(_("Choose the day of the week."))
		try:
			reach.member(self.send_to)
		except reach.CannotReach as e:
			frappe.throw(str(e))
		self._set_next_run()

	def on_trash(self):
		reach.only_a_person_may_change_this(_("A briefing"))

	def _set_next_run(self):
		if not cint(self.enabled):
			self.next_run = None
			return
		moved = self.is_new() or any(
			self.has_value_changed(f) for f in ("enabled", "frequency", "weekday", "day_of_month", "send_at")
		)
		if moved or not self.next_run:
			self.next_run = next_after(self, now_datetime())


def send_due():
	"""Every few minutes: start whichever briefings have come due.

	Each one's next time is moved forward here, before its job is queued, and
	that is saved with this job. So the job that does the work can fail in any
	way it likes without the same briefing being started again.
	"""
	now = now_datetime()
	due = frappe.get_all(
		DOCTYPE,
		filters={"enabled": 1, "next_run": ("<=", now)},
		fields=["name", "next_run"],
		order_by="next_run asc",
		limit=200,
	)
	for row in due:
		doc = frappe.get_doc(DOCTYPE, row.name)
		upcoming = next_after(doc, now)
		if now - get_datetime(row.next_run) > MAX_LATE:
			doc.db_set(
				{
					"next_run": upcoming,
					"last_run": now,
					"last_status": "Missed",
					"last_error": _("It was due while the site was not running, and was not sent late."),
				},
				update_modified=False,
			)
			continue
		doc.db_set("next_run", upcoming, update_modified=False)
		frappe.enqueue(
			"ai_assist.ai_assist.doctype.ai_assist_briefing.ai_assist_briefing.run",
			queue="default",
			timeout=600,
			briefing=row.name,
			enqueue_after_commit=True,
		)
	return len(due)


def _ask(doc, to):
	"""The answer to this briefing's question, as the person it is for."""
	from ai_assist.ai import brain, licence, telemetry
	from ai_assist.ai.agent import run_agent
	from ai_assist.ai_assist.doctype.ai_assist_note import ai_assist_note as notes

	lic = licence.check()
	if not lic.get("ok"):
		raise reach.CannotReach(lic.get("message") or licence.NO_KEY_MESSAGE)

	try:
		with acting_as(to.user):
			telemetry.set_context(
				channel="WhatsApp",
				user=to.user,
				agent="analyst",
				reference_doctype=DOCTYPE,
				reference_name=doc.name,
			)
			out = run_agent(
				doc.question,
				[],
				mode="desk",
				extra_system=notes.as_context() or None,
				allow_instant=True,
				# A briefing reads. It is never the way a document gets made.
				deny_drafts=True,
				deny_build=True,
			)
	except brain.BrainError as e:
		# Already worded for a person: out of credits, not connected, and so on.
		raise reach.CannotReach(str(e)) from e
	finally:
		telemetry.clear_context()

	reply = (out.get("reply") or "").strip()
	if out.get("instant"):
		# WhatsApp bolds with one asterisk; markdown's two render literally.
		reply = reply.replace("**", "*")
	if not reply:
		raise reach.CannotReach(_("The assistant had no answer to that question."))
	return reply, flt(out.get("credits_spent"))


def run(briefing):
	"""Answer one briefing and send it. Records what happened either way."""
	doc = frappe.get_doc(DOCTYPE, briefing)
	result = {"last_run": now_datetime(), "last_answer": None, "credits_spent": 0}
	try:
		# Both checked before a question is paid for: an answer nobody can be
		# sent is credits spent on nothing.
		to = reach.member(doc.send_to)
		reach.instance()
		# And this one: the hour's messages can be used up by alerts, and a
		# briefing asked for then is charged and left unsent.
		reach.room_this_hour()
		reply, spent = _ask(doc, to)
		text = f"*{doc.title}*\n\n{reply}"
		result.update(last_answer=text[:1000], credits_spent=spent)
		reach.send(to, text)
		result.update(last_status="Sent", last_error=None)
	except reach.CannotReach as e:
		result.update(last_status="Not Sent", last_error=str(e)[:500])
	except Exception as e:
		frappe.log_error(title="AI Assist briefing failed", message=frappe.get_traceback()[-3000:])
		result.update(last_status="Not Sent", last_error=str(e)[:500])
	doc.db_set(result, update_modified=False)
	return result["last_status"]


@frappe.whitelist(methods=["POST"])
def send_now(name: str):
	"""Send this briefing once, now, without moving its schedule."""
	frappe.only_for("System Manager")
	reach.only_a_person_may_change_this(_("A briefing"))
	doc = frappe.get_doc(DOCTYPE, name)
	try:
		to = reach.member(doc.send_to)
		reach.instance()
	except reach.CannotReach as e:
		frappe.throw(str(e))
	frappe.enqueue(
		"ai_assist.ai_assist.doctype.ai_assist_briefing.ai_assist_briefing.run",
		queue="default",
		timeout=600,
		briefing=doc.name,
		enqueue_after_commit=True,
	)
	return {"queued": True, "to": to.member_name}
