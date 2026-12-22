import json
import subprocess

import pytest

from recapper.services import model_file as mf


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(mf, "ROOT", tmp_path)
    monkeypatch.setattr(mf, "_nvidia", lambda: False)
    monkeypatch.setattr(mf.shutil, "which", lambda name: None)
    for name in ("RECAP_MODELS_DIR", "RECAP_VISION_MODEL", "RECAP_OLLAMA", "UV_PROJECT_ENVIRONMENT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    monkeypatch.setenv("OLLAMA_MODELS", str(tmp_path / "ollama"))
    return tmp_path


def write(root, **models):
    (root / "models.json").write_text(json.dumps({"models": models}))
    return mf.load(root / "models.json")


def test_shipped_file_is_valid():
    assert {"face-detector", "whisper-cpp", "faster-whisper", "ollama-vision"} <= {e.key for e in mf.load()}


def test_env_value(root):
    vision = {"type": "ollama", "model": "${RECAP_VISION_MODEL:-moondream}"}
    assert write(root, v=vision)[0].model == "moondream"
    (root / ".env").write_text("RECAP_VISION_MODEL=qwen2.5vl:3b\n")
    assert write(root, v=vision)[0].model == "qwen2.5vl:3b"


@pytest.mark.parametrize("bad", [{"type": "nope"}, {"type": "file", "path": "x"},
                                 {"type": "ollama", "model": "m", "pull": "yes"}])
def test_bad_entries_are_named(root, bad):
    with pytest.raises(mf.ModelFileError, match='"broken"'):
        write(root, broken=bad)


def test_pull_only_missing_and_enabled(root, monkeypatch):
    def file(name, pull, **kw):
        return {"type": "file", "path": name, "url": f"https://x/{name}", "pull": pull, **kw}
    entries = write(root, have=file("have", True), missing=file("missing", True), off=file("off", False),
                    auto=file("auto", "auto", needs="whisper-cli"))
    (root / "models").mkdir()
    (root / "models/have").write_text("old")
    got = []

    def curl(cmd, **kw):
        got.append(cmd[-1])
        if "bad" in cmd[-1]:
            raise subprocess.CalledProcessError(22, "curl")
        mf.Path(cmd[cmd.index("-o") + 1]).write_text("new")
    monkeypatch.setattr(mf.subprocess, "run", curl)

    assert mf.pull(entries) == [] and got == ["https://x/missing"]
    got.clear()
    assert mf.pull(entries) == [] and got == []
    assert mf.pull(entries, fresh=True) == [] and got == ["https://x/have", "https://x/missing"]
    assert (root / "models/have").read_text() == "new"
    # a failed fresh download keeps the old file and is reported
    entries[0].url = "https://x/bad"
    assert mf.pull(entries, fresh=True) == ["have"]
    assert (root / "models/have").read_text() == "new"


def test_present_hugging_face_and_ollama(root):
    hf, ol = write(root, a={"type": "mlx", "model": "org/m"}, b={"type": "ollama", "model": "moondream"})
    snap = root / "hub/models--org--m/snapshots/1"
    snap.mkdir(parents=True)
    (snap / "config.json").write_text("{}")
    assert not mf.present(hf)       # weights still missing
    (snap / "weights.npz").write_text("x")
    assert mf.present(hf)
    assert not mf.present(ol)
    manifest = root / "ollama/manifests/registry.ollama.ai/library/moondream/latest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("{}")
    assert mf.present(ol)
    assert mf._ollama_parts("hf.co/me/m:q4") == ("hf.co", "me/m", "q4")
    assert mf._ollama_parts("me/m") == ("registry.ollama.ai", "me/m", "latest")


def test_extras_follow_enabled_engines(root):
    assert mf.extras(write(root, m={"type": "mlx", "model": "o/m", "pull": True})) == ["mlx"]
    assert mf.extras(write(root, m={"type": "mlx", "model": "o/m", "pull": False})) == []


def test_ollama_is_installed_only_when_true(root, monkeypatch):
    def tools(pull):
        return mf.tools(write(root, v={"type": "ollama", "model": "m", "pull": pull}))
    assert tools(True) == ["ollama"] and tools("auto") == [] and tools(False) == []
    monkeypatch.setattr(mf.shutil, "which", lambda name: name)
    assert tools(True) == []


def test_app_respects_off(root, monkeypatch):
    from recapper.services import models
    write(root, **{"face-detector": {"type": "file", "path": "face/x", "url": "https://x", "pull": False}})
    monkeypatch.setattr(models, "face_model", lambda: None)
    with pytest.raises(FileNotFoundError, match="models.json"):
        models.ensure_face_model()
