# ai_assist/whatsapp/api.py
# Two separate trust boundaries live in this file, and they must not be confused:
#
#   * CLIENT endpoints (send, status) are called by tenant ERPNext sites over the
#     public internet. They are guest endpoints authenticated ONLY by an instance's
#     api_key + api_secret. The key decides which instance you are; a client can
#     never name another tenant's instance.
#   * NODE endpoints (incoming, session_event) are called by whatever holds the
#     live WhatsApp sessions. On a customer's site that is the supplier, which
#     signs each call with this site's own token. The node itself is not part of
#     this app and a customer never runs one.

import hashlib
import hmac
import json
import re
import time

import frappe
import requests
from frappe import _
from frappe.utils import add_to_date, cint, now_datetime

from ai_assist import sealed
from ai_assist.acting import acting_as

DEFAULT_NODE_URL = "http://127.0.0.1:8088"
# The shared number told us its minute is full: how many times a reply written
# in the background asks in all, and the longest it waits between.
BUSY_TRIES = 3
BUSY_WAIT_SECONDS = 45
NODE_TIMEOUT = 30
# A document sent as a PDF. One answer carries a few and no more, and one that
# prints to more than this is not something to push to a phone.
MAX_ATTACHMENTS = 3
MAX_DOCUMENT_BYTES = 5 * 1024 * 1024


# ── helpers ──────────────────────────────────────────────────────────────────
def _node_url():
	return (frappe.conf.get("wa_gateway_node_url") or DEFAULT_NODE_URL).rstrip("/")


def _node_secret():
	return frappe.conf.get("wa_gateway_node_secret") or ""


def _headers():
	h = frappe.request.headers if frappe.request else {}
	return {k.lower(): v for k, v in dict(h).items()}


def _client_instance():
	"""Resolve + authenticate the calling tenant from its API credentials.

	Returns the instance doc. Raises AuthenticationError on any mismatch — the
	same error for unknown key and wrong secret, so the endpoint can't be used
	to enumerate which instances exist.
	"""
	h = _headers()
	key = h.get("x-wa-key") or frappe.form_dict.pop("api_key", None)
	secret = h.get("x-wa-secret") or frappe.form_dict.pop("api_secret", None)
	if not key or not secret:
		frappe.throw(_("Missing API credentials."), frappe.AuthenticationError)

	name = frappe.db.get_value("AI Assist WhatsApp Instance", {"api_key": key}, "name")
	if not name:
		frappe.throw(_("Invalid API credentials."), frappe.AuthenticationError)
	doc = frappe.get_doc("AI Assist WhatsApp Instance", name)
	expected = sealed.read(doc.doctype, doc.name, "api_secret") or ""
	if not hmac.compare_digest(str(secret), str(expected)):
		frappe.throw(_("Invalid API credentials."), frappe.AuthenticationError)
	if not doc.enabled:
		frappe.throw(_("This instance is disabled."), frappe.PermissionError)
	if cint(doc.get("shared")):
		# The shared number answers the people who write to it and does nothing
		# else. It is not a number of ours to send from, so it has no key that
		# sends: the same answer as a key that does not exist.
		frappe.throw(_("Invalid API credentials."), frappe.AuthenticationError)
	return doc


def _require_node():
	"""Authenticate whoever is delivering a gateway event.

	A site that owns its node is called by that node and checks the shared
	secret. Every other site is called by the supplier, which signs with the
	token this site already uses to talk to it, so there is no second secret
	for anyone to configure or leak.
	"""
	if not _direct():
		return _require_control()

	secret = _node_secret()
	if not secret:
		# Fail closed: an unset secret must not mean "let anyone post messages".
		frappe.throw(_("Gateway node secret is not configured."), frappe.AuthenticationError)
	got = _headers().get("x-node-secret") or ""
	if not hmac.compare_digest(str(got), str(secret)):
		frappe.throw(_("Invalid node credentials."), frappe.AuthenticationError)


def _require_control():
	"""Verify the supplier signed this call with our own site token."""
	from ai_assist.ai import licence

	token = (licence._conf() or {}).get("token")
	if not token:
		frappe.throw(_("This site is not connected to AI Assist yet."), frappe.AuthenticationError)
	raw = frappe.request.get_data() if frappe.request else b""
	expected = hmac.new(str(token).encode(), raw, hashlib.sha256).hexdigest()
	got = _headers().get("x-control-signature") or ""
	if not hmac.compare_digest(str(got), expected):
		frappe.local.response["http_status_code"] = 401
		frappe.throw(_("Invalid signature."), frappe.AuthenticationError)


def _rate_limit(instance):
	"""Per-instance outbound cap — the single best protection against getting a
	client's number banned for looking like a bulk sender."""
	limit = int(instance.rate_limit_per_minute or 0)
	if limit <= 0:
		return
	key = f"wa_rate:{instance.name}:{now_datetime().strftime('%Y%m%d%H%M')}"
	cache = frappe.cache()
	used = int(cache.get_value(key) or 0)
	if used >= limit:
		frappe.throw(
			_("Rate limit reached ({0}/min) for this instance.").format(limit),
			frappe.ValidationError,
		)
	cache.set_value(key, used + 1, expires_in_sec=120)


def _direct():
	"""True when this site owns a node and talks to it itself.

	Set only where we run the gateway ourselves: our own operator site, or a
	dev bench with the binary on localhost. A customer site has none of this,
	and must not: the node has one shared secret and no notion of tenants, so
	anything holding it can read, send and log out every other customer's
	session. Customer sites ask the supplier instead, and are never told an
	address at all.
	"""
	return bool(frappe.conf.get("wa_gateway_node_url"))


class SharedNumberBusy(frappe.ValidationError):
	"""The number has no room for another message just now.

	Named for the shared number, where it happens most: that one sends a few
	messages a minute for every company together. A number of a site's own
	can say the same when several replies are waiting to leave it.
	"""


# What a reply says of itself while it waits for the number to have room.
WAITING = "Waiting to be sent: the number was busy."
# How long it goes on being tried, and how many are tried in one go.
RESEND_FOR_SECONDS = 30 * 60
RESEND_AT_ONCE = 20


def _node(action, instance=None, payload=None, method="POST", wait=True):
	"""One gateway action, by whichever route this site has.

	The supplier scopes the call to this site before it reaches the node, so
	naming an instance here can only ever name one of our own.

	`wait` is whether a busy number is waited for. The job that sends what is
	already waiting does not wait again: it comes back in two minutes.
	"""
	from ai_assist.ai import brain
	from ai_assist.whatsapp import shared

	if _direct():
		path = "/health" if action == "health" else f"/session/{instance}/{action}"
		is_shared = False

		def ask():
			return _call_node(path, payload, method)
	else:
		# `waits` says this app knows a busy answer for a number of its own:
		# nothing was sent, send it again shortly. Without it the supplier
		# answers that with a refusal, as it must for an app that does not.
		asked = {"action": action, "instance": instance, "payload": payload or {}, "waits": 1}
		is_shared = bool(shared.is_shared(instance))
		if is_shared:
			# Not a session of ours. The supplier decides what the shared number
			# may do for this site, and to whom.
			asked["shared"] = 1

		def ask():
			return brain._call("ai_assist_control.whatsapp.wa_node", asked)

	try:
		out = ask()
		tried = 1
		while isinstance(out, dict) and out.get("busy"):
			# A number sends a message every few seconds and no faster, and the
			# shared one does that for every company together. There is no room
			# for this one yet and nothing was sent. A reply being written in
			# the background waits its turn. Somebody at a screen is told.
			if frappe.request or not wait or tried >= BUSY_TRIES:
				frappe.throw(
					_("The shared number is busy. Please try again in a minute.")
					if is_shared
					else _("This WhatsApp number is busy. Please try again in a minute."),
					SharedNumberBusy,
				)
			time.sleep(max(2, min(cint(out.get("retry_in")), BUSY_WAIT_SECONDS)))
			out = ask()
			tried += 1
		return out
	except brain.BrainError as e:
		# The supplier already phrased this for the person reading it.
		frappe.throw(str(e))


