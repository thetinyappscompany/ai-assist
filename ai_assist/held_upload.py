# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""The bill itself, kept with the document made from it.

A bill uploaded to be read was read and then gone: the figures went onto a
draft, and the paper they came from had to be found and attached again by
hand. Whoever checks the draft wants the bill beside it, so it is now put
there without being asked for.

The file cannot be attached at the moment it is uploaded, because the document
does not exist yet. It may be made in the same request, by the assistant a
turn or two later, or by the person pressing Save on a form filled in front of
them. So the file is held for a short while, with what was read from it, and
attached when there is something to attach it to:

- held in this site's cache, under a key made of the person's own user and a
  random token, for half an hour, a few at most for each person;
- attached once, by that same person, to a draft that is theirs: one they
  created in the last half hour, still a draft, and may write to;
- stored as a private file, so it is seen by whoever may see the document.

What is uploaded is a stranger's file. Its kind is read from its own first
bytes and from nothing it says about itself: only a PDF or a picture is kept.
Its name is used as a label and never as a path, and its ending is the one its
kind has. Nothing is written to disk until it is attached.
"""

import base64
import os
import re

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

# How long an uploaded file waits for its document, and how new that document must be.
HOLD_SECONDS = 30 * 60
# The browser stops at 14 MB. A little more here for what encoding adds.
MAX_BYTES = 15 * 1024 * 1024
# One person's uploads waiting at once. An older one gives way to a newer.
MOST_HELD = 3
MAX_NAME = 80

_TOKEN = re.compile(r"[a-f0-9]{32}")
_DATA_URL = re.compile(r"^data:[A-Za-z0-9.+/-]{1,80};base64,", re.S)


def _kind(content):
	"""(ending, type) of a file we keep, read from its first bytes. None for anything else."""
	if content[:5] == b"%PDF-":
		return "pdf", "application/pdf"
	if content[:8] == b"\x89PNG\r\n\x1a\n":
		return "png", "image/png"
	if content[:3] == b"\xff\xd8\xff":
		return "jpg", "image/jpeg"
	if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
		return "webp", "image/webp"
	if content[:6] in (b"GIF87a", b"GIF89a"):
		return "gif", "image/gif"
	return None


def _label(filename, ending):
	"""A name for the file as people will see it: theirs, cleaned, with the right ending."""
	said = os.path.basename(str(filename or "").replace("\\", "/"))
	stem = os.path.splitext(said)[0]
	stem = re.sub(r"[^A-Za-z0-9 ._()-]+", " ", stem)
	stem = " ".join(stem.split()).strip(" .")[:MAX_NAME]
	return f"{stem or 'bill'}.{ending}"


def _key(token, user=None):
	return f"ai_assist:held-upload:{user or frappe.session.user}:{token}"


def _mine():
	return f"ai_assist:held-uploads:{frappe.session.user}"


def _file(data_url, filename):
	"""(name, content) of an upload worth keeping, or (None, None)."""
	if not isinstance(data_url, str):
		return None, None
	found = _DATA_URL.match(data_url)
	# Longer than the largest file would be once encoded: not worth decoding to find out.
	if not found or len(data_url) > MAX_BYTES * 4 // 3 + 200:
		return None, None
	try:
		content = base64.b64decode(data_url[found.end() :], validate=True)
	except Exception:
		return None, None
	kind = _kind(content)
	if not kind or not content or len(content) > MAX_BYTES:
		return None, None
	return _label(filename, kind[0]), content


def hold(data_url, filename=None, read=None, message=None):
	"""Keep an uploaded bill, and what was read from it, for a while. Returns a token.

	The reading is kept even when the file is not one we attach, so the person
	can still say what to do with it. None only when there is nobody to keep it
	for or nothing to keep.
	"""
	if frappe.session.user in ("Guest", None):
		return None
	name, content = _file(data_url, filename)
	if not content and not isinstance(read, dict):
		return None

	cache = frappe.cache()
	token = frappe.generate_hash(length=32)
	cache.set_value(
		_key(token),
		{
			"name": name,
			"content": content,
			"read": read if isinstance(read, dict) else None,
			"message": str(message or "")[:8000],
		},
		expires_in_sec=HOLD_SECONDS,
	)
	# The newest few are kept. Whatever they push out is let go now, not in half an hour.
	waiting = [t for t in (cache.get_value(_mine()) or []) if isinstance(t, str)] + [token]
	for old in waiting[:-MOST_HELD]:
		cache.delete_value(_key(old))
	cache.set_value(_mine(), waiting[-MOST_HELD:], expires_in_sec=HOLD_SECONDS)
	return token


def _held(token):
	"""What this person has waiting under a token. Nobody else's, whatever the token."""
	if not isinstance(token, str) or not _TOKEN.fullmatch(token):
		return None
	held = frappe.cache().get_value(_key(token))
	return held if isinstance(held, dict) else None


def reading(token):
	"""(what was read, the request it became) for a held upload, or (None, "")."""
	held = _held(token)
	if not held or not isinstance(held.get("read"), dict):
		return None, ""
	return held["read"], held.get("message") or ""


def _their_new_draft(doctype, name):
	"""The document, when it is one this person has just made and may still change."""
	if not isinstance(doctype, str) or not isinstance(name, str) or not doctype or not name:
		return None
	if not frappe.db.exists("DocType", doctype) or cint(frappe.get_meta(doctype).istable):
		return None
	if not frappe.db.exists(doctype, name):
		return None
	doc = frappe.get_doc(doctype, name)
	if doc.owner != frappe.session.user or cint(doc.docstatus) != 0:
		return None
	if get_datetime(doc.creation) < add_to_date(now_datetime(), seconds=-HOLD_SECONDS):
		return None
	if not doc.has_permission("write"):
		return None
	return doc


def attach(token, doctype, name):
	"""Attach a held bill to the draft made from it. Returns the file's name, or None.

	None means nothing was attached and nothing was changed: the file had gone,
	was somebody else's, or the document is not this person's new draft. It is
	never a reason for the document itself to fail.
	"""
	held = _held(token)
	if not held or not held.get("content"):
		return None
	doc = _their_new_draft(doctype, name)
	if not doc:
		return None
	heard = len(frappe.local.message_log)
	try:
		frappe.db.savepoint("held_upload")
		# Allowed by the checks above: this is their own new draft and they may
		# write to it. The file itself is held to the site's own rules on size,
		# kind and how many a document may carry.
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": held["name"],
				"attached_to_doctype": doc.doctype,
				"attached_to_name": doc.name,
				"is_private": 1,
				"content": held["content"],
			}
		).insert(ignore_permissions=True)
	except Exception:
		frappe.db.rollback(save_point="held_upload")
		del frappe.local.message_log[heard:]
		frappe.log_error(
			title="An uploaded bill could not be attached", message=frappe.get_traceback()[:2000]
		)
		return None
	frappe.cache().delete_value(_key(token))
	return file.file_name


def note(filename):
	"""What is said once a bill has been attached."""
	return _("The bill you uploaded, {0}, is attached to it.").format(filename)
