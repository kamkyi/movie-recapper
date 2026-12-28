"""Validation and editorial scoring for short-form cold opens."""
from __future__ import annotations

import re
from typing import Any

from recapper.pipeline.story import parse_ts
from recapper.pipeline.transcribe.srt import Cue

SCORE_FIELDS = (
    "curiosity_score", "emotional_score", "clarity_score", "originality_score", "accuracy_score",
    "first_three_seconds_score", "retention_score", "spoiler_score", "visual_fit_score", "spoken_language_score",
)
WEIGHTS = {
    "curiosity_score": 0.12, "emotional_score": 0.08, "clarity_score": 0.10, "originality_score": 0.06,
    "accuracy_score": 0.18, "first_three_seconds_score": 0.12, "retention_score": 0.10,
    "spoiler_score": 0.10, "visual_fit_score": 0.07, "spoken_language_score": 0.07,
}


def score_hook(candidate: dict[str, Any]) -> float:
    """Return a weighted 1–10 score; accuracy and spoiler control carry extra weight."""
    return round(sum(float(candidate[key]) * weight for key, weight in WEIGHTS.items()), 2)


def _text(value: Any, maximum: int) -> str:
    return " ".join(str(value or "").split())[:maximum]


def validate_hook_candidates(
    data: dict[str, Any], cues: list[Cue], scenes: list[dict], duration: float, *,
    strategy: str = "auto", avoid_ending_spoilers: bool = True,
) -> tuple[dict[str, Any] | None, list[str]]:
    """Validate candidate evidence, timing, language and spoiler risk, then honor the editor's choice."""
    notes: list[str] = []
    by_id: dict[str, dict[str, Any]] = {}
    errors: dict[str, str] = {}
    if not isinstance(data, dict) or not isinstance(data.get("candidates"), list):
        return None, ["hook candidates missing or malformed"]
    if len(data["candidates"]) != 3:
        return None, ["hook output must contain exactly three candidates"]

    scene_rows = [s for s in scenes if isinstance(s, dict) and _finite(s.get("start")) and _finite(s.get("end"))]
    for raw in data["candidates"]:
        if not isinstance(raw, dict):
            continue
        key = str(raw.get("id", ""))
        if key not in {"A", "B", "C"} or key in by_id:
            continue
        try:
            start, end = parse_ts(raw["scene_start"]), parse_ts(raw["scene_end"])
            if any(type(raw[name]) is not int for name in SCORE_FIELDS):
                raise ValueError("scores must be integers")
            scores = {name: raw[name] for name in SCORE_FIELDS}
            if any(not 1 <= scores[name] <= 10 for name in SCORE_FIELDS):
                raise ValueError("scores must be integers from 1 to 10")
        except (KeyError, TypeError, ValueError) as exc:
            errors[key] = f"{key}: invalid timing or scores ({exc})"
            continue
        raw_narration, raw_overlay = str(raw.get("narration", "")), str(raw.get("overlay_text", ""))
        if len(raw_narration) > 240 or len(raw_overlay) > 48:
            errors[key] = f"{key}: narration or overlay text is too long"
            continue
        narration = _text(raw_narration, 240)
        overlay = _text(raw_overlay, 48)
        evidence = _text(raw.get("supporting_evidence"), 180)
        reason = _text(raw.get("editor_reason"), 500)
        kind = str(raw.get("type", ""))
        emotion = str(raw.get("emotion", ""))
        spoiler_level = str(raw.get("spoiler_level", ""))
        keywords = raw.get("visual_keywords")
        expected_kind = {"A": "mystery", "B": "emotional", "C": "conflict"}.get(key)
        if kind != expected_kind:
            errors[key] = f"{key}: unknown hook type"
            continue
        if emotion not in {"shock", "fear", "sadness", "curiosity", "anger", "joy"} or spoiler_level not in {"low", "medium", "high"}:
            errors[key] = f"{key}: invalid emotion or spoiler level"
            continue
        if not isinstance(keywords, list) or not 1 <= len(keywords) <= 5 or any(not str(word).strip() for word in keywords):
            errors[key] = f"{key}: visual keywords must contain 1–5 phrases"
            continue
        if not (0 <= start < end <= duration) or not (3.0 <= end - start <= 12.0):
            errors[key] = f"{key}: scene must be 3–12 seconds and within the film"
            continue
        if not narration or not overlay or not reason:
            errors[key] = f"{key}: narration, overlay, and editor reason are required"
            continue
        words = narration.split()
        if len(words) > 35 or len(re.findall(r"[.!?]+", narration)) > 2:
            errors[key] = f"{key}: narration is too long for a cold open"
            continue
        relevant = [c for c in cues if c.start < end and c.end > start and c.text.strip()]
        exact_evidence = evidence and any(evidence.casefold() in c.text.casefold() for c in relevant)
        matching_scene = next((s for s in scene_rows if float(s["start"]) <= start + 0.75 and float(s["end"]) >= end - 0.75), None)
        if not relevant or not exact_evidence:
            errors[key] = f"{key}: no matching timestamped transcript evidence"
            continue
        if scene_rows and matching_scene is None:
            errors[key] = f"{key}: selected moment does not fit one detected scene"
            continue
        if scores["accuracy_score"] < 7 or scores["spoken_language_score"] < 7:
            errors[key] = f"{key}: accuracy or spoken-language score is below 7"
            continue
        if avoid_ending_spoilers and (scores["spoiler_score"] < 7 or spoiler_level == "high"):
            errors[key] = f"{key}: spoiler-control score is below 7"
            continue
        by_id[key] = {
            "id": key, "type": kind, "emotion": emotion, "spoiler_level": spoiler_level,
            "visual_keywords": [_text(word, 48) for word in keywords], "narration": narration, "scene_start": round(start, 3),
            "scene_end": round(end, 3), "scores": scores, "overall_score": score_hook(scores),
            "editor_reason": reason, "supporting_evidence": evidence,
            "overlay": {"text": overlay, "start_time": 0.15, "end_time": min(3.0, end - start),
                        "position": "top", "style": "hook", "animation": "fade", "priority": 1},
        }
    notes.extend(errors.values())
    if not by_id:
        return None, notes or ["no safe hook candidate"]

    recommendation = str(data.get("recommended_candidate", ""))
    chosen = by_id.get(recommendation)
    if chosen is None:
        chosen = max(by_id.values(), key=lambda item: (item["overall_score"], item["id"]))
        notes.append("LLM recommendation was unavailable; selected the highest-scoring validated candidate")
    candidates = [by_id[key] for key in sorted(by_id)]
    return {
        "status": "selected", "strategy": strategy, "candidate_id": chosen["id"],
        "type": chosen["type"], "emotion": chosen["emotion"], "spoiler_level": chosen["spoiler_level"],
        "visual_keywords": chosen["visual_keywords"], "narration": chosen["narration"], "scene_start": chosen["scene_start"],
        "scene_end": chosen["scene_end"], "overall_score": chosen["overall_score"], "hook_score": chosen["overall_score"],
        "editor_reason": _text(data.get("final_editor_decision"), 500) or chosen["editor_reason"],
        "overlay": chosen["overlay"], "candidates": candidates, "notes": notes,
    }, notes


