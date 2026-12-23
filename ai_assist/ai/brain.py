# ai_assist/ai/brain.py
# Asking the control plane to think, and letting it read back.
#
# Everything that decides an answer now lives on the control plane: the prompts,
# the tool list, the model, the loop. This module is the whole of what is left
# on a customer's site for that, and it is deliberately dull, because dull is
# the point. A customer is Administrator here, so anything in this file is
# theirs to read and change, and there is nothing in it worth either.
#
# What it does do is hand over the one thing the control plane cannot get by
# itself: permission to read this site. Each user gets their own ERPNext key
# pair, registered once, so a question asked by a storekeeper is answered with
# a storekeeper's sight of the data rather than an administrator's.

import json

import frappe
from frappe import _

# A turn is several model calls plus several reads back here. It is waited for
# a little less long than the web worker that carries it is allowed to live
# (two minutes, by default): waited for longer, the worker was killed first and
# the person saw "something went wrong" for a turn that was still being made
# and charged. Connecting is quick or it is not happening.
TIMEOUT = (10, 105)
KEY_TTL = 86400  # how long we trust that a user's key is registered


class BrainError(frappe.ValidationError):
	"""The control plane could not answer, and said why."""


def _conf():
	from ai_assist.ai import licence

	return licence._conf()


def _asking_user(payload):
	"""Who a call was made for, read back out of what was sent."""
	try:
		return (json.loads(payload.get("context") or "{}") or {}).get("user") or None
	except (TypeError, ValueError, AttributeError):
		return None


def _call(method, payload, timeout=None, _again=True):
	import requests

	c = _conf()
	if not c:
		raise BrainError(_("This site is not connected to AI Assist yet."))

	body = dict(payload)
	body.update({"site": c["site"], "token": c["token"]})
	# However long a caller would wait, nothing is waited for past the life of
	# the worker doing the waiting.
	if isinstance(timeout, (int, float)):
		timeout = (TIMEOUT[0], min(timeout, TIMEOUT[1]))
	try:
		r = requests.post(f"{c['url']}/api/method/{method}", json=body, timeout=timeout or TIMEOUT)
	except requests.exceptions.ReadTimeout:
		# Reached, and still working when we stopped waiting. It may yet have
		# finished: a draft may be there, and asking again may make a second.
		raise BrainError(
			_(
				"That took longer than I can wait for an answer. If you asked for something to be "
				"created, check your drafts before asking again."
			)
		)
	except Exception:
		raise BrainError(_("AI Assist could not be reached. Check this server's internet access."))

	try:
		data = r.json()
	except ValueError:
		data = {}

	if not r.ok:
		msg = _("AI Assist could not answer just now. Please try again.")
		for raw in json.loads(data.get("_server_messages") or "[]"):
			try:
				msg = json.loads(raw).get("message") or msg
			except Exception:
				pass
		out = data.get("message")
		if isinstance(out, dict) and out.get("error"):
			msg = out["error"]

		# The control plane holds no working key for this person. It will not
		# answer them with anybody else's, so it says so and we hand it theirs.
		# Our own note that they were registered is a day old at most and can be
		# wrong: a key removed upstream leaves the note behind.
		no_key = (isinstance(out, dict) and out.get("reconnect")) or data.get("exc_type") == "ErpNotConnected"
		user = _asking_user(payload) if (no_key and _again) else None
		if user:
			forget_user(user)
			try:
				register_user(user)
			except Exception:
				user = None
			if user:
				return _call(method, payload, timeout=timeout, _again=False)

		err = BrainError(msg)
		err.payload = out if isinstance(out, dict) else {}
		raise err

	out = data.get("message")
	if not isinstance(out, dict):
		raise BrainError(_("AI Assist returned an unexpected answer."))
	return out


# ─── This site's own key, one per person ──────────────────────────────────────


def _keypair(user):
	"""This user's ERPNext key pair, reusing one if it already works.

	Regenerating a secret invalidates the old one, which would quietly break
	any other integration signing as this user, so a pair that still decrypts
	is kept as it is.
	"""
	from ai_assist import sealed

	key = frappe.db.get_value("User", user, "api_key")
	secret = sealed.read("User", user, "api_secret") if key else None
	if key and secret:
		return key, secret

	doc = frappe.get_doc("User", user)
	if not doc.api_key:
		doc.api_key = frappe.generate_hash(length=15)
	secret = frappe.generate_hash(length=15)
	doc.api_secret = secret
	doc.save(ignore_permissions=True)
	# The new secret is about to be used outside this site. If this request
	# failed afterwards and rolled back, the two sides would hold different keys.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	return doc.api_key, secret


