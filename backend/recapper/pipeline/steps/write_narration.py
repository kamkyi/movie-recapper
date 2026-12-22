"""Write narration: one Burmese paragraph per planned clip, sized to the clip's length."""
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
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
Write in natural spoken {language}, in Unicode (never Zawgyi), as a storyteller talking to a friend:
past events in order, clear who does what, short sentences, no headings, no emojis, no stage directions.
Each paragraph is read aloud over one clip, so match the requested length closely.
Never invent events that the outline, the clip notes and the clip's dialogue don't support."""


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
        language = ctx.option("narration_language", "Burmese")
        blocks = []
        for s in segs:
            secs = s["end"] - s["start"]
            chars = int(max(40, (secs - 1.0) * cps * 0.95))
            dialogue = compact_transcript(cues, s["start"], s["end"]) or "(no dialogue)"
            blocks.append(f"Clip {s['index']} ({hms(s['start'])[:8]}-{hms(s['end'])[:8]}, {secs:.0f} s, "
                          f"act: {s.get('act', '')}) -> about {chars} {language} characters.\n"
                          f"Note: {s.get('beat', '')}\nPoint: {s.get('why', '')}\nDialogue in this clip:\n{dialogue}")
        outline = plan.get("outline") or {}
        report(0.1, f"Writing {len(segs)} {language} paragraphs")
        data, who = ask_json(
            (REVIEW_SYSTEM if plan.get("style") == "review" else SYSTEM).format(language=language),
            f"Story outline:\n{outline}\n\nWrite one narration paragraph for each clip, in order.\n\n"
            + "\n\n".join(blocks),
            SCHEMA, effort="medium", max_tokens=32000, required=("lines",),
        )
        by_index = {int(x["index"]): " ".join(str(x["narration"]).split()) for x in data["lines"]}
        missing = [s["index"] for s in segs if not by_index.get(s["index"])]
        if missing:
            raise RuntimeError(f"The LLM left out narration for clip(s) {missing}")
        lines = [by_index[s["index"]] for s in segs]
        text_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        for s, line in zip(segs, lines):
            s["narration"] = line
        plan["narration_by"] = who
        save_json(ctx.dir / PLAN_FILE, plan)
        report(1.0, f"{len(lines)} paragraphs in narration.txt ({who})")
