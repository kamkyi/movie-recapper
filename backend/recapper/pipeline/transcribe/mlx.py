"""mlx-whisper on the Apple GPU, using a model already in the Hugging Face cache."""
from pathlib import Path

from recapper.pipeline.base import Report
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import models


class MlxWhisperEngine:
    name = "mlx"
    title = "mlx-whisper (Apple GPU)"

    def _repo(self) -> str | None:
        cached = models.hf_cached("mlx-community/whisper")
        # Prefer the biggest cached model: large > turbo > medium > small > base > tiny.
        for size in ("large-v3", "turbo", "large", "medium", "small", "base", "tiny"):
            for repo in cached:
                if size in repo:
                    return repo
        return cached[0] if cached else None

    def available(self) -> tuple[bool, str]:
        if not models.has_module("mlx_whisper"):
            return False, "not installed (set mlx-whisper to true in models.json, then ./build.sh)"
        repo = self._repo()
        return (True, repo) if repo else (False, "no mlx-community/whisper-* model in the HF cache")

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks=None) -> tuple[list[Cue], str]:
        import mlx_whisper  # optional dependency

        repo = self._repo()
        report(0.02, f"Transcribing with {repo} (no live progress from mlx-whisper)")
        result = mlx_whisper.transcribe(
            str(wav), path_or_hf_repo=repo,
            language=None if language in ("", "auto") else language,
            condition_on_previous_text=False, word_timestamps=False,
        )
        cues = [Cue(float(s["start"]), float(s["end"]), s["text"].strip())
                for s in result.get("segments", []) if s.get("text", "").strip()]
        return cues, result.get("language") or language
