"""Local voice shaping and optional RVC adapter for StoryMaker.

RVC model inference is intentionally optional.  The default path is a small
FFmpeg filter chain that works offline on an 8 GB Apple Silicon Mac.  If a
user installs an RVC CLI and points ``RECAP_RVC_CLI`` and ``RECAP_RVC_MODEL``
at it, the same render request uses that adapter instead.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from recapper.services import ffmpeg

PRESETS: dict[str, dict[str, Any]] = {
    "natural": {"label": "Natural", "pitch": 0, "tempo": 1.0, "lowpass": 0, "highpass": 0, "presence": 1.0},
    "warm": {"label": "Warm", "pitch": -1, "tempo": 0.99, "lowpass": 9800, "highpass": 70, "presence": 1.05},
    "cold": {"label": "Cold", "pitch": 1, "tempo": 1.01, "lowpass": 12500, "highpass": 130, "presence": 0.96},
    "deep": {"label": "Deep", "pitch": -3, "tempo": 0.98, "lowpass": 9000, "highpass": 65, "presence": 1.04},
    "bright": {"label": "Bright", "pitch": 2, "tempo": 1.01, "lowpass": 14000, "highpass": 160, "presence": 1.02},
}


def _preset(name: str) -> tuple[str, dict[str, Any]]:
    key = name.strip().lower() or "natural"
    return (key, PRESETS.get(key, PRESETS["natural"]))


def status() -> dict[str, Any]:
    cli = os.getenv("RECAP_RVC_CLI", "").strip()
    model = os.getenv("RECAP_RVC_MODEL", "").strip()
    available = bool(cli and model and shutil.which(cli))
    cloud = os.getenv("RECAP_VOICE_ENHANCER_URL", "").strip()
    return {"available": available, "provider": "rvc" if available else "local-filter", "model_configured": bool(model),
            "cli_configured": bool(cli), "cloud_configured": bool(cloud), "memory_mode": "low-memory",
            "presets": [{"id": k, "label": v["label"]} for k, v in PRESETS.items()]}


def _rvc_convert(source: Path, output: Path, preset: str, volume: float) -> bool:
    cli = os.getenv("RECAP_RVC_CLI", "").strip()
    model = os.getenv("RECAP_RVC_MODEL", "").strip()
    if not (cli and model and shutil.which(cli)):
        return False
    command = [cli, "--model", model, "--input", str(source), "--output", str(output), "--pitch", str(PRESETS[preset]["pitch"]), "--volume", str(volume)]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=900)
    except (OSError, subprocess.SubprocessError):
        return False
    return output.is_file() and output.stat().st_size > 0


def _cloud_enhance(source: Path, output: Path, preset: str, volume: float) -> bool:
    url = os.getenv("RECAP_VOICE_ENHANCER_URL", "").strip()
    if not url:
        return False
    try:
        import httpx
        headers = {}
        token = os.getenv("RECAP_VOICE_ENHANCER_TOKEN", "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        with httpx.Client(timeout=900) as client, source.open("rb") as handle:
            response = client.post(url, headers=headers, files={"audio": (source.name, handle, "audio/wav")}, data={"preset": preset, "volume": str(volume)})
        response.raise_for_status()
        output.write_bytes(response.content)
    except Exception:
        return False
    return output.is_file() and output.stat().st_size > 0


def process(source: Path, output: Path, *, preset: str = "natural", volume: float = 1.0, provider: str = "local") -> dict[str, Any]:
    """Create a new processed audio track, never overwrite ``source``.

    The local engine uses at most one FFmpeg process and mono 44.1 kHz audio,
    keeping peak memory low.  It is a practical voice-colour fallback, not a
    claim of neural voice identity conversion.
    """
    key, settings = _preset(preset)
    level = max(0.0, min(2.0, float(volume)))
    output.parent.mkdir(parents=True, exist_ok=True)
    selected_provider = provider.strip().lower() or "local"
    if selected_provider == "cloud" and _cloud_enhance(source, output, key, level):
        return {"provider": "cloud", "preset": key, "volume": level, "output": str(output)}
    if key != "natural" and _rvc_convert(source, output, key, level):
        return {"provider": "rvc", "preset": key, "volume": level, "output": str(output)}
    filters = ["aresample=44100", "aformat=channel_layouts=mono"]
    if settings["pitch"]:
        ratio = 2 ** (float(settings["pitch"]) / 12)
        filters += [f"asetrate=44100*{ratio:.6f}", "aresample=44100", f"atempo={settings['tempo'] / ratio:.6f}"]
    else:
        filters.append(f"atempo={settings['tempo']:.6f}")
    if settings["highpass"]:
        filters.append(f"highpass=f={settings['highpass']}")
    if settings["lowpass"]:
        filters.append(f"lowpass=f={settings['lowpass']}")
    filters += ["loudnorm=I=-16:TP=-1.5:LRA=11", f"volume={level * settings['presence']:.4f}"]
    ffmpeg.run_quiet(["-i", str(source), "-vn", "-af", ",".join(filters), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(output)])
    return {"provider": "local-filter", "preset": key, "volume": level, "output": str(output)}
