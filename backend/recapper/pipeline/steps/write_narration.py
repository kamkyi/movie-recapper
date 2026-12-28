"""Write one natural, source-grounded narration paragraph per planned clip."""
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.shortform import first_minute_pacing, validate_timeline
from recapper.pipeline.story import PLAN_FILE, compact_transcript, hms, load_plan, save_json
from recapper.pipeline.transcribe import srt

SCHEMA = {
    "type": "object",
    "properties": {"lines": {"type": "array", "items": {
        "type": "object",
        "properties": {"index": {"type": "integer"}, "narration": {"type": "string"}},
        "required": ["index", "narration"], "additionalProperties": False}}},
    "required": ["lines"],
    "additionalProperties": False,
}

SYSTEM = """You write voice-over narration for a short movie recap video.
Write in natural spoken {language}, in Unicode (never Zawgyi), for international viewers: conversational, clear,
grammatical, concise, and easy to say aloud. Use active verbs, consistent tense and character names, short sentences,
and clear names instead of ambiguous pronouns. Avoid machine-translation phrasing, repeated ideas, passive voice,
unneeded details, and overstatement. In the first minute, quickly establish the protagonist, central conflict, stakes,
and first major problem; keep suspense and action lines especially short. Each paragraph is read over one clip, so
match its requested length. Never invent events, dialogue, characters, or motivations beyond the outline, clip notes,
timestamped dialogue, and clearly marked user-provided information."""


REVIEW_SYSTEM = """You write the voice-over of a video film review.
Write in natural spoken {language}, in Unicode (never Zawgyi), as a critic talking to a friend: honest, specific,
short sentences, no headings, no emojis, no stage directions. Over each clip, say what you think of exactly what is
on screen (acting, directing, dialogue, theme, story logic) and why; mention plot only as far as the point needs.
Each paragraph is read aloud over one clip, so match the requested length closely.
Never invent events that the outline, the clip notes and the clip's dialogue don't support."""


@register
class WriteNarration(Step):
    name = "write_narration"
    title = "Write narration"

    def run(self, ctx: StepContext, report: Report) -> None:
        text_file = ctx.dir / "narration.txt"
        if text_file.is_file() and not ctx.option("force", False):
            raise StepSkipped("narration.txt already exists (tick 'redo' to write it again)")
        plan = load_plan(ctx.dir)
        if not plan:
            raise RuntimeError("No plan yet. Run 'Plan clips' first.")
        if not llm_ready():
            raise StepSkipped("No LLM configured (Algorithm only): the recap keeps the original sound")
        segs = plan["segments"]
        cps = float(ctx.option("chars_per_second", 14.3))
        cues = srt.read(ctx.file("srt")) if ctx.file("srt") else []
        timeline_issues = validate_timeline(cues, float(ctx.project.meta.get("duration") or (cues[-1].end if cues else 0)))
        language = ctx.option("narration_language", "Burmese")
        blocks = []
        hook = plan.get("hook") or {}
        hook_index = next((s["index"] for s in segs if s.get("act") == "hook"), None)
        for s in segs:
            if s.get("act") == "hook":
                continue
            secs = s["end"] - s["start"]
            chars = int(max(40, (secs - 1.0) * cps * 0.95))
            dialogue = compact_transcript(cues, s["start"], s["end"]) or "(no dialogue)"
            blocks.append(f"Clip {s['index']} ({hms(s['start'])[:8]}-{hms(s['end'])[:8]}, {secs:.0f} s, "
                          f"act: {s.get('act', '')}) -> about {chars} {language} characters.\n"
                          f"Note: {s.get('beat', '')}\nPoint: {s.get('why', '')}\nDialogue in this clip:\n{dialogue}")
        outline = plan.get("outline") or {}
        report(0.1, f"Writing {len(segs)} {language} paragraphs")
        by_index: dict[int, str] = {}
        who = plan.get("planned_by", "LLM")
        if blocks:
            instruction = (f"Opening hook to preserve at clip {hook_index}: {hook.get('narration', '')}\n\n"
                           if hook_index else "")
            data, who = ask_json(
                (REVIEW_SYSTEM if plan.get("style") == "review" else SYSTEM).format(language=language),
                f"Story outline:\n{outline}\n\n{instruction}Write one narration paragraph for every listed clip, in order. "
                "Do not add an introduction such as 'today we are going to talk about'.\n\n" + "\n\n".join(blocks),
                SCHEMA, effort="medium", max_tokens=32000, required=("lines",),
            )
            by_index = {int(x["index"]): " ".join(str(x["narration"]).split()) for x in data["lines"]}
        if hook_index:
            by_index[hook_index] = " ".join(str(hook.get("narration", "")).split())
        missing = [s["index"] for s in segs if not by_index.get(s["index"])]
        if missing:
            raise RuntimeError(f"The LLM left out narration for clip(s) {missing}")
        lines = [by_index[s["index"]] for s in segs]
        text_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for s, line in zip(segs, lines):
            s["narration"] = line
        plan["narration_by"] = who
        plan["first_minute"] = first_minute_pacing(lines, cps)
        plan.setdefault("notes", []).extend(f"pacing: sentence exceeds 24 words: {sentence}"
                                            for sentence in plan["first_minute"]["overlong_sentences"])
        if timeline_issues:
            plan.setdefault("notes", []).extend(f"timeline: {issue}" for issue in timeline_issues)
        save_json(ctx.dir / PLAN_FILE, plan)
        pacing = plan["first_minute"]
        report(1.0, f"{len(lines)} paragraphs in narration.txt ({who}); opening covers about "
                    f"{pacing['segments_in_first_minute']} clip(s) in 60 s")
