"""Pick an LLM provider automatically from the keys that are set.

- LLM_PROVIDER=auto (or the Settings page on "Auto"): use the first configured provider in
  LLM_PRIORITY order (default claude, openai, gemini, ollama). If a call fails, try the next.
- A pinned provider (e.g. "gemini") is used alone, with no fallback.
- With nothing configured the app runs in "Algorithm only" mode: no story or narration
  writing, just highlight cuts.
"""
import logging
from dataclasses import dataclass

from recapper.core import db
from recapper.core.config import get_settings
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError, Provider
from recapper.llm.claude import ClaudeProvider
from recapper.llm.gemini import GeminiProvider
from recapper.llm.ollama import OllamaProvider
from recapper.llm.openai import OpenAIProvider

log = logging.getLogger("recapper.llm")

PROVIDERS: dict[str, Provider] = {p.name: p for p in
                                  (ClaudeProvider(), OpenAIProvider(), GeminiProvider(), OllamaProvider())}


def mode() -> str:
    """'auto' or a provider name. The Settings page overrides .env."""
    return db.get_setting("llm_provider") or get_settings().llm_provider or "auto"


def priority() -> list[str]:
    order = [p.strip() for p in get_settings().llm_priority.split(",") if p.strip() in PROVIDERS]
    return order + [p for p in PROVIDERS if p not in order]


def candidates(providers: dict[str, Provider] | None = None, chosen: str | None = None,
               order: list[str] | None = None) -> list[Provider]:
    """Providers to try, in order."""
    providers = providers or PROVIDERS
    chosen = chosen or mode()
    if chosen != "auto":
        p = providers.get(chosen)
        return [p] if p and p.configured() else []
    return [providers[n] for n in (order or priority()) if n in providers and providers[n].configured()]


def status() -> dict:
    cands = candidates()
    return {
        "mode": mode(),
        "priority": priority(),
        "active": cands[0].name if cands else None,
        "algorithm_only": not cands,
        "providers": [{"name": p.name, "title": p.title, "configured": p.configured(), "model": p.model(),
                       "model_choice": llm_models.pinned(p.name) or "auto",
                       "auto_model": llm_models.auto_model(p.name)}
                      for p in PROVIDERS.values()],
    }


@dataclass
class Reply:
    text: str
    provider: str
    model: str
    errors: list[str]


def complete(system: str, user: str, json_schema: dict | None = None, *, effort: str = "medium",
             max_tokens: int = 16000, providers: dict[str, Provider] | None = None,
             chosen: str | None = None, order: list[str] | None = None,
             images: list[bytes] | None = None, task: str | None = None,
             skip: tuple[str, ...] = ()) -> Reply:
    if task:     # per-category choice from the Settings page (recapper.llm.tasks)
        from recapper.llm import tasks
        cands = tasks.candidates(task)
    else:
        cands = candidates(providers, chosen, order)
    cands = [p for p in cands if p.name not in skip]     # e.g. one that keeps returning bad JSON
    if images:
        cands = [p for p in cands if getattr(p, "vision", False)]
        if not cands:
            raise LLMError("No configured LLM can look at pictures")
    if not cands:
        raise LLMError("No LLM is configured (Algorithm only mode). Add an API key in Settings.")
    errors = []
    for p in cands:
        def call():
            return (p.complete(system, user, json_schema, effort=effort, max_tokens=max_tokens, images=images)
                    if images else p.complete(system, user, json_schema, effort=effort, max_tokens=max_tokens))
        try:
            return Reply(call(), p.name, p.model(), errors)
        except LLMError as e:
            failed = p.model()
            # On Auto, a retired model (HTTP 404) is swapped for the newest one the provider offers.
            if ("HTTP 404" in str(e) and providers is None and not llm_models.pinned(p.name)
                    and not getattr(p, "_vision_only", False)):
                new = llm_models.heal(p.name, failed)
                if new:
                    log.warning("LLM %s: model %s is gone, switching Auto to %s", p.name, failed, new)
                    try:
                        return Reply(call(), p.name, p.model(), errors + [f"{p.name}: {failed} unavailable, switched to {new}"])
                    except LLMError as e2:
                        e = e2
            log.warning("LLM %s failed: %s", p.name, e)
            errors.append(f"{p.name}: {e}")
    raise LLMError("All LLM providers failed: " + " | ".join(errors))