def _call_node(path, payload=None, method="POST"):
	url = f"{_node_url()}{path}"
	headers = {"X-Node-Secret": _node_secret(), "Content-Type": "application/json"}
	try:
		if method == "GET":
			r = requests.get(url, headers=headers, timeout=NODE_TIMEOUT)
		else:
			r = requests.post(url, headers=headers, json=payload or {}, timeout=NODE_TIMEOUT)
	except requests.RequestException as e:
		frappe.log_error(title="wa_gateway node unreachable", message=str(e))
		frappe.throw(_("WhatsApp gateway service is not reachable."))
	if r.status_code == 429:
		# The node may say the number has messages ahead of this one, and that
		# it sent nothing. That is a wait and not a fault.
		try:
			said = r.json()
		except ValueError:
			said = None
		if isinstance(said, dict) and said.get("busy"):
			return {"busy": 1, "retry_in": min(max(1, cint(said.get("retry_in"))), 120)}
	if r.status_code >= 400:
		frappe.throw(_("Gateway error: {0}").format(r.text[:300]))
	try:
		return r.json()
	except ValueError:
		return {}


# ── client-facing API (tenant ERPNext sites) ─────────────────────────────────
# Open to guests on purpose: _client_instance() checks the instance's own credentials.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: guest-whitelisted-method
def send(
	to: str | int | None = None,
	text: str | None = None,
	message_type: str | None = "text",
	media_url: str | None = None,
	file_name: str | None = None,
):
	"""Send a WhatsApp message from the caller's own instance."""
	instance = _client_instance()
	if not to:
		frappe.throw(_("'to' is required."))
	if message_type == "text" and not text:
		frappe.throw(_("'text' is required for a text message."))
	_rate_limit(instance)

	msg = frappe.get_doc(
		{
			"doctype": "AI Assist WhatsApp Message",
			"instance": instance.name,
			"direction": "Outgoing",
			"status": "Queued",
			"to_number": str(to),
			"message_type": message_type,
			"body": text,
			"media_url": media_url,
			"file_name": file_name,
		}
	).insert(ignore_permissions=True)
	# The gateway reports delivery back in a request of its own, which has to
	# find this row, and a send that fails below still leaves its record behind.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit

	try:
		res = _node(
			"send",
			instance.name,
			{
				"to": str(to),
				"type": message_type,
				"text": text,
				"media_url": media_url,
				"file_name": file_name,
			},
		)
	except Exception as e:
		msg.db_set({"status": "Failed", "error": str(e)[:500]})
		# The error below rolls the request back; the failure itself is kept.
		frappe.db.commit()
		raise

	msg.db_set({"status": "Sent", "wa_message_id": res.get("id")})
	return {"ok": True, "message": msg.name, "wa_message_id": res.get("id")}


# Open to guests on purpose: _client_instance() checks the instance's own credentials.
@frappe.whitelist(allow_guest=True, methods=["GET", "POST"])  # nosemgrep: guest-whitelisted-method
def status():
	"""Connection state of the caller's own instance."""
	instance = _client_instance()
	return {
		"instance": instance.name,
		"status": instance.status,
		"phone_number": instance.phone_number,
		"last_seen": str(instance.last_seen or ""),
	}


# ── node-facing API (whatever holds the sessions) ────────────────────────────
MESSAGE_TYPES = ("text", "image", "document", "audio", "video", "other")
# What a plain text column holds.
SHORT = 140


def _short(value):
	"""One line of text no longer than its column, or None."""
	if value is None:
		return None
	return " ".join(str(value).split())[:SHORT] or None


def _kind_of(value):
	kind = str(value or "text").strip().lower()
	return kind if kind in MESSAGE_TYPES else "other"


def _seconds(value):
	try:
		return max(0, min(int(float(value or 0)), 24 * 3600))
	except (TypeError, ValueError):
		return 0


