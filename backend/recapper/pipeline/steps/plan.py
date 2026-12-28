"""Plan clips: story outline, evidence-backed hook options, then clips in story order.

The LLM only gives times and notes as JSON. The code checks the times, snaps them to scene
cuts and writes the clip list that the cut step turns into ffmpeg commands. With no LLM
(Algorithm only) it picks highlight windows from loudness, dialogue and scene changes.
"""
from recapper.core import db
import logging

from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.shortform import validate_hook_candidates
from recapper.pipeline.story import (
    PLAN_FILE, algorithm_segments, archive, clip_list, compact_transcript, hms, load_json,
    loudness_per_second, save_json, scene_cuts, story_extras, validate_segments,
)
from recapper.pipeline.transcribe import srt

log = logging.getLogger("recapper.pipeline.plan")

# Outputs that belong to a plan; re-planning moves them to archive/ (nothing is deleted).
PLAN_OUTPUTS = ["clips", "vertical", "final", "recap_parts", "narration", "narration.txt",
                "recap_final.mp4", "recap_preview.mp4", "preview", "broll", "broll_credits.txt", "extras.json", PLAN_FILE, "stranger_read.json"]

OUTLINE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "logline": {"type": "string"},
        "setup": {"type": "string"},
        "problem": {"type": "string"},
        "turn": {"type": "string"},
        "ending": {"type": "string"},
        "characters": {"type": "array", "items": {
            "type": "object", "properties": {"name": {"type": "string"}, "role": {"type": "string"}},
            "required": ["name", "role"], "additionalProperties": False}},
    },
    "required": ["title", "logline", "setup", "problem", "turn", "ending", "characters"],
    "additionalProperties": False,
}

SEGMENTS_SCHEMA = {
    "type": "object",
    "properties": {"segments": {"type": "array", "items": {
        "type": "object",
        "properties": {
            "start": {"type": "string", "description": "HH:MM:SS.mmm in the film"},
            "end": {"type": "string", "description": "HH:MM:SS.mmm in the film"},
            "act": {"type": "string", "enum": ["setup", "problem", "turn", "ending"]},
            "beat": {"type": "string", "description": "What happens in this clip, one or two sentences, English"},
            "why": {"type": "string", "description": "Why the recap needs this moment"},
        },
        "required": ["start", "end", "act", "beat", "why"], "additionalProperties": False}}},
    "required": ["segments"],
    "additionalProperties": False,
}

SYSTEM = """You are a film editor planning a short narrated recap of a feature film for social video.
You work only from the film's subtitles (with timestamps) and the list of scene cuts.
The recap must tell the whole story in order, so a viewer who never saw the film can follow it:
setup, the central problem, the turn, and the ending. Prefer moments with clear action or a strong line.
Never invent events that are not supported by the subtitles, the given plot summary, the picture notes,
or (only when allowed below) your knowledge of this film."""


REVIEW_SYSTEM = """You are planning a short video review of a feature film: criticism and analysis, not a retelling.
You work only from the film's subtitles (with timestamps), the list of scene cuts and the notes given.
Choose moments worth commenting on: a choice in the acting, directing, dialogue, theme or logic of the story that
the reviewer can praise, question or explain. Give viewers only the plot they need to follow the comments, and
do not walk through the film scene by scene. In 'why', write the point the reviewer will make about the moment.
Never invent events that are not supported by the subtitles, the given plot summary, the picture notes,
or (only when allowed below) your knowledge of this film."""
REVIEW_CLIP = (5.0, 12.0)       # seconds of film per moment
REVIEW_FOOTAGE = 0.35           # share of the target length that may be film; the rest is comments

