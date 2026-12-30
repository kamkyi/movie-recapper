from fastapi import APIRouter, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from recapper.core import db, secrets
from recapper.llm import models as llm_models
from recapper.llm import registry
from recapper.llm import tasks as ai_tasks
from recapper.llm.base import LLMError
from recapper.pipeline import options
from recapper.pipeline.transcribe import engines
from recapper.services import face_device

router = APIRouter(prefix="/api/settings", tags=["settings"])


class SettingsIn(BaseModel):
    llm_provider: str | None = None        # auto | claude | openai | gemini | ollama
    transcribe_engine: str | None = None   # auto | whisper_cpp | mlx | faster_whisper | openai
    llm_models: dict[str, str] | None = None  # provider -> model name, or "auto"
    ai: dict[str, str] | None = None          # category -> provider or "auto", e.g. {"story": "gemini"}
    ai_scenes_ollama_model: str | None = None  # local vision model for scenes, or "auto"
    face_device: str | None = None            # auto | gpu | cpu
    defaults: dict | None = None              # app-wide project defaults; null value = built-in default


PROVIDER_KEYS = {"claude": "anthropic_api_key", "openai": "openai_api_key", "gemini": "gemini_api_key",
                 "did": "did_api_key", "pexels": "pexels_api_key", "pixabay": "pixabay_api_key"}


def keys_view() -> dict:
    """Which keys are set and where from. Never the key itself: only its last 4 characters."""
    result = {
        "backend": secrets.backend_label(),
        "keys": {prov: {"set": secrets.get(name) is not None, "hint": secrets.hint(name),
                        "source": secrets.source(name), "saved": secrets.saved(name) is not None}
                 for prov, name in PROVIDER_KEYS.items()},
    }
    gemini = secrets.get_many("gemini_api_keys", "gemini_api_key")
    result["keys"]["gemini"].update({"set": bool(gemini), "count": len(gemini),
                                      "hints": ["…" + key[-4:] if len(key) > 8 else "…" for key in gemini],
                                      "saved": bool(secrets.saved("gemini_api_keys") or secrets.saved("gemini_api_key"))})
    return result


@router.get("")
async def get_settings_view() -> dict:
    return {
        "llm": await run_in_threadpool(registry.status),
        **(await run_in_threadpool(keys_view)),
        "transcribe_engine": db.get_setting("transcribe_engine", "auto"),
        "engines": [e.__dict__ for e in await run_in_threadpool(engines.describe)],
        "ai": await run_in_threadpool(lambda: {t: ai_tasks.status(t) for t in ai_tasks.TASKS}),
        "face": await run_in_threadpool(face_device.status),
        "defaults": options.effective_defaults(),
        "builtin": options.DEFAULTS,
        "custom": options.global_defaults(),
        "categories": options.CATEGORIES,
    }


@router.put("")
async def put_settings(body: SettingsIn) -> dict:
    if body.llm_provider is not None:
        if body.llm_provider != "auto" and body.llm_provider not in registry.PROVIDERS:
            raise HTTPException(400, f"Unknown provider {body.llm_provider}")
        db.set_setting("llm_provider", body.llm_provider)
    if body.llm_models:
        for prov, model in body.llm_models.items():
            if prov not in registry.PROVIDERS:
                raise HTTPException(400, f"Unknown provider {prov}")
            model = model.strip()
            if not model or any(c.isspace() for c in model):
                raise HTTPException(400, "Bad model name")
            llm_models.set_choice(prov, model)
    if body.transcribe_engine is not None:
        if body.transcribe_engine != "auto" and body.transcribe_engine not in engines.all_engines():
            raise HTTPException(400, f"Unknown engine {body.transcribe_engine}")
        db.set_setting("transcribe_engine", body.transcribe_engine)
    for task, value in (body.ai or {}).items():
        if task not in ai_tasks.TASKS:
            raise HTTPException(400, f"Unknown category {task}")
        if value != "auto" and value not in registry.PROVIDERS:
            raise HTTPException(400, f"Unknown provider {value}")
        ai_tasks.set_choice(task, value)
    if body.ai_scenes_ollama_model is not None:
        m = body.ai_scenes_ollama_model.strip() or "auto"
        if any(c.isspace() for c in m):
            raise HTTPException(400, "Bad model name")
        db.set_setting("ai_scenes_ollama_model", m)
    if body.face_device is not None:
        if body.face_device not in face_device.CHOICES:
            raise HTTPException(400, f"face_device must be one of {', '.join(face_device.CHOICES)}")
        db.set_setting("face_device", body.face_device)
    if body.defaults:
        try:
            options.set_global_defaults(body.defaults)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
    return await get_settings_view()


