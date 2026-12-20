"""Google Gemini generateContent over HTTP."""
import base64

import httpx

from recapper.core import secrets
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError, schema_hint


class GeminiProvider:
    name = "gemini"
    title = "Gemini (Google)"
    vision = True

    def _key(self) -> str | None:
        return secrets.get("gemini_api_key")

    def configured(self) -> bool:
        return self._key() is not None

    def model(self) -> str:
        return llm_models.effective("gemini")

    def complete(self, system: str, user: str, json_schema: dict | None = None,
                 effort: str = "medium", max_tokens: int = 16000,
                 images: list[bytes] | None = None) -> str:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model()}:generateContent"
        gen: dict = {"maxOutputTokens": max_tokens}
        if json_schema:
            gen["responseMimeType"] = "application/json"
            system = system + schema_hint(json_schema)
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [*({"inline_data": {"mime_type": "image/jpeg",
                                                         "data": base64.b64encode(b).decode()}}
                                                       for b in images or []), {"text": user}]}],
            "generationConfig": gen,
        }
        try:
            r = httpx.post(url, json=body, timeout=300, headers={"x-goog-api-key": self._key()})
        except httpx.HTTPError as e:
            raise LLMError(f"Gemini: connection failed: {e}") from e
        if r.status_code != 200:
            raise LLMError(f"Gemini: HTTP {r.status_code}: {r.text[:300]}")
        cands = r.json().get("candidates") or []
        if not cands or not cands[0].get("content"):
            raise LLMError("Gemini returned no content (possibly blocked)")
        return "".join(p.get("text", "") for p in cands[0]["content"].get("parts", []))