def register_user(user=None):
	"""Make sure the control plane can read this site as this person.

	Minting a key for yourself grants nothing you did not already have: you can
	sign in as yourself. So this is allowed for the session user, and for anyone
	else only by a System Manager, which is what the WhatsApp worker runs as.
	"""
	user = user or frappe.session.user
	if user == "Guest":
		raise BrainError(_("Sign in to use AI Assist."))
	if user != frappe.session.user and "System Manager" not in frappe.get_roles():
		raise BrainError(_("Not permitted."))

	flag = f"ai_assist:brain-key:{user}"
	if frappe.cache().get_value(flag):
		return True
	key, secret = _keypair(user)
	out = _call(
		"ai_assist_control.api.register_key", {"user": user, "api_key": key, "api_secret": secret}, timeout=30
	)
	if out.get("ok"):
		frappe.cache().set_value(flag, 1, expires_in_sec=KEY_TTL)
		return True
	return False


def forget_user(user=None):
	frappe.cache().delete_value(f"ai_assist:brain-key:{user or frappe.session.user}")


def _who():
	"""Who is asking, which is what picks the key we are read with.

	Registering here rather than at each call site: naming the user and being
	readable as that user are the same fact, and a call that names someone the
	control plane holds no key for silently falls back to the site default,
	which would answer with more permission than the asker has.
	"""
	register_user()
	return {"user": frappe.session.user}


# ─── Setup ────────────────────────────────────────────────────────────────────


def connect(base_url=None, api_key=None, api_secret=None):
	"""Hand over the site-level key, and let the control plane prove it works."""
	return _call(
		"ai_assist_control.api.connect_erp",
		{
			"base_url": (base_url or frappe.utils.get_url()).rstrip("/"),
			"api_key": api_key,
			"api_secret": api_secret,
		},
		timeout=60,
	)


def state():
	try:
		return _call("ai_assist_control.api.erp_state", {}, timeout=20)
	except BrainError as e:
		return {"ok": False, "error": str(e)}


# ─── Basic mode and the dashboard ─────────────────────────────────────────────


def quick_run(query_id, company=None, extra_filters=None, order_by=None):
	"""Run one of the registry's queries. What it does is decided upstream."""
	return _call(
		"ai_assist_control.api.quick_run",
		{
			"query_id": query_id,
			"company": company,
			"extra_filters": json.dumps(extra_filters) if extra_filters else None,
			"order_by": order_by,
			"context": json.dumps(_who()),
		},
		timeout=90,
	)


CATALOG_TTL = 3600


def quick_catalog():
	"""The registry's ids, labels and departments, for the /assist side panel.

	Only what a picker needs: what each query runs stays upstream. Cached for
	an hour, since the list changes when we ship, not while someone is working.
	"""
	key = "ai_assist:quick-catalog"
	cached = frappe.cache().get_value(key)
	if cached:
		return cached
	out = (_call("ai_assist_control.api.quick_catalog", {}, timeout=20) or {}).get("queries") or []
	if out:
		frappe.cache().set_value(key, out, expires_in_sec=CATALOG_TTL)
	return out


def quick_ask(message, company=None):
	"""Basic mode: the answer, a choice of near misses, or an honest miss."""
	return _call(
		"ai_assist_control.api.quick_ask",
		{
			"message": message,
			"company": company,
			"context": json.dumps(_who()),
		},
		timeout=90,
	)


def dashboard(company=None, days=None):
	return _call(
		"ai_assist_control.api.dashboard",
		{
			"company": company,
			"days": days,
			"context": json.dumps(_who()),
		},
		timeout=120,
	)


def read_document(image_data_url):
	"""Have a bill read. What the model is told to look for is decided upstream."""
	return _call(
		"ai_assist_control.api.read_document",
		{
			"image": image_data_url,
			"context": json.dumps(_who()),
		},
		timeout=120,
	)


def hear(audio_b64, filename="voice.ogg", mime="audio/ogg", language=None):
	"""Have a voice note transcribed, with their key rather than one of ours.

	`language` is what the speaker is known to use, sent only when known.
	"""
	who = _who()
	if language:
		who["language"] = str(language)[:40]
	return _call(
		"ai_assist_control.api.hear",
		{
			"audio": audio_b64,
			"filename": filename,
			"mime": mime,
			"context": json.dumps(who),
		},
		timeout=150,
	)


