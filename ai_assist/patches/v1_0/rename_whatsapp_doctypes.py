# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Give this app's WhatsApp doctypes names no other app uses.

A DocType name is global on a site. This app called its doctypes WhatsApp
Instance, WhatsApp Contact and WhatsApp Message, and so does the Notifier app.
With both installed, whichever migrated last overwrote the other's definition,
and the other app broke. Every one of them is now "AI Assist WhatsApp ...".

Runs before the model sync, so the rename carries the table, its rows, every
Link that points at it and the documents' history across, and the sync then
finds the new name already there instead of making an empty one.

Only a doctype this app still owns is renamed. Where another app's definition
overwrote ours, the record and the table belong to that app now; renaming
them would take its doctype away from it. Our rows in that shared table are
copied across after the sync instead, by `copy_rows_left_behind`.
"""

import frappe

MODULE = "WhatsApp"

# Old name -> new name, in an order where a doctype is renamed before the
# doctypes that link to it. rename_doc rewrites the links either way; the
# order only keeps each step's work small.
RENAMES = {
	"WhatsApp Instance": "AI Assist WhatsApp Instance",
	"WhatsApp Contact": "AI Assist WhatsApp Contact",
	"WhatsApp Chat": "AI Assist WhatsApp Chat",
	"WhatsApp Message": "AI Assist WhatsApp Message",
	"WhatsApp Team Member": "AI Assist WhatsApp Team Member",
}

# A column only this app's version of the doctype has, and that every one of
# its rows fills. A row with it set in a shared table is ours.
OURS = {
	"WhatsApp Instance": "api_key",
	"WhatsApp Contact": "phone",
	"WhatsApp Chat": "contact",
	"WhatsApp Message": "direction",
	"WhatsApp Team Member": "user",
}


def execute():
	"""pre_model_sync: rename what is still ours."""
	for old, new in RENAMES.items():
		if not frappe.db.exists("DocType", old) or frappe.db.exists("DocType", new):
			continue
		if frappe.db.get_value("DocType", old, "module") != MODULE:
			continue  # another app's now; see copy_rows_left_behind
		frappe.rename_doc("DocType", old, new, force=True, ignore_permissions=True)
		frappe.db.commit()  # nosemgrep: frappe-manual-commit
	report_code_that_names_old_doctypes()


def copy_rows_left_behind():
	"""post_model_sync: our rows in a table another app took over.

	Copied, not moved: the old table is that app's, and what it does with rows
	it never wrote is its decision. Rows already copied are skipped, so running
	this again changes nothing.
	"""
	for old, new in RENAMES.items():
		if not frappe.db.exists("DocType", old) or not frappe.db.exists("DocType", new):
			continue
		if frappe.db.get_value("DocType", old, "module") == MODULE:
			continue  # still ours: the rename above will have handled it
		marker = OURS[old]
		old_columns = set(frappe.db.get_table_columns(old))
		if marker not in old_columns:
			continue  # the table never held our rows
		columns = sorted(old_columns & set(frappe.db.get_table_columns(new)))
		listed = ", ".join(f"`{c}`" for c in columns)
		# Only column names read from the two tables' own definitions are
		# interpolated. Nothing here comes from a caller.
		frappe.db.sql(  # nosemgrep: frappe-sql-format-injection
			f"""insert ignore into `tab{new}` ({listed})
			    select {listed} from `tab{old}` where ifnull(`{marker}`, '') != ''"""
		)
	frappe.db.commit()  # nosemgrep: frappe-manual-commit


# Places where a site keeps its own code. A rename moves links, not text inside
# code, so a script that names an old doctype breaks after it. Which app's
# doctype such a script means cannot be told from here, so they are listed for
# a person rather than rewritten.
CODE = {
	"Client Script": "script",
	"Server Script": "script",
	"Report": "query",
	"Notification": "message",
	"Print Format": "html",
}


def report_code_that_names_old_doctypes():
	found = []
	for doctype, field in CODE.items():
		if not frappe.db.table_exists(doctype) or not frappe.db.has_column(doctype, field):
			continue
		for old, new in RENAMES.items():
			for name in frappe.get_all(doctype, filters={field: ("like", f"%{old}%")}, pluck="name"):
				found.append(f"{doctype} {name!r} names {old!r}: use {new!r}")
	if found:
		frappe.log_error(
			title="AI Assist WhatsApp rename: update these scripts",
			message="\n".join(sorted(set(found))),
		)
