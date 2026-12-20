"""Transcribe the project's WAV into an SRT with the chosen (or auto-picked) engine."""
from recapper.core import db
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.transcribe import engines, srt


@register
class Transcribe(Step):
    name = "transcribe"
    title = "Transcribe to SRT"

    def run(self, ctx: StepContext, report: Report) -> None:
        existing = ctx.file("srt")
        if existing and not ctx.option("force", False):
            raise StepSkipped(f"Already has {existing.name} (tick 'redo' to transcribe again)")
        wav = ctx.file("wav")
        if not wav:
            raise RuntimeError("No WAV yet. Run 'Extract audio' first.")

        choice = ctx.option("engine", db.get_setting("transcribe_engine", "auto"))
        engine = engines.pick(choice)
        language = ctx.option("language", "auto")
        report(0.0, f"Engine: {engine.title}")
        cues, detected = engine.transcribe(wav, language, report, cancel=ctx.cancel,
                                           chunks=ctx.project.meta.get("cloud_chunks"))
        if not cues:
            raise RuntimeError("The engine returned no subtitles")

        out = ctx.dir / "srt" / "transcript.srt"
        if out.exists():
            out.replace(out.with_name("transcript.prev.srt"))
        srt.write(out, cues)
        ctx.set_file("srt", out)
        db.update_project(ctx.slug, meta={"language": detected, "transcribed_with": engine.name})
        report(1.0, f"{len(cues)} subtitles, language {detected}")
