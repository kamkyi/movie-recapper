"""Delete, keys, local-only guard, pause/stop/cancel, transcript quality, Look filters, export."""
import os
import subprocess
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from recapper.core import db, secrets
from recapper.core.paths import project_dir
from recapper.jobs.runner import JobRunner
from recapper.main import app, host_allowed, origin_allowed
from recapper.pipeline import base, brand
from recapper.pipeline.steps.reframe import background, fit_filter
from recapper.pipeline.story import transcript_quality
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import export as exporter
from recapper.services import projects


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _video(path: Path, seconds: int = 3) -> Path:
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", f"testsrc=size=320x180:rate=25:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=440:duration={seconds}",
                    "-c:v", "libx264", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


# ------------------------------------------------------------------ delete

def test_delete_removes_folder_rows_and_optionally_source(client, tmp_path):
    src = _video(tmp_path / "outside.mp4")
    p = client.post("/api/projects/register", json={"path": str(src), "name": "Delete me"}).json()
    slug = p["slug"]
    root = project_dir(slug)
    (root / "narration" / "01.mp3").write_bytes(b"x")
    client.post(f"/api/projects/{slug}/jobs", json={"steps": ["extract_audio"]})
    for _ in range(100):
        if client.get(f"/api/projects/{slug}/jobs").json()[0]["status"] not in ("queued", "running"):
            break
        time.sleep(0.1)
    info = client.get(f"/api/projects/{slug}/delete-info").json()
    assert info["source_inside"] is False and info["folder_bytes"] > 0

    r = client.delete(f"/api/projects/{slug}")           # delete_source defaults to false
    assert r.status_code == 200, r.text
    assert not root.exists() and src.is_file()          # the original movie is kept
    assert db.project_by_slug(slug) is None
    with db.session() as s:
        assert not s.exec(db.select(db.Job).where(db.Job.project_id == p["id"])).first()

    p2 = client.post("/api/projects/register", json={"path": str(src), "name": "Delete me too"}).json()
    assert client.delete(f"/api/projects/{p2['slug']}?delete_source=true").json()["removed_source"] is True
    assert not src.exists()


def test_delete_refused_while_job_running(monkeypatch, tmp_path):
    src = _video(tmp_path / "busy.mp4")
    p = projects.create("Busy", src)
    monkeypatch.setattr(projects, "active_job", lambda pid: {"id": 1, "status": "running", "kind": "render"})
    with pytest.raises(projects.DeleteRefused):
        projects.delete(p.slug)
    monkeypatch.undo()
    projects.delete(p.slug)


def test_delete_never_leaves_projects_dir(monkeypatch, tmp_path):
    src = _video(tmp_path / "evil.mp4")
    p = projects.create("Evil", src)
    with db.session() as s:
        row = s.get(db.Project, p.id)
        row.slug = "../../escape"
        s.add(row)
        s.commit()
    with pytest.raises(projects.DeleteRefused):
        projects.delete("../../escape")


def test_demo_not_reregistered_after_delete(monkeypatch):
    db.set_setting("demo_deleted", "1")
    assert projects.register_demo() is None
    db.set_setting("demo_deleted", "0")


# ------------------------------------------------------------------ keys

def test_keys_are_write_only(client):
    key = "AIzaTESTKEY-1234567890abcdefWXYZ"
    r = client.put("/api/settings/keys", json={"provider": "gemini", "key": key})
    assert r.status_code == 200
    body = r.text
    assert key not in body and "WXYZ" in body           # only the last 4 characters
    g = r.json()["keys"]["gemini"]
    assert g["set"] and g["saved"] and g["source"] == "memory"
    assert secrets.get("gemini_api_key") == key
    assert key not in client.get("/api/settings").text
    assert client.put("/api/settings/keys", json={"provider": "nope", "key": key}).status_code == 400
    assert client.put("/api/settings/keys", json={"provider": "gemini", "key": "short"}).status_code == 400
    assert client.delete("/api/settings/keys/gemini").json()["keys"]["gemini"]["set"] is False


def test_encrypted_file_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("RECAP_SECRETS_BACKEND", "file")
    monkeypatch.setenv("RECAP_SECRET_KEY_FILE", str(tmp_path / "k" / "secret.key"))
    secrets.clear_cache()
    secrets.set("openai_api_key", "sk-test-0123456789")
    store = secrets._store_path()
    assert b"sk-test" not in store.read_bytes()          # encrypted at rest
    assert oct((tmp_path / "k" / "secret.key").stat().st_mode & 0o777) == "0o600"
    secrets.clear_cache()
    assert secrets.saved("openai_api_key") == "sk-test-0123456789"
    secrets.delete("openai_api_key")
    assert secrets.saved("openai_api_key") is None
    store.unlink(missing_ok=True)
    secrets.clear_cache()


