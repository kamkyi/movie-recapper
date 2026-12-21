"""Which AI does which job, chosen per category on the Settings page.

story   planning the recap, writing / rewriting the narration, story checks.
        Auto: Gemini, then Claude (cloud models write the best stories). Only if neither has a key:
        OpenAI, then the local LLM (Ollama).
scenes  describing what happens in each scene (vision). Auto: the local vision model on this
        computer's hardware (Ollama with e.g. qwen2.5vl / llava / gemma3) when one is installed and
        running, else Gemini, Claude, OpenAI.

Scene *cuts* are always found locally (PySceneDetect); this module is only about the AI.
"""
from dataclasses import dataclass

from recapper.core import db
from recapper.llm.base import Provider


@dataclass(frozen=True)
class Task:
    name: str
    title: str
    auto: tuple[str, ...]          # Auto order
    fallback: tuple[str, ...]      # tried on Auto only if nothing in `auto` is configured
    vision: bool = False


TASKS: dict[str, Task] = {
    "story": Task("story", "Story writing and rewriting", ("gemini", "claude"), ("openai", "ollama")),
    "scenes": Task("scenes", "Scene understanding (vision)", ("ollama", "gemini", "claude", "openai"), (),
                   vision=True),
}

VISION_HINTS = ("llava", "vision", "gemma3", "vl", "minicpm-v", "moondream", "llama4", "mistral-small3")


def choice(task: str) -> str:
    """'auto' or a provider name. Story falls back to the old single 'llm_provider' setting."""
    c = db.get_setting(f"ai_{task}")
    if not c and task == "story":
        c = db.get_setting("llm_provider")
    return c or "auto"


def set_choice(task: str, value: str) -> None:
    db.set_setting(f"ai_{task}", value)


def ollama_vision_choice() -> str:
    return db.get_setting("ai_scenes_ollama_model") or "auto"


def ollama_vision_model() -> str | None:
    """The local vision model for scenes: the one picked in Settings, else the first installed one."""
    from recapper.llm import models as llm_models
    picked = ollama_vision_choice()
    if picked != "auto":
        return picked
    try:
        installed = llm_models.list_models("ollama")
    except Exception:
        return None
    return next((m for m in installed if any(h in m.lower() for h in VISION_HINTS)), None)


def providers(task: str) -> dict[str, Provider]:
    """The providers for a task; for scenes, Ollama runs the local vision model instead of the text model."""
    from recapper.llm.ollama import OllamaProvider
    from recapper.llm.registry import PROVIDERS
    if not TASKS[task].vision:
        return PROVIDERS
    out = dict(PROVIDERS)
    model = ollama_vision_model() if PROVIDERS["ollama"].configured() else None
    out["ollama"] = OllamaProvider(model=model, vision_only=True)
    return out


def candidates(task: str) -> list[Provider]:
    t = TASKS[task]
    provs = providers(task)

    def usable(name: str) -> bool:
        p = provs.get(name)
        return bool(p and p.configured() and (not t.vision or getattr(p, "vision", False)))

    c = choice(task)
    if c != "auto":
        return [provs[c]] if usable(c) else []
    found = [provs[n] for n in t.auto if usable(n)]
    return found or [provs[n] for n in t.fallback if usable(n)]


def status(task: str) -> dict:
    t = TASKS[task]
    cands = candidates(task)
    provs = providers(task)
    return {
        "task": task, "title": t.title, "choice": choice(task), "auto_order": list(t.auto + t.fallback),
        "active": cands[0].name if cands else None,
        "active_model": cands[0].model() if cands else None,
        "chain": [p.name for p in cands],
        "options": [{"name": n, "title": provs[n].title, "configured": provs[n].configured(),
                     "usable": bool(provs[n].configured() and (not t.vision or getattr(provs[n], "vision", False))),
                     "model": provs[n].model()} for n in provs],
        **({"ollama_model_choice": ollama_vision_choice(), "ollama_model": provs["ollama"].model() or None}
           if t.vision else {}),
    }
