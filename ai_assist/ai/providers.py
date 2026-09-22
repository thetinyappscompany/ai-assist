# ai_assist/ai/providers.py
# Multi-provider LLM client. One entrypoint (chat) speaking the OpenAI messages/tools
# dialect; Anthropic is adapted to it. Provider + key come from AI Assist Settings
# (site-wide platform key) unless the caller passes overrides.

import json

import frappe
import requests

OPENAI_COMPAT = {
	"openai": {"base": "https://api.openai.com/v1", "model": "gpt-4o"},
	"groq": {"base": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-120b"},
	"deepseek": {"base": "https://api.deepseek.com", "model": "deepseek-chat"},
	"mistral": {"base": "https://api.mistral.ai/v1", "model": "mistral-small-latest"},
	"qwen": {
		"base": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
		"model": "qwen-plus",
	},
}

VISION_MODELS = {
	"openai": "gpt-4o",
	"groq": "qwen/qwen3.8-27b",  # llama-4-scout was retired; qwen3.8 takes images
	"mistral": "pixtral-12b-2409",
	"anthropic": "claude-sonnet-4-20250514",
}

TIMEOUT = 120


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


def _post(url, headers, payload):
	import time

	last = None
	net_fails = 0
	for attempt in range(3):
		try:
			r = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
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
			# Brief backoff only — the web worker has a 120s budget for the WHOLE
			# turn, and chat()/vision() have a fallback provider to fail over to.
			last = f"HTTP 429: {r.text[:200]}"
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
	explicit = bool(provider and api_key)
	if not explicit:
		p, k, m, _ = get_settings()
		provider = provider or p
		api_key = api_key or k
		model = model or m
	if not api_key:
		raise ProviderError("No AI key configured — set one in AI Assist Settings.")

	provider = provider.lower()
	fb, fb_key = (None, None) if explicit else _fallback_chat_provider(provider)
	if fb and _limited(provider):
		# Primary recently exhausted its 429 retries — skip straight to the
		# fallback for LIMIT_COOLDOWN instead of paying ~12s of backoff per turn.
		try:
			return _dispatch(fb, messages, system, tools, fb_key, None, max_tokens)
		except ProviderError:
			pass  # fallback down too — give the primary its chance after all
	try:
		return _dispatch(provider, messages, system, tools, api_key, model, max_tokens)
	except ProviderError as e:
		# Primary failed (VPN DNS blip, rate limit, outage). If a second provider
		# is configured under Vision, retry the same turn there once.
		if "429" in str(e):
			_mark_limited(provider)
		if not fb:
			raise
		frappe.logger("ai_assist").warning(f"{provider} failed ({e}) — falling back to {fb}")
		try:
			return _dispatch(fb, messages, system, tools, fb_key, None, max_tokens)
		except ProviderError:
			raise e  # the primary's error is the one worth showing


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


def _fallback_chat_provider(primary):
	"""The vision provider doubles as the chat fallback when it's a different,
	chat-capable provider with its own key (e.g. chat=groq, vision=mistral)."""
	s = frappe.get_cached_doc("AI Assist Settings")
	fb = (s.get("vision_provider") or "").lower()
	if not fb or fb == primary or (fb not in OPENAI_COMPAT and fb != "anthropic"):
		return None, None
	key = s.get_password("vision_api_key", raise_exception=False) or ""
	return (fb, key) if key else (None, None)


def _dispatch(provider, messages, system, tools, api_key, model, max_tokens):
	if provider == "anthropic":
		return _chat_anthropic(messages, system, tools, api_key, model, max_tokens)
	if provider == "gemini":
		# Served through Google's OpenAI-compatible endpoint to keep one code path.
		conf = {"base": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "gemini-2.0-flash"}
		return _chat_openai(messages, system, tools, api_key, model or conf["model"], conf["base"], max_tokens)
	conf = OPENAI_COMPAT.get(provider)
	if not conf:
		raise ProviderError(f"Unknown provider: {provider}")
	return _chat_openai(messages, system, tools, api_key, model or conf["model"], conf["base"], max_tokens)


def _clean_openai_msg(m):
	"""History can hold raw messages from ANOTHER provider (failover mid-turn);
	e.g. Groq's gpt-oss adds a 'reasoning' field that Mistral 422-rejects.
	Send only the standard OpenAI-dialect fields."""
	keep = {k: m[k] for k in ("role", "content", "tool_calls", "tool_call_id", "name") if m.get(k) is not None}
	if "content" not in keep and "tool_calls" not in keep:
		keep["content"] = ""
	return keep


def _chat_openai(messages, system, tools, api_key, model, base, max_tokens):
	messages = [_clean_openai_msg(m) for m in messages]
	msgs = ([{"role": "system", "content": system}] if system else []) + messages
	payload = {"model": model, "messages": msgs, "max_tokens": max_tokens}
	if tools:
		payload["tools"] = tools
	data = _post(
		f"{base}/chat/completions",
		{"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
		payload,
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
	return {"text": msg.get("content") or "", "tool_calls": calls, "raw_message": msg}


def _chat_anthropic(messages, system, tools, api_key, model, max_tokens):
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
	return {"text": text, "tool_calls": calls, "raw_message": raw}


def vision(image_data_url, prompt, provider=None, api_key=None, model=None, max_tokens=2048):
	"""Single-image extraction. Returns the model's text reply."""
	vp, vk, vm = get_vision_settings()
	provider = (provider or vp).lower()
	api_key = api_key or vk
	model = model or vm or VISION_MODELS.get(provider)
	if provider == "deepseek" or not model:
		# DeepSeek has no vision — fall back to any configured vision-capable provider.
		raise ProviderError(f"Provider '{provider}' has no vision model configured.")
	if not api_key:
		raise ProviderError("No AI key configured — set one in AI Assist Settings.")

	try:
		return _vision_call(provider, api_key, model, image_data_url, prompt, max_tokens)
	except ProviderError as e:
		# Vision provider down/rate-limited → try the main chat provider's vision model.
		p, k, _, _ = get_settings()
		if p == provider or not k or not VISION_MODELS.get(p):
			raise
		frappe.logger("ai_assist").warning(f"vision on {provider} failed ({e}) — falling back to {p}")
		try:
			return _vision_call(p, k, VISION_MODELS[p], image_data_url, prompt, max_tokens)
		except ProviderError:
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
	return ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
