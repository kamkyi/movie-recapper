from fastapi.testclient import TestClient
import subprocess

from recapper.main import app
from recapper.services import bloopers, storymaker, voice_rvc


def test_transcript_analysis_detects_fillers_pauses_repeats_and_incomplete():
    result = storymaker.analyze_transcript([
        {"start": 0, "end": 1, "text": "Um, this is the beginning"},
        {"start": 3, "end": 4, "text": "This is the beginning"},
        {"start": 4, "end": 5, "text": "And then it changed..."},
    ])
    assert result["fillers"][0]["word"] == "um"
    assert result["pauses"][0]["seconds"] == 2.0
    assert result["repeats"][0]["repeats_cue"] == 0
    assert result["incomplete"][0]["cue"] == 0


def test_blooper_classifier_keeps_categories_and_requires_approval():
    clips = bloopers.classify_cues([
        {"start": 0, "end": 1, "text": "Um, I forgot the line"},
        {"start": 1, "end": 2, "text": "Haha, wait"},
        {"start": 2, "end": 3, "text": "The phone interrupted us"},
    ])
    assert [clip["category"] for clip in clips] == ["hesitation", "funny reaction", "unexpected interruption"]
    assert all(clip["included"] is False for clip in clips)
    assert all(0 <= clip["confidence"] <= 1 for clip in clips)


def test_voice_mixer_uses_low_memory_local_preset_without_overwriting_source(tmp_path):
    source = tmp_path / "voice.mp4"
    output = tmp_path / "warm.wav"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=0.4", str(source)], check=True)
    original = source.read_bytes()
    result = voice_rvc.process(source, output, preset="warm", volume=0.8)
    assert result["provider"] == "local-filter"
    assert result["preset"] == "warm"
    assert output.is_file() and output.stat().st_size > 0
    assert source.read_bytes() == original


def test_voice_status_exposes_optional_cloud_and_rvc_seams(monkeypatch):
    monkeypatch.setenv("RECAP_VOICE_ENHANCER_URL", "https://voice.example.test/enhance")
    monkeypatch.setenv("RECAP_RVC_CLI", "missing-rvc-cli")
    status = voice_rvc.status()
    assert status["cloud_configured"] is True
    assert status["available"] is False
    assert {item["id"] for item in status["presets"]} >= {"warm", "cold"}


def test_suggestion_decisions_build_non_destructive_plan(tmp_path, monkeypatch):
    monkeypatch.setenv("RECAP_DATA_DIR", str(tmp_path))
    from recapper.core.config import get_settings
    get_settings.cache_clear()
    project = storymaker.create_project("Test story")
    suggestions = [{"id": "a", "kind": "cut", "status": "accepted"}, {"id": "b", "kind": "broll", "status": "rejected"}]
    updated = storymaker.update_project(project["id"], {"suggestions": suggestions, "edit_plan": {"cuts": [suggestions[0]], "effects": []}})
    assert updated["edit_plan"]["cuts"][0]["id"] == "a"
    assert updated["recordings"] == []


def test_storymaker_api_preserves_recording_and_review_plan():
    with TestClient(app) as client:
        created = client.post("/api/story-maker/projects", json={"title": "API story", "idea": "A test idea"})
        assert created.status_code == 200
        project = created.json()
        project_id = project["id"]
        updated = client.put(f"/api/story-maker/projects/{project_id}", json={"scenes": [{"id": "s1", "title": "Opening", "text": "Um, this is a test story", "note": "pause"}]})
        assert updated.status_code == 200
        upload = client.post(f"/api/story-maker/projects/{project_id}/recordings", files={"file": ("take.webm", b"webm fixture", "video/webm")}, data={"metadata": '{"camera":"fixture"}'})
        assert upload.status_code == 200
        assert upload.json()["bytes"] == len(b"webm fixture")
        transcript = client.post(f"/api/story-maker/projects/{project_id}/transcribe").json()
        assert transcript["fillers"][0]["word"] == "um"
        suggestions = client.post(f"/api/story-maker/projects/{project_id}/suggestions").json()
        assert suggestions
        suggestions[0]["status"] = "accepted"
        decision = client.put(f"/api/story-maker/projects/{project_id}/suggestions", json=suggestions).json()
        assert decision["accepted"] == 1
        rendered = client.post(f"/api/story-maker/projects/{project_id}/render").json()
        assert rendered["original_preserved"] is True


def test_storymaker_render_requires_a_saved_recording():
    with TestClient(app) as client:
        project = client.post("/api/story-maker/projects", json={"title": "Missing take"}).json()
        response = client.post(f"/api/story-maker/projects/{project['id']}/render")
        assert response.status_code == 409
        assert "retry the upload" in response.json()["detail"].lower()


