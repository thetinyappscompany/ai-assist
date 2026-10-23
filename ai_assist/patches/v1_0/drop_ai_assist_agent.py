# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Remove the per-site agent doctype.

Agents are defined on the control plane now. Leaving the doctype behind would
leave a System Manager a table they can still add rows to, and those rows would
quietly do nothing, which is a worse answer than the menu entry disappearing.
"""

import frappe


def execute():
	if not frappe.db.exists("DocType", "AI Assist Agent"):
		return
	frappe.db.delete("AI Assist Agent")
	frappe.delete_doc("DocType", "AI Assist Agent", force=True, ignore_missing=True)
	frappe.db.commit()
