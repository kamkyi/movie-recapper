"""`recapper` command line: the same pipeline steps as the dashboard, run in the terminal.

    recapper serve                         start the dashboard
    recapper projects                      list projects
    recapper import ~/Movies/film.mp4      add a project (video stays where it is)
    recapper extract  -p demo              16 kHz WAV + cloud chunks
    recapper transcribe -p demo --redo     make the SRT
    recapper cut | vertical | mirror | narrate | recap  -p demo
    recapper all -p demo                   narrate + recap (like the old run_all.sh)
"""
import sys
import time
from pathlib import Path
from typing import Optional

import typer

from recapper.core import db
from recapper.pipeline.base import StepContext, StepSkipped, get_step

app = typer.Typer(add_completion=False, no_args_is_help=True, help=__doc__)

ProjectOpt = typer.Option("demo", "--project", "-p", help="Project slug")
RedoOpt = typer.Option(False, "--redo", help="Make outputs again even if they exist")


class _Console:
    """Progress line in the terminal: [ 42%] message"""

    def __init__(self, title: str):
        self.title, self.last, self.t0 = title, "", time.monotonic()

    def __call__(self, p: float, msg: str = "") -> None:
        self.last = msg or self.last
        line = f"\r[{p * 100:3.0f}%] {self.title}: {self.last}"[:150]
        sys.stdout.write(line.ljust(150))
        sys.stdout.flush()

    def done(self, note: str) -> None:
        sys.stdout.write(f"\r{self.title}: {note} ({time.monotonic() - self.t0:.0f}s)".ljust(150) + "\n")


def _ensure_project(slug: str) -> None:
    db.engine()
    if slug == "demo":
        from recapper.services.projects import register_demo
        register_demo()
    if not db.project_by_slug(slug):
        typer.secho(f"No project '{slug}'. See: recapper projects", fg="red")
        raise typer.Exit(1)


def _run(slug: str, names: list[str], params: dict) -> None:
    _ensure_project(slug)
    ctx = StepContext(slug=slug, params={k: v for k, v in params.items() if v is not None})
    for name in names:
        step = get_step(name)
        out = _Console(step.title)
        try:
            step.run(ctx, out)
            out.done(out.last or "done")
        except StepSkipped as e:
            out.done(f"skipped: {e}")
        except KeyboardInterrupt:
            ctx.cancel.set()
            out.done("cancelled")
            raise typer.Exit(130)
        except Exception as e:
            out.done(f"FAILED: {e}")
            raise typer.Exit(1)


@app.command()
def serve(port: Optional[int] = typer.Option(None, help="Port (default RECAP_PORT or 8765)"),
          host: str = "127.0.0.1", reload: bool = False) -> None:
    """Start the dashboard server."""
    import uvicorn

    from recapper.core.config import get_settings
    uvicorn.run("recapper.main:app", host=host, port=port or get_settings().recap_port, reload=reload)


@app.command()
def projects() -> None:
    """List projects."""
    db.engine()
    from recapper.services.projects import all_projects, register_demo, to_dict
    register_demo()
    for p in all_projects():
        d = to_dict(p)
        typer.echo(f"{d['slug']:<24} {d['name']:<32} files: {', '.join(d['files']) or '-'}  "
                   f"clips {d['counts']['clips']}, vertical {d['counts']['vertical']}, "
                   f"narration {d['counts']['narration']}")


@app.command("import")
def import_video(path: Path, name: Optional[str] = None) -> None:
    """Add a project for a video file (the file is not copied)."""
    db.engine()
    from recapper.services.projects import create
    p = create(name or path.stem, path)
    typer.echo(f"Created project '{p.slug}'")


@app.command()
def extract(project: str = ProjectOpt, redo: bool = RedoOpt, track: int = 0) -> None:
    """Extract a 16 kHz mono WAV and small Opus chunks for cloud APIs."""
    _run(project, ["extract_audio"], {"force": redo, "audio_track": track})


@app.command()
def transcribe(project: str = ProjectOpt, redo: bool = RedoOpt,
               engine: str = typer.Option("auto", help="auto | whisper_cpp | mlx | faster_whisper | openai"),
               language: str = typer.Option("auto", help="auto, zh, en, my, ...")) -> None:
    """Make the SRT."""
    _run(project, ["transcribe"], {"force": redo, "engine": engine, "language": language})


