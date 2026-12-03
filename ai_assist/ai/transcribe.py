# ai_assist/ai/transcribe.py
# Speech -> text for WhatsApp voice notes, transcribed upstream.
#
# Why transcribe at all, rather than send audio to the model: everything
# downstream is text — the intent matcher, the tool loop, the chat history that
# makes a confirmation ("yes, create it") mean anything. A transcript is also
# what makes the chat log readable to a human later.
#
# This used to call a speech service from here, which meant that service's key
# had to be stored on this site for it. It is not this site's key, and anyone
# who is Administrator here could read it, so the call moved to the control
# plane along with everything else that needs a key.

import base64

import frappe


class TranscriptionError(Exception):
	"""The service failed, as opposed to nothing intelligible being said."""


def available():
	"""Whether this site can have a voice note transcribed at all."""
	from ai_assist.ai import licence

	return bool(licence.check().get("ok"))


def transcribe(data, filename="voice.ogg", mime="audio/ogg", language=None):
	"""Return the spoken text, or "" when nothing intelligible was said.

	`language` is the one the speaker is known to use, when their entry on the
	team list says. It is a help to whoever listens, not an order: someone set
	to Marathi who sends a note in English is still heard in English.

	Raises TranscriptionError only when the service itself failed, so a caller
	can tell "I could not hear you" apart from "transcription is broken".
	"""
	if not data:
		return ""
	from ai_assist.ai import brain

	try:
		out = brain.hear(base64.b64encode(data).decode(), filename=filename, mime=mime,
		                 language=language)
	except Exception as e:
		raise TranscriptionError(str(e)[:300])
	return out.get("text") or ""
