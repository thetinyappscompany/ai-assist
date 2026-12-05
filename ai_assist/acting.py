# ai_assist/acting.py
# The one place in this app that changes who the code is running as.
#
# A question that arrives over WhatsApp reaches this site in a background job,
# and a background job runs as nobody in particular. The answer must not: the
# person who asked may see only what their own roles let them see, so the work
# is done as that person and as nobody stronger. The connector's self-test does
# the same when an administrator asks what a colleague would be shown.
#
# Every caller goes through `acting_as`, so there is one switch to review rather
# than one in every corner. Who may be named is decided before it is called:
# the WhatsApp path takes the user from the site's own team list, never from
# the message, and the self-test demands write access to the settings first.

from contextlib import contextmanager

import frappe


@contextmanager
def acting_as(user):
	"""Run a block under `user`'s own permissions, then hand it back.

	The caller's identity is restored whatever happens inside, including when
	the block raises, so nothing after it runs with borrowed rights.
	"""
	prev = frappe.session.user
	if not user or user == prev:
		yield
		return
	# Narrows what the block can reach to this user's own permissions.
	frappe.set_user(user)  # nosemgrep: frappe-setuser
	try:
		yield
	finally:
		# Hands the job back to whoever it was running as.
		frappe.set_user(prev)  # nosemgrep: frappe-setuser
