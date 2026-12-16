"""Tests for which inbound WhatsApp traffic may trigger an automatic reply.

Written after a live incident: a contact posting a WhatsApp *status* delivers a
message from their number, the gateway logged it as a chat, and the auto-reply
fallback messaged eight times across six contacts who had never written to us.
An auto-reply is an outbound message to a real person, so this decision gets a
test rather than only a filter in the gateway.
"""

import unittest
from unittest import mock

from ai_assist.whatsapp import api as wa


class _Msg(dict):
	"""Stands in for an AI Assist WhatsApp Message document."""

	def __getattr__(self, k):
		return self.get(k)


def _check(to_number, chat=None, is_group=0):
	with mock.patch.object(wa.frappe.db, "get_value", return_value=is_group):
		return wa._is_direct_chat(_Msg(to_number=to_number, chat=chat, instance="khan"))


class TestDirectChatOnly(unittest.TestCase):
	def test_status_posts_never_get_a_reply(self):
		# What the gateway actually recorded during the incident.
		self.assertFalse(_check("status"))

	def test_unaddressable_chats_never_get_a_reply(self):
		for to in ["", None, "status@broadcast", "newsletter", "abc", "123"]:
			self.assertFalse(_check(to), repr(to))

	def test_group_chats_do_not_get_a_reply(self):
		# A group JID is all digits, so the group flag is what excludes it.
		self.assertFalse(_check("120363024512345678", chat="CHAT-1", is_group=1))

	def test_a_real_one_to_one_chat_is_answered(self):
		# For a 1:1 chat WhatsApp names the OTHER party as the chat, so to_number
		# is their number — never this instance's own. A guard that compares the
		# two blocks every genuine message; that bug is what this asserts against.
		self.assertTrue(_check("2207122480", chat="CHAT-2", is_group=0))
		self.assertTrue(_check("2206084445"))
		self.assertTrue(_check("97433966089"))
