# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A change to the ERP itself, staged and waiting on a person.

Nothing in here is live. The rows describe what WOULD be written; the writing
happens in ai_assist.builder.engine when somebody with the rights applies it,
and every step keeps a snapshot of what it replaced so it can be taken back.
"""

import frappe
from frappe import _
from frappe.model.document import Document

from ai_assist.builder import catalogue


class AIBuild(Document):
	def validate(self):
		# Re-checked on every save, not only when the agent proposed it: a human
		# can edit these rows in the form, and the allowlist is the whole fence.
		risks = []
		for step in self.steps:
			risks.append(catalogue.check(step.action, step.target_doctype,
			                             step.target_name, step.payload))
			step.risk = risks[-1]
		self.risk = catalogue.worst(risks)
		if not self.steps:
			frappe.throw(_("A change needs at least one step."))

	def on_trash(self):
		if self.status == "Applied":
			frappe.throw(_("This change is live. Take it back before deleting it."))
