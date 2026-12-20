"""Find model files already on disk, so nothing is downloaded twice."""
import importlib.util
import shutil
from pathlib import Path

from recapper.core.config import get_settings
from recapper.core.paths import models_dir

HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"


def whisper_ggml() -> list[Path]:
    """whisper.cpp models, largest (best) first."""
    found = sorted((models_dir() / "whisper").glob("ggml-*.bin"), key=lambda p: p.stat().st_size, reverse=True)
    return [p for p in found if "silero" not in p.name]


def vad_model() -> Path | None:
    hits = sorted((models_dir() / "vad").glob("ggml-silero*.bin"))
    return hits[-1] if hits else None


def face_model() -> Path | None:
    p = models_dir() / "face" / "blaze_face_full_range.tflite"
    return p if p.is_file() else None


def hf_cached(prefix: str) -> list[str]:
    """Hugging Face repos in the local cache whose name starts with prefix, e.g. 'mlx-community/whisper'."""
    if not HF_CACHE.is_dir():
        return []
    org, _, name = prefix.partition("/")
    repos = []
    for d in HF_CACHE.glob(f"models--{org}--{name}*"):
        if any((d / "snapshots").glob("*/*")):
            repos.append(d.name.removeprefix("models--").replace("--", "/", 1))
    return sorted(repos)


def has_module(name: str) -> bool:
    return importlib.util.find_spec(name) is not None


def inventory() -> dict:
    def size(p: Path | None):
        return {"path": str(p), "mb": round(p.stat().st_size / 1e6, 1)} if p else None

    return {
        "models_dir": str(models_dir()),
        "whisper_cpp": {
            "cli": shutil.which(get_settings().whisper_cli),
            "models": [size(p) for p in whisper_ggml()],
            "vad": size(vad_model()),
        },
        "mlx_whisper": {"installed": has_module("mlx_whisper"),
                        "cached": hf_cached("mlx-community/whisper")},
        "faster_whisper": {"installed": has_module("faster_whisper"),
                           "cached": hf_cached("Systran/faster-whisper")},
        "face": size(face_model()),
        "edge_tts": has_module("edge_tts"),
        "mediapipe": has_module("mediapipe"),
    }
