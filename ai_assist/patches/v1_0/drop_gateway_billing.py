# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Remove the gateway's own billing, which the control plane replaced.

Before the control plane existed, the WhatsApp gateway billed for itself: a
Gateway Plan set a monthly fee and a hard cap, AI Model Rate priced the tokens,
and AI Usage Event recorded what had been spent. Keys came from site_config and
the gateway called the model itself.

None of that is how it works now. Keys, rates, usage and credits all live on
the control plane, and the only writer these three tables ever had went with
the code path that used them. What was left was a customer site showing our
cost prices in its own sidebar, with plans anyone could edit and a usage table
nothing would ever write to again.

The rows go with the tables. They are the record of a metering system that has
not run since the control plane took over, and keeping an unreadable table to
hold them helps nobody; what was actually charged is on the control plane.
"""

import frappe

DEAD = ("Gateway Plan", "AI Usage Event", "AI Model Rate")


def execute():
	# The link is dropped first. A Link field pointing at a doctype that is
	# about to stop existing is the kind of thing that survives a migration and
	# then throws on the next form load.
	if frappe.db.has_column("AI Assist WhatsApp Instance", "plan"):
		frappe.db.sql_ddl("ALTER TABLE `tabAI Assist WhatsApp Instance` DROP COLUMN `plan`")

	for name in DEAD:
		if not frappe.db.exists("DocType", name):
			continue
		frappe.delete_doc("DocType", name, force=True, ignore_missing=True)

	# The workspace keeps its own copy of the menu, so the entries linger in the
	# sidebar until the rows naming them are gone.
	frappe.db.delete("Workspace Link", {"link_to": ("in", DEAD)})
	frappe.db.commit()
