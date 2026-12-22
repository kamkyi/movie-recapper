"""Gemini text-to-speech: a voice that can act. The style is sent apart from the text, so it is never read aloud."""
import base64
import time
from pathlib import Path

import httpx

from recapper.core import secrets
from recapper.core.config import get_settings

URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
RETRY_WAITS = (5, 20, 45)       # seconds; the free tier has a limit per minute

# Google's voice names and its one-word description of each.
VOICES = {
    "Zephyr": "bright", "Puck": "upbeat", "Charon": "informative", "Kore": "firm", "Fenrir": "excitable",
    "Leda": "youthful", "Orus": "firm", "Aoede": "breezy", "Callirrhoe": "easy-going", "Autonoe": "bright",
    "Enceladus": "breathy", "Iapetus": "clear", "Umbriel": "easy-going", "Algieba": "smooth", "Despina": "smooth",
    "Erinome": "clear", "Algenib": "gravelly", "Rasalgethi": "informative", "Laomedeia": "upbeat", "Achernar": "soft",
    "Alnilam": "firm", "Schedar": "even", "Gacrux": "mature", "Pulcherrima": "forward", "Achird": "friendly",
    "Zubenelgenubi": "casual", "Vindemiatrix": "gentle", "Sadachbia": "lively", "Sadaltager": "knowledgeable",
    "Sulafat": "warm",
}


class GeminiVoiceError(RuntimeError):
    pass


def model() -> str:
    return get_settings().gemini_tts_model


def speak(text: str, out: Path, voice: str, style: str) -> None:
    """Write the spoken text to out (WAV). Raises GeminiVoiceError with a message fit for the user."""
    key = secrets.get("gemini_api_key")
    if not key:
        raise GeminiVoiceError("The Gemini voice needs a Gemini API key (Settings → AI keys & models)")
    body = {
        "model": model(),
        "input": [{"type": "user_input", "content": [
            {"type": "text", "text": text, "annotations": [{"type": "speech_metadata", "style": style}]}]}],
        "response_format": {"type": "audio"},
        "generation_config": {"speech_config": [{"voice": voice}]},
    }
    for wait in (*RETRY_WAITS, None):
        try:
            r = httpx.post(URL, json=body, timeout=180, headers={"x-goog-api-key": key})
        except httpx.HTTPError as e:
            if wait is None:
                raise GeminiVoiceError(f"Gemini voice: connection failed: {type(e).__name__}") from e
        else:
            if r.status_code not in (429, 500, 503) or wait is None:
                break
        time.sleep(wait)
    if r.status_code == 429:
        raise GeminiVoiceError("Gemini voice: usage limit reached. Finished lines are kept: run 'Voice' again later")
    if r.status_code != 200:
        raise GeminiVoiceError(f"Gemini voice: HTTP {r.status_code}: {r.text[:300]}")
    try:
        audio = [c["data"] for s in r.json().get("steps") or [] if s.get("type") == "model_output"
                 for c in s.get("content") or [] if c.get("type") == "audio" and c.get("data")]
        data = base64.b64decode(audio[-1]) if audio else b""
    except (ValueError, AttributeError, KeyError, TypeError) as e:
        raise GeminiVoiceError("Gemini voice: the reply could not be read") from e
    if not data.startswith(b"RIFF"):
        raise GeminiVoiceError("Gemini voice: the reply had no sound in it (possibly blocked)")
    out.write_bytes(data)
