"""Tests for voice-note transcription.

The guard here is not pedantry: Whisper invents fluent text from silence or
noise (a plain tone transcribes as "Продолжение следует..."), and this transcript
is fed to an agent that can create records. Anything that is not clearly speech
must come back empty so the caller asks again instead of acting on a guess.
"""

import unittest
from unittest import mock

from ai_assist.ai import transcribe as T


class _Resp:
	status_code = 200

	def __init__(self, payload):
		self._payload = payload

	def json(self):
		return self._payload


def _with_text(text):
	"""Patch out the HTTP call so these tests never touch the network."""
	session = mock.Mock()
	session.post.return_value = _Resp({"text": text})
	return mock.patch.object(T.providers, "_get_session", return_value=session)


class TestTranscribe(unittest.TestCase):
	def setUp(self):
		self.key = mock.patch.object(T, "_groq_key", return_value="test-key")
		self.key.start()
		self.addCleanup(self.key.stop)

	def test_speech_is_returned(self):
		with _with_text(" How many customers do we have? "):
			self.assertEqual(
				T.transcribe(b"audio"), "How many customers do we have?"
			)

	def test_non_speech_artifacts_are_rejected(self):
		# What Whisper actually returns for silence, a tone, or a short breath.
		for junk in [" .", "...", " ", "", "  -  "]:
			with _with_text(junk):
				self.assertEqual(T.transcribe(b"audio"), "", repr(junk))

	def test_empty_audio_is_not_sent_to_the_service(self):
		with _with_text("should not be used") as patched:
			self.assertEqual(T.transcribe(b""), "")
			patched.return_value.post.assert_not_called()

	def test_missing_key_is_an_error_not_a_silent_empty(self):
		with mock.patch.object(T, "_groq_key", return_value=""):
			with self.assertRaises(T.TranscriptionError):
				T.transcribe(b"audio")

	def test_service_failure_raises(self):
		session = mock.Mock()
		resp = _Resp({})
		resp.status_code = 500
		resp.text = "upstream exploded"
		session.post.return_value = resp
		with mock.patch.object(T.providers, "_get_session", return_value=session):
			with self.assertRaises(T.TranscriptionError):
				T.transcribe(b"audio")

	def test_language_is_pinned(self):
		"""Pinning the language is what stops cross-language hallucination."""
		with _with_text("hello") as patched:
			T.transcribe(b"audio")
			sent = patched.return_value.post.call_args.kwargs["data"]
			self.assertEqual(sent["language"], T.DEFAULT_LANGUAGE)
			self.assertEqual(sent["response_format"], "verbose_json")
