"""Extra story lines, cards and stock video (fake LLM, no network)."""
import json
import subprocess

import pytest

from recapper.core import db, secrets
from recapper.pipeline import cards, extras, film
from recapper.pipeline.base import StepContext, StepSkipped
from recapper.pipeline.steps import explain as ex
from recapper.pipeline.steps import plan as plan_step
from recapper.pipeline.steps.broll import Broll
from recapper.pipeline.steps.recap import Recap
from recapper.services import ffmpeg, stock


def line(after, text="abc", **visual):
    return {"after": after, "kind": "who", "text": text, "visual": {"type": "text", "title": "T", **visual}}


@pytest.fixture()
def project(tmp_path):
    db.engine()
    slug = f"extras-{tmp_path.name}".lower().replace("_", "-")[:60]
    with db.session() as s:
        s.add(db.Project(slug=slug, name="X", source_path="/nowhere.mp4", meta_json='{"duration": 60}'))
        s.commit()
    ctx = StepContext(slug)
    (ctx.dir / "narration.txt").write_text("one two three\nfour five six\n")
    (ctx.dir / "plan.json").write_text(json.dumps({"outline": {}, "segments": [
        {"index": 1, "start": 0, "end": 2}, {"index": 2, "start": 2, "end": 4}]}))
    return ctx


def test_clean_items_order_ids_budget():
    items, dropped = extras.clean_items([line(2), {**line(0), "id": 1}, line(9), line(1, ""), {**line(1), "id": 1}], 2)
    assert [x["after"] for x in items] == [0, 1, 2] and dropped == 2
    assert len({x["id"] for x in items}) == 3
    assert extras.clean_items([line(0, "a" * 10), line(1, "b" * 10)], 2, budget=15)[1] == 1
    assert extras.clean_visual({"type": "people", "items": []})["type"] == "text"
    assert extras.clean_visual({"type": "stock", "search": ""})["type"] == "text"


def test_wrap_breaks_burmese_between_syllables():
    text = "အကျဉ်းထောင်မှူးကြီးကအမှန်တရားကိုဖုံးကွယ်ထားတယ်"
    lines = cards.wrap(text, 6)
    assert len(lines) > 1 and "".join(lines) == text
    assert not any(cards._MARK.match(x[0]) or x[1:2] == "\u103A" for x in lines)


def test_explain_saves_lines(project, monkeypatch):
    asked = []

    def ask(system, user, schema, **kw):
        asked.append(user)
        return {"lines": [line(1, "hi")], "clips": [{"clip": 2, "search": "rain"}]}, "Fake"
    monkeypatch.setattr(ex, "llm_ready", lambda: True)
    monkeypatch.setattr(ex, "ask_json", ask)
    ex.Explain().run(project, lambda p, m: None)
    data = extras.load(project.dir)
    assert data["items"][0]["text"] == "hi" and data["scenery"] == {"2": "rain"} and "one two three" in asked[0]
    with pytest.raises(StepSkipped):
        ex.Explain().run(project, lambda p, m: None)
    project.params["extra_lines"] = False
    assert extras.wanted(project) == []


@pytest.fixture()
def rendered(project, monkeypatch):
    """Two 1 s clips, voices of 0.5 s and 3 s, and an extra line after clip 1."""
    def make(path, *args):
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args, str(path)], check=True)
    for i, voice in ((1, 0.5), (2, 3)):
        make(project.dir / "final" / f"0{i}_a.mp4", "-f", "lavfi", "-i", "testsrc=s=180x320:d=1:r=25", "-pix_fmt", "yuv420p")
        make(project.dir / "narration" / f"0{i}.mp3", "-f", "lavfi", "-i", f"sine=d={voice}")
    make(project.dir / "narration" / "x01.mp3", "-f", "lavfi", "-i", "sine=d=1")
    items, _ = extras.clean_items([line(1)], 2)
    extras.save(project.dir, {"items": items, "scenery": {"2": "rain"}})
    project.params.update(encoder="x264", align_narration=False)
    make(project.dir / "stock.mp4", "-f", "lavfi", "-i", "color=red:s=320x180:d=1:r=25", "-pix_fmt", "yuv420p")
    return project


