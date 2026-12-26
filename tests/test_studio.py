import httpx
import numpy as np
from fastapi.testclient import TestClient

from recapper.api import studio
from recapper.llm import ollama
from recapper.main import app
from recapper.services.dialogue import _predict


def test_dialogue_spectrogram_round_trip_keeps_timing():
    samples = np.random.default_rng(17).normal(size=13037).astype(np.float32)
    restored = _predict(samples, lambda spec: spec.transpose(0, 2, 1, 3))
    np.testing.assert_allclose(restored, samples, atol=1e-6)


def test_cloud_render_requires_explicit_media_upload_confirmation(monkeypatch):
    monkeypatch.setattr(studio.secrets, "get", lambda key: "fixture" if key == "did_api_key" else None)
    with TestClient(app) as client:
        response = client.post("/api/studio/renders", files={"portrait": ("p.jpg", b"fixture", "image/jpeg"),
                                                           "recording": ("speech.wav", b"fixture", "audio/wav")},
                               data={"engine": "cloud", "speech": "recording"})
    assert response.status_code == 400
    assert "confirm" in response.json()["detail"]


def test_burmese_writer_prefers_compact_model_and_releases_memory(monkeypatch):
    monkeypatch.setattr(studio.models, "effective", lambda name: "llama3.2:3b")
    monkeypatch.setattr(studio.models, "pinned", lambda name: None)
    monkeypatch.setattr(studio.models, "list_models", lambda name: ["qwen3:0.6b", "llama3.2:3b"])
    body = studio.DraftIn(brief="တစ်မိနစ်စာ ဇာတ်လမ်းတို")
    picked = studio._writing_provider(body)["ollama"]
    assert picked.model() == "qwen3:0.6b"

    def chat(url, json, timeout):
        assert json["options"]["num_ctx"] == 2048
        assert json["think"] is False and json["keep_alive"] == 0
        return httpx.Response(200, json={"message": {"content": "မင်္ဂလာပါ"}})

    monkeypatch.setattr(ollama.httpx, "post", chat)
    assert picked.complete("", body.brief, max_tokens=340) == "မင်္ဂလာပါ"
    monkeypatch.setattr(studio.models, "pinned", lambda name: "llama3.2:3b")
    assert studio._writing_provider(body)["ollama"].model() == "llama3.2:3b"
