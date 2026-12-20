"""Mirror background (port of legacy/scripts/mirror_bg_all.sh): vertical/ -> final/.

Keeps the clean picture band of each 1080x1920 vertical clip (which removes the black bars,
the watermark and the burned-in subtitles) and fills above and below with a flipped,
blurred, darkened mirror of the picture.
"""
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.steps._util import list_videos
from recapper.services import ffmpeg

W, H = 1080, 1920
# Measured on the demo clips: the picture starts at y=232 and the subtitles begin at y=1488.
DEFAULTS = {"keep_top": 240, "keep_bottom": 1456, "blur": 12, "darken": 0.15, "crf": 20}


def build_filter(keep_top: int, keep_bottom: int, blur: int, darken: float) -> str:
    band = keep_bottom - keep_top
    pad_top = (H - band) // 2
    pad_bot = H - band - pad_top
    if band <= 0 or pad_top > band or pad_bot > band:
        raise ValueError(f"keep_top/keep_bottom leave a band of {band} px; it must be between {H // 3} and {H}")
    bg = "vflip"
    if blur > 0:
        bg += f",boxblur={blur}:1"
    bg += f",eq=brightness=-{darken}"
    return (f"[0:v]crop={W}:{band}:0:{keep_top},split=3[fg][t][b];"
            f"[t]crop={W}:{pad_top}:0:0,{bg}[top];"
            f"[b]crop={W}:{pad_bot}:0:{band - pad_bot},{bg}[bot];"
            f"[top][fg][bot]vstack=inputs=3,format=yuv420p[v]")


@register
class MirrorBackground(Step):
    name = "mirror_bg"
    title = "Mirror background (hide subtitles)"

    def run(self, ctx: StepContext, report: Report) -> None:
        clips = list_videos(ctx.dir / "vertical")
        if not clips:
            raise StepSkipped("No clips in vertical/ (run the vertical crop first)")
        o = {k: ctx.option(k, v) for k, v in DEFAULTS.items()}
        filt = build_filter(int(o["keep_top"]), int(o["keep_bottom"]), int(o["blur"]), float(o["darken"]))
        n = len(clips)
        for i, src in enumerate(clips):
            out = ctx.dir / "final" / src.name
            if out.is_file() and not ctx.option("force", False):
                continue
            part = out.with_name(f".{src.stem}.partial{src.suffix}")
            try:
                ffmpeg.run(["-i", str(src), "-filter_complex", filt, "-map", "[v]", "-map", "0:a?",
                            "-c:v", "libx264", "-preset", "medium", "-crf", str(o["crf"]), "-c:a", "copy",
                            "-sn", "-dn", "-movflags", "+faststart", str(part)],
                           total=ffmpeg.duration(src),
                           on_progress=lambda p, m, i=i: report((i + p) / n, f"{i + 1}/{n} {src.name}"),
                           label=src.name)
                part.replace(out)
            finally:
                part.unlink(missing_ok=True)
        report(1.0, f"{n} clips in final/")
