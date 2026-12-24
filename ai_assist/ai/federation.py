# ai_assist/ai/federation.py
# Talks to the TTAC Admin control plane.
#
# Two jobs, both best-effort and both safe to run twice: push this site's call
# log, and pull back how long that log should be kept. Neither may ever break
# answering a user's question, so every failure here is logged and swallowed.

import json

import frappe
from frappe.utils import cint

from ai_assist import sealed

TIMEOUT = 20
BATCH = 200

PUSH_FIELDS = [
	"name",
	"occurred_on",
	"user",
	"channel",
	"kind",
	"provider",
	"model",
	"fallback_used",
	"status",
	"input_tokens",
	"output_tokens",
	"total_tokens",
	"duration_ms",
	"cost",
	"currency",
	"rated",
	"agent",
	"tool_calls",
	"correlation_id",
	"error",
	"prompt",
	"response",
]


def _conf():
	try:
		s = frappe.get_cached_doc("AI Assist Settings")
	except Exception:
		return None
	if not cint(s.get("federation_enabled")):
		return None
	from ai_assist.ai.control import server_url

	url = server_url()
	site = s.get("control_site") or frappe.local.site
	token = sealed.read("AI Assist Settings", "AI Assist Settings", "control_token")
	if not url or not token:
		return None
	return {"url": url, "site": site, "token": token}


def _post(path, payload):
	import requests

	r = requests.post(f"{payload['__url']}/api/method/{path}", json=payload["body"], timeout=TIMEOUT)
	r.raise_for_status()
	return (r.json() or {}).get("message") or {}


def push_pending(limit=BATCH):
	"""Send call rows the control plane has not seen yet."""
	c = _conf()
	if not c:
		return 0
	try:
		rows = frappe.get_all(
			"AI Call Log",
			filters={"pushed": 0},
			fields=PUSH_FIELDS,
			order_by="occurred_on asc",
			limit_page_length=cint(limit) or BATCH,
		)
		if not rows:
			return 0

		for r in rows:
			if r.get("occurred_on"):
				r["occurred_on"] = str(r["occurred_on"])

		res = _post(
			"ai_assist_control.api.ingest",
			{
				"__url": c["url"],
				"body": {"site": c["site"], "token": c["token"], "rows": rows},
			},
		)
		if not res.get("ok"):
			frappe.log_error(
				title="AI federation: ingest refused",
				message=str(res)[:2000],  # the token is never in the response
			)
			return 0

		# Mark pushed only after the far end has accepted them. A row counted as
		# sent but never stored would silently vanish from the bill.
		names = [r["name"] for r in rows]
		frappe.db.set_value("AI Call Log", {"name": ("in", names)}, "pushed", 1, update_modified=False)
		# The far end has them now. Losing this mark would send them a second time.
		frappe.db.commit()
		return len(names)
	except Exception:
		frappe.log_error(title="AI federation: push failed", message=frappe.get_traceback()[:2000])
		return 0


def pull_config():
	"""Adopt the logging settings the control plane has chosen.

	That is all there is to adopt. Which model answers is decided, and stays,
	upstream: this site makes no model call, so it is sent no provider, no model
	and no key, and anything of that kind in the reply is ignored rather than
	stored. A site's own disk is its administrator's to read.
	"""
	c = _conf()
	if not c:
		return None
	try:
		import requests

		# The key travels in the body: an address ends up in access logs.
		r = requests.post(
			f"{c['url']}/api/method/ai_assist_control.api.get_config",
			json={"site": c["site"], "token": c["token"]},
			timeout=TIMEOUT,
		)
		r.raise_for_status()
		cfg = (r.json() or {}).get("message") or {}
		if not cfg or cint(cfg.get("allow_site_override")):
			return cfg

		s = frappe.get_doc("AI Assist Settings")
		changed = []
		for f in ("log_calls", "log_content", "content_retention_days"):
			if cfg.get(f) is not None and cint(s.get(f)) != cint(cfg.get(f)):
				s.set(f, cint(cfg.get(f)))
				changed.append(f)

		if changed:
			s.save(ignore_permissions=True)
			# Fetched while answering a read, which Frappe would not save by itself.
			frappe.db.commit()
		return cfg
	except Exception:
		frappe.log_error(title="AI federation: config pull failed", message=frappe.get_traceback()[:2000])
		return None
