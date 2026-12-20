"""Story check: is the SRT complete enough to tell the story? Where are the gaps?"""
from recapper.core import db
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import compact_transcript, hms, save_json, silent_gaps, story_extras, transcript_quality
from recapper.pipeline.transcribe import srt

SCHEMA = {
    "type": "object",
    "properties": {
        "complete": {"type": "boolean"},
        "score": {"type": "integer", "description": "0-10, how well the subtitles alone tell the story"},
        "language": {"type": "string"},
        "summary": {"type": "string", "description": "Short plot summary from the subtitles, in English"},
        "gaps": {"type": "array", "items": {
            "type": "object",
            "properties": {"start": {"type": "string"}, "end": {"type": "string"}, "reason": {"type": "string"}},
            "required": ["start", "end", "reason"], "additionalProperties": False}},
        "advice": {"type": "string"},
    },
    "required": ["complete", "score", "language", "summary", "gaps", "advice"],
    "additionalProperties": False,
}

SYSTEM = """You review machine-made subtitles of a feature film before a recap video is made from them.
Judge only whether the subtitles carry enough of the story to follow the plot from start to end.
Typical problems: long stretches with no lines, garbled or repeated lines, missing ending, wrong language.
Be honest: if the plot cannot be followed, set complete to false and list the gaps with times."""


@register
class StoryCheck(Step):
    name = "story_check"
    title = "Check story"

    def run(self, ctx: StepContext, report: Report) -> None:
        if not llm_ready():
            raise StepSkipped("No LLM configured (Algorithm only): story check skipped")
        srt_path = ctx.file("srt")
        if not srt_path:
            raise RuntimeError("No SRT yet. Run 'Transcribe' first.")
        cues = srt.read(srt_path)
        duration = ctx.project.meta.get("duration") or (cues[-1].end if cues else 0)
        quality = transcript_quality(cues, duration)
        save_json(ctx.dir / "transcript_quality.json", quality)
        holes = silent_gaps(cues, duration)
        hint = "\n".join(f"- {hms(a)[:8]} to {hms(b)[:8]} has no subtitles" for a, b in holes) or "- none"
        report(0.1, f"Asking the LLM about {len(cues)} subtitle lines")
        data, who = ask_json(
            SYSTEM,
            f"Film length: {hms(duration)[:8]}. Subtitle lines: {len(cues)}.\n"
            f"Silent stretches found by code:\n{hint}\n\n"
            + (f"{extras}\n\n" if (extras := story_extras(ctx.dir, ctx.option)) else "")
            + (f"Plot summary from the user:\n{summary}\n\n"
               if (summary := (ctx.option("plot_summary", "") or "").strip()) else "")
            + f"Subtitles:\n{compact_transcript(cues)}",
            SCHEMA, effort="medium", max_tokens=16000, required=("complete", "gaps"),
        )
        data["checked_by"] = who
        data["silent_stretches"] = [[round(a, 1), round(b, 1)] for a, b in holes]
        data["quality"] = quality
        save_json(ctx.dir / "story_check.json", data)
        db.update_project(ctx.slug, meta={"story_check": {k: data[k] for k in ("complete", "score", "summary")}})
        verdict = "complete" if data.get("complete") else f"{len(data.get('gaps', []))} gap(s)"
        report(1.0, f"Story {verdict}, score {data.get('score')}/10 ({who})")
