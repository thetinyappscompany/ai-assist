import frappe
from frappe import _
from frappe.utils import cint, get_system_timezone

no_cache = 1


def get_context():
	"""Serve the SPA. Anonymous users go to login and come back here.

	This is the dashboard WE operate — instances, credentials, message logs —
	not anything a client site renders, so there is no guest path.
	"""
	if frappe.session.user == "Guest":
		frappe.local.flags.redirect_location = "/login?redirect-to=/wa"
		raise frappe.Redirect

	frappe.db.commit()
	context = frappe._dict()
	context.boot = get_boot()
	return context


@frappe.whitelist(methods=["POST"], allow_guest=True)
def get_context_for_dev():
	"""`yarn dev` has no Jinja page, so it fetches the same boot payload.

	Gated on developer_mode, exactly as orbit and crm do it — without the
	gate this would hand session context to any anonymous caller.
	"""
	if not frappe.conf.developer_mode:
		frappe.throw(_("This method is only meant for developer mode"))
	return get_boot()


def get_boot():
	return frappe._dict(
		{
			"frappe_version": frappe.__version__,
			"default_route": "/wa",
			"site_name": frappe.local.site,
			"user_id": frappe.session.user,
			"read_only_mode": frappe.flags.read_only,
			"csrf_token": frappe.sessions.get_csrf_token(),
			"setup_complete": cint(frappe.get_system_settings("setup_complete")),
			"timezone": {
				"system": get_system_timezone(),
				"user": frappe.db.get_value("User", frappe.session.user, "time_zone")
				or get_system_timezone(),
			},
		}
	)
