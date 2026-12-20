"""Which model each LLM provider uses, and the list of models a provider offers.

On the Settings page each provider has a model choice:
- "Auto": the model from .env (CLAUDE_MODEL, OPENAI_MODEL, GEMINI_MODEL, OLLAMA_MODEL). If the
  provider says that model no longer exists (HTTP 404), the app picks the newest suitable model
  from the provider's own list, remembers it, and retries (see registry.complete).
- A model name from the list: always that model, with no switching.
"""
import re
import time

import httpx

from recapper.core import db, secrets
from recapper.core.config import get_settings

_list_cache: dict[str, tuple[float, list[str]]] = {}
LIST_TTL = 600  # seconds


def _default(name: str) -> str:
    s = get_settings()
    return {"claude": s.claude_model, "openai": s.openai_model,
            "gemini": s.gemini_model, "ollama": s.ollama_model}[name]


def pinned(name: str) -> str | None:
    """The model chosen on the Settings page, or None on Auto."""
    v = db.get_setting(f"llm_model_{name}") or ""
    return None if v in ("", "auto") else v


def auto_model(name: str) -> str:
    """The model Auto uses: one picked after a 404, else the .env default."""
    healed = db.get_setting(f"llm_auto_model_{name}")
    default = _default(name)
    # A healed choice only stands while .env still names the model that failed.
    if healed and db.get_setting(f"llm_auto_from_{name}") == default:
        return healed
    return default


def effective(name: str) -> str:
    return pinned(name) or auto_model(name)


def set_choice(name: str, model: str) -> None:
    db.set_setting(f"llm_model_{name}", "" if model == "auto" else model)


def heal(name: str, failed: str) -> str | None:
    """After a 404 on Auto: pick a replacement from the provider's list and remember it."""
    best = rank(name, [m for m in list_models(name, fresh=True) if m != failed])
    if not best:
        return None
    db.set_setting(f"llm_auto_model_{name}", best)
    db.set_setting(f"llm_auto_from_{name}", _default(name))
    return best


# ------------------------------------------------------------------ provider model lists

def list_models(name: str, fresh: bool = False) -> list[str]:
    """Models the provider offers for text generation. Empty if it can't be reached."""
    at, cached = _list_cache.get(name, (0.0, []))
    if cached and not fresh and time.monotonic() - at < LIST_TTL:
        return cached
    try:
        out = _FETCH[name]()
    except (httpx.HTTPError, KeyError, ValueError):
        out = []
    if out:
        _list_cache[name] = (time.monotonic(), out)
    return out


def _gemini() -> list[str]:
    key = secrets.get("gemini_api_key")
    if not key:
        return []
    r = httpx.get("https://generativelanguage.googleapis.com/v1beta/models", params={"pageSize": 1000},
                  headers={"x-goog-api-key": key}, timeout=10)
    r.raise_for_status()
    return sorted(m["name"].removeprefix("models/") for m in r.json().get("models", [])
                  if "generateContent" in m.get("supportedGenerationMethods", [])
                  and m["name"].startswith("models/gemini"))


def _openai() -> list[str]:
    key = secrets.get("openai_api_key")
    if not key:
        return []
    r = httpx.get("https://api.openai.com/v1/models", headers={"Authorization": f"Bearer {key}"}, timeout=10)
    r.raise_for_status()
    skip = ("audio", "realtime", "transcribe", "tts", "image", "search", "embedding", "moderation", "instruct")
    return sorted(m["id"] for m in r.json().get("data", [])
                  if re.match(r"^(gpt-|o\d|chatgpt-)", m["id"]) and not any(s in m["id"] for s in skip))


def _claude() -> list[str]:
    key = secrets.get("anthropic_api_key")
    if not key:
        return []
    r = httpx.get("https://api.anthropic.com/v1/models", params={"limit": 1000},
                  headers={"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout=10)
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", [])]  # newest first, as the API returns them


def _ollama() -> list[str]:
    r = httpx.get(f"{get_settings().ollama_host.rstrip('/')}/api/tags", timeout=2)
    r.raise_for_status()
    return sorted(m["name"] for m in r.json().get("models", []))


_FETCH = {"gemini": _gemini, "openai": _openai, "claude": _claude, "ollama": _ollama}


def rank(name: str, models: list[str]) -> str | None:
    """The replacement Auto picks: the newest stable model of the same family."""
    if name == "gemini":
        # Stable Flash models only (no preview / exp / image / tts / live), newest version first,
        # full Flash before Flash-Lite at the same version.
        found = []
        for m in models:
            x = re.fullmatch(r"gemini-(\d+(?:\.\d+)?)-flash(-lite)?(-\d{3})?", m)
            if x:
                found.append((float(x.group(1)), x.group(2) is None, m))
        return max(found)[2] if found else None
    if name == "claude":
        return models[0] if models else None
    return None  # OpenAI and Ollama: no safe guess; choose a model on the Settings page
