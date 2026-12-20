"""Render the recap (grown from legacy/scripts/make_recap.sh).

Clip N (from final/, vertical/ or clips/: whichever has the most, in that order of preference)
+ narration/NN.mp3 -> recap_parts/NN.mp4, then all parts are joined into recap_final.mp4.

- The voice starts in a gap in the dialogue (align_narration), and the part lasts until the
  voice ends + tail; the last frame is frozen if the clip is shorter.
- audio_mode 'duck': the movie plays at duck_volume and dips under the voice (sidechain).
  audio_mode 'fixed': the movie stays at bg_volume (15 %), like the old script.
- captions: Burmese narration captions burned in (needs an ffmpeg with libass).
- No narration at all (Algorithm only): parts keep the original sound.
- Preview runs (params preview) render the first clips small and fast into recap_preview.mp4.
"""
import json

from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.captions import caption_events, myanmar_font, write_ass
from recapper.pipeline.steps._util import list_videos, settings_changed, save_settings, up_to_date
from recapper.pipeline.story import parse_ts
from recapper.pipeline.transcribe import srt
from recapper.services import ffmpeg

KEYS = ("tail", "bg_volume", "duck_volume", "audio_mode", "align_narration", "captions", "caption_font",
        "quality", "encoder")


def pick_source(ctx: StepContext):
    choice = ctx.option("recap_source", "auto")
    if choice != "auto":
        return ctx.out(choice)
    folders = [ctx.out(n) for n in ("final", "vertical", "clips")]
    return max(folders, key=lambda d: (len(list_videos(d)), -folders.index(d)))


def voice_offset(clip_start: float | None, cues: list, base: float = 0.3, max_wait: float = 2.5) -> float:
    """Start the voice at `base` s, or right after a line of dialogue that is playing then."""
    if clip_start is None:
        return base
    t = base
    for c in cues:
        a, b = c.start - clip_start, c.end - clip_start
        if a <= t < b + 0.1:
            t = b + 0.15
    return round(t, 3) if t <= max_wait else base


