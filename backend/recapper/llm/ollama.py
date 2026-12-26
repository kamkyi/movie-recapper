"""A local model through Ollama."""
import time

import base64

import httpx

from recapper.core.config import get_settings
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError

# Ollama keeps about 155 MB in memory for every picture it has seen, up to 8 GB: more than a small computer has, so
# the model crashed after some 50 pictures. Unloading it now and then frees that memory; loading takes a few seconds.
UNLOAD_EVERY = 10
_pictures = 0

_reach_cache: dict[str, tuple[float, bool]] = {}


class OllamaProvider:
    name = "ollama"
    title = "Ollama (local)"

    def __init__(self, model: str | None = None, vision_only: bool = False, thinking: bool | None = None,
                 context_tokens: int | None = None, keep_alive: int | None = None):
        """model: use this model instead of the Settings/.env one (scenes use a local vision model).
        vision_only: this instance is for pictures; it can look only if a vision model was found."""
        self._model = model
        self._vision_only = vision_only
        self._thinking = thinking
        self._context_tokens = context_tokens
        self._keep_alive = keep_alive

    def _host(self) -> str:
        return get_settings().ollama_host.rstrip("/")

    def configured(self) -> bool:
        """Counts as set only if the Ollama server answers (checked at most every 30 s)."""
        host = self._host()
        if not host:
            return False
        at, ok = _reach_cache.get(host, (0.0, False))
        if time.monotonic() - at < 30:
            return ok
        try:
            ok = httpx.get(f"{host}/api/tags", timeout=0.5).status_code == 200
        except httpx.HTTPError:
            ok = False
        _reach_cache[host] = (time.monotonic(), ok)
        return ok

    def model(self) -> str:
        if self._vision_only:
            return self._model or ""
        return self._model or llm_models.effective("ollama")

    @property
    def vision(self) -> bool:
        if self._vision_only:
            return bool(self._model)
        m = self.model().lower()
        return any(k in m for k in ("llava", "vision", "gemma3", "vl", "minicpm-v", "moondream"))

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        body: dict = {
            "model": self.model(),
            "messages": [*([{"role": "system", "content": system}] if system else []), {"role": "user", "content": user,
                          **({"images": [base64.b64encode(b).decode() for b in images]} if images else {})}],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        if json_schema:
            body["format"] = json_schema
        if self._thinking is not None:
            body["think"] = self._thinking
        if self._context_tokens is not None:
            body["options"]["num_ctx"] = self._context_tokens
        global _pictures
        if self._keep_alive is not None:
            body["keep_alive"] = self._keep_alive
        elif images:
            _pictures += len(images)
            if _pictures >= UNLOAD_EVERY:
                body["keep_alive"] = 0
                _pictures = 0
        for attempt in range(2):
            try:
                r = httpx.post(f"{self._host()}/api/chat", json=body, timeout=600)
            except httpx.HTTPError as e:
                raise LLMError(f"Ollama: connection failed: {e}") from e
            if r.status_code != 500 or attempt:
                break
            time.sleep(2)       # the model crashed: Ollama starts it again, with empty memory, on the next request
        if r.status_code != 200:
            raise LLMError(f"Ollama: HTTP {r.status_code}: {r.text[:300]}")
        return r.json().get("message", {}).get("content", "")