def test_storymaker_render_creates_new_mp4_from_original(tmp_path):
    source = tmp_path / "take.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=8:duration=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(source)], check=True)
    with TestClient(app) as client:
        project = client.post("/api/story-maker/projects", json={"title": "Render story"}).json()
        uploaded = client.post(f"/api/story-maker/projects/{project['id']}/recordings", files={"file": ("take.mp4", source.read_bytes(), "video/mp4")}, data={"metadata": "{}"}).json()
        result = client.post(f"/api/story-maker/projects/{project['id']}/render").json()
        assert result["status"] == "done"
        assert result["original_preserved"] is True
        assert client.get(f"/api/story-maker/projects/{project['id']}/rendered").status_code == 200
        voice_result = client.post(f"/api/story-maker/projects/{project['id']}/render", json={"voice": {"provider": "local", "preset": "warm", "volume": 0.85}}).json()
        assert voice_result["status"] == "done"
        assert voice_result["voice"]["preset"] == "warm"
        assert voice_result["original_preserved"] is True
        assert voice_result["renderId"] != result["renderId"]
        assert voice_result["output"] != result["output"]
        assert client.get(result["outputFileUrl"]).status_code == 200
        assert client.get(voice_result["outputFileUrl"]).status_code == 200
        history = client.get(f"/api/story-maker/projects/{project['id']}/renders").json()
        assert len(history) == 2
        assert all(r["projectId"] == project["id"] for r in history)
        other = client.post("/api/story-maker/projects", json={"title": "Other project"}).json()
        assert client.get(f"/api/story-maker/projects/{other['id']}/rendered").status_code == 404
        assert client.get(f"/api/story-maker/projects/{other['id']}/rendered?render_id={result['renderId']}").status_code == 404
        assert client.get(f"/api/story-maker/projects/{other['id']}/recordings/{uploaded['id']}").status_code == 404


def test_delete_confirmation_isolation_and_origin():
    with TestClient(app) as client:
        a = storymaker.create_project("Delete A")
        b = storymaker.create_project("Keep B")
        storymaker.save_recording(a["id"], "take.webm", b"A", {})
        storymaker.save_recording(b["id"], "take.webm", b"B", {})
        url = f"/api/story-maker/projects/{a['id']}"
        assert client.delete(url).status_code == 400
        assert storymaker.get_project(a["id"])
        assert client.delete(url + "?confirmed=true", headers={"Origin": "https://untrusted.example"}).status_code == 403
        assert client.delete(url + "?confirmed=true").status_code == 200
        assert not storymaker.project_dir(a["id"]).exists()
        assert storymaker.get_project(b["id"])
        assert storymaker._recording_path(storymaker.get_project(b["id"])).read_bytes() == b"B"


def test_delete_local_project_with_legacy_drive_metadata():
    with TestClient(app) as client:
        project = storymaker.create_project("Cloud project")
        project["drive"] = {"folder_id": "unknown-cloud-folder"}
        storymaker._write_json(storymaker.project_dir(project["id"]) / "project.json", project)
        response = client.delete(f"/api/story-maker/projects/{project['id']}?confirmed=true")
        assert response.status_code == 200
        assert storymaker.get_project(project["id"]) is None


def test_delete_filesystem_failure_can_retry(monkeypatch):
    project = storymaker.create_project("Retry deletion")
    storymaker.save_recording(project["id"], "take.webm", b"A", {})
    original = storymaker.shutil.rmtree
    def fail(_):
        raise OSError("Disk unavailable")
    monkeypatch.setattr(storymaker.shutil, "rmtree", fail)
    with TestClient(app) as client:
        url = f"/api/story-maker/projects/{project['id']}?confirmed=true"
        assert client.delete(url).status_code == 503
        assert storymaker.get_project(project["id"])
        monkeypatch.setattr(storymaker.shutil, "rmtree", original)
        assert client.delete(url).status_code == 200


def test_render_failure_clears_preview_and_cannot_delete_during_render(monkeypatch):
    project = storymaker.create_project("Failed render")
    storymaker.save_recording(project["id"], "take.webm", b"fixture", {})
    with TestClient(app) as client:
        url = f"/api/story-maker/projects/{project['id']}"
        def fail_render(project, **kwargs):
            assert storymaker.get_project(project["id"])["render"]["status"] == "rendering"
            assert client.get(url + "/rendered").status_code == 404
            assert client.delete(url + "?confirmed=true").status_code == 409
            raise RuntimeError("test failure")
        monkeypatch.setattr(storymaker, "render_project", fail_render)
        result = client.post(url + "/render").json()
        assert result["status"] == "failed"
        assert client.get(url).json()["status"] == "Review"
        assert client.get(url + "/rendered").status_code == 404


def test_project_paths_and_recording_paths_cannot_escape(tmp_path):
    import pytest
    with pytest.raises(ValueError):
        storymaker.project_dir("../other")
    project = storymaker.create_project("Isolated")
    foreign = tmp_path / "foreign.mp4"
    foreign.write_bytes(b"private")
    project["recordings"] = [{"id": "bad", "file": str(foreign)}]
    assert storymaker._recording_path(project) is None


def test_bloopers_render_applies_local_effects_without_overwriting_source(tmp_path, monkeypatch):
    monkeypatch.setenv("RECAP_DATA_DIR", str(tmp_path))
    from recapper.core.config import get_settings
    get_settings.cache_clear()
    source = tmp_path / "source.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "testsrc=size=160x90:rate=8:duration=1", "-f", "lavfi", "-i", "sine=frequency=440:duration=1", "-c:v", "libx264", "-c:a", "aac", "-shortest", str(source)], check=True)
    project = storymaker.create_project("Effects story")
    target = storymaker.project_dir(project["id"]) / "recordings" / "take.mp4"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(source.read_bytes())
    project["recordings"] = [{"id": "take", "file": "recordings/take.mp4"}]
    result = bloopers.render(project, [{"id": "b", "start": 0, "end": 0.8, "transcript": "Haha", "included": True, "captions": False, "effects": {"zoom": True, "sound_effect": "Pop", "music": "Light", "transition": "Fade"}}])
    assert result["status"] == "done"
    assert (storymaker.project_dir(project["id"]) / result["output"]).is_file()
    assert target.read_bytes() == source.read_bytes()
