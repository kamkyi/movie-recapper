import httpx
import pytest
from fastapi.testclient import TestClient

from recapper.core import secrets
from recapper.llm.gemini import GeminiProvider
from recapper.main import app


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client


def test_gemini_keys_are_deduplicated_and_masked(client):
    secrets.delete("gemini_api_keys")
    key_a = "AIzaTESTKEY-aaaaaaaaaaaa"
    key_b = "AIzaTESTKEY-bbbbbbbbbbbb"
    response = client.post("/api/settings/keys/gemini", json={"keys": [key_a, key_b, key_a]})
    assert response.status_code == 200
    info = response.json()["keys"]["gemini"]
    assert info["count"] == 2 and info["hints"] == ["…aaaa", "…bbbb"]
    assert key_a not in response.text and key_b not in response.text
    assert secrets.get_many("gemini_api_keys") == [key_a, key_b]
    secrets.delete("gemini_api_keys")


def test_gemini_rotates_after_key_rejection(monkeypatch):
    provider = GeminiProvider()
    keys = ["AIzaTESTKEY-aaaaaaaaaaaa", "AIzaTESTKEY-bbbbbbbbbbbb"]
    calls = []
    monkeypatch.setattr(provider, "_keys", lambda: keys)
    provider.__class__._key_index = 0
    monkeypatch.setattr(provider, "model", lambda: "gemini-test")

    def post(*_args, **_kwargs):
        calls.append(_kwargs["headers"]["x-goog-api-key"])
        if len(calls) == 1:
            return httpx.Response(401, text="invalid key")
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]}}]})

    monkeypatch.setattr("recapper.llm.gemini.httpx.post", post)
    assert provider.complete("system", "user") == "ok"
    assert calls == keys
