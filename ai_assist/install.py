# ai_assist/install.py
# What this site needs in place, and nothing a customer is asked to decide.
#
# The built-in agents used to be seeded here as editable rows. They are defined
# on the control plane now, because the instructions that shape every answer
# are not a field a customer edits, and a seventh agent is not a site's to add.

import frappe

OPERATOR_ROLE = "ERPERA Operator"


def ensure_operator_role():
	"""The role that may read permlevel-1 fields.

	Which model answered, what the call cost us, and the control-plane address
	are ours, not the client's. They sit at permlevel 1 and only this role can
	read them, so a site's own System Manager sees the call without the vendor
	behind it. Nobody is granted the role by default: it is handed out on the
	sites we operate.
	"""
	if not frappe.db.exists("Role", OPERATOR_ROLE):
		frappe.get_doc({
			"doctype": "Role",
			"role_name": OPERATOR_ROLE,
			"desk_access": 1,
			"is_custom": 1,
		}).insert(ignore_permissions=True)


def after_migrate():
	try:
		ensure_operator_role()
	except Exception:
		frappe.log_error(title="ai_assist ensure_operator_role failed")

