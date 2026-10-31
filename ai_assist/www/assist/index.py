import frappe

# Module-level so the website renderer never serves a cached guest copy.
no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=%2Fassist"
		raise frappe.Redirect
	context.no_cache = 1
	context.csrf_token = frappe.sessions.get_csrf_token()
	# First paint in the person's Desk theme; the page's own toggle overrides it.
	theme = (frappe.db.get_value("User", frappe.session.user, "desk_theme") or "").lower()
	context.desk_theme = theme if theme in ("light", "dark") else "automatic"
	return context
