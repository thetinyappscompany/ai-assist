# ai_assist/install.py
# What this site needs in place, and nothing a customer is asked to decide.
#
# The built-in agents used to be seeded here as editable rows. They are defined
# on the control plane now, because the instructions that shape every answer
# are not a field a customer edits, and a seventh agent is not a site's to add.

import frappe

OPERATOR_ROLE = "TTAC Operator"
SETTINGS = "AI Assist Settings"


def ensure_operator_role():
	"""The role that may read permlevel-1 fields.

	Which model answered, what the call cost us, and the control-plane address
	are ours, not the client's. They sit at permlevel 1 and only this role can
	read them, so a site's own System Manager sees the call without the vendor
	behind it. Nobody is granted the role by default: it is handed out on the
	sites we operate.
	"""
	if not frappe.db.exists("Role", OPERATOR_ROLE):
		frappe.get_doc(
			{
				"doctype": "Role",
				"role_name": OPERATOR_ROLE,
				"desk_access": 1,
				"is_custom": 1,
			}
		).insert(ignore_permissions=True)


def show_quick_departments():
	"""Start every quick-query department ticked.

	A field default only reaches a single with nothing stored at all. On a site
	that already has settings, a new tick box reads as off, and the /assist side
	panel would come up empty. Only a box with no stored value is set, so one
	someone has unticked stays unticked.
	"""
	from ai_assist.api import DEPARTMENTS

	stored = frappe.db.get_singles_dict(SETTINGS)
	if not stored:
		# Still on the DocType's defaults. Writing a few boxes here would make
		# every other field read as unset, Log Every Call included.
		return
	for d in DEPARTMENTS:
		field = "quick_" + d["id"]
		if field not in stored:
			frappe.db.set_single_value(SETTINGS, field, 1)


def after_migrate():
	try:
		ensure_operator_role()
	except Exception:
		frappe.log_error(title="ai_assist ensure_operator_role failed")
	try:
		show_quick_departments()
	except Exception:
		frappe.log_error(title="ai_assist show_quick_departments failed")
