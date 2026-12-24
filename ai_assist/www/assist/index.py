import frappe

# Module-level so the website renderer never serves a cached guest copy.
no_cache = 1


def get_context(context):
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=%2Fassist"
		raise frappe.Redirect
	# The same rule as every method this page calls: it is for the people who
	# work in this ERP, not for a customer signed in to the portal.
	from ai_assist.api import only_staff

	only_staff()
	context.no_cache = 1
	# Who the page is for, so that a conversation kept in this browser tab is
	# never shown to the next person who signs in on it.
	context.asking_user = frappe.session.user
	context.csrf_token = frappe.sessions.get_csrf_token()
	# First paint in the person's Desk theme; the page's own toggle overrides it.
	theme = (frappe.db.get_value("User", frappe.session.user, "desk_theme") or "").lower()
	context.desk_theme = theme if theme in ("light", "dark") else "automatic"
	return context