@app.command()
def cut(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """Cut clips from the movie using the project's clip list."""
    _run(project, ["cut"], {"force": redo})


@app.command()
def vertical(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """clips/ -> vertical/: 9:16 crop that follows the face."""
    _run(project, ["face_focus"], {"force": redo})


@app.command()
def mirror(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """vertical/ -> final/: hide subtitles with a mirrored background."""
    _run(project, ["mirror_bg"], {"force": redo})


@app.command()
def narrate(project: str = ProjectOpt, redo: bool = RedoOpt,
            only: Optional[list[int]] = typer.Option(None, help="Line numbers to make, e.g. --only 1 --only 3")) -> None:
    """narration.txt -> narration/NN.mp3 (Burmese TTS + effects)."""
    _run(project, ["narrate"], {"force": redo, "only": only or None})


@app.command()
def recap(project: str = ProjectOpt, redo: bool = RedoOpt,
          limit: Optional[int] = typer.Option(None, help="Only the first N clips (quick test)")) -> None:
    """Clips + narration -> recap_parts/ -> recap_final.mp4."""
    _run(project, ["recap"], {"force": redo, "limit": limit})


@app.command("all")
def run_all(project: str = ProjectOpt) -> None:
    """Narration, then the recap render (what legacy run_all.sh did)."""
    _run(project, ["narrate", "recap"], {})


@app.command()
def scenes(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """Detect scene cuts (PySceneDetect) and save one frame per scene."""
    _run(project, ["scenes"], {"force": redo})


@app.command()
def check(project: str = ProjectOpt) -> None:
    """LLM story check: is the SRT complete enough? Where are the gaps?"""
    _run(project, ["story_check"], {})


@app.command()
def plan(project: str = ProjectOpt, redo: bool = RedoOpt,
         segments: Optional[int] = None, minutes: Optional[float] = None) -> None:
    """Story outline + clip plan (LLM, or highlights in Algorithm only mode)."""
    _run(project, ["plan"], {"force": redo, "segments": segments, "target_minutes": minutes})


@app.command()
def write(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """Write the Burmese narration for the planned clips (narration.txt)."""
    _run(project, ["write_narration"], {"force": redo})


@app.command()
def explain(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """Extra story lines (LLM): who, why, what was skipped, with a picture for each."""
    _run(project, ["explain"], {"force": redo})


@app.command()
def broll(project: str = ProjectOpt, redo: bool = RedoOpt) -> None:
    """Pictures for the extra lines: animated cards and stock video."""
    _run(project, ["broll"], {"force": redo})


@app.command()
def reframe(project: str = ProjectOpt, redo: bool = RedoOpt,
            ratio: Optional[str] = typer.Option(None, help="9:16 | 1:1 | 4:5 | 16:9"),
            fill: Optional[str] = typer.Option(None, help="crop | blur | mirror | black")) -> None:
    """clips/ -> final/ with the project's crop, tracking, background and subtitle cover settings."""
    _run(project, ["reframe"], {"force": redo, "ratio": ratio, "fill": fill})


@app.command()
def stranger(project: str = ProjectOpt) -> None:
    """LLM that never saw the film reads the clips and narration: does the story make sense?"""
    _run(project, ["stranger_read"], {})


@app.command()
def preview(project: str = ProjectOpt, clips: int = 2) -> None:
    """Quick low-res preview of the first clips -> recap_preview.mp4."""
    from recapper.pipeline.steps import PREVIEW_PIPELINE
    _run(project, PREVIEW_PIPELINE, {"preview": True, "limit": clips})


@app.command("recap-now")
def recap_now(project: str = ProjectOpt) -> None:
    """The whole pipeline: extract, transcribe, scenes, story, plan, narration, extra lines, voice, cut, reframe, B-roll, render, stranger read."""
    from recapper.pipeline.steps import FULL_PIPELINE
    _run(project, FULL_PIPELINE, {})


if __name__ == "__main__":
    app()
