"""Plan clips: a story outline first (setup, problem, turn, ending), then the clips in order.

The LLM only gives times and notes as JSON. The code checks the times, snaps them to scene
cuts and writes the clip list that the cut step turns into ffmpeg commands. With no LLM
(Algorithm only) it picks highlight windows from loudness, dialogue and scene changes.
"""
from recapper.core import db
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import (
    PLAN_FILE, algorithm_segments, archive, clip_list, compact_transcript, hms, load_json,
    loudness_per_second, save_json, scene_cuts, story_extras, validate_segments,
)
from recapper.pipeline.transcribe import srt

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
            report(0.45, f"Choosing {n} clips ({who})")
            cut_text = ", ".join(f"{c:.1f}" for c in cuts) or "(no scene list)"
            ask = (f"Outline:\n{outline}\n\nChoose exactly {n} clips that tell this story in order. "
                   f"Total length about {target:.0f} s; each clip 10 to 45 s, long enough for one narration "
                   f"paragraph to be read over it. Start and end each clip on a scene cut where possible.\n"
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
        moved = archive(root, PLAN_OUTPUTS, "replan")
        save_json(root / PLAN_FILE, {"mode": mode, "style": "review" if review else "story", "planned_by": who, "outline": outline,
                                     "segments": segments, "notes": notes})
        db.update_project(ctx.slug, config={"clips": clip_list(segments)})
        msg = f"{len(segments)} clips, {sum(s['end'] - s['start'] for s in segments):.0f}s ({who})"
        if moved:
            msg += f"; old outputs moved to {moved.relative_to(root)}"
        report(1.0, msg)