def test_log_masking():
    import logging
    from recapper.main import MaskSecrets
    rec = logging.LogRecord("x", logging.ERROR, "", 0, "bad key sk-ant-abcdefghijklmnop and %s", ("AIza" + "x" * 30,), None)
    MaskSecrets().filter(rec)
    assert "sk-ant" not in rec.getMessage() and "AIza" not in rec.getMessage()


# ------------------------------------------------------------------ local-only guard

def test_host_and_origin_guard(client):
    assert host_allowed("127.0.0.1:8765") and host_allowed("localhost") and not host_allowed("evil.com:8765")
    assert origin_allowed(None) and origin_allowed("http://localhost:5173") and not origin_allowed("https://evil.com")
    assert client.get("/api/projects", headers={"host": "evil.com"}).status_code == 403
    assert client.put("/api/settings/keys", json={"provider": "gemini", "key": "x" * 20},
                      headers={"origin": "https://evil.com"}).status_code == 403
    assert client.get("/api/projects", headers={"origin": "https://evil.com"}).status_code == 200   # reads are fine


# ------------------------------------------------------------------ pause / stop / cancel

@base.register
class _Slow(base.Step):
    name = "_slow"
    title = "slow test step"

    def run(self, ctx, report):
        for i in range(30):
            report(i / 30, f"tick {i}")
            time.sleep(0.02)


@base.register
class _Proc(base.Step):
    name = "_proc"
    title = "child process step"

    def run(self, ctx, report):
        proc = base.track(subprocess.Popen(["sleep", "30"]))
        while proc.poll() is None:
            ctx.check_cancel()
            time.sleep(0.02)
        ctx.check_cancel()


def _wait(job_id, statuses, timeout=10.0):
    t = time.time()
    while time.time() - t < timeout:
        with db.session() as s:
            job = s.get(db.Job, job_id)
            if job.status in statuses:
                return job
        time.sleep(0.02)
    raise AssertionError(f"job {job_id} never reached {statuses}")


@pytest.fixture
def runner(tmp_path):
    r = JobRunner()
    r._thread = threading.Thread(target=r._loop, daemon=True)
    r._thread.start()
    p = projects.create("Runner", _video(tmp_path / "r.mp4", 1))
    yield r, p
    projects.delete(p.slug)


def test_stop_after_step_then_continue(runner):
    r, p = runner
    job = r.submit(p.id, ["_slow", "_slow", "_slow"])
    _wait(job["id"], {"running"})
    time.sleep(0.05)
    assert r.stop(job["id"])
    done = _wait(job["id"], {"stopped"})
    with db.session() as s:
        runs = list(s.exec(db.select(db.StepRun).where(db.StepRun.job_id == done.id).order_by(db.StepRun.position)))
    assert runs[0].status == "done" and runs[-1].status == "stopped"
    nxt = r.continue_job(done.id)
    assert nxt and len(nxt["steps"]) == sum(x.status == "stopped" for x in runs)
    _wait(nxt["id"], {"done"})


def test_pause_suspends_child_and_cancel_kills_it(runner):
    r, p = runner
    job = r.submit(p.id, ["_proc", "_slow"])
    _wait(job["id"], {"running"})
    for _ in range(100):
        ctx = r._ctx.get(job["id"])
        if ctx and ctx.procs:
            break
        time.sleep(0.02)
    proc = ctx.procs[0]
    assert r.pause(job["id"])
    _wait(job["id"], {"paused"})
    state = subprocess.run(["ps", "-o", "stat=", "-p", str(proc.pid)], capture_output=True, text=True).stdout
    assert state.strip().startswith("T")                 # stopped by SIGSTOP
    assert r.resume(job["id"])
    _wait(job["id"], {"running"})
    assert r.cancel(job["id"])
    done = _wait(job["id"], {"cancelled"})
    assert proc.wait(timeout=5) is not None
    with db.session() as s:
        runs = list(s.exec(db.select(db.StepRun).where(db.StepRun.job_id == done.id).order_by(db.StepRun.position)))
    assert [x.status for x in runs] == ["cancelled", "cancelled"]


# ------------------------------------------------------------------ transcript quality