@register
class Recap(Step):
    name = "recap"
    title = "Render"

    def run(self, ctx: StepContext, report: Report) -> None:
        o = {k: ctx.option(k) for k in KEYS}
        src_dir = pick_source(ctx)
        clips = list_videos(src_dir)
        if ctx.limit():
            clips = clips[: ctx.limit()]
        if not clips:
            raise StepSkipped("No clips yet (run 'Cut clips' and 'Reframe')")
        has_text = (ctx.dir / "narration.txt").is_file()
        lines = [x for x in (ctx.dir / "narration.txt").read_text(encoding="utf-8").splitlines() if x.strip()] if has_text else []
        clip_list = ctx.option("clips", []) or []
        cues = srt.read(ctx.file("srt")) if (o["align_narration"] and ctx.file("srt")) else []

        encoder = ffmpeg.pick_encoder(o["encoder"])
        codec = ffmpeg.video_codec_args(encoder, int(o["quality"]), preview=ctx.preview)
        exe = "ffmpeg"
        if o["captions"] and has_text:
            exe = ffmpeg.libass_ffmpeg()
            if not exe:
                raise RuntimeError("Captions need an ffmpeg with libass (macOS: brew install ffmpeg-full)")
        font = myanmar_font(o["caption_font"] or "auto")

        parts_dir = ctx.out("recap_parts")
        sig = {**o, "encoder": encoder, "source": src_dir.name, "preview": ctx.preview}
        force = ctx.option("force", False) or settings_changed(parts_dir, sig)
        warnings, parts, failed = [], [], []
        n = len(clips)
        for i, clip in enumerate(clips, 1):
            nn = f"{i:02d}"
            voice = ctx.dir / "narration" / f"{nn}.mp3"
            part = parts_dir / f"{nn}.mp4"
            info = ffmpeg.probe(clip)
            cdur, has_audio = info["duration"], bool(info["audio"])
            narrated = voice.is_file() and voice.stat().st_size > 0
            if not narrated and has_text:
                failed.append(f"{nn} (narration/{voice.name} missing: run 'Voice')")
                continue
            if up_to_date(part, clip, *([voice] if narrated else [])) and not force:
                parts.append(part)
                continue

            if narrated:
                vdur = ffmpeg.duration(voice)
                start = parse_ts(clip_list[i - 1]["start"]) if i - 1 < len(clip_list) else None
                offset = voice_offset(start, cues) if o["align_narration"] else 0.0
                length = offset + vdur + float(o["tail"])
                if length > cdur + 0.05:
                    warnings.append(f"{nn}: voice is {length - cdur:.1f}s longer than the clip; last frame frozen")
            else:
                vdur, offset, length = 0.0, 0.0, cdur
            pad = max(0.0, length - cdur)

            vf = "[0:v]fps=25,setsar=1,format=yuv420p"
            if pad > 0:
                vf += f",tpad=stop_mode=clone:stop_duration={pad:.3f}"
            ass = parts_dir / f".{nn}.ass"
            if o["captions"] and narrated:
                marks_file = voice.with_suffix(".json")
                marks = json.loads(marks_file.read_text(encoding="utf-8")) if marks_file.is_file() else []
                w, h = info["video"]["width"], info["video"]["height"]
                text = lines[i - 1] if i - 1 < len(lines) else ""
                write_ass(ass, caption_events(text, marks, vdur, max_chars=round(34 * w / 1080) if h >= w else 60),
                          offset, w, h, font)
                vf += f",subtitles='{ass}'"
            vf += "[v]"

            ms = int(offset * 1000)
            delay = f"adelay={ms}:all=1," if ms else ""
            fmt = "aresample=48000,aformat=channel_layouts=stereo"
            if not narrated:
                af = f"[0:a]{fmt}[a]" if has_audio else "anullsrc=r=48000:cl=stereo[a]"
                inputs = ["-i", str(clip)]
            elif not has_audio:
                af = f"[1:a]{fmt},{delay}apad[a]"
                inputs = ["-i", str(clip), "-i", str(voice)]
            elif o["audio_mode"] == "fixed":
                af = (f"[0:a]{fmt},volume={o['bg_volume']}[bg];[1:a]{fmt},{delay}anull[vo];"
                      "[bg][vo]amix=inputs=2:duration=longest:normalize=0[a]")
                inputs = ["-i", str(clip), "-i", str(voice)]
            else:  # duck
                af = (f"[0:a]{fmt},volume={o['duck_volume']},apad[bg];[1:a]{fmt},{delay}apad,asplit=2[vo1][vo2];"
                      "[bg][vo1]sidechaincompress=threshold=0.012:ratio=14:attack=20:release=400[ducked];"
                      "[ducked][vo2]amix=inputs=2:duration=longest:normalize=0[a]")
                inputs = ["-i", str(clip), "-i", str(voice)]

            tmp = parts_dir / f".{nn}.partial.mp4"
            try:
                ffmpeg.run_with(exe, [*inputs, "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
                                      "-t", f"{length:.3f}", *codec, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                                      "-ac", "2", "-movflags", "+faststart", str(tmp)],
                                total=length,
                                on_progress=lambda p, m, i=i, name=clip.name: report((i - 1 + p) / (n + 1), f"{i}/{n} {name}"),
                                label=f"part {nn}")
                tmp.replace(part)
                parts.append(part)
            except Exception as e:
                failed.append(f"{nn} ({clip.name}): {e}")
            finally:
                tmp.unlink(missing_ok=True)
                ass.unlink(missing_ok=True)

        if failed:
            raise RuntimeError("Not joining, because these parts failed: " + "; ".join(failed))
        save_settings(parts_dir, sig)

        report(n / (n + 1), f"Joining {len(parts)} parts")
        listfile = parts_dir / ".concat.txt"
        listfile.write_text("".join(f"file '{p.resolve()}'\n" for p in parts))
        # A preview or --limit test run must never replace the full recap.
        final = ctx.dir / ("recap_preview.mp4" if (ctx.preview or ctx.limit()) else "recap_final.mp4")
        tmp = ctx.dir / f".{final.stem}.partial.mp4"
        try:
            ffmpeg.run_quiet(["-f", "concat", "-safe", "0", "-i", str(listfile), "-c", "copy",
                              "-movflags", "+faststart", str(tmp)])
            tmp.replace(final)
        finally:
            tmp.unlink(missing_ok=True)
            listfile.unlink(missing_ok=True)
        ctx.set_file("preview" if final.stem == "recap_preview" else "recap", final)
        msg = f"{final.name} ({ffmpeg.duration(final):.0f}s, {encoder}{', captions' if exe != 'ffmpeg' else ''})"
        if warnings:
            msg += " | " + " / ".join(warnings)
        report(1.0, msg)
