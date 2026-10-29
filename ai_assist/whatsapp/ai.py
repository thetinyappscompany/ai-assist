"""AI usage metering for the gateway.

Companion to `api.py`. Same tenants, same credentials, same rate-limit shape —
a client site authenticates with the API key/secret it already holds for
WhatsApp, and reports what it spent on inference.

Two ways usage gets recorded, and the difference decides what you may bill:

  record_usage   CLIENT-REPORTED. The tenant's site says what it spent. Fine
                 as accounting when the caller is our own app using its own
                 provider key. Not billable to a third party — under-reporting
                 pays less.

  proxy_chat     MEASURED. We call the provider, so we count tokens from the
                 provider's own response. This is the only figure that can be
                 charged to someone else, and the only path that enforces quota
                 before spending money.
"""

import json

import frappe
import requests
from frappe import _
from frappe.utils import add_days, flt, getdate, now_datetime

from ai_assist.whatsapp.api import _client_instance


# ── client-facing (tenant ERPNext sites) ─────────────────────────────────────
@frappe.whitelist(allow_guest=True, methods=["POST"])
def record_usage(
	model=None,
	input_tokens=0,
	output_tokens=0,
	provider=None,
	kind="chat",
	reference=None,
	error=None,
):
	"""Record one inference call against the calling tenant.

	Authenticated exactly like `api.send` — the caller proves itself with the
	instance's API key and secret, and we never take the instance name from the
	request body. A tenant can only ever write usage against itself.
	"""
	instance = _client_instance()

	doc = frappe.get_doc(
		{
			"doctype": "AI Usage Event",
			"instance": instance.name,
			"occurred_on": now_datetime(),
			"kind": kind or "chat",
			"provider": provider,
			"model": model,
			"input_tokens": int(input_tokens or 0),
			"output_tokens": int(output_tokens or 0),
			"reference": reference,
			"error": error,
		}
	)
	doc.insert(ignore_permissions=True)
	frappe.db.commit()
	return {"ok": True, "name": doc.name, "cost": doc.cost, "rated": bool(doc.rated)}


# ── operator-facing (our dashboard) ──────────────────────────────────────────
@frappe.whitelist()
def usage_summary(from_date=None, to_date=None, instance=None):
	"""Totals for the dashboard: headline figures, by model, by instance.

	One pass per grouping rather than pulling every event into Python — this
	table grows per request forever, so it must never be summed client-side.
	"""
	frappe.only_for("System Manager")

	to_date = getdate(to_date or now_datetime())
	from_date = getdate(from_date or add_days(to_date, -30))

	conds = ["occurred_on >= %(from_date)s", "occurred_on < %(to_date)s"]
	params = {"from_date": from_date, "to_date": add_days(to_date, 1)}
	if instance:
		conds.append("instance = %(instance)s")
		params["instance"] = instance
	where = " AND ".join(conds)

	totals = frappe.db.sql(
		f"""SELECT COUNT(*) AS calls,
		           COALESCE(SUM(input_tokens), 0)  AS input_tokens,
		           COALESCE(SUM(output_tokens), 0) AS output_tokens,
		           COALESCE(SUM(cost), 0)          AS cost,
		           SUM(CASE WHEN rated = 0 THEN 1 ELSE 0 END) AS unrated,
		           SUM(CASE WHEN IFNULL(error, '') <> '' THEN 1 ELSE 0 END) AS errors
		    FROM `tabAI Usage Event` WHERE {where}""",
		params,
		as_dict=True,
	)[0]

	by_model = frappe.db.sql(
		f"""SELECT COALESCE(model, '(unknown)') AS model,
		           COUNT(*) AS calls,
		           COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
		           COALESCE(SUM(cost), 0) AS cost,
		           MIN(rated) AS rated
		    FROM `tabAI Usage Event` WHERE {where}
		    GROUP BY model ORDER BY cost DESC, calls DESC LIMIT 20""",
		params,
		as_dict=True,
	)

	by_instance = frappe.db.sql(
		f"""SELECT instance, COUNT(*) AS calls,
		           COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens,
		           COALESCE(SUM(cost), 0) AS cost
		    FROM `tabAI Usage Event` WHERE {where}
		    GROUP BY instance ORDER BY cost DESC, calls DESC LIMIT 50""",
		params,
		as_dict=True,
	)

	daily = frappe.db.sql(
		f"""SELECT DATE(occurred_on) AS day, COUNT(*) AS calls,
		           COALESCE(SUM(cost), 0) AS cost
		    FROM `tabAI Usage Event` WHERE {where}
		    GROUP BY DATE(occurred_on) ORDER BY day""",
		params,
		as_dict=True,
	)

	return {
		"from_date": str(from_date),
		"to_date": str(to_date),
		"totals": totals,
		"by_model": by_model,
		"by_instance": by_instance,
		"daily": daily,
	}


@frappe.whitelist()
def unrated_models():
	"""Models we have recorded usage for but never priced.

	Surfaced in the dashboard because the failure is silent otherwise: usage
	accrues, cost stays 0, and nobody notices until an invoice looks wrong.
	"""
	frappe.only_for("System Manager")
	return frappe.db.sql(
		"""SELECT COALESCE(model, '(unknown)') AS model, COUNT(*) AS calls,
		          COALESCE(SUM(input_tokens + output_tokens), 0) AS tokens
		   FROM `tabAI Usage Event`
		   WHERE rated = 0
		   GROUP BY model ORDER BY calls DESC LIMIT 20""",
		as_dict=True,
	)


# ── measured metering: we call the provider, so we count the real response ───
PROVIDERS = {
	"anthropic": {
		"url": "https://api.anthropic.com/v1/messages",
		"auth": lambda k: {"x-api-key": k, "anthropic-version": "2023-06-01"},
	},
	"openai": {
		"url": "https://api.openai.com/v1/chat/completions",
		"auth": lambda k: {"Authorization": f"Bearer {k}"},
	},
	"groq": {
		"url": "https://api.groq.com/openai/v1/chat/completions",
		"auth": lambda k: {"Authorization": f"Bearer {k}"},
	},
	"deepseek": {
		"url": "https://api.deepseek.com/chat/completions",
		"auth": lambda k: {"Authorization": f"Bearer {k}"},
	},
	"mistral": {
		"url": "https://api.mistral.ai/v1/chat/completions",
		"auth": lambda k: {"Authorization": f"Bearer {k}"},
	},
	# Hermes Agent's local OpenAI-compatible proxy, which attaches our Nous
	# Portal OAuth credential upstream. The bearer here is a placeholder by
	# design -- the real credential never leaves the proxy, and the proxy only
	# listens on loopback.
	"nous": {
		"url": "http://127.0.0.1:8645/v1/chat/completions",
		"auth": lambda k: {"Authorization": f"Bearer {k or 'local'}"},
		"local_proxy": True,
	},
}

PROXY_TIMEOUT = 120


def _provider_key(provider):
	"""Our key, from site config — never a tenant's.

	The whole point of the proxy is that WE hold the credential; a key that
	arrived in the request would mean the caller could bill someone else's
	account, and would put us back to trusting what the client reports.
	"""
	return frappe.conf.get(f"wa_gateway_{provider}_key") or ""


def _month_bounds():
	"""First of this month, first of next. Calendar month, not rolling 30 days —
	a cap the customer can reason about resets on a date they can name."""
	today = getdate(now_datetime())
	start = today.replace(day=1)
	end = (
		start.replace(year=start.year + 1, month=1)
		if start.month == 12
		else start.replace(month=start.month + 1)
	)
	return start, end


def _check_quota(instance):
	"""Refuse before spending, not after.

	A quota checked only at invoice time is not a quota — the money is already
	gone. `hard_cap_ai_cost` on the plan is the stop; an instance with no plan
	has no cap, which is deliberate for internal and trial instances.
	"""
	plan_name = frappe.db.get_value("WhatsApp Instance", instance.name, "plan")
	if not plan_name:
		return
	cap = flt(frappe.db.get_value("Gateway Plan", plan_name, "hard_cap_ai_cost"))
	if cap <= 0:
		return
	start, end = _month_bounds()
	spent = flt(
		frappe.db.sql(
			"""SELECT COALESCE(SUM(cost), 0) FROM `tabAI Usage Event`
			   WHERE instance = %s AND occurred_on >= %s AND occurred_on < %s""",
			(instance.name, start, end),
		)[0][0]
	)
	if spent >= cap:
		frappe.throw(
			_("Monthly AI limit reached for this instance ({0} of {1}).").format(
				round(spent, 4), cap
			),
			frappe.ValidationError,
		)


def _extract_usage(provider, payload):
	"""Token counts as the provider reported them.

	Anthropic returns input_tokens/output_tokens; the OpenAI-compatible ones
	return prompt_tokens/completion_tokens. Missing means missing — we record
	zero and leave the event unrated rather than estimating, because a guessed
	token count that lands on an invoice is worse than a visible gap.
	"""
	u = payload.get("usage") or {}
	if provider == "anthropic":
		return int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)
	return int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)


def _extract_text(provider, payload):
	try:
		if provider == "anthropic":
			return "".join(b.get("text", "") for b in payload.get("content", []))
		return payload["choices"][0]["message"]["content"]
	except (KeyError, IndexError, TypeError):
		return ""


def _extract_tool_calls(provider, payload):
	"""Tool calls normalised to the OpenAI dialect, whatever the provider used.

	Clients run one agent loop; they should not have to know that Anthropic
	returns tool_use content blocks while everyone else returns tool_calls.
	"""
	calls = []
	if provider == "anthropic":
		for block in payload.get("content") or []:
			if block.get("type") == "tool_use":
				calls.append(
					{
						"id": block.get("id"),
						"name": block.get("name"),
						"arguments": block.get("input") or {},
					}
				)
		return calls
	try:
		msg = payload["choices"][0]["message"]
	except (KeyError, IndexError, TypeError):
		return calls
	for tc in msg.get("tool_calls") or []:
		fn = tc.get("function") or {}
		try:
			args = json.loads(fn.get("arguments") or "{}")
		except Exception:
			args = {}
		calls.append({"id": tc.get("id"), "name": fn.get("name"), "arguments": args})
	return calls


