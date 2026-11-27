# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

MAX_TITLE = 70


class AIConversation(Document):
	"""A saved Copilot thread.

	Deliberately readable only by the person who had the conversation. The
	permission rule on this doctype is `if_owner` for every role and nothing
	else, so a System Manager cannot read someone else's chat from the Desk.
	A chat with an ERP contains salaries, margins and customer names; it is not
	ordinary configuration data and should not be browsable like it.
	"""

	def before_insert(self):
		self.user = self.user or frappe.session.user
		if not self.title:
			self.title = _("New chat")

	def validate(self):
		if self.user != frappe.session.user and frappe.session.user != "Administrator":
			frappe.throw(_("A conversation belongs to the person who had it."))
		self.message_count = len(self.messages or [])
		if self.messages:
			self.last_message_on = self.messages[-1].sent_on or now_datetime()

	def append_turn(self, role, content, agent=None, actions=None):
		"""Add one message and keep the derived columns honest."""
		self.append("messages", {
			"role": role,
			"content": content or "",
			"agent": agent or self.agent,
			"sent_on": now_datetime(),
			"actions_json": frappe.as_json(actions) if actions else None,
		})
		return self

	def retitle_from_first_question(self):
		"""Name the thread after the first thing asked, the way a person would.

		Only ever runs while the thread is still called "New chat", so a title
		the user typed is never overwritten.
		"""
		if self.title and self.title != _("New chat"):
			return
		first = next((m for m in (self.messages or []) if m.role == "user"), None)
		if not first:
			return
		text = " ".join((first.content or "").split())
		if len(text) > MAX_TITLE:
			cut = text[:MAX_TITLE].rsplit(" ", 1)[0]
			text = (cut or text[:MAX_TITLE]).rstrip(",.;:") + "..."
		self.title = text or _("New chat")
