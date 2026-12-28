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
    scores = {"curiosity_score": 9, "emotional_score": 8, "clarity_score": 9, "originality_score": 8,
              "accuracy_score": 9, "first_three_seconds_score": 9, "retention_score": 9, "spoiler_score": 9,
              "visual_fit_score": 8, "spoken_language_score": 9, "overall_score": 9}
    hook = {"candidates": [
        {"id": "A", "type": "mystery", "emotion": "curiosity", "spoiler_level": "low", "visual_keywords": ["dark doorway"],
         "narration": "Who is waiting outside?", "overlay_text": "WHO IS OUTSIDE?",
         "scene_start": 60, "scene_end": 70, "supporting_evidence": "line 60", "editor_reason": "Strong question.", **scores},
        {"id": "B", "type": "emotional", "emotion": "sadness", "spoiler_level": "low", "visual_keywords": ["woman", "phone"],
         "narration": "She hears the one voice she thought was gone.", "overlay_text": "SHE HEARD HIM AGAIN",
         "scene_start": 100, "scene_end": 110, "supporting_evidence": "line 100", "editor_reason": "Clear emotional turn.", **scores},
        {"id": "C", "type": "conflict", "emotion": "fear", "spoiler_level": "medium", "visual_keywords": ["police lights"],
         "narration": "The police are closing in on him.", "overlay_text": "THE HUNT BEGINS",
         "scene_start": 140, "scene_end": 150, "supporting_evidence": "line 140", "editor_reason": "Clear stakes.", **scores},
    ], "recommended_candidate": "B", "final_editor_decision": "B pairs a clear emotion with a restrained spoiler."}
    segs = {"segments": [
        {"start": "00:00:19", "end": "00:00:41", "act": "setup", "beat": "a", "why": "w"},
        {"start": "00:02:01", "end": "00:02:39", "act": "ending", "beat": "b", "why": "w"},
    ]}
    calls = fake_llm(monkeypatch, plan_step, [outline, hook, segs])
    plan_step.PlanClips().run(project, lambda p, m: None)
    plan = json.loads((project.dir / PLAN_FILE).read_text())
    assert plan["mode"] == "llm" and plan["planned_by"] == "Fake model"
    assert plan["hook"]["candidate_id"] == "B"
    assert [(s["start"], s["end"]) for s in plan["segments"]] == [(100, 110), (20.04, 39.96), (120.04, 159.96)]
    assert "Scene cuts" in calls[2]
    assert db.project_by_slug(project.slug).config["clips"][0]["name"] == "01_hook"

    with pytest.raises(StepSkipped):            # planned already
        plan_step.PlanClips().run(project, lambda p, m: None)

    fake_llm(monkeypatch, wn, [{"lines": [{"index": 2, "narration": "ပထမ"}, {"index": 3, "narration": "ဒုတိယ"}]}])
    wn.WriteNarration().run(project, lambda p, m: None)
    written = (project.dir / "narration.txt").read_text(encoding="utf-8").splitlines()
    assert written[0] == "She hears the one voice she thought was gone."
    assert len(written) == 3 and all(written[1:])
    plan = json.loads((project.dir / PLAN_FILE).read_text())
    assert plan["first_minute"]["segments_in_first_minute"] == 3


def test_plan_stops_on_story_gaps(project, monkeypatch):
    (project.dir / "story_check.json").write_text(json.dumps({"complete": False, "gaps": [], "summary": ""}))
    fake_llm(monkeypatch, plan_step, [])
    with pytest.raises(RuntimeError, match="gaps"):
        plan_step.PlanClips().run(project, lambda p, m: None)
