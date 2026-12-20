"""Transcription engines behind one interface, and the 'auto' choice by hardware."""
import platform
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from recapper.core.config import get_settings
from recapper.pipeline.base import Report
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import models


class Engine(Protocol):
    name: str
    title: str

    def available(self) -> tuple[bool, str]: ...

    def transcribe(self, wav: Path, language: str, report: Report, *, cancel=None,
                   chunks: list[dict] | None = None) -> tuple[list[Cue], str]:
        """Returns (cues, detected language)."""
        ...


@dataclass
class EngineInfo:
    name: str
    title: str
    available: bool
    detail: str


def all_engines() -> dict[str, Engine]:
    from recapper.pipeline.transcribe.faster import FasterWhisperEngine
    from recapper.pipeline.transcribe.mlx import MlxWhisperEngine
    from recapper.pipeline.transcribe.openai_api import OpenAIEngine
    from recapper.pipeline.transcribe.whisper_cpp import WhisperCppEngine
    engines: list[Engine] = [WhisperCppEngine(), MlxWhisperEngine(), FasterWhisperEngine(), OpenAIEngine()]
    return {e.name: e for e in engines}


def describe() -> list[EngineInfo]:
    out = []
    for e in all_engines().values():
        ok, detail = e.available()
        out.append(EngineInfo(e.name, e.title, ok, detail))
    return out


def auto_order() -> list[str]:
    """Best local engine for this machine first, cloud last."""
    apple = platform.system() == "Darwin" and platform.machine() == "arm64"
    nvidia = shutil.which("nvidia-smi") is not None
    if apple:
        return ["whisper_cpp", "mlx", "faster_whisper", "openai"]
    if nvidia:
        return ["faster_whisper", "whisper_cpp", "openai"]
    return ["whisper_cpp", "faster_whisper", "openai"]


def pick(choice: str = "auto") -> Engine:
    engines = all_engines()
    if choice != "auto":
        if choice not in engines:
            raise ValueError(f"Unknown engine '{choice}'. Known: {', '.join(engines)}")
        ok, detail = engines[choice].available()
        if not ok:
            raise RuntimeError(f"{engines[choice].title} is not available: {detail}")
        return engines[choice]
    for name in auto_order():
        if name in engines and engines[name].available()[0]:
            return engines[name]
    raise RuntimeError("No transcription engine is available. See the System page.")


def openai_key() -> str | None:
    key = get_settings().openai_api_key
    return key.get_secret_value() if key and key.get_secret_value() else None


__all__ = ["Engine", "EngineInfo", "all_engines", "describe", "pick", "auto_order", "models", "openai_key"]
