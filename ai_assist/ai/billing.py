# ai_assist/ai/billing.py
# The site's half of buying credits.
#
# Everything here is a relay. The wallet lives on the licence server, and this
# module's whole job is to let the Desk page talk to it without the browser
# ever holding the site's key.
#
# That is the one design decision worth stating. It would be simpler to hand
# the key to the page and let it call the licence server directly, and that is
# what some apps do. But the key is this site's identity: anyone who reads it
# out of a network tab can spend the balance. So the page calls us, we call
# them, and the key stays on this side of the wire.

import json

import frappe
from frappe import _

TIMEOUT = 20


def _conf():
	"""Where to call, and with what. Mirrors the licence check deliberately."""
	from ai_assist.ai import licence

	c = licence._conf()
	if not c:
		frappe.throw(
			_(
				"This site is not connected to AI Assist yet. "
				"Open Setup & Status and press Connect This Site, then come back here."
			)
		)
	return c


def _call(method, payload=None, post=False):
	"""One request to the licence server. Never echoes the token."""
	import requests

	c = _conf()
	args = dict(payload or {})
	args.update({"site": c["site"], "token": c["token"]})

	try:
		# Always in the body. `post` used to choose between that and the
		# address, and an address is written into access logs along the way
		# with this site's key in it.
		r = requests.post(f"{c['url']}/api/method/{method}", json=args, timeout=TIMEOUT)
	except Exception:
		frappe.throw(_("Could not reach the licence server. Please try again."))

	try:
		body = r.json()
	except ValueError:
		body = {}

	if not r.ok:
		# Frappe puts a readable sentence in _server_messages; anything else is
		# ours to swallow rather than show a stranger a traceback.
		msg = _("The licence server refused that request.")
		for raw in json.loads(body.get("_server_messages") or "[]"):
			try:
				msg = json.loads(raw).get("message") or msg
			except Exception:
				pass
		frappe.throw(msg)

	return body.get("message")


def _guard():
	"""Only someone who runs the site may spend its money."""
	if frappe.session.user == "Administrator":
		return
	if not frappe.has_permission("AI Assist Settings", "write"):
		frappe.throw(_("Only an administrator can buy credits for this site."), frappe.PermissionError)


@frappe.whitelist()
def account():
	"""Balance, validity, pricing and past payments."""
	_guard()
	out = _call("ai_assist_control.api.credit_account")
	_forget_a_refusal_that_is_over(out)
	return out


def _forget_a_refusal_that_is_over(account_now):
	"""Stop turning questions away once the account says there are credits again.

	A refusal is remembered for a few minutes, so that a site with no credits
	does not ask the licence server before every question. Paid on the pay
	page, the credits arrive there and this site goes on saying it has run
	out until the memory lapses, with "starts answering again straight away"
	on the screen beside it. This page is where the payment is watched for, so
	it is also where the stale refusal is dropped.
	"""
	try:
		from ai_assist.ai import licence

		if not isinstance(account_now, dict):
			return
		has_credits = float(account_now.get("balance") or 0) > 0 and not account_now.get("expired")
		remembered = frappe.cache().get_value(licence._CACHE_KEY) or {}
		if has_credits and remembered.get("reason") in ("no_credits", "credits_expired"):
			licence.clear_cache()
	except Exception:
		pass


@frappe.whitelist()
def usage(days: int | str = 30):
	"""Where the credits went: when, who, from where, what kind of answer, how many."""
	_guard()
	return _call("ai_assist_control.api.credit_usage", {"days": days})


@frappe.whitelist()
def quote(credits: int | str | None = None):
	"""Price a basket. Safe to call while the customer is still typing."""
	_guard()
	return _call("ai_assist_control.api.credit_quote", {"credits": credits})


@frappe.whitelist(methods=["POST"])
def create_order(credits: int | str | None = None):
	"""Open an order and hand the browser what the checkout needs."""
	_guard()
	return _call("ai_assist_control.api.credit_order", {"credits": credits}, post=True)


@frappe.whitelist(methods=["POST"])
def confirm(
	razorpay_order_id: str | None = None,
	razorpay_payment_id: str | None = None,
	razorpay_signature: str | None = None,
):
	"""Report a finished payment. The licence server decides if it counts."""
	_guard()
	out = _call(
		"ai_assist_control.api.credit_confirm",
		{
			"razorpay_order_id": razorpay_order_id,
			"razorpay_payment_id": razorpay_payment_id,
			"razorpay_signature": razorpay_signature,
		},
		post=True,
	)

	# A refusal cached a moment ago would otherwise keep this site locked out
	# for minutes after it has just been paid for.
	from ai_assist.ai import licence

	licence.clear_cache()
	return out


@frappe.whitelist(methods=["POST"])
def simulate(order_id: str | None = None, fail: int | str = 0):
	"""Stand in for the checkout while there is no working gateway key."""
	_guard()
	return _call("ai_assist_control.api.credit_simulate", {"order_id": order_id, "fail": fail}, post=True)
