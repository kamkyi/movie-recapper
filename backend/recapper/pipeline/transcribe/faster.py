"""faster-whisper (CTranslate2): NVIDIA GPU on Linux, CPU elsewhere."""
import shutil
from pathlib import Path

from recapper.pipeline.base import Report, StepCancelled
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import ffmpeg, models


class FasterWhisperEngine:
    name = "faster_whisper"
    title = "faster-whisper (NVIDIA / CPU)"

    def _model(self) -> str:
        cached = models.hf_cached("Systran/faster-whisper")
        for size in ("large-v3", "medium", "small", "base"):
            for repo in cached:
                if repo.endswith(size):
                    return size
        # Nothing cached: medium in int8 is the most that fits a 2 GB card.
        return "medium"

    def available(self) -> tuple[bool, str]:
        if not models.has_module("faster_whisper"):
            return False, "not installed (uv sync --extra nvidia)"
        return True, f"model {self._model()}"

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks=None) -> tuple[list[Cue], str]:
        from faster_whisper import WhisperModel  # optional dependency

        cuda = shutil.which("nvidia-smi") is not None
        size = self._model()
        report(0.01, f"Loading faster-whisper {size} on {'GPU' if cuda else 'CPU'}")
        model = WhisperModel(size, device="cuda" if cuda else "cpu", compute_type="int8")
        total = ffmpeg.duration(wav)
        segments, info = model.transcribe(
            str(wav), language=None if language in ("", "auto") else language,
            vad_filter=True, condition_on_previous_text=False,
        )
        cues = []
        for seg in segments:  # a generator: transcription happens while we iterate
            if cancel is not None and cancel.is_set():
                raise StepCancelled()
            if seg.text.strip():
                cues.append(Cue(seg.start, seg.end, seg.text.strip()))
            if total:
                report(min(seg.end / total, 0.999), seg.text.strip()[:120])
        return cues, info.language
