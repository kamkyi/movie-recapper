"""Stranger read: an LLM that has never seen the film reads only the clips (their dialogue)
and the narration, and says whether the story makes sense."""
from recapper.core import db
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline import extras
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import compact_transcript, hms, load_plan, parse_ts, save_json
from recapper.pipeline.steps.narrate import read_lines
from recapper.pipeline.transcribe import srt

SCHEMA = {
    "type": "object",
    "properties": {
        "makes_sense": {"type": "boolean"},
        "score": {"type": "integer", "description": "1-10"},
        "story_as_understood": {"type": "string"},
        "confusing": {"type": "array", "items": {
            "type": "object", "properties": {"clip": {"type": "integer"}, "issue": {"type": "string"}},
            "required": ["clip", "issue"], "additionalProperties": False}},
        "suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["makes_sense", "score", "story_as_understood", "confusing", "suggestions"],
    "additionalProperties": False,
}

SYSTEM = """You have never seen this film. You are shown only what a viewer of a short recap video gets:
the clips in order (their dialogue) and the narration read over each clip.
Say honestly whether the story makes sense from this alone: who the people are, what happens and why,
and how it ends. Point to the clip where you got confused. Reply in English."""


@register
class StrangerRead(Step):
    name = "stranger_read"
    title = "Stranger read"

    def run(self, ctx: StepContext, report: Report) -> None:
        if not llm_ready():
            raise StepSkipped("No LLM configured (Algorithm only)")
        text = ctx.dir / "narration.txt"
        if not text.is_file():
            raise StepSkipped("No narration to read")
        lines = read_lines(text)
        plan = load_plan(ctx.dir)
        clips = (plan or {}).get("segments") or [
            {"index": i, "start": parse_ts(c["start"]), "end": parse_ts(c["end"])}
            for i, c in enumerate(ctx.option("clips", []) or [], 1)]
        cues = srt.read(ctx.file("srt")) if ctx.file("srt") else []
        between: dict[int, str] = {}
        for x in extras.wanted(ctx):
            seen = " | ".join(t for t in (x["visual"]["title"], *(f"{i['label']}: {i['note']}" for i in x["visual"]["items"])) if t)
            between[x["after"]] = (between.get(x["after"], "") + f"\n\nExplaining card: {x['text']}"
                                   + (f"\nOn screen: {seen}" if seen else ""))
        blocks = [between[0].strip()] if 0 in between else []
        for i, line in enumerate(lines, 1):
            seg = clips[i - 1] if i <= len(clips) else None
            dialogue = compact_transcript(cues, seg["start"], seg["end"]) if seg and cues else ""
            span = f" ({hms(seg['end'] - seg['start'])[3:8]})" if seg else ""
            blocks.append(f"Clip {i}{span}\nNarration: {line}\nDialogue heard: {dialogue or '(none)'}{between.get(i, '')}")
        report(0.1, f"Reading {len(lines)} clips as a stranger")
        data, who = ask_json(SYSTEM, "\n\n".join(blocks), SCHEMA, effort="medium", max_tokens=16000,
                             required=("makes_sense", "score"))
        data["read_by"] = who
        save_json(ctx.dir / "stranger_read.json", data)
        db.update_project(ctx.slug, meta={"stranger_read": {"makes_sense": data["makes_sense"], "score": data["score"]}})
        report(1.0, f"{'Makes sense' if data['makes_sense'] else 'Confusing'}: {data['score']}/10 ({who})")
