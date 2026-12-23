import pytest

from recapper.llm import registry
from recapper.llm.base import LLMError, parse_json


class Fake:
    def __init__(self, name, configured=True, fail=False):
        self.name, self.title, self._c, self._fail, self.calls = name, name, configured, fail, 0

    def configured(self):
        return self._c

    def model(self):
        return f"{self.name}-model"

    def complete(self, system, user, json_schema=None, effort="medium", max_tokens=16000):
        self.calls += 1
        if self._fail:
            raise LLMError("bad key")
        return f"hi from {self.name}"


ORDER = ["claude", "openai", "gemini", "ollama"]


def fakes(**kw):
    return {n: kw.get(n, Fake(n, configured=False)) for n in ORDER}


def test_auto_picks_first_configured_in_priority_order():
    ps = fakes(openai=Fake("openai"), gemini=Fake("gemini"))
    r = registry.complete("s", "u", providers=ps, chosen="auto", order=ORDER)
    assert r.provider == "openai" and ps["gemini"].calls == 0


def test_falls_back_when_a_call_fails():
    ps = fakes(claude=Fake("claude", fail=True), gemini=Fake("gemini"))
    r = registry.complete("s", "u", providers=ps, chosen="auto", order=ORDER)
    assert r.provider == "gemini"
    assert r.errors and r.errors[0].startswith("claude")


def test_pinned_provider_has_no_fallback():
    ps = fakes(claude=Fake("claude", fail=True), gemini=Fake("gemini"))
    with pytest.raises(LLMError):
        registry.complete("s", "u", providers=ps, chosen="claude", order=ORDER)


def test_nothing_configured_is_algorithm_only():
    with pytest.raises(LLMError, match="Algorithm only"):
        registry.complete("s", "u", providers=fakes(), chosen="auto", order=ORDER)
    st = registry.status()        # real providers; conftest clears every key
    assert st["algorithm_only"] and st["active"] is None


def test_parse_json_fence():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}


def test_auto_model_rank():
    from recapper.llm.models import rank
    gem = ["gemini-2.5-flash", "gemini-3.5-flash-lite", "gemini-3.5-flash-preview-09", "gemini-3-pro",
           "gemini-3.5-flash-image", "gemini-3.0-flash"]
    assert rank("gemini", gem) == "gemini-3.5-flash-lite"
    assert rank("gemini", gem + ["gemini-3.5-flash"]) == "gemini-3.5-flash"
    assert rank("gemini", ["gemini-3-pro"]) is None
    assert rank("claude", ["claude-new", "claude-old"]) == "claude-new"
    assert rank("openai", ["gpt-x"]) is None


def test_ollama_frees_picture_memory_and_survives_a_crash(monkeypatch):
    import httpx
    from recapper.llm import ollama
    sent, replies = [], []

    def post(url, json, timeout):
        sent.append(json)
        return replies.pop(0) if replies else httpx.Response(200, json={"message": {"content": "ok"}})
    monkeypatch.setattr(ollama.httpx, "post", post)
    monkeypatch.setattr(ollama.time, "sleep", lambda s: None)
    monkeypatch.setattr(ollama, "_pictures", 0)
    p = ollama.OllamaProvider(model="moondream", vision_only=True)
    for _ in range(2 * ollama.UNLOAD_EVERY):
        p.complete("", "x", images=[b"1"])
    assert [i + 1 for i, b in enumerate(sent) if b.get("keep_alive") == 0] == [ollama.UNLOAD_EVERY, 2 * ollama.UNLOAD_EVERY]
    crash = httpx.Response(500, json={"error": "unexpected EOF"})
    replies[:] = [crash]
    assert p.complete("", "x", images=[b"1"]) == "ok"
    replies[:] = [crash, crash]
    with pytest.raises(LLMError, match="500"):
        p.complete("", "x", images=[b"1"])


def test_gemini_asks_again_when_no_answer_comes(monkeypatch):
    import httpx
    from recapper.llm import gemini
    good = httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "hi"}]}}]})
    replies = []

    def post(*a, **k):
        r = replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return r
    monkeypatch.setattr(gemini.httpx, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    monkeypatch.setattr(gemini.GeminiProvider, "_key", lambda self: "k")
    monkeypatch.setattr(gemini.GeminiProvider, "_busy", {})
    monkeypatch.setattr(gemini.llm_models, "effective", lambda n: "m")
    monkeypatch.setattr(gemini.llm_models, "list_models", lambda n: [])
    replies[:] = [httpx.ReadTimeout("slow"), httpx.Response(503), good]
    assert gemini.GeminiProvider().complete("s", "u") == "hi"
    replies[:] = [httpx.ReadTimeout("slow")] * 2
    with pytest.raises(LLMError, match="2 times"):
        gemini.GeminiProvider().complete("s", "u")


def test_gemini_uses_the_next_model_while_one_is_overloaded(monkeypatch):
    import httpx
    from recapper.llm import gemini
    asked = []

    def post(url, **k):
        m = url.split("models/")[1].split(":")[0]
        asked.append(m)
        if m == "gemini-3.8-flash":
            return httpx.Response(503, text="high demand")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": m}]}}]})
    monkeypatch.setattr(gemini.httpx, "post", post)
    monkeypatch.setattr(gemini.time, "sleep", lambda s: None)
    monkeypatch.setattr(gemini.GeminiProvider, "_key", lambda self: "k")
    monkeypatch.setattr(gemini.GeminiProvider, "_busy", {})
    monkeypatch.setattr(gemini.llm_models, "effective", lambda n: "gemini-3.8-flash")
    monkeypatch.setattr(gemini.llm_models, "list_models", lambda n: ["gemini-3.7-flash", "gemini-3.8-flash", "gemini-3.6-flash"])
    p = gemini.GeminiProvider()
    assert p.complete("s", "u") == "gemini-3.7-flash" and p.model() == "gemini-3.7-flash"
    asked.clear()
    p.complete("s", "u")
    assert asked == ["gemini-3.7-flash"]                 # the busy one is not asked again for a while
    monkeypatch.setattr(gemini.llm_models, "pinned", lambda n: "gemini-3.8-flash")
    with pytest.raises(LLMError, match="503"):            # a model the user chose is never swapped
        p.complete("s", "u")