def run(ctx):
    said = []
    Broll().run(ctx, lambda p, m: said.append(m))
    Recap().run(ctx, lambda p, m: said.append(m))
    return said[-1], ffmpeg.duration(ctx.dir / "recap_final.mp4")


def test_card_between_clips_and_freeze_without_key(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: [])
    msg, length = run(rendered)
    assert "continued with B-roll" in msg
    assert length == pytest.approx(1.0 + 1.8 + 3.5, abs=0.4)      # clip 1 + extra line + clip 2
    # Removing the line removes it from the video, and its picture.
    extras.save(rendered.dir, {"items": [], "scenery": {}})
    Recap().run(rendered, lambda p, m: None)
    assert ffmpeg.duration(rendered.dir / "recap_final.mp4") == pytest.approx(4.5, abs=0.4)


def test_hook_overlay_is_burned_into_first_recap_part(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: [])
    if not ffmpeg.libass_ffmpeg():
        pytest.skip("FFmpeg build has no libass subtitles filter")
    (rendered.dir / "plan.json").write_text(json.dumps({
        "segments": [{"index": 1, "start": 0, "end": 1}, {"index": 2, "start": 2, "end": 4}],
        "hook": {"status": "selected", "overlay": {"text": "THE DOOR WAS LOCKED", "start_time": 0.15,
                 "end_time": 0.8, "position": "top", "style": "hook", "animation": "fade", "priority": 1}},
    }))
    rendered.params.update(encoder="x264", align_narration=False, captions=False, force=True)
    Recap().run(rendered, lambda p, m: None)
    part = rendered.dir / "recap_parts" / "01.mp4"
    assert ffmpeg.probe(part)["video"] is not None
    assert ffmpeg.duration(rendered.dir / "recap_final.mp4") > 1


def test_stock_fills_the_gap(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: ["pexels"])
    monkeypatch.setattr(stock, "find", lambda *a: {"id": "pexels-1", "path": rendered.dir / "stock.mp4", "page": "p",
                                                   "author": "A", "provider": "pexels", "license": "L"})
    msg, length = run(rendered)
    assert "continued with B-roll" in msg and length == pytest.approx(6.3, abs=0.4)
    assert "by A" in (rendered.dir / "broll_credits.txt").read_text()
    # The end of clip 2 shows the red stock clip, not the frozen test picture.
    px = subprocess.run(["ffmpeg", "-v", "error", "-ss", "3", "-i", str(rendered.dir / "recap_parts" / "02.mp4"), "-frames:v", "1",
                         "-vf", "scale=1:1,format=rgb24", "-f", "rawvideo", "-"], capture_output=True).stdout
    assert px[0] > 120 and px[1] < 80


def test_stock_library_reuses_and_hides_key(monkeypatch):
    secrets.set("pixabay_api_key", "SECRETKEY123")
    calls = []

    class Reply:
        status_code = 200

        def json(self):
            return {"hits": [{"id": 7, "pageURL": "p", "user": "U", "duration": 9,
                              "videos": {"s": {"url": "u", "width": 640, "height": 360},
                                         "l": {"url": "big", "width": 1920, "height": 1080}}}]}
    monkeypatch.setattr(stock.httpx, "get", lambda url, **kw: calls.append(kw) or Reply())
    monkeypatch.setattr(stock, "_download", lambda url, dst: dst.write_text(url))
    try:
        first = stock.find("City, Rain!", 1920, 1080, 5)
        again = stock.find("city rain", 1920, 1080, 5)
        assert first["id"] == again["id"] == "pixabay-7" and len(calls) == 1 and first["path"].read_text() == "big"

        def broken(url, **kw):
            raise stock.httpx.ConnectError(f"{url}?key=SECRETKEY123")
        monkeypatch.setattr(stock.httpx, "get", broken)
        with pytest.raises(stock.StockError) as e:
            stock.find("sea", 1920, 1080, 5)
        assert "SECRETKEY" not in str(e.value)
    finally:
        secrets.delete("pixabay_api_key")


