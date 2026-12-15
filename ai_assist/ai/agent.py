# ai_assist/ai/agent.py
# Handing one turn to the control plane.
#
# The agent used to live here: the prompts, the tool definitions, the loop, the
# rule that stops the model submitting a document. All of it ran on the
# customer's own site, which means all of it was theirs to read, retune or
# delete, because they are Administrator here and no permission in Frappe
# changes that. So it moved to the control plane, and what is left is this.
#
# The signature is unchanged on purpose, so the Desk widget, CoWork and the
# WhatsApp worker call the same function they always did. What they get back is
# the same shape too: a reply, the history to carry forward, and any draft or
# navigation the turn produced.
#
# There is deliberately no local fallback. One would mean shipping the prompts
# and tools back down here, which is the thing this change exists to stop.

import frappe

from ai_assist.ai import brain


def run_agent(
	message,
	history=None,
	mode="cowork",
	extra_system=None,
	allow_instant=False,
	deny_drafts=False,
	deny_build=False,
	can_attach=False,
	screen=None,
):
	"""One conversational turn, reasoned upstream.

	Returns {reply, history, last_draft?, actions?, attachments?, screen?}."""
	from ai_assist.ai import telemetry

	ctx = telemetry.get_context() or {}
	out = brain.ask(
		message,
		history=history or [],
		mode=mode,
		extra_system=extra_system,
		deny_drafts=deny_drafts,
		deny_build=deny_build,
		channel=ctx.get("channel") or "Desk",
		agent=ctx.get("agent"),
		user=ctx.get("user") or frappe.session.user,
		allow_instant=allow_instant,
		can_attach=can_attach,
		screen=screen,
	)
	# With a form to show there may be nothing else to say, and the caller shows it.
	nothing_to_say = "" if out.get("screen") else "Done."
	res = {"reply": out.get("reply") or nothing_to_say, "history": out.get("history") or []}
	for key in (
		"last_draft",
		"last_build",
		"actions",
		"screen",
		"attachments",
		"credits",
		"credits_spent",
		"instant",
		"result",
	):
		if out.get(key) is not None:
			res[key] = out[key]
	return res
