# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Carry the old per-contact settings over to the team whitelist.

Who the assistant answers on WhatsApp used to be four boxes on each contact:
AI Replies, Answer As, Allow Creating Records, Allow Changing How The ERP
Works. It is now one list, AI Assist WhatsApp Team Member, and the gate reads only that.

So every contact that was being answered becomes an entry on the list, with
exactly the rights it had: nobody loses access on upgrade, and nobody gains a
right they were not given. A contact mapped to Administrator is carried over as
it was even though the form would not let you add one today; taking away
something a site is relying on is not a migration's call to make.

The contact's own columns are left in the table. Nothing reads them any more.
"""

import frappe

CONTACT = "AI Assist WhatsApp Contact"
MEMBER = "AI Assist WhatsApp Team Member"


def execute():
	if not frappe.db.has_column(CONTACT, "ai_user"):
		return  # a site installed after the boxes were removed

	optional = [c for c in ("allow_create", "allow_build") if frappe.db.has_column(CONTACT, c)]
	columns = ", ".join(["name", "phone", "full_name", "push_name", "ai_user", *optional])
	# Only column names from the fixed list above are interpolated. Nothing here comes from a caller.
	rows = frappe.db.sql(  # nosemgrep: frappe-sql-format-injection
		f"""select {columns} from `tabAI Assist WhatsApp Contact`
		    where ifnull(ai_enabled, 0) = 1 and ifnull(ai_user, '') != ''""",
		as_dict=True,
	)

	from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member import (
		digits,
	)

	for row in rows:
		phone = digits(row.phone)
		if not phone or frappe.db.exists(MEMBER, {"phone": phone}):
			continue
		doc = frappe.get_doc(
			{
				"doctype": MEMBER,
				"member_name": row.full_name or row.push_name or phone,
				"phone": phone,
				"user": row.ai_user,
				"enabled": 1,
				"allow_create": 1 if row.get("allow_create") else 0,
				"allow_build": 1 if row.get("allow_build") else 0,
				"notes": "Carried over from the contact's own settings.",
			}
		)
		doc.flags.carried_over = True
		try:
			doc.insert(ignore_permissions=True)
		except Exception:
			# One odd number must not stop the rest, or the upgrade.
			frappe.log_error(
				title="WhatsApp whitelist: a contact could not be carried over",
				message=f"{row.name}: {frappe.get_traceback()[:1500]}",
			)
	frappe.db.commit()
