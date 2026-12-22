"""faster-whisper (CTranslate2): NVIDIA GPU on Linux, CPU elsewhere."""
import shutil
from pathlib import Path

from recapper.pipeline.base import Report, StepCancelled
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import ffmpeg, models

# Whisper parameters (millions), to check that a model fits the GPU's memory.
PARAMS_M = {"large-v3": 1550, "medium": 769, "small": 244, "base": 74}
# Best first. int8 needs an NVIDIA GPU of compute capability 6.1+ (Pascal / GTX 10xx or newer) and
# float16 7.0+; older cards such as the GTX 950M (Maxwell, 5.0) only run float32.
GPU_TYPES = ("int8_float16", "float16", "int8", "int8_float32", "float32")
BYTES = {"int8_float16": 1, "int8": 1, "int8_float32": 1, "float16": 2, "float32": 4}


def _vram_mb() -> int:
    import subprocess
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.total", "--format=csv,noheader,nounits"],
                             capture_output=True, text=True, timeout=10).stdout
        return int(float(out.split()[0]))
    except (OSError, ValueError, IndexError, subprocess.TimeoutExpired):
        return 0


def load_cuda_libs() -> bool:
    """Load CUDA 12 cuBLAS / cuDNN from the nvidia-*-cu12 pip packages (the 'nvidia' extra), so the GPU
    works without a system CUDA toolkit or LD_LIBRARY_PATH. True if cuBLAS is loadable."""
    import ctypes
    import glob
    import site
    roots = [d for d in site.getsitepackages() + [site.getusersitepackages()] if d]
    found = False
    for lib in ("cublas/lib/libcublasLt.so.12", "cublas/lib/libcublas.so.12", "cudnn/lib/libcudnn*.so.9"):
        for root in roots:
            for path in sorted(glob.glob(f"{root}/nvidia/{lib}")):
                try:
                    ctypes.CDLL(path, mode=ctypes.RTLD_GLOBAL)
                    found = found or "libcublas.so" in path
                except OSError:
                    pass
    if not found:
        try:
            ctypes.CDLL("libcublas.so.12", mode=ctypes.RTLD_GLOBAL)   # a system CUDA toolkit
            found = True
        except OSError:
            pass
    return found


def pick_device(size: str) -> tuple[str, str, str]:
    """(device, compute_type, why): the GPU with the best type it supports if the model fits, else CPU int8."""
    if not shutil.which("nvidia-smi"):
        return "cpu", "int8", "no NVIDIA GPU"
    import ctranslate2
    try:
        if ctranslate2.get_cuda_device_count() < 1:
            return "cpu", "int8", "CUDA not usable"
        supported = ctranslate2.get_supported_compute_types("cuda")
    except Exception as e:
        return "cpu", "int8", f"CUDA not usable ({e})"
    if not load_cuda_libs():
        return "cpu", "int8", "CUDA 12 libraries missing (run ./build-no-cache.sh)"
    ct = next((t for t in GPU_TYPES if t in supported), None)
    if not ct or ct == "float32":
        # Maxwell and older (e.g. GTX 950M, compute 5.0): no int8/float16 here, and the prebuilt
        # CTranslate2 GPU kernels fail on them ("invalid device"). The CPU in int8 is the fast path.
        return "cpu", "int8", "GPU too old for int8/float16 (needs GTX 10xx or newer)"
    need = PARAMS_M.get(size, 769) * BYTES[ct] * 1.1 + 400      # weights + working memory, in MB
    vram = _vram_mb()
    if vram and need > vram:
        return "cpu", "int8", f"{size} in {ct} needs ~{need / 1024:.1f} GB, the GPU has {vram / 1024:.1f} GB"
    return "cuda", ct, f"GPU, {ct}"


def _read_wav(wav: Path):
    """16 kHz mono PCM WAV (made by extract_audio) -> float32 samples. Skips PyAV, whose newer
    versions break faster-whisper's own decoder (open() got an unexpected keyword 'metadata_errors')."""
    import wave

    import numpy as np
    with wave.open(str(wav), "rb") as w:
        if w.getsampwidth() == 2 and w.getnchannels() == 1 and w.getframerate() == 16000:
            return np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16).astype(np.float32) / 32768.0
    return str(wav)     # anything else: let faster-whisper decode it


class FasterWhisperEngine:
    name = "faster_whisper"
    title = "faster-whisper (NVIDIA / CPU)"

    def _cached(self) -> str | None:
        cached = models.hf_cached("Systran/faster-whisper")
        for size in ("large-v3", "medium", "small", "base"):
            for repo in cached:
                if repo.endswith(size):
                    return size
        return None

    def _model(self) -> str:
        """The best model on disk, else the one from models.json (downloaded on first use)."""
        entry = models.configured("faster-whisper")
        # Default: medium in int8 is the most that fits a 2 GB card.
        return self._cached() or (entry.model.removeprefix("Systran/faster-whisper-") if entry else "medium")

    def available(self) -> tuple[bool, str]:
        if not models.has_module("faster_whisper"):
            return False, "not installed (uv sync --extra nvidia)"
        entry = models.configured("faster-whisper")
        if entry and entry.pull is False and not self._cached():
            return False, "no model on disk, and faster-whisper is off in models.json"
        return True, f"model {self._model()}"

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks=None) -> tuple[list[Cue], str]:
        from faster_whisper import WhisperModel  # optional dependency

        size = self._model()
        device, ctype, why = pick_device(size)
        audio = _read_wav(wav)
        total = ffmpeg.duration(wav)
        try:
            return self._run(WhisperModel, size, device, ctype, why, audio, total, language, report, cancel)
        except StepCancelled:
            raise
        except Exception as e:      # CUDA out of memory / driver trouble: do it on the CPU instead
            if device == "cpu":
                raise
            report(0.01, f"GPU failed ({str(e)[:120]}); continuing on the CPU")
            return self._run(WhisperModel, size, "cpu", "int8", "GPU failed", audio, total, language, report, cancel)

    def _run(self, WhisperModel, size, device, ctype, why, audio, total, language, report, cancel):
        report(0.01, f"Loading faster-whisper {size} on {device.upper()} ({ctype}; {why})")
        model = WhisperModel(size, device=device, compute_type=ctype)
        segments, info = model.transcribe(
            audio, language=None if language in ("", "auto") else language,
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