def test_transcript_quality_finds_holes_repeats_and_made_up_lines():
    cues = [Cue(i * 3.0, i * 3.0 + 2.0, f"line {i}") for i in range(20)]           # 0-60 s
    cues += [Cue(200.0 + k, 200.5 + k, "Help me") for k in range(4)]               # loop after a hole
    cues += [Cue(300.0, 302.0, "Thank you for watching!")]
    q = transcript_quality(cues, 400.0)
    assert [h[0] for h in q["holes"]][:1] == [59.0] and q["holes"][-1][1] == 400.0
    assert len(q["repeats"]) == 1 and q["repeats"][0]["text"] == "Help me"
    assert len(q["suspicious"]) == 1
    assert 0 <= q["score"] < 7 and 0 < q["coverage"] < 1


# ------------------------------------------------------------------ Look filters

BASE = {"subtitle_cover": "off", "fill_strength": 0.5, "fill_color": "#112233"}


@pytest.mark.parametrize("fill", ["blur", "darkblur", "fog", "zoom", "mirror", "black", "color"])
def test_every_background_renders(fill, tmp_path):
    src = _video(tmp_path / "f.mp4", 1)
    g = fit_filter(320, 180, 180, 320, {**BASE, "fill": fill})
    assert g.endswith("[v]")
    out = tmp_path / "o.mp4"
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-i", str(src), "-filter_complex", g,
                    "-map", "[v]", "-frames:v", "3", str(out)], check=True)
    assert out.stat().st_size > 0


def test_color_is_sanitised():
    assert "0x000000" in background("[s]", 180, 320, 100, 110, {"fill": "color", "fill_color": "red;evil"})


def test_brand_overlay_graph(tmp_path):
    o = {"logo": True, "logo_pos": "bottom-left", "logo_size": 0.2, "logo_opacity": 0.5, "logo_margin": 0.03}
    ass = tmp_path / "wm.ass"
    brand.write_watermark_ass(ass, {"watermark_text": "© Test {x}", "watermark_pos": "top-right"}, 1080, 1920, 12.0)
    text = ass.read_text()
    assert "\\an9" in text and "{x}" not in text and "(x)" in text
    g = brand.add_brand("[0:v]null[v]", 1080, 1920, o, 1, ass)
    assert "[1:v]" in g and "overlay=30:H-h-32" in g.replace("32", "32") or "overlay=32:H-h-32" in g
    assert "subtitles=" in g and g.endswith("format=yuv420p[v]")
    drift = tmp_path / "d.ass"
    brand.write_watermark_ass(drift, {"watermark_text": "x", "watermark_drift": True}, 1080, 1920, 25.0)
    assert drift.read_text().count("\\move(") == 3


# ------------------------------------------------------------------ export

def test_export_never_overwrites(tmp_path):
    src = tmp_path / "recap_final.mp4"
    src.write_bytes(b"video")
    out = tmp_path / "out"
    out.mkdir()
    a = exporter.export(src, out, "My film: recap?")
    b = exporter.export(src, out, "My film: recap?")
    assert a.name == "My film recap.mp4" and b.name == "My film recap (2).mp4"
    assert db.get_setting("export_dir") == str(out)


def test_export_api_with_dest(client, tmp_path):
    src = _video(tmp_path / "e.mp4", 1)
    p = client.post("/api/projects/register", json={"path": str(src), "name": "Export me"}).json()
    assert client.post(f"/api/projects/{p['slug']}/export", json={"dest": str(tmp_path)}).status_code == 409
    (project_dir(p["slug"]) / "recap_final.mp4").write_bytes(b"fake")
    r = client.post(f"/api/projects/{p['slug']}/export", json={"dest": str(tmp_path)}).json()
    assert r["ok"] and Path(r["path"]).read_bytes() == b"fake"
    client.delete(f"/api/projects/{p['slug']}")


# ------------------------------------------------------------------ edits are applied on Recap now

def test_item_fingerprints(tmp_path):
    from recapper.pipeline.steps._util import item_changed, save_item
    assert item_changed(tmp_path, "01.mp3", {"text": "a"}) is False        # unknown: keep
    save_item(tmp_path, "01.mp3", {"text": "a", "rate": "-15%"})
    assert item_changed(tmp_path, "01.mp3", {"text": "a", "rate": "-15%"}) is False
    assert item_changed(tmp_path, "01.mp3", {"text": "b", "rate": "-15%"}) is True
    assert item_changed(tmp_path, "01.mp3", {"text": "a", "rate": "-5%"}) is True


