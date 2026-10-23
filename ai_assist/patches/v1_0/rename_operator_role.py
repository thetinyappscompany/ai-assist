# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The permlevel-1 role moves to the TTAC name.

Renamed rather than recreated, so the people who already hold it keep holding
it. A fresh role would quietly strip the vendor's own sight of which model
answered and what the call cost.
"""

import frappe

OLD = "ERPERA Operator"
NEW = "TTAC Operator"


def execute():
	if not frappe.db.exists("Role", OLD):
		return
	if frappe.db.exists("Role", NEW):
		# Both exist. Move everyone onto the new one rather than leaving
		# somebody holding a role nothing checks for any more.
		frappe.db.sql("update `tabHas Role` set role = %s where role = %s", (NEW, OLD))
		frappe.db.sql("update `tabCustom DocPerm` set role = %s where role = %s", (NEW, OLD))
		frappe.db.sql("update `tabDocPerm` set role = %s where role = %s", (NEW, OLD))
		frappe.delete_doc("Role", OLD, force=True, ignore_missing=True)
	else:
		frappe.rename_doc("Role", OLD, NEW, force=True)
	frappe.db.commit()
	frappe.clear_cache()
