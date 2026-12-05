# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

import frappe
from frappe.model.document import Document


class AICallLog(Document):
	pass


def purge_old_content(days=None):
	"""Blank out prompts and responses older than the retention window.

	The usage columns — tokens, cost, timing — are kept forever: they are what
	billing and capacity planning run on, and they contain nothing private. The
	prompt and response are a client's own business data, so they age out. This
	is the reason the two live in one doctype rather than two: one row, two
	different lifetimes.
	"""
	if days is None:
		days = frappe.db.get_single_value("AI Assist Settings", "content_retention_days")
	days = int(days or 0)
	if days <= 0:
		return 0  # 0 = keep content indefinitely; an explicit choice, not a default
	cutoff = frappe.utils.add_days(frappe.utils.nowdate(), -days)
	# Run by the scheduler, which commits the job when it finishes.
	frappe.db.sql(
		"""update `tabAI Call Log`
		   set prompt = NULL, response = NULL
		   where occurred_on < %s and (prompt is not null or response is not null)""",
		(cutoff,),
	)
	return frappe.db.sql("select row_count()")[0][0]