@router.get("/models/{provider}")
async def provider_models(provider: str) -> dict:
    """The models this provider offers (asked live from the provider, cached for 10 minutes)."""
    if provider not in registry.PROVIDERS:
        raise HTTPException(400, f"Unknown provider {provider}")
    found = await run_in_threadpool(llm_models.list_models, provider)
    return {"models": found, "choice": llm_models.pinned(provider) or "auto",
            "auto_model": llm_models.auto_model(provider)}


class KeyIn(BaseModel):
    provider: str
    key: str


class GeminiKeysIn(BaseModel):
    keys: list[str]


@router.put("/keys")
async def save_key(body: KeyIn) -> dict:
    name = PROVIDER_KEYS.get(body.provider)
    if not name:
        raise HTTPException(400, f"Unknown provider {body.provider}")
    key = body.key.strip()
    if len(key) < 10 or any(c.isspace() for c in key):
        raise HTTPException(400, "That doesn't look like an API key")
    await run_in_threadpool(secrets.set, name, key)
    return await get_settings_view()


@router.put("/keys/gemini")
async def save_gemini_keys(body: GeminiKeysIn) -> dict:
    keys = list(dict.fromkeys(key.strip() for key in body.keys if key.strip()))
    if not keys or any(len(key) < 10 or any(c.isspace() for c in key) for key in keys):
        raise HTTPException(400, "Each Gemini API key must be non-empty and look valid")
    await run_in_threadpool(secrets.set_many, "gemini_api_keys", keys)
    return await get_settings_view()


@router.post("/keys/gemini")
async def add_gemini_keys(body: GeminiKeysIn) -> dict:
    additions = list(dict.fromkeys(key.strip() for key in body.keys if key.strip()))
    if not additions or any(len(key) < 10 or any(c.isspace() for c in key) for key in additions):
        raise HTTPException(400, "Each Gemini API key must be non-empty and look valid")
    existing = secrets.get_many("gemini_api_keys", "gemini_api_key")
    await run_in_threadpool(secrets.set_many, "gemini_api_keys", existing + additions)
    return await get_settings_view()


@router.delete("/keys/{provider}")
async def delete_key(provider: str) -> dict:
    name = PROVIDER_KEYS.get(provider)
    if not name:
        raise HTTPException(400, f"Unknown provider {provider}")
    await run_in_threadpool(secrets.delete, name)
    return await get_settings_view()


@router.delete("/keys/gemini/all")
async def delete_gemini_keys() -> dict:
    for name in ("gemini_api_keys", "gemini_api_key"):
        try:
            await run_in_threadpool(secrets.delete, name)
        except KeyError:
            pass
    return await get_settings_view()


@router.post("/llm/test")
async def test_llm(provider: str | None = None) -> dict:
    """Send one tiny request through the same auto-pick and fallback path the pipeline uses.
    With ?provider=gemini, test only that provider."""
    if provider and provider not in registry.PROVIDERS:
        raise HTTPException(400, f"Unknown provider {provider}")
    try:
        reply = await run_in_threadpool(
            lambda: registry.complete("You are a connection test.", "Reply with the single word OK.",
                                      effort="low", max_tokens=2048, chosen=provider)
        )
    except LLMError as e:
        return {"ok": False, "error": str(e)}
    return {"ok": True, "provider": reply.provider, "model": reply.model,
            "reply": reply.text.strip()[:200], "fell_back_from": reply.errors}
