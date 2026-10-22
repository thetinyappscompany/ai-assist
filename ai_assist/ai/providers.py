# ai_assist/ai/providers.py
# Multi-provider LLM client. One entrypoint (chat) speaking the OpenAI messages/tools
# dialect; Anthropic is adapted to it. Provider + key come from AI Assist Settings
# (site-wide platform key) unless the caller passes overrides.

import json
import time

import frappe
import requests

from ai_assist.ai import telemetry

OPENAI_COMPAT = {
	"openai": {"base": "https://api.openai.com/v1", "model": "gpt-4o"},
	"groq": {"base": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"},
	"deepseek": {"base": "https://api.deepseek.com", "model": "deepseek-chat"},
	"mistral": {"base": "https://api.mistral.ai/v1", "model": "mistral-small-latest"},
	"qwen": {
		"base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
		"model": "qwen-plus",
	},
	# Hermes Agent's local proxy, which attaches our Nous Portal OAuth credential
	# upstream. Base URL comes from settings because the proxy may be on another
	# host; the api_key is a placeholder the proxy ignores.
	"nous": {
		"base": "http://127.0.0.1:8645/v1",
		"model": "deepseek/deepseek-v4-pro",
	},
}

VISION_MODELS = {
	"nous": "qwen/qwen3.8-omni-flash",
	"openai": "gpt-4o",
	"groq": "qwen/qwen3.8-27b",  # llama-4-scout was retired; qwen3.8 takes images
	"mistral": "pixtral-12b-2409",
	"anthropic": "claude-sonnet-4-20250514",
}

TIMEOUT = 120

# One pooled session per worker: keep-alive means the DNS lookup and TLS handshake
# are paid once, not on every roundtrip of every turn. On a box with flaky DNS that
# alone was worth multi-second stalls mid-conversation.
_session = None


def _get_session():
	global _session
	if _session is None:
		import requests.adapters

		_session = requests.Session()
		adapter = requests.adapters.HTTPAdapter(pool_connections=4, pool_maxsize=8, max_retries=0)
		_session.mount("https://", adapter)
	return _session


def provider_base(provider, default):
	"""Site-level override, so a local proxy can live on another host/port."""
	return (frappe.conf.get(f"ai_assist_{provider}_url") or default).rstrip("/")


def get_settings():
	"""Resolved provider config: (provider, api_key, model, vision_model)."""
	s = frappe.get_cached_doc("AI Assist Settings")
	provider = (s.provider or "groq").lower()
	api_key = s.get_password("api_key", raise_exception=False) or ""
	model = (s.model or "").strip() or None
	vision_model = (s.vision_model or "").strip() or None
	return provider, api_key, model, vision_model


def get_vision_settings():
	"""Vision may use its own provider/key (e.g. chat on Groq, vision on Mistral)."""
	s = frappe.get_cached_doc("AI Assist Settings")
	provider = (s.get("vision_provider") or s.provider or "groq").lower()
	key = ""
	if s.get("vision_provider"):
		key = s.get_password("vision_api_key", raise_exception=False) or ""
	if not key:
		key = s.get_password("api_key", raise_exception=False) or ""
	model = (s.vision_model or "").strip() or None
	return provider, key, model


class ProviderError(Exception):
	pass


class ProviderNetworkError(ProviderError):
	"""DNS/connection failure — the provider never answered. Triggers chat() fallback."""


def _post(url, headers, payload, backoff_429=True):
	last = None
	net_fails = 0
	for attempt in range(3):
		try:
			r = _get_session().post(url, headers=headers, json=payload, timeout=TIMEOUT)
		except requests.RequestException as e:
			# DNS/connection blip (flaky VPN). Fail over to the fallback provider
			# fast instead of burning the worker's 120s budget retrying a dead path.
			net_fails += 1
			last = str(e)
			if net_fails >= 2:
				raise ProviderNetworkError(last)
			time.sleep(1)
			continue
		if r.status_code == 429:
			last = f"HTTP 429: {r.text[:200]}"
			if not backoff_429:
				# Another provider is available — trying it now beats sleeping here.
				raise ProviderError(last)
			if attempt < 2:
				time.sleep(4 * (attempt + 1))
			continue
		if r.status_code in (500, 502, 503, 529):
			last = f"HTTP {r.status_code}: {r.text[:200]}"
			if attempt < 2:
				time.sleep(2 * (attempt + 1))
			continue
		if r.status_code >= 400:
			raise ProviderError(f"HTTP {r.status_code}: {r.text[:300]}")
		return r.json()
	raise ProviderError(last or "provider unreachable")


def chat(messages, system=None, tools=None, provider=None, api_key=None, model=None, max_tokens=4096):
	"""One completion turn.

	messages: OpenAI-style [{role, content, tool_calls?, tool_call_id?}, ...]
	tools:    OpenAI-style [{type:"function", function:{name, description, parameters}}]
	Returns {"text": str, "tool_calls": [{"id","name","arguments"(dict)}], "raw_message": dict}
	"""
	# Every model call is licensed, with no exception for the channel it came
	# from. This is the single choke point: Desk, WhatsApp and any future
	# surface all arrive here, so a caller cannot be added later that skips it.
	from ai_assist.ai import licence

	state = licence.ensure()

	explicit = bool(provider and api_key)

	# The licence server can answer on this site's behalf. When it does, this
	# site holds no provider key and never learns which model replied, which is
	# the only way to keep that to ourselves: whoever runs this site is
	# Administrator on it and can read anything stored here.
	if state.get("relay") and not explicit:
		from ai_assist.ai import relay as relay_mod

		t = telemetry.timer()
		try:
			out = relay_mod.chat(messages, system=system, tools=tools, max_tokens=max_tokens)
		except ProviderError as e:
			telemetry.log_call(kind="chat", messages=messages, system=system,
				duration_ms=t.ms, status="Failed", error=str(e), relayed=True)
			raise
		telemetry.log_call(kind="chat", messages=messages, system=system, result=out,
			usage=out.get("usage"), duration_ms=t.ms,
			fallback_used=bool(out.get("fallback_used")), relayed=True,
			credits=out.get("credits_spent"))
		return out

	if not explicit:
		p, k, m, _ = get_settings()
		provider = provider or p
		api_key = api_key or k
		model = model or m
	provider = (provider or "").lower()
	if not api_key and provider == "nous":
		api_key = "local"  # the proxy attaches the real credential
	if not api_key:
		raise ProviderError("No AI key configured — set one in AI Assist Settings.")
	fb, fb_key, fb_model = (None, None, None) if explicit else _fallback_chat_provider(provider)

	order = [(provider, api_key, model)]
	if fb:
		order.append((fb, fb_key, fb_model))
		if _limited(provider) and not _limited(fb):
			# Primary was rate-limited recently — lead with the fallback, but only
			# while the fallback itself looks healthy. Preferring a provider that
			# is ALSO flagged just buys a guaranteed failure before every call.
			order.reverse()

	# Every attempt is metered — including the ones that fail. A provider that
	# burns three seconds and returns 429 costs real time, and a log that only
	# records successes cannot explain where a slow turn went.
	first_error = None
	for i, (prov, key, mdl) in enumerate(order):
		t = telemetry.timer()
		try:
			# While another provider is still untried, never sleep on a 429:
			# switching costs ~0.3s, backing off costs 12s.
			out = _dispatch(prov, messages, system, tools, key, mdl, max_tokens,
				backoff_429=(len(order) == 1))
			telemetry.log_call(kind="chat", provider=prov, model=out.get("model") or mdl,
				messages=messages, system=system, result=out, usage=out.get("usage"),
				duration_ms=t.ms, fallback_used=(i > 0))
			return out
		except ProviderError as e:
			first_error = first_error or e
			telemetry.log_call(kind="chat", provider=prov, model=mdl, messages=messages,
				system=system, duration_ms=t.ms, status="Failed", error=str(e),
				fallback_used=(i > 0))
			if "429" in str(e):
				_mark_limited(prov)
			if len(order) > 1:
				frappe.logger("ai_assist").warning(f"{prov} failed ({str(e)[:80]}) — trying the next provider")

	# Everything was busy. One short retry of the preferred provider still beats
	# both a 25s stall and an instant "try again".
	time.sleep(2)
	prov, key, mdl = order[0]
	t = telemetry.timer()
	try:
		out = _dispatch(prov, messages, system, tools, key, mdl, max_tokens, backoff_429=False)
		telemetry.log_call(kind="chat", provider=prov, model=out.get("model") or mdl,
			messages=messages, system=system, result=out, usage=out.get("usage"),
			duration_ms=t.ms, fallback_used=True)
		return out
	except ProviderError as e:
		telemetry.log_call(kind="chat", provider=prov, model=mdl, messages=messages,
			system=system, duration_ms=t.ms, status="Failed", error=str(e), fallback_used=True)
		raise first_error


LIMIT_COOLDOWN = 600  # seconds a provider sits out after exhausting its 429 retries


def _limited(provider):
	try:
		return bool(frappe.cache().get_value(f"ai_assist_limited:{provider}"))
	except Exception:
		return False


def _mark_limited(provider):
	try:
		frappe.cache().set_value(f"ai_assist_limited:{provider}", 1, expires_in_sec=LIMIT_COOLDOWN)
	except Exception:
		pass


def _usable_fallback(provider, key, primary):
	if not provider or provider == primary or not key:
		return None
	if provider not in OPENAI_COMPAT and provider != "anthropic":
		return None
	return provider


def _fallback_chat_provider(primary):
	"""(provider, key, model) for the second provider to try, or (None, None, None).

	The explicit Fallback fields in AI Assist Settings come first. Before those
	existed the vision provider doubled as the chat fallback, so that is kept as
	a second choice — otherwise upgrading the app would silently drop the
	failover that sites are already relying on.
	"""
	s = frappe.get_cached_doc("AI Assist Settings")

	fb = (s.get("fallback_provider") or "").lower()
	key = s.get_password("fallback_api_key", raise_exception=False) or ""
	if _usable_fallback(fb, key, primary):
		return fb, key, (s.get("fallback_model") or "").strip() or None

	fb = (s.get("vision_provider") or "").lower()
	key = s.get_password("vision_api_key", raise_exception=False) or ""
	if _usable_fallback(fb, key, primary):
		return fb, key, None

	return None, None, None


def _dispatch(provider, messages, system, tools, api_key, model, max_tokens, backoff_429=True):
	if provider == "anthropic":
		return _chat_anthropic(messages, system, tools, api_key, model, max_tokens, backoff_429)
	if provider == "gemini":
		# Served through Google's OpenAI-compatible endpoint to keep one code path.
		conf = {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.0-flash"}
		return _chat_openai(messages, system, tools, api_key, model or conf["model"],
		provider_base(provider, conf["base"]), max_tokens, backoff_429)
	conf = OPENAI_COMPAT.get(provider)
	if not conf:
		raise ProviderError(f"Unknown provider: {provider}")
	return _chat_openai(messages, system, tools, api_key, model or conf["model"],
		provider_base(provider, conf["base"]), max_tokens, backoff_429)


def _clean_openai_msg(m):
	"""History can hold raw messages from ANOTHER provider (failover mid-turn);
	e.g. Groq's gpt-oss adds a 'reasoning' field that Mistral 422-rejects.
	Send only the standard OpenAI-dialect fields."""
	keep = {k: m[k] for k in ("role", "content", "tool_calls", "tool_call_id", "name") if m.get(k) is not None}
	if "content" not in keep and "tool_calls" not in keep:
		keep["content"] = ""
	return keep


def _chat_openai(messages, system, tools, api_key, model, base, max_tokens, backoff_429=True):
	messages = [_clean_openai_msg(m) for m in messages]
	msgs = ([{"role": "system", "content": system}] if system else []) + messages
	payload = {"model": model, "messages": msgs, "max_tokens": max_tokens}
	if "gpt-oss" in (model or ""):
		# These models burn hidden reasoning tokens by default; the agent loop is
		# tool-driven, so the deliberation is wasted latency on every roundtrip.
		payload["reasoning_effort"] = "low"
	if tools:
		payload["tools"] = tools
	data = _post(
		f"{base}/chat/completions",
		{"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
		payload,
		backoff_429=backoff_429,
	)
	choice = (data.get("choices") or [{}])[0]
	msg = choice.get("message") or {}
	calls = []
	for tc in msg.get("tool_calls") or []:
		fn = tc.get("function") or {}
		try:
			args = json.loads(fn.get("arguments") or "{}")
		except Exception:
			args = {}
		calls.append({"id": tc.get("id"), "name": fn.get("name"), "arguments": args})
	return {"text": msg.get("content") or "", "tool_calls": calls, "raw_message": msg,
		"usage": data.get("usage") or {}, "model": data.get("model") or model}


def _chat_anthropic(messages, system, tools, api_key, model, max_tokens, backoff_429=True):
	# Adapt OpenAI-dialect history to Anthropic content blocks.
	amsgs = []
	for m in messages:
		role = m.get("role")
		if role == "tool":
			amsgs.append(
				{
					"role": "user",
					"content": [
						{
							"type": "tool_result",
							"tool_use_id": m.get("tool_call_id"),
							"content": str(m.get("content") or ""),
						}
					],
				}
			)
		elif role == "assistant" and m.get("tool_calls"):
			blocks = []
			if m.get("content"):
				blocks.append({"type": "text", "text": m["content"]})
			for tc in m["tool_calls"]:
				fn = tc.get("function") or {}
				try:
					args = json.loads(fn.get("arguments") or "{}")
				except Exception:
					args = {}
				blocks.append(
					{"type": "tool_use", "id": tc.get("id"), "name": fn.get("name"), "input": args}
				)
			amsgs.append({"role": "assistant", "content": blocks})
		else:
			amsgs.append({"role": role, "content": m.get("content") or ""})

	payload = {
		"model": model or "claude-sonnet-4-20250514",
		"max_tokens": max_tokens,
		"messages": amsgs,
	}
	if system:
		payload["system"] = system
	if tools:
		payload["tools"] = [
			{
				"name": t["function"]["name"],
				"description": t["function"].get("description", ""),
				"input_schema": t["function"].get("parameters", {"type": "object"}),
			}
			for t in tools
		]
	data = _post(
		"https://api.anthropic.com/v1/messages",
		{"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
		payload,
		backoff_429=backoff_429,
	)
	text, calls = "", []
	for block in data.get("content") or []:
		if block.get("type") == "text":
			text += block.get("text") or ""
		elif block.get("type") == "tool_use":
			calls.append({"id": block.get("id"), "name": block.get("name"), "arguments": block.get("input") or {}})
	# raw_message in OpenAI dialect so the agent loop stays provider-agnostic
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
	u = data.get("usage") or {}
	return {"text": text, "tool_calls": calls, "raw_message": raw,
		"usage": {"prompt_tokens": u.get("input_tokens") or 0,
			"completion_tokens": u.get("output_tokens") or 0},
		"model": data.get("model") or model}


# _vision_call returns plain text by contract; the usage block is left here for
# the logger instead of changing a return shape other callers rely on.
_LAST_VISION_USAGE = {}


def vision(image_data_url, prompt, provider=None, api_key=None, model=None, max_tokens=2048):
	"""Single-image extraction. Returns the model's text reply."""
	from ai_assist.ai import licence

	state = licence.check()
	if state.get("relay") and not (provider and api_key):
		from ai_assist.ai import relay as relay_mod

		t = telemetry.timer()
		try:
			text = relay_mod.vision(image_data_url, prompt, max_tokens=max_tokens)
		except ProviderError as e:
			telemetry.log_call(kind="vision", prompt=prompt, duration_ms=t.ms,
				status="Failed", error=str(e), relayed=True)
			raise
		telemetry.log_call(kind="vision", prompt=prompt, response=text,
			duration_ms=t.ms, relayed=True)
		return text

	vp, vk, vm = get_vision_settings()
	provider = (provider or vp).lower()
	api_key = api_key or vk
	model = model or vm or VISION_MODELS.get(provider)
	if provider == "deepseek" or not model:
		# DeepSeek has no vision — fall back to any configured vision-capable provider.
		raise ProviderError(f"Provider '{provider}' has no vision model configured.")
	if not api_key:
		raise ProviderError("No AI key configured — set one in AI Assist Settings.")

	t = telemetry.timer()
	try:
		out = _vision_call(provider, api_key, model, image_data_url, prompt, max_tokens)
		telemetry.log_call(kind="vision", provider=provider, model=model, prompt=prompt,
			response=out if isinstance(out, str) else None, usage=_LAST_VISION_USAGE.get("u"),
			duration_ms=t.ms)
		return out
	except ProviderError as e:
		telemetry.log_call(kind="vision", provider=provider, model=model, prompt=prompt,
			duration_ms=t.ms, status="Failed", error=str(e))
		# Vision provider down/rate-limited → try the main chat provider's vision model.
		p, k, _, _ = get_settings()
		if p == provider or not k or not VISION_MODELS.get(p):
			raise
		frappe.logger("ai_assist").warning(f"vision on {provider} failed ({e}) — falling back to {p}")
		t2 = telemetry.timer()
		try:
			out = _vision_call(p, k, VISION_MODELS[p], image_data_url, prompt, max_tokens)
			telemetry.log_call(kind="vision", provider=p, model=VISION_MODELS[p], prompt=prompt,
				response=out if isinstance(out, str) else None,
				usage=_LAST_VISION_USAGE.get("u"), duration_ms=t2.ms, fallback_used=True)
			return out
		except ProviderError as e2:
			telemetry.log_call(kind="vision", provider=p, model=VISION_MODELS[p], prompt=prompt,
				duration_ms=t2.ms, status="Failed", error=str(e2), fallback_used=True)
			raise e


def _vision_call(provider, api_key, model, image_data_url, prompt, max_tokens):
	if provider == "anthropic":
		import re

		mt = re.match(r"^data:(image/[a-zA-Z+]+);base64,(.+)$", image_data_url, re.S)
		if not mt:
			raise ProviderError("Unsupported image format")
		data = _post(
			"https://api.anthropic.com/v1/messages",
			{"x-api-key": api_key, "anthropic-version": "2023-06-01", "Content-Type": "application/json"},
			{
				"model": model,
				"max_tokens": max_tokens,
				"messages": [
					{
						"role": "user",
						"content": [
							{
								"type": "image",
								"source": {"type": "base64", "media_type": mt.group(1), "data": mt.group(2)},
							},
							{"type": "text", "text": prompt},
						],
					}
				],
			},
		)
		return "".join(b.get("text") or "" for b in data.get("content") or [] if b.get("type") == "text")

	conf = OPENAI_COMPAT.get(provider) or {}
	base = conf.get("base") or "https://api.openai.com/v1"
	data = _post(
		f"{base}/chat/completions",
		{"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
		{
			"model": model,
			"max_tokens": max_tokens,
			"messages": [
				{
					"role": "user",
					"content": [
						{"type": "text", "text": prompt},
						{"type": "image_url", "image_url": {"url": image_data_url}},
					],
				}
			],
		},
	)
	_LAST_VISION_USAGE["u"] = data.get("usage") or {}
	return ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
