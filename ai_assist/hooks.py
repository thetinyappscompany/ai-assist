app_name = "ai_assist"
app_title = "AI Assist"
app_publisher = "The Tiny App Company"
app_description = (
	"Ask your ERPNext a question in plain language and get the answer with the documents behind it"
)
app_email = "Apps@thetinyappscompany.com"
app_license = "mit"

# Desk widget: floating AI assistant (launcher in navbar + workspace sidebar)
# Bundled (not a raw /assets path) so every build gets a hashed filename —
# /assets is served with a one-year cache, so a fixed URL would strand users
# on a stale widget after each change.
app_include_js = ["assist_live.bundle.js", "assist_widget.bundle.js"]

after_migrate = ["ai_assist.install.after_migrate"]
after_install = ["ai_assist.install.after_migrate"]

# Whether to offer this person the welcome guide: opened once for each, then never again.
extend_bootinfo = ["ai_assist.guide.boot"]

# Apps
# ------------------

# required_apps = []

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "ai_assist",
# 		"logo": "/assets/ai_assist/logo.png",
# 		"title": "Ai Assist",
# 		"route": "/ai_assist",
# 		"has_permission": "ai_assist.api.permission.has_app_permission"
# 	}
# ]

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/ai_assist/css/ai_assist.css"
# app_include_js = "/assets/ai_assist/js/ai_assist.js"

# include js, css files in header of web template
# web_include_css = "/assets/ai_assist/css/ai_assist.css"
# web_include_js = "/assets/ai_assist/js/ai_assist.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "ai_assist/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "ai_assist/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "ai_assist.utils.jinja_methods",
# 	"filters": "ai_assist.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "ai_assist.install.before_install"
# after_install = "ai_assist.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "ai_assist.uninstall.before_uninstall"
# after_uninstall = "ai_assist.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "ai_assist.utils.before_app_install"
# after_app_install = "ai_assist.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "ai_assist.utils.before_app_uninstall"
# after_app_uninstall = "ai_assist.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "ai_assist.build.after_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "ai_assist.notifications.get_notification_config"

# Permissions
# -----------
# Permissions evaluated in scripted ways

# permission_query_conditions = {
# 	"Event": "frappe.desk.doctype.event.event.get_permission_query_conditions",
# }
#
# has_permission = {
# 	"Event": "frappe.desk.doctype.event.event.has_permission",
# }

# Document Events
# ---------------
# Hook on document methods and events

# WhatsApp alerts. Only the kinds of document named here are watched, so saving
# anything else on the site costs nothing at all. For these, the handler does
# one cached lookup and nothing more unless an alert has been set up for that
# kind of document. It never raises. Types from an app that is not installed
# are simply never saved, so their rows do nothing.
_ON_ALERT = "ai_assist.ai_assist.doctype.ai_assist_alert.ai_assist_alert.on_event"
_ALERT = {"after_insert": _ON_ALERT, "on_submit": _ON_ALERT, "on_cancel": _ON_ALERT}
doc_events = {
	"Lead": _ALERT,
	"Opportunity": _ALERT,
	"Prospect": _ALERT,
	"Appointment": _ALERT,
	"Customer": _ALERT,
	"Quotation": _ALERT,
	"Sales Order": _ALERT,
	"Delivery Note": _ALERT,
	"Sales Invoice": _ALERT,
	"POS Invoice": _ALERT,
	"Blanket Order": _ALERT,
	"Supplier": _ALERT,
	"Material Request": _ALERT,
	"Request for Quotation": _ALERT,
	"Supplier Quotation": _ALERT,
	"Purchase Order": _ALERT,
	"Purchase Receipt": _ALERT,
	"Purchase Invoice": _ALERT,
	"Subcontracting Order": _ALERT,
	"Subcontracting Receipt": _ALERT,
	"Payment Entry": _ALERT,
	"Payment Request": _ALERT,
	"Journal Entry": _ALERT,
	"Dunning": _ALERT,
	"Item": _ALERT,
	"Stock Entry": _ALERT,
	"Stock Reconciliation": _ALERT,
	"Pick List": _ALERT,
	"Delivery Trip": _ALERT,
	"Quality Inspection": _ALERT,
	"BOM": _ALERT,
	"Work Order": _ALERT,
	"Job Card": _ALERT,
	"Production Plan": _ALERT,
	"Asset": _ALERT,
	"Asset Repair": _ALERT,
	"Maintenance Visit": _ALERT,
	"Warranty Claim": _ALERT,
	"Issue": _ALERT,
	"Project": _ALERT,
	"Task": _ALERT,
	"Timesheet": _ALERT,
	"ToDo": _ALERT,
	"Employee": _ALERT,
	"Job Applicant": _ALERT,
	"Leave Application": _ALERT,
	"Attendance": _ALERT,
	"Expense Claim": _ALERT,
	"Employee Advance": _ALERT,
	"Salary Slip": _ALERT,
	"Payroll Entry": _ALERT,
}

# Scheduled Tasks
# ---------------

scheduler_events = {
	"daily": [
		# Prompts and responses age out; tokens, cost and timing are kept.
		"ai_assist.ai_assist.doctype.ai_call_log.ai_call_log.purge_old_content",
	],
	"hourly": [
		# Both no-op unless this site has been pointed at a control plane.
		"ai_assist.ai.federation.push_pending",
		"ai_assist.ai.federation.pull_config",
		# A site restored or moved gets its key back. Does nothing otherwise.
		"ai_assist.ai.enrol.reconnect_if_lost",
	],
	"cron": {
		# Briefings that have come due are started. Does nothing when there are none.
		"*/10 * * * *": [
			"ai_assist.ai_assist.doctype.ai_assist_briefing.ai_assist_briefing.send_due",
		],
		# WhatsApp replies made while the shared number was busy are sent when
		# it has room. Reads one cache key and stops when nothing is waiting.
		"*/2 * * * *": [
			"ai_assist.whatsapp.api.send_waiting",
		],
	},
}

# scheduler_events = {
# 	"all": [
# 		"ai_assist.tasks.all"
# 	],
# 	"daily": [
# 		"ai_assist.tasks.daily"
# 	],
# 	"hourly": [
# 		"ai_assist.tasks.hourly"
# 	],
# 	"weekly": [
# 		"ai_assist.tasks.weekly"
# 	],
# 	"monthly": [
# 		"ai_assist.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "ai_assist.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# extend_doctype_class = {
# 	"Task": "ai_assist.custom.task.CustomTaskMixin"
# }

# Overriding Methods
# ------------------------------
#
# override_whitelisted_methods = {
# 	"frappe.desk.doctype.event.event.get_events": "ai_assist.event.get_events"
# }
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "ai_assist.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["ai_assist.utils.before_request"]
# after_request = ["ai_assist.utils.after_request"]

# Job Events
# ----------
# before_job = ["ai_assist.utils.before_job"]
# after_job = ["ai_assist.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"ai_assist.auth.validate"
# ]

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []
