# ai_assist/ai/telemetry.py
# Records every model call to AI Call Log.
#
# Instrumented at the provider boundary rather than at each call site, because a
# call site that is added later would otherwise simply not be metered — and an
# unmetered call is one we pay for and cannot bill. Everything here is
# best-effort: logging must never be the reason a user's question fails.

import json
import time
import uuid

import frappe

MAX_CONTENT = 8000  # per field; enough to read back, short enough not to bloat rows

# Set per request by the surface that started it (Desk, WhatsApp, a job), so a
# row can say who asked and through what, not just which model answered.
_CTX_KEY = "_ai_assist_call_ctx"


def set_context(**kw):
	"""Tag every call made for the rest of this request/job."""
	ctx = dict(getattr(frappe.local, _CTX_KEY, None) or {})
	ctx.update({k: v for k, v in kw.items() if v is not None})
	if not ctx.get("correlation_id"):
		ctx["correlation_id"] = uuid.uuid4().hex[:16]
	setattr(frappe.local, _CTX_KEY, ctx)
	return ctx


def get_context():
	return dict(getattr(frappe.local, _CTX_KEY, None) or {})


def clear_context():
	setattr(frappe.local, _CTX_KEY, None)


class timer:
	"""Wall-clock milliseconds since it was created.

	Starts on construction, not on __enter__, because the call sites use it as a
	plain object around a try/except rather than a context manager.
	"""

	def __init__(self):
		self._t = time.perf_counter()

	def __enter__(self):
		return self

	def __exit__(self, *exc):
		return False

	@property
	def ms(self):
		return int((time.perf_counter() - self._t) * 1000)


def _settings():
	try:
		return frappe.get_cached_doc("AI Assist Settings")
	except Exception:
		return None


def dev_mode():
	"""Whether this person may see the workings. Both, or neither.

	The role says who is allowed to look; the switch says when. Two gates
	rather than one because they fail in different directions: a role alone
	leaks on a shared screen the moment we join a customer's call, and a switch
	alone would hand the customer their own diagnostics the day someone leaves
	it on.

	Both sit at permlevel 1, where only TTAC Operator has read and write.
	System Manager holds permlevel 0 only, so a customer who is Administrator
	on their own site can neither read this field nor turn it on.

	Never raises: an unreadable setting means off, because the safe answer to
	"may I show the internals" is no.
	"""
	try:
		from ai_assist.install import OPERATOR_ROLE

		if OPERATOR_ROLE not in frappe.get_roles():
			return False
		s = _settings()
		return bool(s and int(s.get("developer_mode") or 0))
	except Exception:
		return False


def rate_for(provider, model):
	"""(input_per_million, output_per_million, currency) or None if unrated."""
	if not model:
		return None
	row = frappe.db.get_value(
		"AI Model Rate",
		{"model": model, "enabled": 1},
		["input_rate_per_million", "output_rate_per_million", "currency"],
		as_dict=True,
	)
	if not row and provider:
		row = frappe.db.get_value(
			"AI Model Rate",
			{"provider": provider, "enabled": 1, "model": ("in", ("", None))},
			["input_rate_per_million", "output_rate_per_million", "currency"],
			as_dict=True,
		)
	if not row:
		return None
	return (
		float(row.input_rate_per_million or 0),
		float(row.output_rate_per_million or 0),
		row.currency or "INR",
	)


def compute_cost(provider, model, input_tokens, output_tokens):
	"""(cost, currency, rated). Unrated models cost 0 and say so.

	A missing rate must not silently read as "this call was free" — the `rated`
	flag is what separates a genuinely free call from one nobody has priced yet.
	"""
	r = rate_for(provider, model)
	if not r:
		return 0.0, (frappe.db.get_default("currency") or "INR"), False
	in_rate, out_rate, currency = r
	cost = (int(input_tokens or 0) * in_rate + int(output_tokens or 0) * out_rate) / 1_000_000.0
	return round(cost, 6), currency, True


def _shorten(v):
	if v is None:
		return None
	s = v if isinstance(v, str) else json.dumps(v, default=str)
	return s[:MAX_CONTENT] + ("…" if len(s) > MAX_CONTENT else "")


def _prompt_text(messages, system=None):
	"""The last user turn — what the person actually asked.

	Not the whole message array: on a tool loop that array carries the entire
	conversation plus every tool result, repeated on each roundtrip. Storing it
	per call would multiply one turn's data by the number of roundtrips.
	"""
	for m in reversed(messages or []):
		if m.get("role") == "user":
			c = m.get("content")
			if isinstance(c, list):  # multimodal parts
				c = " ".join(p.get("text", "") for p in c if isinstance(p, dict))
			if c:
				return _shorten(c)
	return _shorten(system) if system else None


def log_call(
	kind="chat",
	provider=None,
	model=None,
	messages=None,
	system=None,
	result=None,
	usage=None,
	duration_ms=0,
	status="Success",
	error=None,
	fallback_used=False,
	prompt=None,
	response=None,
	relayed=False,
	credits=None,
):
	"""Write one AI Call Log row. Never raises.

	A relayed call was made by the licence server, not here. Its row carries no
	provider, no model and no upstream cost, because this site is not told any
	of those and storing a blank is honest where storing a guess is not. It is
	also marked as already pushed: the server that made the call already has
	the record, and sending ours would duplicate it with worse data.
	"""
	try:
		s = _settings()
		if s is not None and not int(s.get("log_calls") or 0):
			return None

		usage = usage or {}
		in_tok = int(usage.get("prompt_tokens") or usage.get("input_tokens") or 0)
		out_tok = int(usage.get("completion_tokens") or usage.get("output_tokens") or 0)
		if relayed:
			cost, currency, rated = 0.0, None, 0
		else:
			cost, currency, rated = compute_cost(provider, model, in_tok, out_tok)

		ctx = get_context()
		doc = {
			"doctype": "AI Call Log",
			"occurred_on": frappe.utils.now_datetime(),
			"user": ctx.get("user") or frappe.session.user,
			"channel": ctx.get("channel") or "Desk",
			"agent": ctx.get("agent"),
			"correlation_id": ctx.get("correlation_id"),
			"reference_doctype": ctx.get("reference_doctype"),
			"reference_name": ctx.get("reference_name"),
			"kind": kind,
			"provider": provider,
			"model": model,
			"fallback_used": 1 if fallback_used else 0,
			"status": status,
			"input_tokens": in_tok,
			"output_tokens": out_tok,
			"total_tokens": in_tok + out_tok,
			"duration_ms": int(duration_ms or 0),
			"cost": cost,
			"currency": currency,
			"rated": 1 if rated else 0,
			"credits_used": float(credits) if credits else 0.0,
			"pushed": 1 if relayed else 0,
			"error": _shorten(error) if error else None,
		}

		# Content is opt-out: prompts and responses are the client's own business
		# data, so an operator can turn them off entirely and keep the metering.
		if s is None or int(s.get("log_content") or 0):
			doc["prompt"] = prompt if prompt is not None else _prompt_text(messages, system)
			doc["response"] = _shorten(response if response is not None else (result or {}).get("text"))
			calls = (result or {}).get("tool_calls") or []
			if calls:
				doc["tool_calls"] = _shorten([c.get("name") for c in calls])

		frappe.get_doc(doc).insert(ignore_permissions=True)
		return doc
	except Exception:
		# A metering failure must never surface as a failed question.
		frappe.log_error(title="AI call logging failed", message=frappe.get_traceback()[:2000])
		return None