_SCORE = {"type": "integer", "minimum": 1, "maximum": 10}
HOOK_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {"type": "array", "minItems": 3, "maxItems": 3, "items": {
            "type": "object", "properties": {
                "id": {"type": "string", "enum": ["A", "B", "C"]},
                "type": {"type": "string", "enum": ["mystery", "emotional", "conflict"]},
                "emotion": {"type": "string", "enum": ["shock", "fear", "sadness", "curiosity", "anger", "joy"]},
                "spoiler_level": {"type": "string", "enum": ["low", "medium", "high"]},
                "narration": {"type": "string"}, "overlay_text": {"type": "string"},
                "scene_start": {"type": "number"}, "scene_end": {"type": "number"},
                "visual_keywords": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string"}},
                "supporting_evidence": {"type": "string", "description": "Short exact dialogue from this scene's transcript"},
                "curiosity_score": _SCORE, "emotional_score": _SCORE, "clarity_score": _SCORE,
                "originality_score": _SCORE, "accuracy_score": _SCORE,
                "first_three_seconds_score": _SCORE, "retention_score": _SCORE,
                "spoiler_score": {**_SCORE, "description": "10 means ending-safe; 1 means major ending spoiler"},
                "visual_fit_score": _SCORE, "spoken_language_score": _SCORE,
                "overall_score": _SCORE, "editor_reason": {"type": "string"},
            },
            "required": ["id", "type", "emotion", "spoiler_level", "narration", "overlay_text", "scene_start", "scene_end", "visual_keywords", "supporting_evidence",
                         "curiosity_score", "emotional_score", "clarity_score", "originality_score", "accuracy_score",
                         "first_three_seconds_score", "retention_score", "spoiler_score", "visual_fit_score",
                         "spoken_language_score", "overall_score", "editor_reason"],
            "additionalProperties": False,
        }},
        "recommended_candidate": {"type": "string", "enum": ["A", "B", "C"]},
        "final_editor_decision": {"type": "string"},
    },
    "required": ["candidates", "recommended_candidate", "final_editor_decision"],
    "additionalProperties": False,
}

HOOK_SYSTEM = """Act as a senior movie editor, short-form retention strategist, professional narrator, and visual storytelling director.
Use general short-form storytelling principles: earn curiosity in the first 1–3 seconds, make the stakes clear, pair
short conversational narration with a useful visual, and leave an honest unanswered question. There is no live trend
feed in this application, so use this stable editorial guide; do not imitate a named creator or copy a recognizable
script, branding, structure, or catchphrase. Work only from the timestamped transcript, detected scenes, and allowed
notes. Never invent movie facts. Return exactly three distinct candidates: A mystery/curiosity, B emotional/shocking,
and C conflict/stakes. For each, use a 3–12 second detected scene, name the emotion and spoiler level, provide 1–5
concrete visual keywords, and cite exact supporting dialogue from that scene.
Write narration in {language}. Score curiosity, emotion, clarity, originality, accuracy, first-three-second strength,
first-minute retention, spoiler safety, visual fit, and natural spoken language from 1 to 10 (10 is best; spoiler_score 10 is safest).
Then choose a final recommendation with editorial judgment, not by blindly selecting the numeric maximum. Each hook
must be 1–2 short spoken sentences in {language}, start with tension or a surprising supported fact, avoid generic intros,
{spoiler_rule}, and make the viewer wonder what happens next. State the recommendation and checks in the
final_editor_decision. The requested strategy is {strategy}; auto means choose the best fit for the film's tone and
scene. For a fixed strategy, prioritize it while keeping the three candidate types distinct."""


def _context(ctx: StepContext, cues, duration) -> str:
    parts = [f"Film length: {hms(duration)[:8]}."]
    check = load_json(ctx.dir / "story_check.json")
    if check:
        parts.append(f"Story check summary: {check.get('summary', '')}")
        if check.get("gaps"):
            parts.append("Known subtitle gaps: " + "; ".join(f"{g['start']}-{g['end']} {g['reason']}" for g in check["gaps"]))
    extras = story_extras(ctx.dir, ctx.option)
    if extras:
        parts.append(extras)
    summary = (ctx.option("plot_summary", "") or "").strip()
    if summary:
        parts.append(f"Plot summary from the user (trust it over the subtitles):\n{summary}")
    parts.append(f"Subtitles:\n{compact_transcript(cues)}")
    return "\n\n".join(parts)