def _raw_message(provider, payload, text, calls):
	"""The assistant turn in OpenAI shape, ready to append to the client's history."""
	if provider != "anthropic":
		try:
			return payload["choices"][0]["message"]
		except (KeyError, IndexError, TypeError):
			pass
	raw = {"role": "assistant", "content": text or None}
	if calls:
		raw["tool_calls"] = [
			{
				"id": c["id"],
				"type": "function",
				"function": {"name": c["name"], "arguments": json.dumps(c["arguments"])},
			}
			for c in calls
		]
	return raw


def _anthropic_tools(tools):
	"""OpenAI tool schemas -> Anthropic's input_schema shape."""
	out = []
	for t in tools or []:
		fn = t.get("function") or t
		out.append(
			{
				"name": fn.get("name"),
				"description": fn.get("description", ""),
				"input_schema": fn.get("parameters") or {"type": "object"},
			}
		)
	return out


@frappe.whitelist(allow_guest=True, methods=["POST"])
def proxy_chat(messages, model=None, provider=None, system=None, max_tokens=1024,
               kind="chat", reference=None, tools=None):
	"""Call a model on the tenant's behalf and meter what it actually cost.

	Authenticated like every other client endpoint: the instance's own key and
	secret. The tenant never sees our provider credential, and cannot name a
	model we have not priced without it showing up as unrated.
	"""
	instance = _client_instance()
	_check_quota(instance)

	provider = (provider or frappe.conf.get("wa_gateway_default_provider") or "anthropic").lower()
	if provider not in PROVIDERS:
		frappe.throw(_("Unsupported provider: {0}").format(provider))
	model = model or frappe.conf.get("wa_gateway_default_model")
	if not model:
		frappe.throw(_("No model given and no default configured."))

	spec = PROVIDERS[provider]
	key = _provider_key(provider)
	if not key and spec.get("local_proxy"):
		key = "local"
	if not key:
		# Fail closed and say which key is missing — silently falling back to
		# an unmetered path is how billing quietly stops working.
		frappe.throw(_("No gateway key configured for provider {0}.").format(provider))

	if isinstance(messages, str):
		messages = frappe.parse_json(messages)
	if isinstance(tools, str):
		tools = frappe.parse_json(tools)

	url = frappe.conf.get(f"wa_gateway_{provider}_url") or spec["url"]
	body = {"model": model, "messages": messages, "max_tokens": int(max_tokens or 1024)}
	if system:
		if provider == "anthropic":
			body["system"] = system
		else:
			body["messages"] = [{"role": "system", "content": system}] + list(messages)

	if tools:
		# Tool calling is what makes an agent loop possible on the client side,
		# so it has to survive the proxy rather than be dropped here.
		body["tools"] = _anthropic_tools(tools) if provider == "anthropic" else tools

	headers = {"Content-Type": "application/json"}
	headers.update(spec["auth"](key))

	err = None
	payload = {}
	try:
		r = requests.post(url, headers=headers, json=body, timeout=PROXY_TIMEOUT)
		payload = r.json() if r.content else {}
		if r.status_code >= 400:
			err = str(payload.get("error") or r.text)[:500]
	except requests.RequestException as e:
		err = str(e)[:500]

	inp, out = _extract_usage(provider, payload)
	# The Hermes/Nous proxy reports what the call actually cost. Prefer that over
	# our own rate table: a figure from the upstream cannot drift out of date.
	upstream_cost = None
	try:
		c = (payload.get("usage") or {}).get("cost")
		if c is not None:
			upstream_cost = float(c)
	except (TypeError, ValueError):
		upstream_cost = None

	# Record even on failure: a request that errored after the provider read
	# the prompt still cost money, and an invisible failure is how a runaway
	# loop goes unnoticed.
	event = frappe.get_doc(
		{
			"doctype": "AI Usage Event",
			"instance": instance.name,
			"occurred_on": now_datetime(),
			"kind": kind or "chat",
			"provider": provider,
			"model": model,
			"input_tokens": inp,
			"output_tokens": out,
			"reference": reference,
			"error": err,
		}
	)
	event.insert(ignore_permissions=True)
	if upstream_cost is not None and not event.cost:
		event.db_set("cost", upstream_cost)
		event.cost = upstream_cost
	frappe.db.commit()

	if err:
		frappe.throw(_("Model call failed: {0}").format(err))

	text = _extract_text(provider, payload)
	calls = _extract_tool_calls(provider, payload)
	return {
		"ok": True,
		"text": text,
		"tool_calls": calls,
		"raw_message": _raw_message(provider, payload, text, calls),
		"model": model,
		"provider": provider,
		"usage": {"input_tokens": inp, "output_tokens": out},
		"cost": event.cost,
		"rated": bool(event.rated),
	}
