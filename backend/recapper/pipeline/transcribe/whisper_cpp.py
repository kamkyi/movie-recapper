"""whisper.cpp (whisper-cli) with the settings proven in legacy/scripts/transcribe.sh.

- Silero VAD so whisper only hears speech (no drifting or skipped lines)
- -mc 0 stops repeated lines during music
- -ml 42 -sow gives short cues split on words, each with its own timing
- the language is detected from 30 s in the middle of the film, not the (often silent) start
On Apple Silicon whisper.cpp runs on the GPU through Metal.
"""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from recapper.core.config import get_settings
from recapper.pipeline.base import Report, StepCancelled, cancelled, run_tracked, track
from recapper.pipeline.transcribe import srt
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import ffmpeg, models

_SEGMENT = re.compile(r"^\[(\d+:\d{2}:\d{2}\.\d{3}) --> (\d+:\d{2}:\d{2}\.\d{3})\]\s*(.*)$")


class WhisperCppEngine:
    name = "whisper_cpp"
    title = "whisper.cpp (local)"
    max_len = 42

    def _cli(self) -> str | None:
        return shutil.which(get_settings().whisper_cli)

    def available(self) -> tuple[bool, str]:
        if not self._cli():
            return False, "whisper-cli not found (brew install whisper-cpp)"
        m = models.whisper_ggml()
        if not m:
            return False, f"no ggml model in {models.models_dir() / 'whisper'}"
        vad = models.vad_model()
        return True, f"{m[0].name}" + (" + Silero VAD" if vad else " (no VAD model)")

    def detect_language(self, wav: Path, model: Path, tmp: Path) -> str:
        dur = ffmpeg.duration(wav)
        mid = max(0.0, dur / 2 - 15)
        probe = tmp / "probe.wav"
        ffmpeg.run_quiet(["-ss", f"{mid:.1f}", "-t", "30", "-i", str(wav), "-ar", "16000", "-ac", "1", str(probe)])
        out = run_tracked([self._cli(), "-m", str(model), "-f", str(probe), "-l", "auto", "-dl"])
        m = re.search(r"auto-detected language: ([a-z]+)", out.stdout + out.stderr)
        return m.group(1) if m else "auto"

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks=None) -> tuple[list[Cue], str]:
        ok, detail = self.available()
        if not ok:
            raise RuntimeError(detail)
        model = models.whisper_ggml()[0]
        vad = models.vad_model()
        total = ffmpeg.duration(wav)
        with tempfile.TemporaryDirectory(prefix="recapper-wcpp-") as tmpd:
            tmp = Path(tmpd)
            if language in ("", "auto"):
                report(0.0, "Detecting language from the middle of the film")
                language = self.detect_language(wav, model, tmp)
                report(0.01, f"Language: {language}")
            out_base = tmp / "out"
            cmd = [self._cli(), "-m", str(model), "-f", str(wav), "-l", language, "-mc", "0",
                   "-ml", str(self.max_len), "-sow", "-osrt", "-of", str(out_base)]
            if vad:
                cmd += ["--vad", "-vm", str(vad)]
            proc = track(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True))
            tail: list[str] = []
            assert proc.stdout is not None
            try:
                for line in proc.stdout:
                    line = line.rstrip()
                    tail = (tail + [line])[-20:]
                    m = _SEGMENT.match(line)
                    if m and total > 0:
                        end = srt.parse_time(m.group(2).replace(".", ","))
                        report(min(end / total, 0.999), m.group(3).strip()[:120])
                    if cancel is not None and cancel.is_set():
                        raise StepCancelled()
            except BaseException:
                proc.kill()
                proc.wait()
                raise
            if proc.wait() != 0:
                if cancelled() or (cancel is not None and cancel.is_set()):
                    raise StepCancelled()
                raise RuntimeError("whisper-cli failed:\n" + "\n".join(tail[-8:]))
            return srt.read(out_base.with_suffix(".srt")), language
