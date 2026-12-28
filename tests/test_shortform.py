from recapper.pipeline.captions import caption_events, write_ass, write_overlay_ass
from recapper.pipeline.shortform import (
    SCORE_FIELDS,
    first_minute_pacing,
    score_hook,
    validate_caption_events,
    validate_hook_candidates,
    validate_render_plan,
    validate_timeline,
)
from recapper.pipeline.transcribe.srt import Cue


def candidate(key, kind, start, line, **changes):
    scores = {name: 8 for name in SCORE_FIELDS}
    return {
        "id": key,
        "type": kind,
        "emotion": "curiosity" if kind == "mystery" else "sadness" if kind == "emotional" else "fear",
        "spoiler_level": "low",
        "visual_keywords": ["dark room", "doorway"],
        "narration": "He hears a voice from the room he just locked.",
        "overlay_text": "SOMEONE IS INSIDE",
        "scene_start": start,
        "scene_end": start + 8,
        "supporting_evidence": line,
        "editor_reason": "The visual and exact line create a clear question.",
        **scores,
        **changes,
    }


def test_hook_scores_and_editor_recommendation_wins_over_highest_score():
    rows = [
        candidate("A", "mystery", 10, "Who is there?", **{k: 10 for k in SCORE_FIELDS}),
        candidate("B", "emotional", 30, "I thought you were gone.", **{k: 8 for k in SCORE_FIELDS}),
        candidate("C", "conflict", 50, "We have to leave now.", **{k: 9 for k in SCORE_FIELDS}),
    ]
    assert score_hook(rows[0]) > score_hook(rows[1])
    selected, issues = validate_hook_candidates(
        {"candidates": rows, "recommended_candidate": "B", "final_editor_decision": "B has the best emotional fit."},
        [Cue(10, 12, "Who is there?"), Cue(30, 32, "I thought you were gone."), Cue(50, 52, "We have to leave now.")],
        [{"start": 0, "end": 20}, {"start": 20, "end": 40}, {"start": 40, "end": 60}], 60,
    )
    assert selected and selected["candidate_id"] == "B"
    assert selected["overlay"]["text"] == "SOMEONE IS INSIDE"
    assert not issues


def test_hook_falls_back_for_unsupported_and_spoiler_prone_candidate():
    rows = [
        candidate("A", "mystery", 10, "A line from the scene.", spoiler_score=2),
        candidate("B", "emotional", 30, "A line from the scene.", spoiler_score=2),
        candidate("C", "conflict", 50, "A line from the scene.", spoiler_score=2),
    ]
    selected, issues = validate_hook_candidates(
        {"candidates": rows, "recommended_candidate": "A", "final_editor_decision": "A"},
        [Cue(10, 12, "A line from the scene."), Cue(30, 32, "A line from the scene."),
         Cue(50, 52, "A line from the scene.")],
        [{"start": 0, "end": 20}, {"start": 20, "end": 40}, {"start": 40, "end": 60}], 60,
    )
    assert selected is None
    assert any("spoiler-control score" in issue for issue in issues)

    rows[0]["supporting_evidence"] = "invented line"
    selected, issues = validate_hook_candidates(
        {"candidates": rows, "recommended_candidate": "A", "final_editor_decision": "A"},
        [Cue(10, 12, "A line from the scene."), Cue(30, 32, "A line from the scene."),
         Cue(50, 52, "A line from the scene.")],
        [{"start": 0, "end": 20}, {"start": 20, "end": 40}, {"start": 40, "end": 60}], 60,
    )
    assert selected is None
    assert any("matching timestamped transcript evidence" in issue for issue in issues)


def test_timeline_and_caption_timestamps_are_validated_and_bounded():
    cues = [Cue(0, 2, "first"), Cue(1, 3, "overlap"), Cue(8, 12, "past end")]
    issues = validate_timeline(cues, 10)
    assert any("overlaps" in issue for issue in issues)
    assert any("invalid timestamps" in issue for issue in issues)
    events = caption_events("One sentence. Another sentence.", [{"start": 0, "end": 20, "text": "One sentence. Another sentence."}], 4, 12)
    assert events and events[-1][1] <= 4
    assert validate_caption_events(events, 4) == []
    assert validate_caption_events([(0, 5, "late")], 4)


def test_overlay_and_render_plan_validation(tmp_path):
    overlay_file = tmp_path / "hook.ass"
    write_overlay_ass(overlay_file, {"text": "THE DOOR WAS ALREADY LOCKED", "start_time": 0.2,
                                     "end_time": 2.7, "position": "top", "animation": "pop"},
                      0.0, 1080, 1920, "Arial")
    content = overlay_file.read_text()
    assert "THE DOOR WAS" in content and "\\fad" not in content
    plan = {"segments": [{"start": 10, "end": 18}], "hook": {"status": "selected", "overlay": {
        "text": "THE DOOR", "start_time": 0.2, "end_time": 2.7}}}
    assert validate_render_plan(plan, 20) == []
    assert validate_render_plan(plan, 12)


def test_caption_style_is_configurable_and_uses_safe_placement(tmp_path):
    path = tmp_path / "captions.ass"
    write_ass(path, [(0, 1, "A short caption")], 0, 1080, 1920, "Arial", size_percent=5,
              color="#FFCC00", outline_color="#112233", stroke=5, shadow=3, position="top")
    rendered = path.read_text()
    assert "&H0000CCFF&" in rendered and "&H00332211&" in rendered
    assert ",5,3,8," in rendered


def test_first_minute_pacing_flags_long_sentences():
    pace = first_minute_pacing(["One short line.", "This sentence has many words and deliberately keeps going "
                                "until it crosses the twenty four word opening sentence limit for mobile narration "
                                "without giving the viewer a natural pause."], 10)
    assert pace["segments_in_first_minute"] == 2
    assert pace["estimated_total_seconds"] > 0
    assert pace["overlong_sentences"]