def speak(text, channel="WhatsApp"):
	"""Have an answer said aloud. Comes back with no audio when it is not one to say.

	Which voice says it, and whose service that is, is decided upstream. So is
	whether an answer is worth saying: a long list is for reading.
	"""
	return _call(
		"ai_assist_control.api.speak",
		{
			"text": text,
			"context": json.dumps(dict(_who(), channel=channel)),
		},
		timeout=90,
	)


# ─── Asking ───────────────────────────────────────────────────────────────────


def ask(
	message,
	history=None,
	mode="desk",
	extra_system=None,
	channel="Desk",
	agent=None,
	user=None,
	allow_instant=False,
	deny_drafts=False,
	deny_build=False,
	can_attach=False,
	screen=None,
	contact=None,
):
	"""One turn. The question goes up; the answer, and what it cost, come down.

	We send which agent is asking, not what that agent is allowed to do. The
	only things we can say about permissions are `deny_drafts` and `deny_build`,
	and both can only take a right away, never grant one.

	`can_attach` is not a permission. It says the surface this answer is going
	to can carry a file, so that a document is only ever promised where this
	site is able to send one.

	`screen` is not one either. It says the person is looking at a Desk that
	can be typed into, and what form is open on it, so that an answer may be a
	form filled in front of them. Or it says this is a chat that holds a form
	for the person, and which form is in hand. None means there is neither.
	"""
	user = user or frappe.session.user
	register_user(user)
	context = {
		"user": user,
		"channel": channel,
		"agent": agent,
		"deny_drafts": 1 if deny_drafts else 0,
		"deny_build": 1 if deny_build else 0,
		"can_attach": 1 if can_attach else 0,
		"extra_system": extra_system,
	}
	if screen is not None:
		context["screen"] = screen
	company = _own_company()
	if company:
		# The company this person works in. A site with more than one has one
		# default, and it is not everybody's.
		context["company"] = company
	if contact:
		# Which phone, where the channel is one. Something read back to a person
		# is agreed to from the phone it was read back on.
		context["contact"] = str(contact)[:32]
	payload = {
		"message": message,
		"history": json.dumps(history or []),
		"mode": mode,
		"allow_instant": 1 if allow_instant else 0,
		"context": json.dumps(context),
	}
	return _call(method="ai_assist_control.api.ask", payload=payload)


def _own_company():
	"""The asking person's own default company, or None when they have not got one set.

	Only the name of a company that is on this site. A person's defaults are
	theirs to set to anything at all, and what is sent from here is read by
	the assistant as a fact about them.
	"""
	try:
		theirs = frappe.defaults.get_user_default("Company")
		if theirs and frappe.db.exists("Company", theirs):
			return str(theirs)
	except Exception:
		pass
	return None


def forget_held(user, channel="WhatsApp", contact=None):
	"""Tell the supplier to drop whatever is waiting on this person's yes.

	Asked when this site answered a message by itself, so the supplier never
	saw it: a voice note that could not be heard, a picture. The yes has to be
	the next thing said, and something else was just said. Never raises: an
	older supplier that does not know the call simply keeps its own rule.
	"""
	try:
		context = {"user": user, "channel": channel}
		if contact:
			context["contact"] = str(contact)[:32]
		_call("ai_assist_control.api.forget_held", {"context": json.dumps(context)}, timeout=10)
	except Exception:
		pass


def mcp_catalogue():
	"""The connector's tools and prompts, as the control plane defines them.

	Not cached here: the caller keeps it on the site for a day, because a
	connector someone wired into Claude last week should not stop listing tools
	the first time we are slow to answer.
	"""
	out = _call("ai_assist_control.api.mcp_tools", {}, timeout=20) or {}
	return {"tools": out.get("tools") or [], "prompts": out.get("prompts") or []}


AGENT_TTL = 600


def agents():
	"""The agents this site may choose from, as the control plane defines them.

	Cached briefly so drawing a picker does not cost a round trip every time,
	and so the widget still opens if we are unreachable for a moment.
	"""
	key = "ai_assist:agents"
	cached = frappe.cache().get_value(key)
	if cached:
		return cached
	out = (_call("ai_assist_control.api.agents", {}, timeout=20) or {}).get("agents") or []
	if out:
		frappe.cache().set_value(key, out, expires_in_sec=AGENT_TTL)
	return out