def test_overlay_choice(monkeypatch, tmp_path):
    monkeypatch.setattr(film, "folder", lambda: tmp_path)
    monkeypatch.setattr(film, "_make", lambda name: tmp_path / f"made-{name}")
    (tmp_path / "smoke.gif").write_text("x")
    assert film.overlay("none") is None and film.overlay("") is None and film.overlay("unknown") is None
    assert film.overlay("rain")[0] == "rain" and film.overlay("smoke")[1].name == "smoke.gif" and "smoke" in film.names()


def test_overlay_loop_is_seamless():
    frames = list(film._frames("snow"))
    step = abs(frames[1].astype(int) - frames[0]).mean()
    assert abs(frames[0].astype(int) - frames[-1]).mean() < step * 1.5


def test_freeze_frame_and_old_film_everywhere(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: [])
    items, _ = extras.clean_items([line(1, type="freeze", items=[{"label": "Zoe", "note": "detective"}])], 2)
    extras.save(rendered.dir, {"items": items, "scenery": {}})
    rendered.params.update(film_look="old", film_look_on="all")
    _, length = run(rendered)
    assert length == pytest.approx(6.3, abs=0.4)
    said = []
    Broll().run(rendered, lambda p, m: said.append(m))
    assert ", 0 new" in said[-1]         # nothing changed: nothing is drawn again


def test_review_mode(project, monkeypatch):
    asked = []

    def ask(system, user, schema, **kw):
        asked.append((system, user))
        if "segments" in schema["properties"]:
            return {"segments": [{"start": t, "end": t + 30, "act": "setup", "beat": "b", "why": "the acting"}
                                 for t in range(0, 600, 60)]}, "Fake"
        if "lines" in schema["properties"]:
            return {"lines": [line(1, "x" * 30)], "clips": []}, "Fake"
        return {"setup": "s", "ending": "e"}, "Fake"
    srt_file = project.dir / "srt" / "t.srt"
    srt_file.write_text("1\n00:00:01,000 --> 00:00:03,000\nhello\n\n")
    project.set_file("srt", srt_file)
    db.update_project(project.slug, meta={"duration": 600})
    for mod in (plan_step, ex):
        monkeypatch.setattr(mod, "llm_ready", lambda: True)
        monkeypatch.setattr(mod, "ask_json", ask)
    project.params.update(recap_mode="review", target_minutes=3, force=True)
    plan_step.PlanClips().run(project, lambda p, m: None)
    plan = json.loads((project.dir / "plan.json").read_text())
    lengths = [s["end"] - s["start"] for s in plan["segments"]]
    assert plan["style"] == "review" and max(lengths) <= 12.01 and sum(lengths) <= 180 * 0.35 * 1.1 + 0.01
    assert [s["index"] for s in plan["segments"]] == list(range(1, len(lengths) + 1))
    assert "criticism" in asked[0][0]
    (project.dir / "narration.txt").write_text("a comment on it\n" * len(lengths))
    ex.Explain().run(project, lambda p, m: None)
    assert "This video is a review" in asked[-1][0]


def test_grain_has_a_bitrate_limit():
    assert ffmpeg.capped(["-c:v", "h264_videotoolbox", "-q:v", "65", "-allow_sw", "1"], 1080, 1920) == [
        "-c:v", "h264_videotoolbox", "-b:v", "12000k", "-allow_sw", "1"]
    assert ffmpeg.capped(["-c:v", "libx264", "-crf", "20"], 360, 640)[-4:] == ["-maxrate", "1500k", "-bufsize", "3000k"]


