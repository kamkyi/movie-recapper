"""Cut clips from the movie (port of legacy/scripts/cut_clips.sh).

The clip list is the project config key "clips": [{"start": "00:05:03", "end": "00:06:27", "name": "01_x"}],
written by the plan step (or by hand). If the clip's narration is already made and is longer
than the clip, the clip is cut longer so the voice fits without freezing the picture.
"""
import re
from pathlib import Path

from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.steps._util import item_changed, save_item
from recapper.pipeline.story import hms, load_plan, parse_ts
from recapper.services import ffmpeg

_LINE = re.compile(r"^\s*(\d+:\d{2}:\d{2}(?:\.\d+)?)\|(\d+:\d{2}:\d{2}(?:\.\d+)?)\|([\w.-]+)\s*$")


def parse_clip_list(text: str) -> list[dict]:
    """Read 'start|end|name' lines, the format used in cut_clips.sh."""
    return [{"start": m[1], "end": m[2], "name": m[3]} for line in text.splitlines() if (m := _LINE.match(line))]


@register
class Cut(Step):
    name = "cut"
    title = "Cut clips"

    def run(self, ctx: StepContext, report: Report) -> None:
        clips = ctx.option("clips", []) or []
        if not clips:
            raise StepSkipped("No clip list yet (run 'Plan clips')")
        if ctx.limit():
            clips = clips[: ctx.limit()]
        src = Path(ctx.project.source_path)
        duration = float(ctx.project.meta.get("duration") or 0)
        out_dir = ctx.out("clips")
        tail = float(ctx.option("tail", 0.5))
        # A review shows only the footage each point needs: the picture continues with B-roll instead.
        fit = ctx.option("fit_to_narration", (load_plan(ctx.dir) or {}).get("style") != "review")
        for i, c in enumerate(clips):
            out = out_dir / f"{c['name']}.mp4"
            start, end = parse_ts(c["start"]), parse_ts(c["end"])
            voice = ctx.dir / "narration" / f"{i + 1:02d}.mp3"
            # Re-cut when the clip's times change or its voice was remade (it may be longer now).
            sig = {"start": start, "end": end, "tail": tail, **({} if fit else {"fit": False}),
                   "voice": round(ffmpeg.duration(voice), 2) if voice.is_file() else None}
            voice_newer = voice.is_file() and out.is_file() and voice.stat().st_mtime > out.stat().st_mtime
            if (out.is_file() and not ctx.option("force", False) and not voice_newer
                    and not item_changed(out_dir, out.name, sig)):
                continue
            if voice.is_file() and fit:
                need = ffmpeg.duration(voice) + tail + 0.4   # 0.4 s: room for the voice to start in a gap
                if end - start < need:
                    end = min(start + need, duration or start + need)
            report(i / len(clips), f"Cutting {c['name']} ({hms(start)[:8]} to {hms(end)[:8]})")
            partial = out_dir / f".{c['name']}.partial.mp4"
            try:
                # Same flags as cut_clips.sh: re-encode so cuts land on the exact frame.
                ffmpeg.run_quiet(["-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(src),
                                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                                  "-c:a", "aac", "-b:a", "160k", str(partial)])
                partial.replace(out)
                save_item(out_dir, out.name, sig)
            finally:
                partial.unlink(missing_ok=True)
        report(1.0, f"{len(clips)} clips in {out_dir.relative_to(ctx.dir)}/")
