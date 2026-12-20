"""A local model through Ollama."""
import time

import base64

import httpx

from recapper.core.config import get_settings
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError

_reach_cache: dict[str, tuple[float, bool]] = {}


class OllamaProvider:
    name = "ollama"
    title = "Ollama (local)"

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
        return llm_models.effective("ollama")

    @property
    def vision(self) -> bool:
        m = self.model().lower()
        return any(k in m for k in ("llava", "vision", "gemma3", "vl", "minicpm-v", "moondream"))

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        body: dict = {
            "model": self.model(),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user,
                          **({"images": [base64.b64encode(b).decode() for b in images]} if images else {})}],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        if json_schema:
            body["format"] = json_schema
        try:
            r = httpx.post(f"{self._host()}/api/chat", json=body, timeout=600)
        except httpx.HTTPError as e:
            raise LLMError(f"Ollama: connection failed: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"Ollama: HTTP {r.status_code}: {r.text[:300]}")
        return r.json().get("message", {}).get("content", "")