def test_ai_designs_every_clip(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: [])
    monkeypatch.setattr(ex, "llm_ready", lambda: True)
    asked = []

    def ask(system, user, *a, **k):
        asked.append((system, user))
        return {"lines": [line(1, "x", look="noir", enter="flash"), line(1, "y", look="nonsense")],
                "clips": [{"clip": 1, "search": "sea", "look": "off", "overlay": "none", "motion": "none", "enter": "cut"},
                          {"clip": 2, "search": "rain", "look": "old", "motion": "push_in", "why": "a memory"}]}, "Fake"
    monkeypatch.setattr(ex, "ask_json", ask)
    rendered.params.update(force=True, extra_share=1.0, effects="subtle")
    ex.Explain().run(rendered, lambda p, m: None)
    assert "going back in time" in asked[0][0] and "subtle" in asked[0][1]
    data = extras.load(rendered.dir)
    assert list(data["design"]) == ["2"] and data["design"]["2"]["why"] == "a memory"
    assert [(x["visual"]["look"], x["visual"]["enter"]) for x in data["items"]] == [("noir", "flash"), ("off", "cut")]
    use = lambda look, where, effects, i: film.clip_design(look, where, effects, data["design"], i)  # noqa: E731
    assert use("auto", "broll", "medium", 1) == film.PLAIN
    assert use("auto", "broll", "off", 2) == {**film.PLAIN, "look": "old"}
    assert use("off", "all", "medium", 2)["look"] == "off" and use("cold", "all", "medium", 1)["look"] == "cold"

    # Only the clip whose design changes is rendered again.
    rendered.params["force"] = False
    extras.save(rendered.dir, {**data, "items": []})
    Recap().run(rendered, lambda p, m: None)
    parts = [rendered.dir / "recap_parts" / f"0{i}.mp4" for i in (1, 2)]
    before = [p.stat().st_mtime_ns for p in parts]
    extras.save(rendered.dir, {**data, "items": [], "design": {"2": {"look": "warm"}}})
    Recap().run(rendered, lambda p, m: None)
    after = [p.stat().st_mtime_ns for p in parts]
    assert after[0] == before[0] and after[1] > before[1]


def test_rewind_adds_a_lead_and_delays_the_voice(rendered, monkeypatch):
    monkeypatch.setattr(stock, "providers", lambda: [])
    clip = rendered.dir / "final" / "01_a.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=180x320:d=3:r=25", "-f", "lavfi", "-i",
                    "sine=d=3", "-pix_fmt", "yuv420p", str(clip)], check=True)
    every = {"look": "cinema", "overlay": "dust", "motion": "shake", "enter": "rewind", "title": "Eight years ago"}
    extras.save(rendered.dir, {"items": [], "scenery": {}, "design": {"1": every, "2": {"enter": "glitch", "motion": "pull_out"}}})
    Recap().run(rendered, lambda p, m: None)
    part = rendered.dir / "recap_parts" / "01.mp4"
    assert ffmpeg.duration(part) == pytest.approx(0.5 + 0.5 + film.REWIND, abs=0.15)
    quiet = ffmpeg.silences(part, min_len=0.3)
    assert quiet and quiet[0][0] < 0.1 and quiet[0][1] == pytest.approx(film.REWIND, abs=0.12)


@pytest.mark.parametrize("look", list(film.LOOKS))
def test_every_look_renders(look, tmp_path):
    g = film.look_graph(look, "[0:v]", "[v]", 1, 180, 320)
    ffmpeg.run_quiet(["-f", "lavfi", "-i", "testsrc=s=180x320:d=0.4:r=25", *film.look_args(look), "-filter_complex", g,
                      "-map", "[v]", "-t", "0.4", str(tmp_path / "o.mp4")])
    assert ffmpeg.probe(tmp_path / "o.mp4")["video"]["height"] == 320


def test_ai_never_puts_a_name_on_a_film_frame(project, monkeypatch):
    monkeypatch.setattr(ex, "llm_ready", lambda: True)
    monkeypatch.setattr(ex, "ask_json", lambda *a, **k: ({"lines": [
        line(1, "x", type="freeze", items=[{"label": "Ann", "note": "spy"}])], "clips": []}, "Fake"))
    project.params.update(extra_share=1.0)
    ex.Explain().run(project, lambda p, m: None)
    assert extras.load(project.dir)["items"][0]["visual"]["type"] == "people"
