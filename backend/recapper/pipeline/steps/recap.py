"""Render the recap (grown from legacy/scripts/make_recap.sh).

Clip N (from final/, vertical/ or clips/: whichever has the most, in that order of preference)
+ narration/NN.mp3 -> recap_parts/NN.mp4, then all parts are joined into recap_final.mp4.

- The voice starts in a gap in the dialogue (align_narration), and the part lasts until the
  voice ends + tail. If the clip is shorter, broll/fNN.mp4 continues it (stock video or a slow freeze).
- Extra story lines (extras.json) become their own parts between the clips: broll/xNN.mp4 + narration/xNN.mp3.
- audio_mode 'duck': the movie plays at duck_volume and dips under the voice (sidechain).
  audio_mode 'fixed': the movie stays at bg_volume (15 %), like the old script.
- captions: Burmese narration captions burned in (needs an ffmpeg with libass).
- No narration at all (Algorithm only): parts keep the original sound.
- Preview runs (params preview) render the first clips small and fast into recap_preview.mp4.
"""
import json

from recapper.pipeline import cards, extras, film
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.captions import caption_events, myanmar_font, write_ass, write_overlay_ass
from recapper.pipeline.shortform import validate_caption_events, validate_render_plan
from recapper.pipeline.steps._util import item_changed, list_videos, save_item, save_settings, settings_changed, up_to_date
from recapper.pipeline.story import load_plan, parse_ts
from recapper.pipeline.transcribe import srt
from recapper.services import dialogue, ffmpeg

KEYS = ("tail", "bg_volume", "duck_volume", "audio_mode", "align_narration", "captions", "caption_font",
        "caption_size", "caption_color", "caption_outline_color", "caption_stroke", "caption_shadow", "caption_position",
        "quality", "encoder", "film_look", "film_look_on", "effects")
FPS = 25
MIN_FILL = 0.6      # seconds; a shorter gap is not worth a cut to other footage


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


def voice_file(root, stem: str):
    f = root / "narration" / f"{stem}.mp3"
    return f if f.is_file() and f.stat().st_size > 0 else None


