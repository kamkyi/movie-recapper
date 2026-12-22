"""Find model files already on disk, so nothing is downloaded twice."""
import importlib.util
import shutil
from pathlib import Path

from recapper.core.config import get_settings
from recapper.core.paths import models_dir
from recapper.services import model_file

HF_CACHE = Path.home() / ".cache" / "huggingface" / "hub"


def configured(kind: str, key: str | None = None) -> model_file.Entry | None:
    """The models.json entry of this type (and name), preferring one that is not switched off."""
    try:
        hits = [e for e in model_file.load() if e.type == kind and key in (None, e.key)]
    except model_file.ModelFileError:
        return None         # the build scripts report a broken file; the app keeps its defaults
    return next((e for e in hits if e.pull is not False), hits[0] if hits else None)


def whisper_ggml() -> list[Path]:
    """whisper.cpp models, largest (best) first."""
    found = sorted((models_dir() / "whisper").glob("ggml-*.bin"), key=lambda p: p.stat().st_size, reverse=True)
    return [p for p in found if "silero" not in p.name]


def vad_model() -> Path | None:
    hits = sorted((models_dir() / "vad").glob("ggml-silero*.bin"))
    return hits[-1] if hits else None


FACE_URL = ("https://storage.googleapis.com/mediapipe-models/face_detector/"
            "blaze_face_full_range/float16/latest/blaze_face_full_range.tflite")


def face_model() -> Path | None:
    p = models_dir() / "face" / "blaze_face_full_range.tflite"
    return p if p.is_file() else None


def ensure_face_model() -> Path:
    """The MediaPipe face model, downloaded once (about 1 MB) if it is not on disk yet."""
    found = face_model()
    if found:
        return found
    entry = configured("file", "face-detector")
    if entry and entry.pull is False:
        raise FileNotFoundError('Face model missing and "face-detector" is off in models.json. '
                                "Set its pull to true, then run ./build.sh --models.")
    import urllib.request
    dst = models_dir() / "face" / "blaze_face_full_range.tflite"
    dst.parent.mkdir(parents=True, exist_ok=True)
    part = dst.with_name(dst.name + ".part")
    try:
        with urllib.request.urlopen(FACE_URL, timeout=60) as r, part.open("wb") as f:
            shutil.copyfileobj(r, f)
        if part.stat().st_size < 100_000:
            raise OSError("download too small")
        part.replace(dst)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise FileNotFoundError(f"Face model missing and the download failed ({e}). Put "
                                f"blaze_face_full_range.tflite in {dst.parent} (see README).") from e
    return dst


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
