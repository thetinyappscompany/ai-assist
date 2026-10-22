# ai_assist/ai/relay.py
# Asking our licence server to answer, instead of calling a model ourselves.
#
# When the licence server says `relay`, this site stops holding a provider key
# and stops knowing which model replies. The conversation goes up, the answer
# comes down, and the reply deliberately carries no provider, no model and no
# upstream cost, because this site's operator is its Administrator and anything
# that arrives here is something they can read.
#
# The return shape matches providers.chat() exactly, so the agent loop, the
# Desk panel and WhatsApp need no idea which way the call went.

import json

import frappe
from frappe import _

TIMEOUT = 180  # a tool-using turn through two hops; the provider cap is 120


def _conf():
	from ai_assist.ai import licence

	return licence._conf()


def _call(method, payload):
	import requests

	c = _conf()
	if not c:
		from ai_assist.ai.providers import ProviderError

		raise ProviderError("This site is not connected to AI Assist.")

	body = dict(payload)
	body.update({"site": c["site"], "token": c["token"]})

	try:
		r = requests.post(f"{c['url']}/api/method/{method}", json=body, timeout=TIMEOUT)
	except Exception:
		from ai_assist.ai.providers import ProviderNetworkError

		raise ProviderNetworkError("AI Assist could not be reached.")

	try:
		data = r.json()
	except ValueError:
		data = {}

	if not r.ok:
		from ai_assist.ai.providers import ProviderError

		# The licence server writes one readable sentence for a person; the
		# rest of its response is ours and stays out of the user's way.
		msg = _("AI Assist could not answer just now. Please try again.")
		for raw in json.loads(data.get("_server_messages") or "[]"):
			try:
				msg = json.loads(raw).get("message") or msg
			except Exception:
				pass
		raise ProviderError(msg)

	out = data.get("message") or {}
	if not isinstance(out, dict) or "text" not in out:
		from ai_assist.ai.providers import ProviderError

		raise ProviderError(_("AI Assist returned an unexpected answer."))
	return out


def _context():
	"""Who asked and through what, so the record on our side is not anonymous."""
	from ai_assist.ai import telemetry

	ctx = telemetry.get_context()
	return {
		"user": ctx.get("user") or frappe.session.user,
		"channel": ctx.get("channel") or "Desk",
		"agent": ctx.get("agent"),
		"correlation_id": ctx.get("correlation_id"),
	}


def chat(messages, system=None, tools=None, max_tokens=4096):
	"""One completion turn, answered upstream."""
	return _call("erpera_admin.api.chat", {
		"messages": json.dumps(messages),
		"system": system,
		"tools": json.dumps(tools) if tools else None,
		"max_tokens": max_tokens,
		"context": json.dumps(_context()),
	})


def vision(image_data_url, prompt, max_tokens=2048):
	"""One image, answered upstream. Returns the text, like providers.vision."""
	out = _call("erpera_admin.api.see", {
		"image": image_data_url,
		"prompt": prompt,
		"max_tokens": max_tokens,
		"context": json.dumps(_context()),
	})
	return out.get("text") or ""
