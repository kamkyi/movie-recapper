"""Google Gemini generateContent over HTTP."""
import base64
import time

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
            # Structured output: Gemini's decoder is held to the schema, so the reply is always valid JSON
            # (a prompt hint alone let quotes inside the narration break it).
            gen["responseMimeType"] = "application/json"
            gen["responseJsonSchema"] = json_schema
        r = self._post(url, system, user, gen, images)
        if r.status_code == 400 and json_schema and "responseJsonSchema" in r.text:
            gen.pop("responseJsonSchema")          # an older model without it: describe the shape instead
            r = self._post(url, system + schema_hint(json_schema), user, gen, images)
        if r.status_code != 200:
            raise LLMError(f"Gemini: HTTP {r.status_code}: {r.text[:300]}")
        cands = r.json().get("candidates") or []
        if not cands or not cands[0].get("content"):
            raise LLMError("Gemini returned no content (possibly blocked)")
        if cands[0].get("finishReason") == "MAX_TOKENS":
            raise LLMError(f"Gemini: the reply was cut off at {max_tokens} tokens")
        return "".join(p.get("text", "") for p in cands[0]["content"].get("parts", []))

    RETRY_WAITS = (5, 15, 30)        # seconds; for "high demand" (503), rate limits (429) and hiccups (500)

    def _post(self, url: str, system: str, user: str, gen: dict, images: list[bytes] | None) -> httpx.Response:
        for wait in (*self.RETRY_WAITS, None):
            r = self._post_once(url, system, user, gen, images)
            if r.status_code not in (429, 500, 503) or wait is None:
                return r
            time.sleep(wait)
        return r

    def _post_once(self, url: str, system: str, user: str, gen: dict, images: list[bytes] | None) -> httpx.Response:
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [*({"inline_data": {"mime_type": "image/jpeg",
                                                         "data": base64.b64encode(b).decode()}}
                                                       for b in images or []), {"text": user}]}],
            "generationConfig": gen,
        }
        try:
            return httpx.post(url, json=body, timeout=300, headers={"x-goog-api-key": self._key()})
        except httpx.HTTPError as e:
            raise LLMError(f"Gemini: connection failed: {e}") from e
