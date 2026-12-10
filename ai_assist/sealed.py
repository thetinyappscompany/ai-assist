# ai_assist/sealed.py
# Reading the secrets this site keeps, when the site may no longer be able to.
#
# A site encrypts what it stores with a key of its own. Restore a backup on
# another server, or move the site, and that key is usually a new one: every
# secret saved before then is still in the database and can no longer be read.
#
# The framework treats that as an error worth a dialog, and raises its dialog
# even when the caller asked for no exception. This app reads a secret on
# nearly every page, so a restored site would show the same technical message
# on every screen to every person, most of whom can do nothing about it.
#
# So secrets are read through here. A secret that cannot be read is simply not
# there, quietly, and `unreadable` lets the one page that can do something
# about it say what happened in words meant for a person.

import frappe
from frappe.query_builder import Table
from frappe.utils.password import get_decrypted_password


def read(doctype, name, field):
	"""The secret, or None when there is none or it can no longer be read.

	Never raises, and leaves no message behind for the person on the page.
	"""
	try:
		said = len(frappe.local.message_log)
	except Exception:
		said = None
	try:
		return get_decrypted_password(doctype, name, field, raise_exception=False) or None
	except Exception:
		return None
	finally:
		if said is not None:
			try:
				del frappe.local.message_log[said:]
			except Exception:
				pass


def unreadable(doctype, name, field):
	"""True when a secret is stored here and this site cannot read it any more."""
	try:
		auth = Table("__Auth")
		stored = (
			frappe.qb.from_(auth)
			.select(auth.password)
			.where(
				(auth.doctype == doctype)
				& (auth.name == name)
				& (auth.fieldname == field)
				& (auth.encrypted == 1)
			)
			.limit(1)
		).run()
	except Exception:
		return False
	return bool(stored and stored[0][0]) and read(doctype, name, field) is None
