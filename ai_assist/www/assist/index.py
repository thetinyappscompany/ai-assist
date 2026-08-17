import frappe

# Module-level so the website renderer never serves a cached guest copy.
no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=%2Fassist"
		raise frappe.Redirect
	context.no_cache = 1
	return context