def _resolve_inbox(instance, phone, push_name=None, is_group=False, subject=None):
	"""Find or create the contact and the chat an inbound message belongs to.

	An inbox is modelled as contact -> chat -> messages, and that shape is
	what makes assignment, resolution and reporting possible at all; a flat
	message log cannot express "who is this" or "is this handled".
	"""
	digits = "".join(c for c in str(phone or "") if c.isdigit())[:SHORT]
	if not digits:
		return None, None
	subject = _short(subject)

	contact = frappe.db.get_value("AI Assist WhatsApp Contact", {"phone": digits}, "name")
	if not contact:
		contact = (
			frappe.get_doc(
				{
					"doctype": "AI Assist WhatsApp Contact",
					"phone": digits,
					"push_name": _short(push_name),
					"full_name": _short(push_name),
					"instance": instance,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	elif push_name and not frappe.db.get_value("AI Assist WhatsApp Contact", contact, "push_name"):
		frappe.db.set_value(
			"AI Assist WhatsApp Contact",
			contact,
			{"push_name": _short(push_name), "full_name": _short(push_name)},
		)

	# A group is its own conversation. Looked up by contact alone, a message a
	# person posts in a group lands in that person's one-to-one chat, and from
	# there it is indistinguishable from something they said to us directly.
	where = {"contact": contact, "instance": instance, "is_group": 1 if is_group else 0}
	if is_group:
		where["group_subject"] = subject
	chat = frappe.db.get_value("AI Assist WhatsApp Chat", where, "name")
	if not chat:
		chat = (
			frappe.get_doc(
				{
					"doctype": "AI Assist WhatsApp Chat",
					"contact": contact,
					"instance": instance,
					"status": "Open",
					"is_group": 1 if is_group else 0,
					"group_subject": subject,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)
	return contact, chat


def _attach_media(msg, data):
	"""Save an inbound voice note as a File on the message.

	Only the paired device can decrypt WhatsApp media, so the node downloads it
	and hands us the bytes; keeping the file means a transcript can always be
	checked against what was actually said.
	"""
	import base64

	try:
		raw = base64.b64decode(data["media_b64"])
	except Exception:
		frappe.log_error(title="WhatsApp media decode failed", message=msg.name)
		return
	ext = {"audio/ogg": "ogg", "audio/mpeg": "mp3", "audio/mp4": "m4a", "audio/wav": "wav"}.get(
		(data.get("mime") or "").split(";")[0].strip(), "ogg"
	)
	try:
		f = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": f"{msg.name}.{ext}",
				"attached_to_doctype": "AI Assist WhatsApp Message",
				"attached_to_name": msg.name,
				"is_private": 1,
				"content": raw,
				"decode": False,
			}
		).insert(ignore_permissions=True)
		msg.db_set("media_url", f.file_url)
	except Exception as e:
		frappe.log_error(title="WhatsApp media save failed", message=str(e)[:500])


def _instance_of(data):
	"""Which of this site's numbers an event is about.

	An event names a number we linked. One that came by the shared number names
	none, because that session is not ours: the supplier marks it, and it is
	filed under our record of the shared number, if we are using it. Only the
	supplier can say so. A node of our own has no shared number to speak for.
	"""
	if data.get("shared") and not _direct():
		from ai_assist.whatsapp import shared

		return shared.instance_name()
	return data.get("instance")


# Open to guests on purpose: _require_node() checks the node's secret or the supplier's signature.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: guest-whitelisted-method
def incoming():
	"""A message arrived on some session. Log it, then hand it to the tenant."""
	_require_node()
	data = frappe.request.get_json(silent=True) or {}
	instance = _instance_of(data)
	if not instance or not frappe.db.exists("AI Assist WhatsApp Instance", instance):
		frappe.throw(_("Unknown instance."))

	# The same message can arrive twice: WhatsApp redelivers what it did not see
	# acknowledged, and a signed event can be replayed by anything that saw it.
	# Either way the second copy must not become a second answer, and certainly
	# not a second draft invoice.
	wa_id = (data.get("id") or "").strip()
	storing = None
	if wa_id:
		seen = frappe.db.get_value(
			"AI Assist WhatsApp Message",
			{"instance": instance, "wa_message_id": wa_id, "direction": "Incoming"},
			"name",
		)
		if seen:
			return {"ok": True, "message": seen, "duplicate": True}
		# Looked for and not found is not the same as not arriving. A message
		# is handed over again when the first hand-over was slow to be
		# answered, which is when this site is busy, and then the copies are
		# taken up together: each looks, each finds nothing, and each stores
		# it. One of them is told to come back. By then the other has stored
		# it and the answer above is "seen".
		storing = "ai_assist:wa:storing:" + hashlib.sha256(f"{instance}\n{wa_id}".encode()).hexdigest()
		if not _once(storing, STORING_SECONDS):
			frappe.local.response["http_status_code"] = 503
			return {"ok": False, "retry": True}

	try:
		contact, chat = _resolve_inbox(
			instance,
			data.get("from"),
			data.get("push_name"),
			bool(data.get("is_group")),
			data.get("group_subject"),
		)
		msg = frappe.get_doc(
			{
				"doctype": "AI Assist WhatsApp Message",
				"instance": instance,
				"contact": contact,
				"chat": chat,
				"direction": "Incoming",
				"status": "Received",
				# What WhatsApp sends is whatever the sender's phone says. Each
				# is cut to what its column holds: a document with a very long
				# name must not be the reason a message is turned away.
				"from_number": _short(data.get("from")),
				"to_number": _short(data.get("to")),
				"wa_message_id": _short(data.get("id")),
				"message_type": _kind_of(data.get("type")),
				"body": data.get("text") if isinstance(data.get("text"), str) else None,
				"media_url": _short(data.get("media_url")),
				"media_mime": _short(data.get("mime")),
				"file_name": _short(data.get("file_name")),
				"duration_seconds": _seconds(data.get("seconds")),
				# raw minus the audio payload: a base64 voice note would bloat every
				# row and is already saved as a file attachment.
				"raw": json.dumps({k: v for k, v in data.items() if k != "media_b64"}, indent=1)[:9000],
			}
		).insert(ignore_permissions=True)
	except Exception:
		# Whoever handed this over is told it arrived. A refusal here is counted
		# against this site by the shared number, which stops passing anything
		# on after a few of them: one odd message would silence a company.
		frappe.db.rollback()
		if storing:
			# Not stored, so nobody is storing it: another copy may try.
			frappe.cache().delete_value(storing)
		frappe.log_error(title="WhatsApp message could not be stored")
		return {"ok": True, "stored": False}

	if data.get("media_b64"):
		_attach_media(msg, data)
	# WhatsApp hands a message over once. It is kept from here on, whatever
	# goes wrong while the rest of this request works out what to do with it.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	if storing:
		# Stored, so the next copy finds it by looking. Nothing is being stored any more.
		frappe.cache().delete_value(storing)

	if chat:
		frappe.db.set_value(
			"AI Assist WhatsApp Chat",
			chat,
			{
				"last_message": str(data.get("text") or "")[:140],
				"last_message_on": now_datetime(),
				"unread_count": (frappe.db.get_value("AI Assist WhatsApp Chat", chat, "unread_count") or 0)
				+ 1,
				"status": "Open",
			},
		)
		frappe.db.set_value("AI Assist WhatsApp Contact", contact, "last_seen", now_datetime())

	# Forwarding happens in the background so a slow tenant site can never stall
	# the gateway's receive loop.
	#
	# The assistant is only woken for something said to us, just now. A message
	# posted in a group was said to the group. And one that sat on WhatsApp's
	# servers while the session was down is an instruction from the past: "raise
	# the invoice" from last night should be read by a person this morning, not
	# carried out by a machine the moment the connection comes back.
	if not data.get("is_group") and not _stale(data.get("timestamp")):
		frappe.enqueue(
			"ai_assist.whatsapp.api.autoreply",
			queue="short",
			message_name=msg.name,
			enqueue_after_commit=True,
		)
	frappe.enqueue(
		"ai_assist.whatsapp.api.forward_to_client",
		queue="short",
		message_name=msg.name,
		enqueue_after_commit=True,
	)
	return {"ok": True, "message": msg.name}


# How long one copy of a message is taken to be storing it. Storing takes a
# moment; this is for a worker that died in the middle of one.
STORING_SECONDS = 60
# How old a message may be and still be acted on.
MAX_AGE_SECONDS = 15 * 60
# One number may start this many assistant turns an hour. A person asks a few
# dozen questions on a busy day. Two auto-responders answering each other ask
# thousands, and every one is a model call and an outbound message from a
# number WhatsApp is watching.
TURNS_PER_HOUR = 40
# The "someone will get back to you" text goes to a number once a day at most.
FALLBACK_EVERY_SECONDS = 24 * 3600


def _stale(timestamp):
	"""True when the sender wrote this too long ago to act on it now."""
	try:
		sent = int(timestamp or 0)
	except (TypeError, ValueError):
		return False
	if sent <= 0:
		return False  # the node did not say; treat as fresh rather than drop it
	import time

	return (time.time() - sent) > MAX_AGE_SECONDS


def _was_group(msg):
	"""Whether the event itself said this came from a group.

	Read from the stored event rather than from the chat it was filed under: the
	filing is our own bookkeeping, and getting it wrong once is how a group
	message came to be answered as if it were private.
	"""
	try:
		return bool((json.loads(msg.get("raw") or "{}") or {}).get("is_group"))
	except (TypeError, ValueError):
		return False


def _contact_gate(contact):
	"""Who, if anyone, this number is answered as, and what they may ask for.

	Returns {"blocked", "user", "allow_create", "allow_build"}. A phone number
	is the only proof of identity WhatsApp gives us, so the answer is read from
	the team whitelist on every message, not remembered from when the number
	was set up. Each of these makes a number nobody:

	- it is not on the whitelist, or its entry is paused;
	- the ERP user its entry names has since been disabled. Someone who has
	  left the company keeps their phone, and their number would otherwise keep
	  their sight of the books for as long as nobody remembered the list.

	And a contact blocked in the inbox gets nothing at all, whitelisted or not.
	"""
	from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member import (
		member_for,
	)

	nobody = {"blocked": False, "user": None, "allow_create": False, "allow_build": False}
	row = frappe.db.get_value("AI Assist WhatsApp Contact", contact, ["phone", "blocked"], as_dict=True) or {}
	if cint(row.get("blocked")):
		return dict(nobody, blocked=True)
	member = member_for(row.get("phone"))
	if not member:
		return nobody
	user = (member.get("user") or "").strip()
	if not user or user == "Guest" or not cint(frappe.db.get_value("User", user, "enabled")):
		return nobody
	return {
		"blocked": False,
		"user": user,
		"allow_create": bool(cint(member.get("allow_create"))),
		"allow_build": bool(cint(member.get("allow_build"))),
	}


def _mark(key):
	"""A cache key as this site alone would write it."""
	return frappe.cache().make_key(key)


def _once(key, seconds):
	"""True the first time in `seconds`, False after. A broken cache says True.

	Asked of the cache in one step. Read and then written, two callers arriving
	together were both the first: two runs of the job that sends what waited
	could send one reply twice, and two copies of one message could both be
	stored.
	"""
	try:
		# One step that both asks and takes, which set_value cannot do. The key
		# is made by make_key, so it is this site's own and no other site's.
		cache, mark = frappe.cache(), _mark(key)  # nosemgrep: frappe-cache-breaks-multitenancy
		return bool(cache.set(mark, 1, nx=True, ex=max(1, cint(seconds))))
	except Exception:
		return True


def _over_the_hourly_limit(contact):
	"""Count this number's turns in the current hour; True once past the line."""
	try:
		key = f"ai_assist:wa:turns:{contact}:{now_datetime().strftime('%Y%m%d%H')}"
		cache = frappe.cache()
		used = cint(cache.get_value(key))
		if used >= TURNS_PER_HOUR:
			return True
		cache.set_value(key, used + 1, expires_in_sec=3900)
	except Exception:
		pass
	return False


# How long one person's turn is waited for before the next of theirs starts
# anyway, and how long a turn may hold its place.
ONE_AT_A_TIME_WAIT = 150
ONE_AT_A_TIME_HOLD = 240


class _one_at_a_time:
	"""One person's messages are answered in turn, not side by side.

	Two workers pick up two messages sent seconds apart. Side by side, "make
	it 12" and "save" each read the form as it was, and the save keeps the old
	figure or the two of them make two documents. A turn that cannot get its
	place in time goes ahead regardless: a message is never dropped for it.
	"""

	def __init__(self, contact):
		self.contact, self.lock = contact, None

	def __enter__(self):
		if not self.contact:
			return self
		try:
			cache = frappe.cache()
			lock = cache.lock(
				cache.make_key(f"ai_assist:wa:turn:{self.contact}"),
				timeout=ONE_AT_A_TIME_HOLD,
				blocking_timeout=ONE_AT_A_TIME_WAIT,
			)
			if lock.acquire():
				self.lock = lock
		except Exception:
			self.lock = None
		return self

	def __exit__(self, *_exc):
		try:
			if self.lock:
				self.lock.release()
		except Exception:
			pass
		return False


def autoreply(message_name):
	"""Answer an incoming WhatsApp message, after any earlier one from the same person."""
	contact = frappe.db.get_value("AI Assist WhatsApp Message", message_name, "contact")
	with _one_at_a_time(contact):
		# What an earlier turn saved is read as it now is, not as this job saw
		# the database when it started waiting.
		frappe.db.rollback()
		return _answer(message_name)


def _answer(message_name):
	"""Answer an incoming WhatsApp message with the assistant.

	Runs in the background: the node must never wait on a model call to finish
	delivering a message.

	Three gates, deliberately. The instance must have auto_reply on, the number
	must be on the team whitelist, AND its entry must name an enabled ERP user,
	whose permissions the answer is built with. Answering a stranger's "who owes us money" with real
	figures would be a data breach wearing a chatbot costume, so unknown numbers
	get the fallback text or nothing at all.
	"""
	msg = frappe.get_doc("AI Assist WhatsApp Message", message_name)
	if msg.direction != "Incoming":
		return
	# Defence in depth: the node already drops status/channel traffic, but an
	# auto-reply is an outbound message to a real person, so it does not rely on
	# one filter. Anything that is not addressed to this instance's own number is
	# not a conversation with us and gets no reply.
	if not _is_direct_chat(msg) or _was_group(msg):
		return
	inst = frappe.get_doc("AI Assist WhatsApp Instance", msg.instance)
	if not inst.get("auto_reply"):
		return

	gate = _contact_gate(msg.contact)
	if gate["blocked"]:
		# Blocked means nothing goes back, the holding text included.
		_set_typing(inst, msg.from_number, False)
		return
	as_user = gate["user"]
	# A contact with no mapped ERP user gets no data. The node posts as Guest, so
	# without this the agent would either answer as Guest (every read denied) or,
	# worse, be handed an admin session by a message from any number on earth.
	# Resolved before transcription as well as before the agent: a voice note
	# costs a model call, and a number we will not answer must not be able to
	# spend one.
	if not as_user:
		fallback = (inst.get("auto_reply_fallback") or "").strip()
		# Once a day per number. Answering every message from every stranger
		# makes this number a machine that messages people who did not ask, which
		# is what WhatsApp bans numbers for, and anyone can make it happen.
		if fallback and _once(f"ai_assist:wa:fallback:{msg.contact}", FALLBACK_EVERY_SECONDS):
			_send_reply(inst, msg, fallback)
		else:
			# Nothing is going out, so leave no indicator running on their phone.
			_set_typing(inst, msg.from_number, False)
		return

	# Licence before transcription: a voice note costs a model call, so checking
	# after we had already paid for it would defeat the point. WhatsApp gets no
	# exemption from the key that every other channel needs. And after the team
	# list, not before: what is wrong with this site's licence is for its own
	# people to hear, once in a while, not for every number that writes in.
	from ai_assist.ai import licence

	lic = licence.check()
	if not lic.get("ok"):
		if _once(f"ai_assist:wa:licence-said:{msg.contact}", 3600):
			_send_reply(inst, msg, lic.get("message") or licence.NO_KEY_MESSAGE)
		else:
			_set_typing(inst, msg.from_number, False)
		return

	nothing_said = not (msg.body or "").strip()
	if nothing_said and msg.message_type != "audio":
		# A picture, a PDF, a sticker, a thumbs up. None of it is read here,
		# and none of it is counted as a question. For a file, they are told
		# so, once in a while: sent a bill and answered with silence, a person
		# assumes it is being worked on.
		_set_typing(inst, msg.from_number, False)
		if msg.message_type in ("image", "document", "video") and _once(
			f"ai_assist:wa:media-said:{msg.contact}", 3600
		):
			_nothing_is_waiting_now(msg, as_user)
			_send_reply(
				inst,
				msg,
				_(
					"I can read typed messages and voice notes here, not pictures or files. "
					"To book a bill from a photo or a PDF, upload it in AI Assist in ERPNext."
				),
			)
		return

	if _over_the_hourly_limit(msg.contact):
		_set_typing(inst, msg.from_number, False)
		# Said once an hour, or the notice itself becomes the loop.
		if _once(f"ai_assist:wa:limit-said:{msg.contact}", 3600):
			_send_reply(
				inst,
				msg,
				_(
					"That is a lot of messages in one hour, so I am pausing for a while. "
					"Please try again later, or use AI Assist in ERPNext."
				),
			)
		return

	# MENU, and a number in reply to it. Counted as a turn above like any other
	# message: the list is made here and costs nothing, but it is still a
	# message sent to a phone, and nobody is to be able to have many sent.
	picked = None
	if msg.message_type == "text":
		from ai_assist.whatsapp import menu

		typed = (msg.body or "").strip()
		if menu.asked_for(typed):
			_set_typing(inst, msg.from_number, False)
			# Answered by this site, so a yes no longer means the last proposal.
			_nothing_is_waiting_now(msg, as_user)
			listed, items = menu.build(as_user, bool(gate.get("allow_create")))
			_send_reply(inst, msg, listed)
			menu.remember(msg, listed, items)
			return
		picked = menu.chosen(msg, typed)
		if picked:
			# Kept as what they sent and what it stood for, so that the record
			# and the next turn's memory both say what was asked. Answered as
			# if they had typed it.
			msg.db_set("body", f"{typed}. {picked['prompt']}"[:1500], update_modified=False)
			msg.body = picked["prompt"]

	# A voice note has no text until we make some, and making some is a call to
	# the control plane, which answers for a person rather than for a site. This
	# job runs as Guest, who holds no key there, so the transcript is fetched as
	# the same user the agent will answer as.
	if msg.message_type == "audio" and not (msg.body or "").strip():
		_set_typing(inst, msg.from_number, True, ttl=90)
		try:
			with acting_as(as_user):
				heard = _voice_text(msg)
		except CannotHear as e:
			# Not a note that could not be made out: the listening itself
			# failed, and the reason is already in words for a person (out of
			# credits, not connected). Saying "send it again" would be untrue.
			_nothing_is_waiting_now(msg, as_user)
			_say_it_failed(inst, msg, str(e))
			return
		if not heard:
			# They were answered by this site, so whatever was waiting on their
			# yes is no longer the last thing said. A correction spoken and
			# not heard, followed by "ok", must not carry out what it corrected.
			_nothing_is_waiting_now(msg, as_user)
			_send_reply(
				inst,
				msg,
				"Sorry, I could not make out that voice note. Could you send it again, or type the question?",
			)
			return
	if not (msg.body or "").strip():
		_set_typing(inst, msg.from_number, False)
		return

	from ai_assist.ai import telemetry

	_set_typing(inst, msg.from_number, True, ttl=90)
	# Documents the answer wants sent with it. Passing the list is what says
	# this channel can carry a file.
	wanted = []
	failed = []
	try:
		with acting_as(as_user):
			telemetry.set_context(
				channel="WhatsApp",
				user=as_user,
				agent=inst.get("auto_reply_agent") or "analyst",
				reference_doctype="AI Assist WhatsApp Message",
				reference_name=msg.name,
			)
			reply = _compose_reply(
				msg, inst.get("auto_reply_agent") or "analyst", gate, attach=wanted, failed=failed
			)
	finally:
		telemetry.clear_context()
	if failed:
		# No answer could be made. Said, not left as a typing indicator that
		# stops: out of credits and "try again" are different things to do.
		_say_it_failed(inst, msg, failed[0])
		return
	if reply:
		# A transcript is a guess, so show the user what was heard before acting
		# on it — a misheard amount is far cheaper to catch here than afterwards.
		answer = reply
		if msg.get("transcript"):
			reply = f"\u201c{msg.transcript}\u201d\n\n{reply}"
		elif picked:
			# A number is easy to mistype. What it stood for is said first.
			reply = f"\u201c{picked['prompt'][:200]}\u201d\n\n{reply}"
		_send_reply(inst, msg, reply)
		# The documents the answer said it was sending, each printed as the same
		# person the answer was built for.
		for doc in wanted[:MAX_ATTACHMENTS]:
			_send_document(inst, msg, doc, as_user)
		# The text has gone, so whatever happens to the voice the person has
		# their answer. What is spoken is the answer alone: reading their own
		# words back to them aloud is noise.
		if _wants_voice(inst, msg):
			_send_voice(inst, msg, answer, as_user)
	else:
		_set_typing(inst, msg.from_number, False)


def _is_direct_chat(msg):
	"""True only for a one-to-one conversation with this instance's number.

	A WhatsApp status post arrives as a message addressed to "status" rather than
	to us; so do channel and broadcast-list posts. Replying to one messages a
	contact who never wrote to us. Group chats are excluded too: an assistant
	that answers every group message is a nuisance, and nobody has asked for it.
	"""
	# NOTE: for a one-to-one chat WhatsApp sets the chat to the OTHER party, so
	# `to_number` holds their number, never ours. Comparing it against this
	# instance's own number blocks every genuine message — the test is whether the
	# chat is addressable at all.
	to = "".join(c for c in str(msg.to_number or "") if c.isdigit())
	if len(to) < 7:
		return False  # "status", a channel handle, anything unaddressable
	if msg.get("chat") and frappe.db.get_value("AI Assist WhatsApp Chat", msg.chat, "is_group"):
		return False
	return True


def _set_typing(inst, to_number, on=True, ttl=90):
	"""Show (or clear) the "typing…" indicator on the recipient's phone.

	Best-effort by design: a presence hint must never cost us the actual reply,
	so every failure here is swallowed. The node refreshes it on its own,
	because WhatsApp expires it after ~25s and an agent turn can easily outlast
	that.
	"""
	try:
		_node("typing", inst.name, {"to": to_number, "on": bool(on), "ttl_seconds": int(ttl)})
	except Exception:
		pass


def _speaks(msg):
	"""The language the sender's entry on the team list says they speak, or None."""
	from ai_assist.whatsapp.doctype.ai_assist_whatsapp_team_member.ai_assist_whatsapp_team_member import (
		member_for,
	)

	try:
		phone = frappe.db.get_value("AI Assist WhatsApp Contact", msg.contact, "phone")
		return ((member_for(phone) or {}).get("speaks") or "").strip() or None
	except Exception:
		# Never the reason a voice note goes unheard.
		return None


class CannotHear(Exception):
	"""The listening itself failed, for a reason already worded for a person."""


def _nothing_is_waiting_now(msg, as_user):
	"""This site has just answered them itself, so a yes no longer means the last proposal.

	A form held for them stops counting as just shown, and the supplier is told
	to drop whatever it read back. Neither may fail a reply.
	"""
	try:
		from ai_assist import form_in_hand
		from ai_assist.ai import brain

		form_in_hand.another_answer_went(msg.contact, as_user)
		with acting_as(as_user):
			brain.forget_held(as_user, channel="WhatsApp", contact=msg.contact)
	except Exception:
		pass


def _say_it_failed(inst, msg, reason):
	"""Tell them why there is no answer, once in a while, in words they can act on."""
	from ai_assist.ai import licence

	# What this site believes about its licence may be an hour old. Looked at
	# again next time, so the reason they are given then is the true one.
	licence.clear_cache()
	_set_typing(inst, msg.from_number, False)
	if _once(f"ai_assist:wa:failed-said:{msg.contact}", 600):
		_send_reply(
			inst,
			msg,
			(reason or "").strip()[:500]
			or _("I could not answer that just now. Please try again in a few minutes."),
		)


def _voice_text(msg):
	"""Transcribe a voice note and store the transcript on the message.

	Returns the text, or "" when nothing could be made out. Raises CannotHear
	when the listening itself failed. The transcript is saved to `body` as well
	so the chat log reads normally and so the next turn's history contains
	words rather than an empty audio row.
	"""
	from ai_assist.ai import transcribe as T

	if not msg.media_url:
		return ""
	try:
		content = frappe.get_doc("File", {"file_url": msg.media_url}).get_content()
	except Exception as e:
		frappe.log_error(title="WhatsApp voice file missing", message=str(e)[:300])
		return ""
	# File hands back text when the bytes happen to decode as text. Audio almost
	# never does, and "almost" is not a reason to lose somebody's message.
	if isinstance(content, str):
		content = content.encode()
	try:
		text = T.transcribe(
			content, filename=f"{msg.name}.ogg", mime=msg.media_mime or "audio/ogg", language=_speaks(msg)
		)
	except T.TranscriptionError as e:
		frappe.log_error(title="WhatsApp transcription failed", message=str(e)[:500])
		raise CannotHear(str(e)[:300]) from e
	if text:
		msg.db_set({"transcript": text, "body": text})
	return text


def _chat_history(msg, limit=12):
	"""Recent turns of this WhatsApp chat, as agent messages.

	Without history every message is a first message: the agent asks "shall I
	create it?" and then cannot remember having asked, so the confirmation step
	that makes creation safe can never complete.
	"""
	rows = frappe.get_all(
		"AI Assist WhatsApp Message",
		# Voice notes too: their transcript is in `body`. Left out, a person who
		# speaks to this instead of typing has every earlier thing they said
		# forgotten, including the request their "yes" is answering.
		filters={"chat": msg.chat, "name": ("!=", msg.name), "message_type": ("in", ("text", "audio"))},
		fields=["direction", "body"],
		order_by="creation desc",
		limit=limit,
	)
	out = []
	for r in reversed(rows):
		body = (r.body or "").strip()
		if body:
			out.append(
				{
					"role": "user" if r.direction == "Incoming" else "assistant",
					"content": body[:1500],
				}
			)
	return out


def _agent_builds(agent_id):
	"""Whether this instance's agent is the one that changes the ERP itself."""
	from ai_assist.api import _agent_builds as asked

	try:
		return asked(agent_id)
	except Exception:
		return False


def _compose_reply(msg, agent_id, gate=None, attach=None, failed=None):
	"""Registry first — instant and free — then the agent for anything else.

	Both now happen in one call upstream: the control plane tries the
	deterministic registry before it reaches for a model, and says which it
	used. Unlike the Desk this asks for the free answer on every message, not
	only the first, because a WhatsApp thread is mostly one-off questions.

	`attach` is a list the caller owns. Whatever documents the answer wants
	sent with it are added to it, as {doctype, name, print_format}. A caller
	that passes none is a caller that cannot send a file, and is not offered one.

	`failed` is another. When no answer could be made, the reason goes in it, in
	words for the person: the supplier's own sentence where it gave one, and
	nothing of this site's workings otherwise.
	"""
	text = (msg.body or "").strip()

	try:
		from ai_assist import form_in_hand
		from ai_assist.ai.agent import run_agent
		from ai_assist.ai_assist.doctype.ai_assist_note import ai_assist_note as notes

		# What the agent may do is settled upstream, including the fact that a
		# WhatsApp thread has no Desk to navigate. The one thing only this side
		# knows is whether this particular number is trusted to create at all,
		# and that can only ever take the right away.
		gates = gate if gate is not None else _contact_gate(msg.contact)
		builds = _agent_builds(agent_id)
		# There is no screen here to watch a form fill in on, so a form is held
		# for this person and shown back to them in the chat. Only for a number
		# trusted to create, and only for the person this job is answering as.
		holds = bool(gates.get("allow_create")) and not builds and frappe.session.user != "Guest"
		holder, person = msg.contact, frappe.session.user
		form = form_in_hand.get(holder, person) if holds else None
		out = run_agent(
			text,
			_chat_history(msg),
			mode="desk",
			# What the company has written down about itself, the same as in the app.
			extra_system=notes.as_context() or None,
			# Builder is a conversation, never a one-liner: an instant canned
			# answer mid-way through "what should I call it" would throw the
			# thread away and the user would have to start again. So is a form
			# in hand: "add 5 sugar" is a correction, not a question about sugar.
			allow_instant=not builds and not form,
			deny_drafts=not gates.get("allow_create"),
			deny_build=not gates.get("allow_build"),
			can_attach=attach is not None,
			screen=form_in_hand.seen(form) if holds else None,
			# Which phone this is, so that what is read back here is agreed to
			# from here and not from another phone of the same person.
			contact=msg.contact,
		)
		if attach is not None:
			attach.extend(a for a in (out.get("attachments") or []) if isinstance(a, dict))
		reply = (out.get("reply") or "").strip()
		if out.get("instant"):
			# WhatsApp bolds with one asterisk; markdown's two render literally.
			reply = reply.replace("**", "*")
		if holds and out.get("screen"):
			# What was asked for is a request. What is done with the form, and
			# every figure in it, is this site's own.
			reply = form_in_hand.answer(holder, person, out["screen"], said=reply[:600])
		elif form:
			form_in_hand.another_answer_went(holder, person)
		return reply[:3000]
	except Exception as e:
		from ai_assist.ai.brain import BrainError
		from ai_assist.ai.licence import LicenceError

		frappe.log_error(title="WhatsApp auto-reply failed", message=str(e)[:500])
		if failed is not None:
			# Those two already carry a sentence written for a person.
			failed.append(str(e) if isinstance(e, (BrainError, LicenceError)) else "")
		return ""


def _send_reply(inst, msg, text):
	"""Send through the node and log it against the same chat."""
	out = frappe.get_doc(
		{
			"doctype": "AI Assist WhatsApp Message",
			"instance": inst.name,
			"contact": msg.contact,
			"chat": msg.chat,
			"direction": "Outgoing",
			"status": "Queued",
			"to_number": msg.from_number,
			"message_type": "text",
			"body": text,
		}
	).insert(ignore_permissions=True)
	try:
		res = _node("send", inst.name, {"to": msg.from_number, "type": "text", "text": text})
		out.db_set({"status": "Sent", "wa_message_id": (res or {}).get("id")})
		if msg.chat:
			frappe.db.set_value(
				"AI Assist WhatsApp Chat",
				msg.chat,
				{"last_message": text[:140], "last_message_on": now_datetime()},
			)
	except SharedNumberBusy:
		# The answer is made, and has been paid for. It used to be thrown away
		# here. It waits, and goes out when the number has room.
		out.db_set({"status": "Queued", "error": WAITING})
		_something_is_waiting()
	except Exception as e:
		out.db_set({"status": "Failed", "error": str(e)[:500]})
	# The reply has left for the phone and cannot be recalled, so the record of
	# it is kept even if a later step of the same job fails and rolls back.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit


_WAITING_FLAG = "ai_assist:wa:replies-waiting"


def _something_is_waiting():
	"""Leave word for the job that sends what is waiting. Without it that job does nothing at all."""
	try:
		frappe.cache().set_value(_WAITING_FLAG, 1, expires_in_sec=RESEND_FOR_SECONDS + 600)
	except Exception:
		pass


def send_waiting():
	"""Send the replies that were made while their number was busy. Every two minutes.

	Each is tried once. If the number is still busy the rest wait as well, and
	a reply that has waited half an hour is given up on and marked so, with
	the reason. Whoever it was for must still be somebody this site answers:
	a person taken off the list while their answer waited is not sent it.
	"""
	cache = frappe.cache()
	try:
		if not cache.get_value(_WAITING_FLAG, use_local_cache=False):
			return
	except Exception:
		return
	rows = frappe.get_all(
		"AI Assist WhatsApp Message",
		filters={
			"direction": "Outgoing",
			"status": "Queued",
			"message_type": "text",
			"error": WAITING,
			"creation": (">", add_to_date(now_datetime(), seconds=-(RESEND_FOR_SECONDS + 600))),
		},
		fields=["name", "instance", "contact", "chat", "to_number", "body", "creation"],
		order_by="creation asc",
		limit=RESEND_AT_ONCE,
	)
	if not rows:
		cache.delete_value(_WAITING_FLAG)
		return
	for row in rows:
		# One sender at a time for each reply, however the runs overlap.
		if not _once(f"ai_assist:wa:resending:{row.name}", 110):
			continue
		waited = (now_datetime() - row.creation).total_seconds()
		gate = _contact_gate(row.contact)
		if gate["blocked"] or not gate["user"]:
			_gave_up(row.name, "Not sent: this number is no longer one this site answers.")
			continue
		if waited > RESEND_FOR_SECONDS:
			_gave_up(row.name, "Not sent: the number stayed busy for half an hour.")
			continue
		try:
			res = _node(
				"send", row.instance, {"to": row.to_number, "type": "text", "text": row.body}, wait=False
			)
		except SharedNumberBusy:
			# Still no room. This one and the rest wait for the next run.
			frappe.cache().delete_value(f"ai_assist:wa:resending:{row.name}")
			break
		except Exception as e:
			_gave_up(row.name, str(e)[:500])
			continue
		frappe.db.set_value(
			"AI Assist WhatsApp Message",
			row.name,
			{"status": "Sent", "wa_message_id": (res or {}).get("id"), "error": None},
		)
		if row.chat:
			frappe.db.set_value(
				"AI Assist WhatsApp Chat",
				row.chat,
				{"last_message": (row.body or "")[:140], "last_message_on": now_datetime()},
			)
		# It has left for the phone. Kept whatever happens to the next one.
		frappe.db.commit()  # nosemgrep: frappe-manual-commit


def _gave_up(name, why):
	frappe.db.set_value("AI Assist WhatsApp Message", name, {"status": "Failed", "error": why})
	frappe.db.commit()  # nosemgrep: frappe-manual-commit


class CannotAttach(Exception):
	"""Why a document is not being sent, in words for the person who asked."""


def _print_as(wanted, as_user):
	"""One document as a PDF, printed with the permissions of the person asking.

	Returns (file name, bytes). What may be printed is decided here, on this
	site, by the same rules as the Print button: the person must be allowed to
	read and to print this document, and a draft or a cancelled one prints only
	if Print Settings allow it. What the answer upstream asked for is a request,
	and nothing more than that.
	"""
	doctype = str(wanted.get("doctype") or "").strip()
	name = str(wanted.get("name") or "").strip()
	with acting_as(as_user):
		meta = frappe.get_meta(doctype) if doctype and frappe.db.exists("DocType", doctype) else None
		if not meta or meta.istable or meta.issingle or not name or not frappe.db.exists(doctype, name):
			raise CannotAttach(_("I could not find {0} {1}.").format(doctype, name))
		doc = frappe.get_doc(doctype, name)
		if not (doc.has_permission("read") and doc.has_permission("print")):
			raise CannotAttach(_("You do not have permission to print {0} {1}.").format(doctype, name))
		settings = frappe.get_cached_doc("Print Settings")
		if meta.is_submittable and (
			(doc.docstatus == 0 and not cint(settings.allow_print_for_draft))
			or (doc.docstatus == 2 and not cint(settings.allow_print_for_cancelled))
		):
			state = _("a draft") if doc.docstatus == 0 else _("cancelled")
			raise CannotAttach(
				_("{0} {1} is {2}, and this site does not print those.").format(doctype, name, state)
			)
		# A print format the answer named is used only if it is one of this
		# document type's own; anything else prints in the usual format.
		print_format = str(wanted.get("print_format") or "").strip()
		if print_format and not frappe.db.exists(
			"Print Format", {"name": print_format, "doc_type": doctype, "disabled": 0}
		):
			print_format = ""
		pdf = frappe.get_print(doctype, name, print_format=print_format or None, as_pdf=True, doc=doc)
	if not pdf:
		raise CannotAttach(_("{0} {1} printed as an empty page.").format(doctype, name))
	if len(pdf) > MAX_DOCUMENT_BYTES:
		raise CannotAttach(_("{0} {1} is too large to send here.").format(doctype, name))
	return name.replace("/", "-").replace("\\", "-") + ".pdf", pdf


def _send_document(inst, msg, wanted, as_user):
	"""Send one document as a PDF, after the text reply. Returns whether it went.

	The text has already said a document is coming, so a failure here is told to
	the person in a line of its own instead of being left as a promise.
	"""
	import base64

	label = " ".join(str(wanted.get(k) or "") for k in ("doctype", "name")).strip()
	try:
		file_name, pdf = _print_as(wanted, as_user)
	except CannotAttach as e:
		_send_reply(inst, msg, str(e))
		return False
	except Exception as e:
		frappe.log_error(title="WhatsApp document could not be printed", message=f"{label}: {str(e)[:500]}")
		_send_reply(inst, msg, _("Sorry, I could not make the PDF of {0}.").format(label))
		return False

	out = frappe.get_doc(
		{
			"doctype": "AI Assist WhatsApp Message",
			"instance": inst.name,
			"contact": msg.contact,
			"chat": msg.chat,
			"direction": "Outgoing",
			"status": "Queued",
			"to_number": msg.from_number,
			"message_type": "document",
			"media_mime": "application/pdf",
			"file_name": file_name,
		}
	).insert(ignore_permissions=True)
	try:
		# Kept with the message, privately, so there is a record of exactly what
		# was sent to whom.
		f = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": file_name,
				"attached_to_doctype": "AI Assist WhatsApp Message",
				"attached_to_name": out.name,
				"is_private": 1,
				"content": pdf,
				"decode": False,
			}
		).insert(ignore_permissions=True)
		out.db_set("media_url", f.file_url)
	except Exception as e:
		frappe.log_error(title="WhatsApp document copy not kept", message=str(e)[:500])
	try:
		res = _node(
			"send",
			inst.name,
			{
				"to": msg.from_number,
				"type": "document",
				"doc_b64": base64.b64encode(pdf).decode(),
				"mime": "application/pdf",
				"file_name": file_name,
			},
		)
		out.db_set({"status": "Sent", "wa_message_id": (res or {}).get("id")})
		sent = True
	except Exception as e:
		out.db_set({"status": "Failed", "error": str(e)[:500]})
		sent = False
	# The PDF has left for the phone, or failed to: either way the record of
	# the attempt outlives whatever the rest of the job does.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	if not sent:
		_send_reply(inst, msg, _("Sorry, I could not send the PDF of {0}.").format(label))
	return sent


VOICE_NEVER = "Never"
VOICE_FOR_VOICE = "When They Send A Voice Note"
VOICE_ALWAYS = "Always"


def _wants_voice(inst, msg):
	"""Whether this number answers this message aloud as well as in text."""
	mode = (inst.get("voice_replies") or VOICE_NEVER).strip()
	if mode == VOICE_ALWAYS:
		return True
	# The default worth having: someone who spoke gets spoken to, and someone
	# who typed in a meeting does not have their phone start talking.
	return mode == VOICE_FOR_VOICE and msg.get("message_type") == "audio"


def _send_voice(inst, msg, text, as_user):
	"""Send the answer again as a voice message. Best-effort, every step of it.

	Only ever called after the text reply has been sent, and only for an answer
	to someone on the whitelist: the holding text, the licence notice and the
	"slow down" notice are never spoken. Nothing here may raise. A voice that
	fails is a missing extra, and the job it runs in has already done its work.
	"""
	from ai_assist.ai import brain

	try:
		# Asked as the same person the answer was built for, as the transcript is.
		with acting_as(as_user):
			spoken = brain.speak(text) or {}
	except Exception as e:
		frappe.log_error(title="WhatsApp voice reply failed", message=str(e)[:500])
		return False

	audio = spoken.get("audio")
	if not audio:
		# Not an error: voice replies are off upstream, or this answer was a
		# list or a long one, which is for reading.
		return False

	out = frappe.get_doc(
		{
			"doctype": "AI Assist WhatsApp Message",
			"instance": inst.name,
			"contact": msg.contact,
			"chat": msg.chat,
			"direction": "Outgoing",
			"status": "Queued",
			"to_number": msg.from_number,
			"message_type": "audio",
			"media_mime": (spoken.get("mime") or "")[:140],
			# No body: the words are already in the text reply beside it, and a
			# body here would put every answer into the next turn's history twice.
			"transcript": (spoken.get("said") or "")[:2000],
		}
	).insert(ignore_permissions=True)
	try:
		res = _node(
			"send",
			inst.name,
			{
				"to": msg.from_number,
				"type": "audio",
				"audio_b64": audio,
				"mime": spoken.get("mime") or "",
				"ptt": bool(spoken.get("ptt")),
			},
		)
		out.db_set({"status": "Sent", "wa_message_id": (res or {}).get("id")})
		sent = True
	except Exception as e:
		out.db_set({"status": "Failed", "error": str(e)[:500]})
		sent = False
	# The voice note has left for the phone, or failed to: the record of the
	# attempt outlives whatever the rest of the job does.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	return sent


# Open to guests on purpose: _require_node() checks the node's secret or the supplier's signature.
@frappe.whitelist(allow_guest=True, methods=["POST"])  # nosemgrep: guest-whitelisted-method
def session_event():
	"""Connection/heartbeat updates from the node (connected, disconnected, QR)."""
	_require_node()
	data = frappe.request.get_json(silent=True) or {}
	instance = data.get("instance")
	if not instance or not frappe.db.exists("AI Assist WhatsApp Instance", instance):
		frappe.throw(_("Unknown instance."))
	update = {"last_seen": now_datetime()}
	if data.get("status") in ("Connected", "Disconnected", "Pairing"):
		update["status"] = data["status"]
	if data.get("phone_number"):
		update["phone_number"] = data["phone_number"]
	if data.get("qr") is not None:
		update["pair_code"] = data.get("qr")
	if data.get("restricted") is not None:
		# A reachout timelock leaves the session "Connected" while silently
		# refusing new conversations, so it has to be recorded separately.
		update["restricted"] = 1 if data.get("restricted") else 0
		update["restricted_detail"] = data.get("detail") or ""
	frappe.db.set_value("AI Assist WhatsApp Instance", instance, update)
	# The open form is told to reload a few lines down and reads the record at
	# once, from another request, so the new status has to be there by then.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit

	# Tell whoever has this number's form open, and nobody else: the message
	# carries the phone number. Pairing is the case that matters: the QR is
	# scanned on a phone, so nothing in the browser knows it worked.
	# after_commit, or a listener can reload and read the pre-commit row.
	frappe.publish_realtime(
		"wa_instance_status",
		{
			"instance": instance,
			"status": update.get("status"),
			"phone_number": update.get("phone_number"),
		},
		doctype="AI Assist WhatsApp Instance",
		docname=instance,
		after_commit=True,
	)
	return {"ok": True}


def forward_to_client(message_name):
	"""Deliver an incoming message to the tenant's webhook, HMAC-signed so the
	receiving site can prove it came from us."""
	msg = frappe.get_doc("AI Assist WhatsApp Message", message_name)
	instance = frappe.get_doc("AI Assist WhatsApp Instance", msg.instance)
	if not instance.webhook_url:
		return
	payload = {
		"instance": instance.name,
		"message": msg.name,
		"direction": "incoming",
		"from": msg.from_number,
		"to": msg.to_number,
		"type": msg.message_type,
		"text": msg.body,
		"media_url": msg.media_url,
		"file_name": msg.file_name,
		"wa_message_id": msg.wa_message_id,
	}
	body = json.dumps(payload, separators=(",", ":")).encode()
	secret = (sealed.read(instance.doctype, instance.name, "webhook_secret") or "").encode()
	sig = hmac.new(secret, body, hashlib.sha256).hexdigest()
	try:
		r = requests.post(
			instance.webhook_url,
			data=body,
			headers={
				"Content-Type": "application/json",
				"X-WA-Signature": sig,
				"X-WA-Instance": instance.name,
			},
			timeout=30,
		)
		if r.status_code < 400:
			msg.db_set("delivered_to_webhook", 1)
		else:
			msg.db_set("error", f"webhook HTTP {r.status_code}: {r.text[:200]}")
	except requests.RequestException as e:
		msg.db_set("error", f"webhook unreachable: {str(e)[:200]}")


# ── admin (gateway operators, normal Frappe auth) ────────────────────────────
def _not_the_shared_number(instance):
	from ai_assist.whatsapp import shared

	if shared.is_shared(instance):
		frappe.throw(
			_(
				"This is the shared number. It is kept connected for you, so it cannot be "
				"linked or disconnected here and has no credentials of its own. "
				"To stop using it, press Stop Using The Shared Number."
			)
		)


@frappe.whitelist(methods=["POST"])
def pair(instance: str):
	"""Start pairing: ask the node to connect and return a QR to scan."""
	frappe.only_for("System Manager")
	_not_the_shared_number(instance)
	res = _node("connect", instance, {})
	frappe.db.set_value(
		"AI Assist WhatsApp Instance", instance, {"status": "Pairing", "pair_code": res.get("qr")}
	)
	# The node has already started pairing, so what the form shows is saved whatever comes next.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	if res.get("qr"):
		res["qr_image"] = qr_data_url(res["qr"])
	return res


@frappe.whitelist(methods=["POST"])
def logout(instance: str):
	frappe.only_for("System Manager")
	_not_the_shared_number(instance)
	res = _node("logout", instance, {})
	frappe.db.set_value(
		"AI Assist WhatsApp Instance", instance, {"status": "Disconnected", "phone_number": None}
	)
	# The node has already signed the phone out, so the record says so whatever comes next.
	frappe.db.commit()  # nosemgrep: frappe-manual-commit
	return res


@frappe.whitelist(methods=["POST"])
def client_credentials(instance: str):
	"""Show an instance's credentials to a gateway operator (never to tenants)."""
	frappe.only_for("System Manager")
	_not_the_shared_number(instance)
	doc = frappe.get_doc("AI Assist WhatsApp Instance", instance)
	return {
		"api_key": doc.api_key,
		"api_secret": sealed.read(doc.doctype, doc.name, "api_secret"),
		"webhook_secret": sealed.read(doc.doctype, doc.name, "webhook_secret"),
	}


# A picture as a gateway may hand one back. Nothing in it can end the attribute
# it is placed in, and it is no larger than a pairing code drawn generously.
_PICTURE = re.compile(r"data:image/(png|jpeg|gif|webp);base64,[A-Za-z0-9+/]+={0,2}")
MAX_PICTURE_CHARS = 400_000


def _is_a_picture(value):
	return isinstance(value, str) and len(value) <= MAX_PICTURE_CHARS and bool(_PICTURE.fullmatch(value))


def qr_data_url(code):
	"""Pairing string -> inline SVG data URL (pyqrcode ships with Frappe, so the
	code never leaves this server to be rendered).

	A gateway that renders the code itself hands back a picture rather than the
	string, and that picture is already what the form needs. Encoding it a
	second time would produce a QR of the image's own base64, which scans as
	nothing at all.

	What comes back from a gateway is put on an administrator's screen, so only
	a picture is let through as one: a PNG, JPEG, GIF or WebP in base64 and
	nothing else. Anything else that calls itself a data URL is shown as no
	picture at all. It is not drawn as a code either, because a code made from
	it would scan as nothing and look as if it should work.
	"""
	if str(code or "").startswith("data:"):
		return code if _is_a_picture(code) else ""

	import base64
	import io

	import pyqrcode

	buf = io.BytesIO()
	pyqrcode.create(code, error="L").svg(buf, scale=4, quiet_zone=2)
	return "data:image/svg+xml;base64," + base64.b64encode(buf.getvalue()).decode()


@frappe.whitelist(methods=["POST"])
def regenerate_credentials(instance: str):
	"""Rotate a tenant's key+secret. The old pair stops working immediately, so
	the client site must be updated at the same time."""
	frappe.only_for("System Manager")
	_not_the_shared_number(instance)
	doc = frappe.get_doc("AI Assist WhatsApp Instance", instance)
	doc.regenerate_credentials()
	return {
		"api_key": doc.api_key,
		"api_secret": sealed.read(doc.doctype, doc.name, "api_secret"),
	}


@frappe.whitelist()
def node_health():
	frappe.only_for("System Manager")
	return _node("health", method="GET")
