"""OpenAI Chat Completions over HTTP."""
import base64

import httpx

from recapper.core import secrets
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError


class OpenAIProvider:
    name = "openai"
    title = "OpenAI"
    vision = True
    url = "https://api.openai.com/v1/chat/completions"

    def _key(self) -> str | None:
        return secrets.get("openai_api_key")

    def configured(self) -> bool:
        return self._key() is not None

    def model(self) -> str:
        return llm_models.effective("openai")

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        body: dict = {
            "model": self.model(),
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": _content(user, images)}],
            "max_completion_tokens": max_tokens,
        }
        if json_schema:
            body["response_format"] = {"type": "json_schema",
                                       "json_schema": {"name": "result", "schema": json_schema, "strict": False}}
        try:
            r = httpx.post(self.url, json=body, timeout=300,
                           headers={"Authorization": f"Bearer {self._key()}"})
        except httpx.HTTPError as e:
            raise LLMError(f"OpenAI: connection failed: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"OpenAI: HTTP {r.status_code}: {r.text[:300]}")
        choice = r.json()["choices"][0]
        if choice.get("message", {}).get("refusal"):
            raise LLMError("OpenAI declined this request")
        return choice["message"].get("content") or ""


def _content(user: str, images: list[bytes] | None):
    if not images:
        return user
    parts: list[dict] = [{"type": "image_url", "image_url": {
        "url": "data:image/jpeg;base64," + base64.b64encode(b).decode(), "detail": "low"}} for b in images]
    return parts + [{"type": "text", "text": user}]