def test_cut_redoes_clip_when_voice_gets_longer(tmp_path):
    from recapper.pipeline.base import StepContext, get_step
    from recapper.services import ffmpeg as ff
    p = projects.create("Recut", _video(tmp_path / "long.mp4", 8))
    db.update_project(p.slug, config={"clips": [{"start": "00:00:01", "end": "00:00:02", "name": "01-a"}]})
    ctx = StepContext(slug=p.slug)
    get_step("cut").run(ctx, lambda *a: None)
    clip = project_dir(p.slug) / "clips" / "01-a.mp4"
    assert ff.duration(clip) < 1.5
    time.sleep(0.05)
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=duration=3",
                    str(project_dir(p.slug) / "narration" / "01.mp3")], check=True)
    get_step("cut").run(ctx, lambda *a: None)
    assert ff.duration(clip) > 3.5                                        # grew to fit the new voice
    projects.delete(p.slug)


# ------------------------------------------------------------------ logo shapes and animated GIF

@pytest.mark.parametrize("shape", ["circle", "rounded", "star", "hexagon", "heart"])
def test_logo_shape_masks(shape, tmp_path):
    import cv2
    mask, ring = brand.shape_assets(shape, 120, 0.05, "#FFD700", tmp_path)
    m = cv2.imread(str(mask), cv2.IMREAD_GRAYSCALE)
    assert m.shape == (120, 120) and m[60, 60] > 200 and m[0, 0] == 0     # inside shows, corner hidden
    assert ring is not None and cv2.imread(str(ring), cv2.IMREAD_UNCHANGED).shape == (120, 120, 4)
    assert brand.shape_assets(shape, 120, 0.0, "#FFD700", tmp_path)[1] is None   # no border


def _render_logo(tmp_path, logo: Path, shape: str) -> Path:
    from recapper.pipeline.options import DEFAULTS
    from recapper.pipeline.steps import reframe
    from recapper.services import ffmpeg as ff
    proj = tmp_path / "proj"
    (proj / "brand").mkdir(parents=True)
    logo.rename(proj / "brand" / logo.name)
    piece = _video(tmp_path / "piece.mp4", 3)
    o = {k: DEFAULTS.get(k) for k in reframe.KEYS}
    o.update(fill="blur", subtitle_cover="off", logo=True, logo_size=0.4, logo_shape=shape, logo_border=0.05, _bars=None)
    dst = tmp_path / "out.mp4"
    reframe.render_one(piece, dst, o, 180, 320, ff.video_codec_args("libx264", 70, preview=True),
                       lambda *a: None, proj, proj / "brand")
    return dst


def _pixel(path: Path, t: float, x: int, y: int) -> tuple[int, int, int]:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1",
                          "-vf", f"crop=6:6:{x}:{y},scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True).stdout
    return raw[0], raw[1], raw[2]


def test_animated_gif_logo_loops_and_ends_with_the_video(tmp_path):
    from recapper.services import ffmpeg as ff
    gif = tmp_path / "logo.gif"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=96x96:d=0.5:r=10",
                    "-f", "lavfi", "-i", "color=blue:s=96x96:d=0.5:r=10", "-filter_complex", "[0][1]concat=n=2:v=1",
                    "-loop", "0", str(gif)], check=True)
    out = _render_logo(tmp_path, gif, "circle")
    assert abs(ff.duration(out) - 3.0) < 0.2                 # an endless GIF must not make the video endless
    x, y = 180 - 6 - 36, 6 + 30                                # middle of the top-right logo
    reds = [_pixel(out, t, x, y)[0] > 150 for t in (0.2, 0.7, 1.2, 1.7, 2.2)]
    assert reds == [True, False, True, False, True]            # red, blue, red...: it loops


def test_logo_upload_detects_gif(client, tmp_path):
    src = _video(tmp_path / "g.mp4", 1)
    p = client.post("/api/projects/register", json={"path": str(src), "name": "Gif logo"}).json()
    gif = tmp_path / "a.gif"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc=s=64x64:d=0.5:r=10",
                    "-loop", "0", str(gif)], check=True)
    r = client.post(f"/api/projects/{p['slug']}/logo", files={"file": ("a.gif", gif.read_bytes(), "image/gif")}).json()
    assert r["animated"] and r["has_logo"]
    png = tmp_path / "b.png"
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "lavfi", "-i", "color=red:s=64x64",
                    "-frames:v", "1", str(png)], check=True)
    r = client.post(f"/api/projects/{p['slug']}/logo", files={"file": ("b.png", png.read_bytes(), "image/png")}).json()
    assert r["has_logo"] and not r["animated"]               # the GIF was replaced
    assert client.post(f"/api/projects/{p['slug']}/logo", files={"file": ("x.txt", b"hello", "text/plain")}).status_code == 400
    client.delete(f"/api/projects/{p['slug']}")
