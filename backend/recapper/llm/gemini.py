"""Google Gemini generateContent over HTTP."""
import base64
import logging
import threading
import time

import httpx

from recapper.core import secrets
from recapper.llm import models as llm_models
from recapper.llm.base import LLMError, schema_hint


log = logging.getLogger("recapper.llm")


class GeminiBusy(LLMError):
    """This model has no room right now (or gives no answer); another one may."""


class GeminiProvider:
    name = "gemini"
    title = "Gemini (Google)"
    vision = True

    def _key(self) -> str | None:
        keys = self._keys()
        if not keys:
            return None
        with self._key_lock:
            return keys[self.__class__._key_index % len(keys)]

    def configured(self) -> bool:
        return self._key() is not None

    # On Auto, an overloaded model is left alone for a while and the next newest one does the work.
    BUSY_SECONDS = 600
    MAX_MODELS = 3
    _busy: dict[str, float] = {}         # model -> when to try it again
    _key_index = 0
    _key_lock = threading.Lock()

    def _keys(self) -> list[str]:
        return secrets.get_many("gemini_api_keys", "gemini_api_key")

    def model(self) -> str:
        m = llm_models.effective("gemini")
        if llm_models.pinned("gemini") or not self._is_busy(m):
            return m
        return llm_models.rank("gemini", [x for x in llm_models.list_models("gemini") if not self._is_busy(x)]) or m

    def _is_busy(self, model: str) -> bool:
        return self._busy.get(model, 0.0) > time.monotonic()

    def complete(self, *args, **kw) -> str:
        keys = self._keys()
        attempted_keys: set[str] = set()
        for left in range(self.MAX_MODELS - 1, -1, -1):
            used = self.model()
            try:
                return self._complete(*args, **kw)
            except GeminiBusy as e:
                attempted_keys.add(self._key())
                if len(keys) > 1 and len(attempted_keys) < len(keys):
                    self._rotate_key()
                    log.warning("Gemini key rate-limited; rotating to the next configured key")
                    continue
                if llm_models.pinned("gemini"):
                    raise
                self._busy[used] = time.monotonic() + self.BUSY_SECONDS
                if not left or self._is_busy(self.model()):
                    raise
                log.warning("Gemini: %s is busy, using %s for a while (%s)", used, self.model(), str(e)[:80])
            except LLMError as e:
                if ("HTTP 401" in str(e) or "HTTP 403" in str(e)) and len(keys) > 1:
                    attempted_keys.add(self._key())
                    if len(attempted_keys) < len(keys):
                        self._rotate_key()
                        log.warning("Gemini key rejected; rotating to the next configured key")
                        continue
                raise
        raise AssertionError("unreachable")

    def _rotate_key(self) -> None:
        with self._key_lock:
            self.__class__._key_index += 1

    def _complete(self, system: str, user: str, json_schema: dict | None = None,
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
        if r.status_code in (429, 500, 503):
            raise GeminiBusy(f"Gemini: HTTP {r.status_code}: {r.text[:300]}")
        if r.status_code != 200:
            raise LLMError(f"Gemini: HTTP {r.status_code}: {r.text[:300]}")
        cands = r.json().get("candidates") or []
        if not cands or not cands[0].get("content"):
            raise LLMError("Gemini returned no content (possibly blocked)")
        if cands[0].get("finishReason") == "MAX_TOKENS":
            raise LLMError(f"Gemini: the reply was cut off at {max_tokens} tokens")
        return "".join(p.get("text", "") for p in cands[0]["content"].get("parts", []))

    RETRY_WAITS = (5, 15, 30)        # seconds; for "high demand" (503), rate limits (429) and hiccups (500)

    LOST_RETRIES = 1                 # a request can hang for the whole timeout, so fewer tries
    TIMEOUT = 240

    def _post(self, url: str, system: str, user: str, gen: dict, images: list[bytes] | None) -> httpx.Response:
        lost = 0
        for wait in (*self.RETRY_WAITS, None):
            try:
                r = self._post_once(url, system, user, gen, images)
            except httpx.HTTPError as e:         # no answer in time, or the connection broke: ask again
                lost += 1
                if lost > self.LOST_RETRIES or wait is None:
                    raise GeminiBusy(f"Gemini: connection failed {lost} times: {e}") from e
                time.sleep(wait)
                continue
            if r.status_code == 429 and len(self._keys()) > 1:
                return r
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
        key = self._key()
        if not key:
            raise LLMError("Gemini: no API key configured")
        return httpx.post(url, json=body, timeout=self.TIMEOUT, headers={"x-goog-api-key": key})
