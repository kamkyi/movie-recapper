"""Reframe: clips/ -> final/ in the chosen shape, in one encode per clip.

Settings (project config, see recapper.pipeline.options):
  ratio            9:16 | 1:1 | 4:5 | 16:9
  fill             crop   full-height crop that follows the face (tracking=face) or stays centred
                   blur | mirror | black   fit the whole picture, fill the rest
  subtitle_cover   off | blur_band (blur a band of the picture) | crop_band (keep only a band,
                   mirror the rest: removes burned-in subtitles, watermarks and black bars)
  resolution, quality, encoder

The defaults (9:16, crop + face, crop_band 240-1456 px) give the same picture as the old
face_focus_all.sh + mirror_bg_all.sh, in one pass instead of two.
"""
import subprocess
from pathlib import Path

import numpy as np

from recapper.pipeline import brand
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register, track
from recapper.pipeline.options import out_size
from recapper.pipeline.steps import face_focus
from recapper.pipeline.steps._util import list_videos, save_settings, settings_changed, up_to_date
from recapper.services import ffmpeg


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


def mirror_fill(w: int, h: int, keep_top: int, keep_bottom: int, src: str = "[0:v]",
                blur: int = 12, darken: float = 0.15) -> str:
    """Keep rows keep_top..keep_bottom of a w x h picture, fill above and below with a flipped,
    blurred, darkened mirror (generalised mirror_bg_all.sh). Ends with [v]."""
    band = keep_bottom - keep_top
    pad_top = (h - band) // 4 * 2      # even: odd strip heights crash ffmpeg 6.1 (Ubuntu 24.04) in vflip+boxblur
    pad_bot = h - band - pad_top
    blur = min(blur, max(0, min(pad_top, pad_bot, band) // 5))   # radius must fit the smallest piece
    bg = f"vflip,boxblur={blur}:1,eq=brightness=-{darken}" if blur > 0 else f"vflip,eq=brightness=-{darken}"
    if pad_top <= band and pad_bot <= band:
        return (f"{src}crop={w}:{band}:0:{keep_top},split=3[fg][t][b];"
                f"[t]crop={w}:{pad_top}:0:0,{bg}[top];"
                f"[b]crop={w}:{pad_bot}:0:{band - pad_bot},{bg}[bot];"
                f"[top][fg][bot]vstack=inputs=3,format=yuv420p[v]")
    # Band smaller than the gaps: stretch the mirrored band to fill them.
    return (f"{src}crop={w}:{band}:0:{keep_top},split=3[fg][t][b];"
            f"[t]{bg},scale={w}:{max(2, pad_top)}[top];"
            f"[b]{bg},scale={w}:{max(2, pad_bot)}[bot];"
            f"[top][fg][bot]vstack=inputs=3,format=yuv420p[v]")


def fit_filter(src_w: int, src_h: int, out_w: int, out_h: int, o: dict) -> str:
    """Filter graph [0:v] -> [v] for the fit modes (blur, mirror, black)."""
    chain, src = [], "[0:v]"
    cover = o["subtitle_cover"]
    bars = o.get("_bars")
    if bars and cover != "crop_band":
        bw, bh, bx, by = bars
        chain.append(f"[0:v]crop={bw}:{bh}:{bx}:{by}[nb]")
        src, src_w, src_h = "[nb]", bw, bh
    pic_h = src_h
    if cover == "blur_band":
        chain.append(_blur_band_ff(src_w, src_h, o, src, "[s]"))
        src = "[s]"
    elif cover == "crop_band":
        top, bottom = _even(src_h * o["band_top"]), _even(src_h * o["band_bottom"])
        pic_h = bottom - top
        chain.append(f"{src}crop={src_w}:{pic_h}:0:{top}[s]")
        src = "[s]"
    fg_h = _even(out_w * pic_h / src_w)
    if fg_h >= out_h:      # the picture is taller than the frame: centre-crop instead
        chain.append(f"{src}scale=-2:{out_h},crop={out_w}:{out_h},setsar=1,format=yuv420p[v]")
        return ";".join(chain)
    y = (out_h - fg_h) // 4 * 2       # even row, so every strip above / below the picture is even
    chain.append(background(src, out_w, out_h, fg_h, y, o))
    return ";".join(chain)


def background(src: str, out_w: int, out_h: int, fg_h: int, y: int, o: dict) -> str:
    """The picture (fg_h tall, at row y) on a background: ends in [v].
    fill: black | color | blur | darkblur | fog | zoom | mirror; fill_strength 0..1."""
    fill = o["fill"]
    s = max(0.0, min(1.0, float(o.get("fill_strength", 0.5))))
    fg = f"[b]scale={out_w}:{fg_h}[fg];[bg][fg]overlay=0:{y},setsar=1,format=yuv420p[v]"
    cover = f"[a]scale={out_w}:{out_h}:force_original_aspect_ratio=increase,crop={out_w}:{out_h}"
    r = max(2, min(round(8 + 32 * s), out_w // 5, out_h // 5))       # blur radius that fits the chroma plane
    if fill == "black":
        return f"{src}scale={out_w}:{fg_h},pad={out_w}:{out_h}:0:{y}:black,setsar=1,format=yuv420p[v]"
    if fill == "color":
        c = str(o.get("fill_color") or "#000000").lstrip("#")
        c = c if len(c) == 6 and all(ch in "0123456789abcdefABCDEF" for ch in c) else "000000"
        return f"{src}scale={out_w}:{fg_h},pad={out_w}:{out_h}:0:{y}:0x{c},setsar=1,format=yuv420p[v]"
    if fill == "zoom":       # the same video enlarged, sharp, a little darker
        return f"{src}split[a][b];{cover},eq=brightness={-0.15 * s:.3f}[bg];{fg}"
    if fill == "darkblur":
        return f"{src}split[a][b];{cover},boxblur={r}:2,eq=brightness={-0.15 - 0.25 * s:.3f}[bg];{fg}"
    if fill == "fog":        # frosted glass: blurred, washed out, a little grain
        return (f"{src}split[a][b];{cover},boxblur={r}:2,"
                f"eq=brightness={0.06 + 0.10 * s:.3f}:contrast={0.75 - 0.3 * s:.3f}:saturation={0.7 - 0.4 * s:.3f},"
                f"noise=alls={round(4 + 8 * s)}:allf=t[bg];{fg}")
    if fill == "blur":
        return f"{src}split[a][b];{cover},boxblur={r}:2,eq=brightness=-0.12[bg];{fg}"
    # mirror
    return (f"{src}scale={out_w}:{fg_h},pad={out_w}:{out_h}:0:{y}[p];"
            + mirror_fill(out_w, out_h, y, y + fg_h, "[p]"))


def _blur_band_ff(w: int, h: int, o: dict, src: str, dst: str) -> str:
    top, bottom = _even(h * o["blur_top"]), _even(h * o["blur_bottom"])
    band = max(2, bottom - top)
    r = max(1, min(20, band // 5))    # boxblur radius must fit inside the (chroma) band
    return f"{src}split[bb0][bb1];[bb1]crop={w}:{band}:0:{top},boxblur={r}:3[bb2];[bb0][bb2]overlay=0:{top}{dst}"


def reframe_crop(src: Path, dst: Path, o: dict, out_w: int, out_h: int, codec: list[str], report,
                 logo: "brand.LogoSpec | None" = None, ass: Path | None = None, exe: str = "ffmpeg") -> str:
    """Crop fill: track (or centre) a full-height window, then cover subtitles, in one encode."""
    import cv2

    info = ffmpeg.probe(src)
    v = info["video"]
    w, h, fps = v["width"], v["height"], v["fps"] or 25.0
    if o["tracking"] == "face":
        xs, cuts, fps, w, h = face_focus.detect_track(src, {"min_confidence": 0.5, "cut_threshold": 40.0},
                                                       lambda p, m: report(p * 0.5, m))
        centers = face_focus.smooth_track(xs, cuts, fps, w, float(o["smooth_seconds"]))
        note = f"face in {sum(x is not None for x in xs) * 100 // max(1, len(xs))}% of frames"
    else:
        n = int(info["duration"] * fps) + 1
        centers, note = np.full(n, w / 2), "centred"

    if "_bars" in o:
        bars = o["_bars"]
    else:
        bars = ffmpeg.detect_bars(src, info["duration"]) if o["subtitle_cover"] != "crop_band" else None
    bx = by = 0
    if bars:      # work inside the real picture, without the black bars
        bw, bh, bx, by = bars
        centers = np.clip(np.asarray(centers, dtype=float) - bx, 0, bw)
        w, h = bw, bh
    rw, rh = out_w / out_h, 1.0
    crop_w = min(w, h * rw / rh)
    scale = out_h / h
    cover = o["subtitle_cover"]
    if cover == "crop_band":
        post = mirror_fill(out_w, out_h, _even(out_h * o["band_top"]), _even(out_h * o["band_bottom"]))
    else:
        post = "[0:v]format=yuv420p[v]"
    post = brand.add_brand(post, out_w, out_h, o, 2 if logo else None, ass, logo)

    blur_rows = (int(h * o["blur_top"]), int(h * o["blur_bottom"])) if cover == "blur_band" else None
    partial = dst.with_name(f".{dst.stem}.partial{dst.suffix}")
    enc = track(subprocess.Popen(
        [exe, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{out_w}x{out_h}", "-r", f"{fps}", "-i", "-",
         "-i", str(src), *(logo.args() if logo else []), "-filter_complex", post, "-map", "[v]", "-map", "1:a?",
         *codec, "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(partial)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE,
    ))
    cap = cv2.VideoCapture(str(src))
    i, n = 0, len(centers)
    try:
        while i < n:
            ok, frame = cap.read()
            if not ok:
                break
            if bars:
                frame = np.ascontiguousarray(frame[by:by + h, bx:bx + w])
            if blur_rows:
                a, b = blur_rows
                frame[a:b] = cv2.blur(frame[a:b], (61, 61))
            x0 = min(max(centers[i] - crop_w / 2, 0), w - crop_w)
            m = np.float32([[scale, 0, -x0 * scale], [0, scale, 0]])
            out = cv2.warpAffine(frame, m, (out_w, out_h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
            enc.stdin.write(out.tobytes())
            i += 1
            if i % 25 == 0:
                report(0.5 + 0.5 * i / n if o["tracking"] == "face" else i / n, "rendering")
        enc.stdin.close()
        err = enc.stderr.read().decode(errors="replace")
        if enc.wait() != 0:
            raise RuntimeError(f"encode failed: {err.strip()[-400:]}")
        partial.replace(dst)
    finally:
        cap.release()
        if enc.poll() is None:
            enc.kill()
        partial.unlink(missing_ok=True)
    return note


def reframe_fit(src: Path, dst: Path, o: dict, out_w: int, out_h: int, codec: list[str], report,
                logo: "brand.LogoSpec | None" = None, ass: Path | None = None, exe: str = "ffmpeg") -> str:
    info = ffmpeg.probe(src)
    v = info["video"]
    if "_bars" not in o:
        o = {**o, "_bars": ffmpeg.detect_bars(src, info["duration"]) if o["subtitle_cover"] != "crop_band" else None}
    filt = brand.add_brand(fit_filter(v["width"], v["height"], out_w, out_h, o), out_w, out_h, o,
                           1 if logo else None, ass, logo)
    partial = dst.with_name(f".{dst.stem}.partial{dst.suffix}")
    try:
        ffmpeg.run_with(exe, ["-i", str(src), *(logo.args() if logo else []), "-filter_complex", filt,
                              "-map", "[v]", "-map", "0:a?", *codec,
                              "-c:a", "copy", "-sn", "-dn", "-movflags", "+faststart", str(partial)],
                        total=info["duration"], on_progress=report, label=src.name)
        partial.replace(dst)
    finally:
        partial.unlink(missing_ok=True)
    return o["fill"]


KEYS = ("ratio", "fill", "tracking", "smooth_seconds", "subtitle_cover", "band_top", "band_bottom",
        "blur_top", "blur_bottom", "resolution", "quality", "encoder", "fill_color", "fill_strength",
        "logo", "logo_pos", "logo_size", "logo_opacity", "logo_margin", "logo_shape", "logo_border",
        "logo_border_color", "watermark_text", "watermark_pos",
        "watermark_size", "watermark_opacity", "watermark_color", "watermark_drift", "caption_font")


def brand_setup(project_dir: Path, o: dict) -> tuple[Path | None, str]:
    """(logo, ffmpeg binary) for a render with these options."""
    logo = brand.logo_path(project_dir, o)
    exe = "ffmpeg"
    if brand.needs_libass(o):
        exe = ffmpeg.libass_ffmpeg()
        if not exe:
            raise RuntimeError("Copyright text needs an ffmpeg with libass: brew install ffmpeg-full")
    return logo, exe


def render_one(src: Path, dst: Path, o: dict, out_w: int, out_h: int, codec: list[str], report,
               project_dir: Path, ass_dir: Path) -> str:
    """Reframe one clip with background, logo and text: the same code for the step and the preview."""
    logo_file, exe = brand_setup(project_dir, o)
    logo = brand.LogoSpec(logo_file, o, out_w, ass_dir) if logo_file else None
    ass = None
    if brand.needs_libass(o):
        ass = ass_dir / f"wm_{src.stem}_{out_w}x{out_h}.ass"
        brand.write_watermark_ass(ass, o, out_w, out_h, ffmpeg.duration(src))
    if o["fill"] == "crop":
        return reframe_crop(src, dst, o, out_w, out_h, codec, report, logo, ass, exe)
    return reframe_fit(src, dst, o, out_w, out_h, codec, report, logo, ass, exe)


@register
class Reframe(Step):
    name = "reframe"
    title = "Reframe (crop, tracking, background)"

    def run(self, ctx: StepContext, report: Report) -> None:
        clips = list_videos(ctx.out("clips"))
        if ctx.limit():
            clips = clips[: ctx.limit()]
        if not clips:
            raise StepSkipped("No clips yet (run 'Cut clips')")
        o = {k: ctx.option(k) for k in KEYS}
        short = 360 if ctx.preview else int(o["resolution"])
        out_w, out_h = out_size(o["ratio"], short)
        encoder = ffmpeg.pick_encoder(o["encoder"])
        codec = ffmpeg.video_codec_args(encoder, int(o["quality"]), preview=ctx.preview)
        out_dir = ctx.out("final")
        logo = brand.logo_path(ctx.dir, o)
        sig = {**o, "encoder": encoder, "preview": ctx.preview,
               "logo_file": f"{logo}:{logo.stat().st_mtime_ns}" if logo else None}
        force = ctx.option("force", False) or settings_changed(out_dir, sig)
        n = len(clips)
        for i, src in enumerate(clips):
            dst = out_dir / f"{src.stem}.mp4"
            if up_to_date(dst, src) and not force:
                continue
            sub = lambda p, m, i=i, name=src.name: report((i + p) / n, f"{i + 1}/{n} {name}: {m}")  # noqa: E731
            note = render_one(src, dst, o, out_w, out_h, codec, sub, ctx.dir, ctx.dir / "brand")
            report((i + 1) / n, f"{i + 1}/{n} {src.name}: {note}")
        save_settings(out_dir, sig)
        report(1.0, f"{n} clips, {out_w}x{out_h} {o['ratio']} {o['fill']}, {encoder}")