def validate_timeline(cues: list[Cue], duration: float) -> list[str]:
    """Return diagnostics for empty, invalid, overlapping or out-of-range subtitle cues."""
    issues: list[str] = []
    previous_end = 0.0
    for index, cue in enumerate(cues, 1):
        if not cue.text.strip():
            issues.append(f"cue {index}: empty text")
        if cue.start < 0 or cue.end <= cue.start or cue.end > duration + 0.05:
            issues.append(f"cue {index}: invalid timestamps")
        if cue.start < previous_end - 0.05:
            issues.append(f"cue {index}: overlaps the previous cue")
        previous_end = max(previous_end, cue.end)
    return issues


def validate_caption_events(events: list[tuple[float, float, str]], duration: float) -> list[str]:
    """Check generated narration captions against the final part duration."""
    issues: list[str] = []
    previous_end = 0.0
    for index, (start, end, text) in enumerate(events, 1):
        if not text.strip():
            issues.append(f"caption {index}: empty text")
        if start < 0 or end <= start or end > duration + 0.05:
            issues.append(f"caption {index}: invalid or out-of-range timestamps")
        if start < previous_end - 0.05:
            issues.append(f"caption {index}: overlaps the previous caption")
        previous_end = max(previous_end, end)
    return issues


def validate_render_plan(plan: dict[str, Any], duration: float) -> list[str]:
    """Validate source clip references and the cold-open overlay before FFmpeg composition."""
    issues: list[str] = []
    segments = plan.get("segments") or []
    for index, segment in enumerate(segments, 1):
        try:
            start, end = float(segment["start"]), float(segment["end"])
        except (KeyError, TypeError, ValueError):
            issues.append(f"segment {index}: missing numeric timestamps")
            continue
        if start < 0 or end <= start or end > duration + 0.05:
            issues.append(f"segment {index}: invalid or out-of-range timestamps")
    hook = plan.get("hook") or {}
    overlay = hook.get("overlay") if hook.get("status") == "selected" else None
    if overlay:
        try:
            start, end = float(overlay["start_time"]), float(overlay["end_time"])
            text = str(overlay["text"]).strip()
        except (KeyError, TypeError, ValueError):
            issues.append("hook overlay: missing text or timestamps")
        else:
            if not text or start < 0 or end <= start or end > duration + 0.05:
                issues.append("hook overlay: invalid text or out-of-range timestamps")
    return issues


def first_minute_pacing(lines: list[str], chars_per_second: float, seconds: float = 60.0) -> dict[str, Any]:
    """Estimate how much narration fits in the opening minute and flag long sentences."""
    if chars_per_second <= 0:
        raise ValueError("chars_per_second must be positive")
    durations = [len(" ".join(line.split())) / chars_per_second for line in lines if line.strip()]
    included, elapsed = 0, 0.0
    for duration in durations:
        if elapsed >= seconds:
            break
        included += 1
        elapsed += duration
    long_sentences = [sentence.strip() for line in lines for sentence in re.split(r"(?<=[.!?])\s+", line)
                      if len(sentence.split()) > 24]
    return {"segments_in_first_minute": included, "estimated_narration_seconds": round(min(seconds, elapsed), 2),
            "estimated_total_seconds": round(sum(durations), 2),
            "overlong_sentences": long_sentences, "within_minute": elapsed <= seconds}


def _finite(value: Any) -> bool:
    try:
        number = float(value)
        return number == number and abs(number) != float("inf")
    except (TypeError, ValueError):
        return False
