"""OpenAI transcription of the small Opus chunks made by extract_audio (cloud backup).

Each chunk is under OpenAI's 25 MB limit; the per-chunk SRTs are shifted by the chunk's
start time and merged. Note: OpenAI says the whisper-1 timestamp path shuts down on
2027-02-26, so local engines are the main path.
"""
from pathlib import Path

import httpx

from recapper.pipeline.base import Report, StepCancelled
from recapper.pipeline.transcribe import srt
from recapper.pipeline.transcribe.engines import openai_key
from recapper.pipeline.transcribe.srt import Cue

URL = "https://api.openai.com/v1/audio/transcriptions"


class OpenAIEngine:
    name = "openai"
    title = "OpenAI Whisper API (cloud)"

    def available(self) -> tuple[bool, str]:
        return (True, "whisper-1") if openai_key() else (False, "OPENAI_API_KEY is not set")

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks: list[dict] | None = None) -> tuple[list[Cue], str]:
        if not chunks:
            raise RuntimeError("No cloud audio chunks. Run 'Extract audio' first.")
        key = openai_key()
        parts = []
        with httpx.Client(timeout=600) as client:
            for i, ch in enumerate(chunks):
                if cancel is not None and cancel.is_set():
                    raise StepCancelled()
                report(i / len(chunks), f"Uploading chunk {i + 1}/{len(chunks)}")
                path = Path(ch["path"])
                data = {"model": "whisper-1", "response_format": "srt"}
                if language not in ("", "auto"):
                    data["language"] = language
                with path.open("rb") as f:
                    r = client.post(URL, headers={"Authorization": f"Bearer {key}"}, data=data,
                                    files={"file": (path.name, f, "audio/ogg")})
                if r.status_code != 200:
                    raise RuntimeError(f"OpenAI error {r.status_code}: {r.text[:300]}")
                parts.append((float(ch["start"]), srt.parse(r.text)))
        return srt.merge_chunks(parts), language
