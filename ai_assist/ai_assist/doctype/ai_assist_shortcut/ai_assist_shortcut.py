# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""A request somebody makes often, kept so that it is one press and not a sentence.

Each person has their own. An administrator can also keep some for everybody
on the site: the questions a company asks every morning are mostly the same
questions.

A shortcut is only ever text put in front of the assistant as the words of the
person who picked it. It gives nobody anything they could not have typed.
"""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint

LABEL_MAX = 40
PROMPT_MAX = 600
PLACES = ("Chat", "CoWork", "With a file")

# Something to be filled in each time: [customer], [amount].
BLANK = re.compile(r"\[[^\[\]\n]{1,40}\]")
_NOT_PRINTED = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def one_line(value, most):
	"""Text with nothing unprinted in it, on one line, no longer than `most`."""
	return " ".join(_NOT_PRINTED.sub("", str(value or "")).split())[:most].strip()


def tidy(value, most):
	"""A prompt: nothing unprinted, lines kept, ends trimmed, no longer than `most`."""
	lines = [" ".join(line.split()) for line in _NOT_PRINTED.sub("", str(value or "")).splitlines()]
	return "\n".join(line for line in lines if line)[:most].strip()


def has_blanks(prompt):
	return bool(BLANK.search(prompt or ""))


def may_share():
	"""True for somebody who runs this site: the people AI Assist Settings is for."""
	try:
		return bool(frappe.has_permission("AI Assist Settings", "write"))
	except Exception:
		return False


class AIAssistShortcut(Document):
	def validate(self):
		self.label = one_line(self.label, LABEL_MAX)
		self.prompt = tidy(self.prompt, PROMPT_MAX)
		if not self.label:
			frappe.throw(_("Give the shortcut a name."))
		if not self.prompt:
			frappe.throw(_("Say what the shortcut should ask."))
		if self.used_in not in PLACES:
			self.used_in = PLACES[0]
		if not self.user:
			self.user = frappe.session.user
		self.shared = 1 if cint(self.shared) else 0
		if self.shared and not may_share():
			frappe.throw(
				_("Only an administrator can share a shortcut with everyone."), frappe.PermissionError
			)
