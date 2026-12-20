import subprocess
import time

import pytest
from fastapi.testclient import TestClient

from recapper.main import app


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="module")
def video(tmp_path_factory):
    path = tmp_path_factory.mktemp("media") / "test.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=320x180:rate=25:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def test_health_and_spa(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/nope").status_code == 404


def test_system(client):
    data = client.get("/api/system").json()
    assert data["hardware"]["cpu"]["cores"] > 0
    assert any(e["name"] == "libx264" for e in data["hardware"]["encoders"])
    assert {e["name"] for e in data["transcription"]["engines"]} >= {"whisper_cpp", "openai"}


def test_settings_show_marks_not_keys(client):
    data = client.get("/api/settings").json()
    assert data["llm"]["algorithm_only"] is True
    assert all(set(p) == {"name", "title", "configured", "model", "model_choice", "auto_model"}
               for p in data["llm"]["providers"])
    # Model choice per provider: pin one, then back to Auto.
    p = client.put("/api/settings", json={"llm_models": {"gemini": "gemini-x-test"}}).json()
    g = next(x for x in p["llm"]["providers"] if x["name"] == "gemini")
    assert g["model_choice"] == "gemini-x-test" and g["model"] == "gemini-x-test"
    p = client.put("/api/settings", json={"llm_models": {"gemini": "auto"}}).json()
    assert next(x for x in p["llm"]["providers"] if x["name"] == "gemini")["model_choice"] == "auto"
    assert client.put("/api/settings", json={"llm_models": {"nope": "x"}}).status_code == 400
    assert client.put("/api/settings", json={"llm_provider": "nope"}).status_code == 400
    assert client.put("/api/settings", json={"transcribe_engine": "whisper_cpp"}).json()["transcribe_engine"] == "whisper_cpp"
    client.put("/api/settings", json={"transcribe_engine": "auto"})
    assert client.post("/api/settings/llm/test").json()["ok"] is False


def test_register_extract_and_edit_srt(client, video):
    r = client.post("/api/projects/register", json={"path": str(video), "name": "Test clip"})
    assert r.status_code == 200, r.text
    proj = r.json()
    slug = proj["slug"]
    assert proj["meta"]["video"]["width"] == 320 and proj["has_thumb"]

    job = client.post(f"/api/projects/{slug}/jobs", json={"steps": ["extract_audio"]}).json()
    for _ in range(100):
        jobs = client.get(f"/api/projects/{slug}/jobs").json()
        if jobs[0]["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert jobs[0]["id"] == job["id"] and jobs[0]["status"] == "done", jobs[0]
    proj = client.get(f"/api/projects/{slug}").json()
    assert proj["files"]["wav"] == "audio/audio.wav" and proj["cloud_chunks"] == 1

    # No SRT yet; write one as a transcription engine would, then edit it through the API.
    from recapper.core import db
    from recapper.core.paths import project_dir
    from recapper.pipeline.transcribe import srt
    path = project_dir(slug) / "srt" / "transcript.srt"
    srt.write(path, [srt.Cue(0.5, 1.5, "hello")])
    db.update_project(slug, files={"srt": "srt/transcript.srt"})
    assert client.get(f"/api/projects/{slug}/srt").json()["cues"][0]["text"] == "hello"
    r = client.put(f"/api/projects/{slug}/srt", json=[{"start": 0.5, "end": 1.8, "text": "hello there"}])
    assert r.status_code == 200
    assert srt.read(path)[0].text == "hello there"
    assert (path.with_name("transcript.orig.srt")).is_file()
    bad = client.put(f"/api/projects/{slug}/srt", json=[{"start": 2, "end": 1, "text": "x"}])
    assert bad.status_code == 400

    assert client.post(f"/api/projects/{slug}/jobs", json={"steps": ["nope"]}).status_code == 400


def test_story_endpoints(client, video):
    slug = client.post("/api/projects/register", json={"path": str(video), "name": "Story test"}).json()["slug"]
    assert client.put(f"/api/projects/{slug}/config", json={"nope": 1}).status_code == 400
    cfg = client.put(f"/api/projects/{slug}/config", json={"ratio": "1:1", "captions": True}).json()
    assert cfg["effective"]["ratio"] == "1:1" and cfg["effective"]["fill"] == "crop"
    r = client.put(f"/api/projects/{slug}/narration", json={"lines": ["one", "two"]}).json()
    assert r["changed"] == [1, 2]
    r = client.put(f"/api/projects/{slug}/narration", json={"lines": ["one", "TWO"]}).json()
    assert r["changed"] == [2]
    assert client.get(f"/api/projects/{slug}/story").json()["narration"] == ["one", "TWO"]
    assert client.get(f"/api/projects/{slug}/results").json()["final"] is None
    assert client.get(f"/api/projects/{slug}/files/narration.txt").status_code == 200
    assert client.get(f"/api/projects/{slug}/files/../../recapper.db").status_code == 404
    assert [s["name"] for s in client.get("/api/pipelines").json()["full"]][-1] == "stranger_read"
