# ai_assist/ai/transcribe.py
# Speech -> text for WhatsApp voice notes, via Groq's Whisper endpoint
# (OpenAI-compatible /audio/transcriptions).
#
# Why transcribe at all, rather than send audio to the model: everything
# downstream is text — the deterministic intent matcher, the tool loop, the chat
# history that makes a confirmation ("yes, create it") mean anything. A transcript
# is also what makes the chat log readable to a human later.

import frappe

from ai_assist.ai import providers, telemetry

DEFAULT_MODEL = "whisper-large-v3-turbo"

# Whisper invents fluent text from silence or noise — a tone transcribes as
# "Продолжение следует..." ("to be continued", a caption it over-learned). Pinning
# the language removes most of it, and anything with almost no letters left is
# treated as "nothing was said" rather than passed on as an instruction.
DEFAULT_LANGUAGE = "en"
MIN_MEANINGFUL_CHARS = 2


class TranscriptionError(Exception):
	pass


def _groq_key():
	"""The Groq key, whether Groq is configured for chat or only for vision."""
	provider, api_key, _, _ = providers.get_settings()
	if provider == "groq" and api_key:
		return api_key
	v_provider, v_key, _ = providers.get_vision_settings()
	if v_provider == "groq" and v_key:
		return v_key
	return ""


def available():
	return bool(_groq_key())


def transcribe(data, filename="voice.ogg", mime="audio/ogg"):
	"""Return the spoken text, or "" when nothing intelligible was said.

	Raises TranscriptionError only when the service itself failed, so a caller
	can tell "I could not hear you" apart from "transcription is broken".
	"""
	# Transcription reaches a vendor without going through providers.chat(), so
	# it needs the licence check of its own. A voice note is a billable call.
	from ai_assist.ai import licence

	licence.ensure()

	key = _groq_key()
	if not key:
		raise TranscriptionError("No Groq API key configured for transcription.")
	if not data:
		return ""

	base = providers.provider_base("groq", "https://api.groq.com/openai/v1")
	model = frappe.conf.get("ai_assist_transcribe_model") or DEFAULT_MODEL
	language = frappe.conf.get("ai_assist_transcribe_language") or DEFAULT_LANGUAGE

	t = telemetry.timer()
	try:
		resp = providers._get_session().post(
			f"{base}/audio/transcriptions",
			headers={"Authorization": f"Bearer {key}"},
			files={"file": (filename, data, mime or "audio/ogg")},
			data={"model": model, "language": language, "response_format": "verbose_json"},
			timeout=120,
		)
	except Exception as e:
		telemetry.log_call(kind="transcription", provider="groq", model=model,
			duration_ms=t.ms, status="Failed", error=str(e))
		raise TranscriptionError(str(e)[:300])
	if resp.status_code >= 400:
		telemetry.log_call(kind="transcription", provider="groq", model=model,
			duration_ms=t.ms, status="Failed", error=f"HTTP {resp.status_code}")
		raise TranscriptionError(f"HTTP {resp.status_code}: {resp.text[:200]}")

	body = resp.json()
	text = (body.get("text") or "").strip()
	# Whisper is billed by audio duration, not tokens; record the seconds it
	# reports so the row still carries what the call actually consumed.
	seconds = int(float(body.get("duration") or 0))
	telemetry.log_call(kind="transcription", provider="groq", model=model,
		prompt=f"[voice note, {seconds}s]", response=text, duration_ms=t.ms,
		usage={"prompt_tokens": seconds, "completion_tokens": 0})
	if sum(c.isalnum() for c in text) < MIN_MEANINGFUL_CHARS:
		return ""
	return text