def clip_timing(ctx: StepContext, i: int, clip, cues: list | None = None, cdur: float | None = None) -> dict:
    """When clip i's voice starts, how long the part is, and how many seconds the clip is too short."""
    cdur = ffmpeg.duration(clip) if cdur is None else cdur
    voice = voice_file(ctx.dir, f"{i:02d}")
    if not voice:
        return {"voice": None, "vdur": 0.0, "offset": 0.0, "length": cdur, "pad": 0.0}
    vdur, offset = ffmpeg.duration(voice), 0.0
    if ctx.option("align_narration"):
        if cues is None:
            cues = srt.read(ctx.file("srt")) if ctx.file("srt") else []
        clip_list = ctx.option("clips", []) or []
        offset = voice_offset(parse_ts(clip_list[i - 1]["start"]) if i <= len(clip_list) else None, cues)
    length = offset + vdur + float(ctx.option("tail"))
    return {"voice": voice, "vdur": vdur, "offset": offset, "length": length, "pad": max(0.0, length - cdur)}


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
        plan = load_plan(ctx.dir) or {}
        plan_issues = validate_render_plan(plan, float(ctx.project.meta.get("duration") or 0)) if plan else []
        if plan_issues:
            raise RuntimeError("Render plan validation failed: " + "; ".join(plan_issues))
        hook = plan.get("hook") or {}
        hook_overlay = hook.get("overlay") if hook.get("status") == "selected" else None
        lines = [x for x in (ctx.dir / "narration.txt").read_text(encoding="utf-8").splitlines() if x.strip()] if has_text else []
        cues = srt.read(ctx.file("srt")) if (o["align_narration"] and ctx.file("srt")) else []

        encoder = ffmpeg.pick_encoder(o["encoder"])
        codec = ffmpeg.video_codec_args(encoder, int(o["quality"]), preview=ctx.preview)
        exe = "ffmpeg"
        if o["captions"] and has_text:
            exe = ffmpeg.libass_ffmpeg()
            if not exe:
                raise RuntimeError("Captions need an ffmpeg with libass (macOS: brew install ffmpeg-full)")
        font = myanmar_font(o["caption_font"] or "auto")
        hook_overlay_enabled = bool(hook_overlay and str(hook_overlay.get("text", "")).strip())
        if hook_overlay_enabled:
            hook_exe = ffmpeg.libass_ffmpeg()
            if hook_exe:
                exe = hook_exe

        parts_dir = ctx.out("recap_parts")
        broll = ctx.out("broll")
        movie_audio = ctx.option("movie_audio", "original")
        dialogue_stamp = dialogue.model_stamp() if movie_audio == "dialogue" else None
        fills = {f.stem: f for f in list_videos(broll) if f.stem.startswith("f")}
        sig = {**o, "encoder": encoder, "source": src_dir.name, "preview": ctx.preview, "fills": sorted(fills)}
        if movie_audio != "original":
            sig.update(movie_audio=movie_audio, dialogue_model=dialogue_stamp)
        force = ctx.option("force", False) or settings_changed(parts_dir, sig)
        design = extras.load(ctx.dir)["design"]
        effects = {i: film.clip_design(o["film_look"], o["film_look_on"], o["effects"], design, i)
                   for i in range(1, len(clips) + 1)}
        titles_exe = ffmpeg.libass_ffmpeg() if any(e["title"] for e in effects.values()) else None
        exe = titles_exe or exe
        line_looks = {extras.stem(x): film.line_look(o["film_look"], x["visual"]) for x in extras.wanted(ctx)}
        warnings, parts, failed = [], [], []
        if hook_overlay_enabled and not ffmpeg.libass_ffmpeg():
            warnings.append("cold-open overlay left out (needs an ffmpeg with libass)")
        # What plays, in order: (name, video, narration text, clip number or None for an extra line)
        seq = [(f"{i:02d}", c, lines[i - 1] if i <= len(lines) else "", i) for i, c in enumerate(clips, 1)]
        for x in reversed(extras.wanted(ctx) if has_text else []):
            nn, video = extras.stem(x), broll / f"{extras.stem(x)}.mp4"
            if x["after"] > len(clips):
                continue
            if not video.is_file() or not voice_file(ctx.dir, nn):
                warnings.append(f"extra line {x['id']} left out (run 'Voice' and 'B-roll')")
                continue
            at = next((k for k, s in enumerate(seq) if s[3] == x["after"]), -1) + 1
            seq.insert(at, (nn, video, x["text"], None))
        n = len(seq)
        for k, (nn, clip, text, i) in enumerate(seq, 1):
            voice = ctx.dir / "narration" / f"{nn}.mp3"
            part = parts_dir / f"{nn}.mp4"
            fill = fills.get(f"f{nn}") if i else None
            info = ffmpeg.probe(clip)
            cdur, has_audio = info["duration"], bool(info["audio"]) and movie_audio != "mute"
            narrated = voice.is_file() and voice.stat().st_size > 0
            if not narrated and has_text:
                failed.append(f"{nn} (narration/{voice.name} missing: run 'Voice')")
                continue
            fx = effects[i] if i else film.PLAIN        # extra lines got their effects in the B-roll step
            look = fx["look"]
            if not item_changed(parts_dir, nn, fx) and up_to_date(part, clip, *([voice] if narrated else []), *([fill] if fill else [])) and not force:
                parts.append(part)
                continue

            if i:
                t = clip_timing(ctx, i, clip, cues, cdur)
                vdur, offset, length, pad = t["vdur"], t["offset"], t["length"], t["pad"]
            else:
                vdur, offset = ffmpeg.duration(voice), 0.3
                length = offset + vdur + float(o["tail"])
                pad = max(0.0, length - cdur)
            if pad < MIN_FILL:
                fill = None
            if i and pad > 0.05:
                warnings.append(f"{nn}: voice is {pad:.1f}s longer than the clip; " + ("continued with B-roll" if fill else "last frame frozen"))

            w, h = info["video"]["width"], info["video"]["height"]
            more: list[str] = []                    # inputs after the clip and the voice
            n_in = 1 + bool(narrated)
            movie_input = "[0:a]"
            if dialogue_stamp is not None and i and has_audio:
                report((k - 1) / (n + 1), f"{k}/{n} isolating movie dialogue")
                speech = dialogue.isolate(clip, parts_dir / "dialogue" / f"{nn}.wav", dialogue_stamp)
                more += ["-i", str(speech)]
                movie_input = f"[{n_in}:a]"
                n_in += 1
            norm = f"fps={FPS},scale={w}:{h},setsar=1,format=yuv420p"
            lead = film.REWIND if fx["enter"] == "rewind" and cdur > film.REWIND * 2 + 0.5 else 0.0
            vf, join = f"[0:v]{norm}[c0]", "[c0]"
            if lead:        # the first seconds of the clip, backwards at double speed, before it plays
                more += ["-t", f"{lead * 2:.3f}", "-i", str(clip)]
                vf += f";[{n_in}:v]{norm},reverse,setpts=PTS/2,fps={FPS},trim=duration={lead:.3f}[cr]"
                join, n_in = "[cr]" + join, n_in + 1
                offset, length = offset + lead, length + lead
            if fill:
                more += ["-i", str(fill)]
                vf += f";[{n_in}:v]{norm}[c1]"
                join, n_in = join + "[c1]", n_in + 1
                pad = 0.2
            vf += f";{join}concat=n={join.count('[')}:v=1:a=0"
            if pad > 0:
                vf += f",tpad=stop_mode=clone:stop_duration={pad:.3f}"
            vf += film.motion_filter(fx["motion"], w, h, length) + "[e0]"
            cur = "[e0]"
            over = film.overlay(fx["overlay"])
            if over:
                more += film.overlay_args(over[1])
                vf += ";" + film.overlay_graph(cur, "[e1]", n_in, over[1], film.STRENGTH.get(over[0], 0.7), w, h)
                cur, n_in = "[e1]", n_in + 1
            if look != "off":
                more += film.look_args(look)
                vf += ";" + film.look_graph(look, cur, "[e2]", n_in, w, h)
                cur = "[e2]"
            vf += f";{cur}null"
            ass, title_ass = parts_dir / f".{nn}.ass", parts_dir / f".{nn}.title.ass"
            hook_ass = parts_dir / f".{nn}.hook.ass"
            if fx["title"] and titles_exe:
                cards.write_title(title_ass, fx["title"], w, h, lead + 0.4, length, font)
                vf += f",subtitles='{title_ass}'"
            elif fx["title"]:
                warnings.append(f"{nn}: title left out (needs an ffmpeg with libass)")
            if i == 1 and hook_overlay_enabled and ffmpeg.libass_ffmpeg():
                overlay_duration = min(float(hook_overlay.get("end_time", 3.0)), max(0.1, cdur))
                overlay = {**hook_overlay, "start_time": min(float(hook_overlay.get("start_time", 0.15)), overlay_duration - 0.1),
                           "end_time": overlay_duration}
                write_overlay_ass(hook_ass, overlay, lead, w, h, font)
                vf += f",subtitles='{hook_ass}'"
            if o["captions"] and narrated:
                marks_file = voice.with_suffix(".json")
                marks = json.loads(marks_file.read_text(encoding="utf-8")) if marks_file.is_file() else []
                events = caption_events(text, marks, vdur, max_chars=round(34 * w / 1080) if h >= w else 60)
                caption_issues = validate_caption_events(events, offset + vdur)
                if caption_issues:
                    raise RuntimeError("Caption timing validation failed: " + "; ".join(caption_issues))
                write_ass(ass, events, offset, w, h, font,
                          size_percent=float(o["caption_size"]), color=str(o["caption_color"]),
                          outline_color=str(o["caption_outline_color"]), stroke=int(o["caption_stroke"]),
                          shadow=int(o["caption_shadow"]), position=str(o["caption_position"]))
                vf += f",subtitles='{ass}'"
            vf += film.enter_filter(fx["enter"]) + ",format=yuv420p[v]"

            ms = int(offset * 1000)
            delay = f"adelay={ms}:all=1," if ms else ""
            fmt = "aresample=48000,aformat=channel_layouts=stereo"
            film_fmt = fmt + (f",adelay={round(lead * 1000)}:all=1" if lead else "")
            if not narrated:
                af = f"{movie_input}{film_fmt}[a]" if has_audio else "anullsrc=r=48000:cl=stereo[a]"
                inputs = ["-i", str(clip)]
            elif not has_audio:
                af = f"[1:a]{fmt},{delay}apad[a]"
                inputs = ["-i", str(clip), "-i", str(voice)]
            elif o["audio_mode"] == "fixed":
                af = (f"{movie_input}{film_fmt},volume={o['bg_volume']}[bg];[1:a]{fmt},{delay}anull[vo];"
                      "[bg][vo]amix=inputs=2:duration=longest:normalize=0[a]")
                inputs = ["-i", str(clip), "-i", str(voice)]
            else:  # duck
                af = (f"{movie_input}{film_fmt},volume={o['duck_volume']},apad[bg];[1:a]{fmt},{delay}apad,asplit=2[vo1][vo2];"
                      "[bg][vo1]sidechaincompress=threshold=0.012:ratio=14:attack=20:release=400[ducked];"
                      "[ducked][vo2]amix=inputs=2:duration=longest:normalize=0[a]")
                inputs = ["-i", str(clip), "-i", str(voice)]

            inputs += more
            grainy = (look if i else line_looks.get(nn)) in film.GRAINY or (bool(fill) and o["film_look"] in film.GRAINY)
            part_codec = ffmpeg.capped(codec, info["video"]["width"], info["video"]["height"]) if grainy else codec
            tmp = parts_dir / f".{nn}.partial.mp4"
            try:
                ffmpeg.run_with(exe, [*inputs, "-filter_complex", f"{vf};{af}", "-map", "[v]", "-map", "[a]",
                                      "-t", f"{length:.3f}", *part_codec, "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
                                      "-ac", "2", "-movflags", "+faststart", str(tmp)],
                                total=length,
                                on_progress=lambda p, m, k=k, name=clip.name: report((k - 1 + p) / (n + 1), f"{k}/{n} {name}"),
                                label=f"part {nn}")
                tmp.replace(part)
                save_item(parts_dir, nn, fx)
                parts.append(part)
            except Exception as e:
                failed.append(f"{nn} ({clip.name}): {e}")
            finally:
                tmp.unlink(missing_ok=True)
                ass.unlink(missing_ok=True)
                title_ass.unlink(missing_ok=True)
                hook_ass.unlink(missing_ok=True)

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
        msg = f"{final.name} ({ffmpeg.duration(final):.0f}s, {encoder}{', captions' if o['captions'] and has_text else ''})"
        if warnings:
            msg += " | " + " / ".join(warnings)
        report(1.0, msg)
