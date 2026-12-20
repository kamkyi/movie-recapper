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
