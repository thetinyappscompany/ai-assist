# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Give an existing site the connector's hourly limit, not no limit at all.

A field default only applies to a row being created, and AI Assist Settings has
existed on these sites for months, so without this every site that upgrades
reads 0 for the limit and 0 means unlimited. An assistant stuck in a loop would
then query the site until someone noticed. 240 an hour is four a minute: more
than a person can ask for and far less than a loop can spend.
"""

import frappe

DOCTYPE = "AI Assist Settings"
DEFAULT = 240


def execute():
	if not frappe.db.exists("DocType", DOCTYPE):
		return
	if frappe.db.get_single_value(DOCTYPE, "mcp_rate_limit"):
		return
	frappe.db.set_single_value(DOCTYPE, "mcp_rate_limit", DEFAULT)
	frappe.db.commit()