@register
class PlanClips(Step):
    name = "plan"
    title = "Plan clips"

    def run(self, ctx: StepContext, report: Report) -> None:
        root = ctx.dir
        force = ctx.option("force", False)
        if (root / PLAN_FILE).is_file() and not force:
            raise StepSkipped("Already planned (tick 'redo' to plan again; current clips move to archive/)")
        if not (root / PLAN_FILE).is_file() and ctx.project.config.get("clips") and not force:
            raise StepSkipped("This project has a hand-made clip list; tick 'redo' to replace it "
                              "(current clips and narration move to archive/)")
        srt_path = ctx.file("srt")
        if not srt_path:
            raise RuntimeError("No SRT yet. Run 'Transcribe' first.")
        cues = srt.read(srt_path)
        duration = float(ctx.project.meta.get("duration") or 0)
        cuts = scene_cuts(root)
        n = int(ctx.option("segments", 12))
        target = float(ctx.option("target_minutes", 5)) * 60

        review = ctx.option("recap_mode", "story") == "review"
        system = REVIEW_SYSTEM if review else SYSTEM
        hook = {"status": "fallback", "reason": "No configured story model; using the normal first planned clip.",
                "strategy": ctx.option("hook_strategy", "auto"), "candidates": []}
        hook_notes: list[str] = []
        if llm_ready():
            check = load_json(root / "story_check.json") or {}
            if (check and not check.get("complete") and not (ctx.option("plot_summary", "") or "").strip()
                    and not ctx.option("ignore_gaps", False)):
                raise RuntimeError("The story check says the subtitles have gaps. Add a plot summary on the "
                                   "Story tab, or tick 'continue anyway', then plan again.")
            context = _context(ctx, cues, duration)
            report(0.05, "Writing the story outline")
            outline, who = ask_json(system, "Write the story outline of this film.\n\n" + context,
                                    OUTLINE_SCHEMA, effort="medium", max_tokens=16000, required=("setup", "ending"))
            hook_strategy = str(ctx.option("hook_strategy", "auto"))
            if hook_strategy not in {"auto", "mystery", "emotional", "shocking", "conflict", "character-focused", "twist-focused"}:
                hook_strategy = "auto"
            scene_data = load_json(root / "scenes.json", {}) or {}
            scene_rows = scene_data.get("scenes", [])
            report(0.32, "Comparing three cold-open hooks")
            try:
                hook_data, hook_by = ask_json(
                    HOOK_SYSTEM.format(
                        strategy=hook_strategy, language=ctx.option("narration_language", "Burmese"),
                        spoiler_rule=("avoid revealing the ending" if ctx.option("hook_avoid_ending_spoilers", True)
                                      else "ending spoilers are permitted when they serve the user's requested strategy"),
                    ),
                    f"Outline: {outline}\n\nDetected scenes (start/end seconds): {scene_rows}\n\n{context}\n\n"
                    "Compare three scene-specific hook candidates. All proposed dialogue evidence must be an exact "
                    "short excerpt of a subtitle line whose timestamp overlaps the selected scene.",
                    HOOK_SCHEMA, effort="high", max_tokens=12000, required=("candidates", "recommended_candidate", "final_editor_decision"),
                )
                hook, hook_notes = validate_hook_candidates(
                    hook_data, cues, scene_rows, duration, strategy=hook_strategy,
                    avoid_ending_spoilers=bool(ctx.option("hook_avoid_ending_spoilers", True)),
                )
                if hook:
                    hook["selected_by"] = hook_by
                else:
                    hook = {"status": "fallback", "reason": "; ".join(hook_notes) or "No safe candidate passed validation.",
                            "strategy": hook_strategy, "candidates": []}
            except Exception as exc:
                log.warning("Hook generation failed for project %s: %s", ctx.slug, exc)
                hook_notes = [f"Hook generation failed: {exc}"]
                hook = {"status": "fallback", "reason": hook_notes[0], "strategy": hook_strategy, "candidates": []}
            report(0.47, f"Choosing {n} story clips ({who})")
            cut_text = ", ".join(f"{c:.1f}" for c in cuts) or "(no scene list)"
            ask = (f"Outline:\n{outline}\n\nChoose exactly {n} clips that tell this story in order. "
                   f"Total length about {target:.0f} s; each clip 10 to 45 s, long enough for one narration "
                   f"paragraph to be read over it. Start and end each clip on a scene cut where possible.\n"
                   "In the first minute, prioritize the protagonist, central conflict, stakes, and first major problem; "
                   "skip minor-character background unless it explains the conflict.\n"
                   f"Scene cuts (seconds): {cut_text}\n\n{context}")
            if review:
                ask = (f"Outline:\n{outline}\n\nChoose up to {n} moments to comment on, in film order. Each clip is "
                       f"{REVIEW_CLIP[0]:.0f} to {REVIEW_CLIP[1]:.0f} s, only as long as the point needs; all clips together "
                       f"at most {target * REVIEW_FOOTAGE:.0f} s.\nScene cuts (seconds): {cut_text}\n\n{context}")
            data, who = ask_json(system, ask, SEGMENTS_SCHEMA, effort="medium", max_tokens=16000, required=("segments",))
            raw, mode = data["segments"], "llm"
        else:
            report(0.1, "No LLM: picking highlights by loudness, dialogue and scene changes")
            wav = ctx.file("wav")
            loud = loudness_per_second(wav) if wav else None
            outline, who = None, "algorithm"
            raw, mode = algorithm_segments(duration, cuts, cues, loud, n, target), "algorithm"

        review = review and mode == "llm"
        segments, notes = validate_segments(raw, duration, cuts, **({"max_len": REVIEW_CLIP[1]} if review else {}))
        if review:
            used, kept = 0.0, []
            for s in segments:
                if kept and used + s["end"] - s["start"] > target * REVIEW_FOOTAGE * 1.1:
                    notes.append(f"clip at {hms(s['start'])[:8]}: dropped, over the footage limit for a review")
                    continue
                used += s["end"] - s["start"]
                kept.append(s)
            segments = [{**s, "index": i, "name": f"{i:02d}_{s['name'].partition('_')[2]}"} for i, s in enumerate(kept, 1)]
        if not segments:
            raise RuntimeError("No usable clips came out of planning: " + "; ".join(notes))
        if hook.get("status") == "selected":
            hook_segment = {"start": hook["scene_start"], "end": hook["scene_end"], "act": "hook",
                            "beat": hook["narration"], "why": hook["editor_reason"], "hook_candidate": hook["candidate_id"]}
            segments.insert(0, hook_segment)
            for i, segment in enumerate(segments, 1):
                segment["index"] = i
                segment["name"] = f"{i:02d}_{'hook' if i == 1 else segment.get('act', 'part')}"
            notes.append("A cold-open hook clip is first; its source scene may appear again in story order.")
        if hook_notes:
            notes.extend(f"hook: {note}" for note in hook_notes)
        moved = archive(root, PLAN_OUTPUTS, "replan")
        save_json(root / PLAN_FILE, {"mode": mode, "style": "review" if review else "story", "planned_by": who, "outline": outline,
                                     "hook": hook, "segments": segments, "notes": notes})
        db.update_project(ctx.slug, config={"clips": clip_list(segments)})
        msg = f"{len(segments)} clips, {sum(s['end'] - s['start'] for s in segments):.0f}s ({who})"
        if moved:
            msg += f"; old outputs moved to {moved.relative_to(root)}"
        report(1.0, msg)
