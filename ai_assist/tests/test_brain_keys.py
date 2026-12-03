# Copyright (c) 2026, The Tiny App Company and contributors
# For license information, please see license.txt

"""Handing over a person's key when the control plane says it has none.

The control plane reads this site as the person asking, with that person's own
key, and refuses rather than use anybody else's. This site remembers for a day
that it has registered someone. The two can disagree: a key removed upstream
leaves our note behind. When they do, the right answer is to hand the key over
again and ask once more, not to show the person an error they can do nothing
about, and never to ask again in a loop.
"""

import json
import unittest
from unittest import mock

from ai_assist.ai import brain

CONF = {"url": "https://control.invalid", "site": "s", "token": "t"}
ASK = {"message": "hello", "context": json.dumps({"user": "asha@example.com"})}


def _response(status, body):
	r = mock.Mock()
	r.ok = status < 400
	r.status_code = status
	r.json.return_value = body
	return r


NO_KEY = _response(409, {"message": {"ok": False, "reconnect": True,
                                     "error": "AI Assist has no working key for asha@example.com."}})
NO_KEY_RAISED = _response(417, {"exc_type": "ErpNotConnected", "_server_messages": "[]"})
ANSWER = _response(200, {"message": {"ok": True, "reply": "Hello."}})


class TestAKeyIsHandedOverWhenAskedFor(unittest.TestCase):
	def _call(self, *responses):
		registered, forgotten = [], []
		with mock.patch.object(brain, "_conf", return_value=CONF), \
		     mock.patch("requests.post", side_effect=list(responses)) as post, \
		     mock.patch.object(brain, "register_user", side_effect=registered.append), \
		     mock.patch.object(brain, "forget_user", side_effect=forgotten.append):
			try:
				out = brain._call("ai_assist_control.api.ask", dict(ASK))
			except brain.BrainError as e:
				out = e
		return out, post.call_count, registered, forgotten

	def test_the_key_is_registered_and_the_question_asked_again(self):
		out, posts, registered, forgotten = self._call(NO_KEY, ANSWER)
		self.assertEqual(out, {"ok": True, "reply": "Hello."})
		self.assertEqual(posts, 2)
		self.assertEqual(registered, ["asha@example.com"])
		# The stale note goes first, or register_user would trust it and do nothing.
		self.assertEqual(forgotten, ["asha@example.com"])

	def test_the_other_endpoints_say_it_differently_and_are_heard_too(self):
		out, posts, registered, _ = self._call(NO_KEY_RAISED, ANSWER)
		self.assertEqual(out, {"ok": True, "reply": "Hello."})
		self.assertEqual((posts, registered), (2, ["asha@example.com"]))

	def test_it_asks_again_once_and_only_once(self):
		out, posts, registered, _ = self._call(NO_KEY, NO_KEY, ANSWER)
		self.assertIsInstance(out, brain.BrainError)
		self.assertEqual((posts, len(registered)), (2, 1))

	def test_a_key_that_cannot_be_registered_is_an_error_not_a_loop(self):
		with mock.patch.object(brain, "_conf", return_value=CONF), \
		     mock.patch("requests.post", side_effect=[NO_KEY, ANSWER]) as post, \
		     mock.patch.object(brain, "forget_user"), \
		     mock.patch.object(brain, "register_user", side_effect=brain.BrainError("Not permitted.")):
			with self.assertRaises(brain.BrainError):
				brain._call("ai_assist_control.api.ask", dict(ASK))
		self.assertEqual(post.call_count, 1)

	def test_an_ordinary_refusal_is_not_retried(self):
		refused = _response(402, {"message": {"ok": False, "error": "This site has run out of credits."}})
		out, posts, registered, _ = self._call(refused, ANSWER)
		self.assertIsInstance(out, brain.BrainError)
		self.assertIn("credits", str(out))
		self.assertEqual((posts, registered), (1, []))

	def test_a_call_made_for_nobody_has_no_key_to_hand_over(self):
		with mock.patch.object(brain, "_conf", return_value=CONF), \
		     mock.patch("requests.post", side_effect=[NO_KEY, ANSWER]) as post, \
		     mock.patch.object(brain, "register_user") as register:
			with self.assertRaises(brain.BrainError):
				brain._call("ai_assist_control.api.erp_state", {})
		self.assertEqual(post.call_count, 1)
		self.assertFalse(register.called)
