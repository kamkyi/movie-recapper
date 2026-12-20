"""Plan and write-narration with a fake LLM (no network)."""
import json

import pytest

from recapper.core import db
from recapper.pipeline.base import StepContext, StepSkipped
from recapper.pipeline.steps import plan as plan_step
from recapper.pipeline.steps import write_narration as wn
from recapper.pipeline.story import PLAN_FILE
from recapper.pipeline.transcribe.srt import Cue, write


@pytest.fixture()
def project():
    db.engine()
    slug = "fake-llm-film"
    with db.session() as s:
        if not db.project_by_slug(slug):
            s.add(db.Project(slug=slug, name="Fake", source_path="/nowhere.mp4",
                             meta_json=json.dumps({"duration": 300.0})))
            s.commit()
    ctx = StepContext(slug)
    for f in ctx.dir.rglob("*"):
        if f.is_file() and f.suffix in (".json", ".txt"):
            f.unlink()
    db.update_project(slug, config={"clips": []})
    srt_path = ctx.dir / "srt" / "transcript.srt"
    write(srt_path, [Cue(t, t + 3, f"line {t}") for t in range(0, 300, 10)])
    ctx.set_file("srt", srt_path)
    (ctx.dir / "scenes.json").write_text(json.dumps({"scenes": [{"start": float(t), "end": float(t + 20)} for t in range(0, 300, 20)]}))
    return ctx


def fake_llm(monkeypatch, module, replies):
    calls = []

    def ask(system, user, schema, **kw):
        calls.append(user)
        return replies[len(calls) - 1], "Fake model"
    monkeypatch.setattr(module, "llm_ready", lambda: True)
    monkeypatch.setattr(module, "ask_json", ask)
    return calls


def test_plan_then_narration(project, monkeypatch):
    outline = {"title": "T", "logline": "L", "setup": "s", "problem": "p", "turn": "t", "ending": "e", "characters": []}
    segs = {"segments": [
        {"start": "00:00:19", "end": "00:00:41", "act": "setup", "beat": "a", "why": "w"},
        {"start": "00:02:01", "end": "00:02:39", "act": "ending", "beat": "b", "why": "w"},
    ]}
    calls = fake_llm(monkeypatch, plan_step, [outline, segs])
    plan_step.PlanClips().run(project, lambda p, m: None)
    plan = json.loads((project.dir / PLAN_FILE).read_text())
    assert plan["mode"] == "llm" and plan["planned_by"] == "Fake model"
    assert [(s["start"], s["end"]) for s in plan["segments"]] == [(20.04, 39.96), (120.04, 159.96)]   # snapped to cuts
    assert "Scene cuts" in calls[1]
    assert db.project_by_slug(project.slug).config["clips"][0]["name"] == "01_setup"

    with pytest.raises(StepSkipped):            # planned already
        plan_step.PlanClips().run(project, lambda p, m: None)

    fake_llm(monkeypatch, wn, [{"lines": [{"index": 1, "narration": "ပထမ"}, {"index": 2, "narration": "ဒုတိယ"}]}])
    wn.WriteNarration().run(project, lambda p, m: None)
    assert (project.dir / "narration.txt").read_text(encoding="utf-8").split() == ["ပထမ", "ဒုတိယ"]


def test_plan_stops_on_story_gaps(project, monkeypatch):
    (project.dir / "story_check.json").write_text(json.dumps({"complete": False, "gaps": [], "summary": ""}))
    fake_llm(monkeypatch, plan_step, [])
    with pytest.raises(RuntimeError, match="gaps"):
        plan_step.PlanClips().run(project, lambda p, m: None)
