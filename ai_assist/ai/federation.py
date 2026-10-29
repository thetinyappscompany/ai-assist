# ai_assist/ai/federation.py
# Talks to the TTAC Admin control plane.
#
# Two jobs, both best-effort and both safe to run twice: push what our calls
# cost, and pull back which model we should be answering with. Neither may ever
# break answering a user's question, so every failure here is logged and
# swallowed.

import json

import frappe
from frappe.utils import cint

TIMEOUT = 20
BATCH = 200

PUSH_FIELDS = [
	"name", "occurred_on", "user", "channel", "kind", "provider", "model",
	"fallback_used", "status", "input_tokens", "output_tokens", "total_tokens",
	"duration_ms", "cost", "currency", "rated", "agent", "tool_calls",
	"correlation_id", "error", "prompt", "response",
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
	token = s.get_password("control_token", raise_exception=False) if hasattr(s, "get_password") else None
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

		res = _post("ai_assist_control.api.ingest", {
			"__url": c["url"],
			"body": {"site": c["site"], "token": c["token"], "rows": rows},
		})
		if not res.get("ok"):
			frappe.log_error(
				title="AI federation: ingest refused",
				message=str(res)[:2000],   # the token is never in the response
			)
			return 0

		# Mark pushed only after the far end has accepted them. A row counted as
		# sent but never stored would silently vanish from the bill.
		names = [r["name"] for r in rows]
		frappe.db.set_value("AI Call Log", {"name": ("in", names)}, "pushed", 1, update_modified=False)
		frappe.db.commit()
		return len(names)
	except Exception:
		frappe.log_error(title="AI federation: push failed", message=frappe.get_traceback()[:2000])
		return 0


def pull_config():
	"""Adopt the provider and model the control plane has chosen."""
	c = _conf()
	if not c:
		return None
	try:
		import requests

		r = requests.get(
			f"{c['url']}/api/method/ai_assist_control.api.get_config",
			params={"site": c["site"], "token": c["token"]},
			timeout=TIMEOUT,
		)
		r.raise_for_status()
		cfg = (r.json() or {}).get("message") or {}
		if not cfg or cint(cfg.get("allow_site_override")):
			return cfg

		s = frappe.get_doc("AI Assist Settings")
		changed = []

		# When the licence server answers on our behalf there is no provider,
		# model or key for this site to adopt, and writing one would put back
		# exactly what relaying exists to keep off this machine.
		slots = () if cint(cfg.get("relay")) else (
			("primary", "provider", "model", "api_key"),
			("fallback", "fallback_provider", "fallback_model", "fallback_api_key"),
		)

		for slot, prov_field, model_field, key_field in slots:
			block = cfg.get(slot)
			if not block:
				continue
			provider, model = block.get("provider"), block.get("model")
			sent_key = block.get("api_key")

			# Switching provider without a key for it would take this site off
			# the air. Only move when a key arrives with the instruction, or we
			# already hold one for that provider.
			have_key = bool(sent_key) or bool(
				s.get_password(key_field, raise_exception=False) if s.get(prov_field) == provider else None
			)
			if provider and provider != s.get(prov_field) and not have_key:
				# Error Log is readable by this site's own System Manager, so the
				# vendor is deliberately left out of the message. The control
				# plane knows which provider it asked for.
				frappe.log_error(
					title="AI federation: provider change ignored",
					message=f"a provider change was requested for the {slot} slot "
					        f"but this site holds no key for it",
				)
				continue

			if provider and s.get(prov_field) != provider:
				s.set(prov_field, provider)
				changed.append(prov_field)
			if model and s.get(model_field) != model:
				s.set(model_field, model)
				changed.append(model_field)
			if sent_key:
				s.set(key_field, sent_key)

		for f in ("log_calls", "log_content", "content_retention_days"):
			if cfg.get(f) is not None and cint(s.get(f)) != cint(cfg.get(f)):
				s.set(f, cint(cfg.get(f)))
				changed.append(f)

		if changed:
			s.save(ignore_permissions=True)
			frappe.db.commit()
		return cfg
	except Exception:
		frappe.log_error(title="AI federation: config pull failed", message=frappe.get_traceback()[:2000])
		return None
