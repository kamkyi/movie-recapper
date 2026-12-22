"""B-roll: the picture for every extra story line, and for the seconds when a voice is longer than its clip.

broll/xNN.mp4   extra line NN: an animated card, stock video, or a freeze frame with a name plate,
                plus an overlay (light leak, dust, ...) and the film look
broll/fNN.mp4   continues clip NN when its voice is longer: stock video, or its last frame with a slow push-in
Silent video in the size of the clips; 'Render' adds the voice."""
from recapper.pipeline import cards, extras, film
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.captions import myanmar_font
from recapper.pipeline.steps._util import item_changed, list_videos, save_item
from recapper.pipeline.steps.recap import FPS, MIN_FILL, clip_timing, pick_source, voice_file
from recapper.services import ffmpeg, stock


@register
class Broll(Step):
    name = "broll"
    title = "B-roll and cards"

    def run(self, ctx: StepContext, report: Report) -> None:
        clips = list_videos(pick_source(ctx))
        if ctx.limit():
            clips = clips[: ctx.limit()]
        if not clips:
            raise StepSkipped("No clips yet (run 'Cut clips' and 'Reframe')")
        root, out = ctx.dir, ctx.out("broll")
        scenery = extras.load(root)["scenery"]
        size = ffmpeg.probe(clips[0])["video"]
        w, h = size["width"], size["height"]
        tail = float(ctx.option("tail", 0.5))

        jobs = []       # (file stem, length, kind, visual, needed)
        for x in extras.wanted(ctx):
            voice = voice_file(root, extras.stem(x))
            if voice:
                jobs.append((extras.stem(x), 0.3 + ffmpeg.duration(voice) + tail, x["kind"], x["visual"], True))
        gap_stock = ctx.option("gap_fill", "broll") == "broll"
        for i, clip in enumerate(clips, 1):
            pad = clip_timing(ctx, i, clip)["pad"]
            if pad >= MIN_FILL:
                jobs.append((f"f{i:02d}", pad + 0.2, "why",
                             {"type": "stock", "title": "", "items": [], "overlay": "none",
                              "search": scenery.get(str(i), "") if gap_stock else ""}, False))
        after = {extras.stem(x): x["after"] for x in extras.load(root)["items"]}
        look, everywhere = ctx.option("film_look", "auto"), ctx.option("film_look_on", "broll") == "all"
        if not jobs:
            raise StepSkipped("Nothing to add (no extra lines with a voice, no gaps)")

        exe = ffmpeg.libass_ffmpeg()
        font = myanmar_font(ctx.option("caption_font", "auto") or "auto")
        encoder = ffmpeg.pick_encoder(ctx.option("encoder", "auto"))
        codec = ffmpeg.video_codec_args(encoder, int(ctx.option("quality", 75)), preview=ctx.preview)
        notes, used, credits, made = [], set(), [], 0
        for k, (name, length, kind, visual, needed) in enumerate(jobs):
            ctx.check_cancel()
            report(k / len(jobs), f"{k + 1}/{len(jobs)} {visual['type']}: {visual['title'] or visual['search']}")
            clip = None
            if visual["type"] == "stock" and visual["search"] and stock.providers():
                try:
                    clip = stock.find(visual["search"], w, h, length, used)
                    if clip is None:
                        notes.append(f"{name}: no stock video for '{visual['search']}'")
                except stock.StockError as e:
                    notes.append(f"{name}: {e}")
            if clip:
                used.add(clip["id"])
                credits.append(f"{name}: {clip['page']} by {clip['author']} ({clip['provider']}, {clip['license']})")
            if clip:
                base = ("stock", clip["path"])
            elif not needed:
                base = ("hold", clips[int(name[1:]) - 1])
            elif visual["type"] == "freeze":
                at = after[name]
                base = ("freeze", clips[at - 1], "last") if 1 <= at <= len(clips) else ("freeze", clips[0], "first")
            else:
                base = ("card",)
                if visual["type"] == "stock":     # no footage: say it with a card
                    visual = {**visual, "type": "text"}
            over = None
            plain = not needed or ctx.option("effects", "medium") == "off"
            motion, enter = ("none", "cut") if plain else (visual.get("motion", "none"), visual.get("enter", "cut"))
            if not plain:
                over = film.overlay(visual.get("overlay", ""))
            # Gap pictures belong to their clip: 'Render' gives them its look. Only a fixed look for B-roll is added here.
            if needed:
                this_look = film.line_look(look, visual)
            else:
                this_look = look if clip and look != "auto" and not everywhere else "off"
            dst = out / f"{name}.mp4"
            sig = {"length": round(length, 2), "kind": kind, "visual": visual, "size": [w, h], "font": font,
                   "clip": clip and clip["id"], "codec": codec, "text": bool(exe), "look": this_look, "motion": motion, "enter": enter, "version": 4,
                   "frame": [base[1].name, base[1].stat().st_mtime_ns] if base[0] in ("freeze", "hold") else None,
                   "overlay": over and [over[0], over[1].stat().st_mtime_ns]}
            if dst.is_file() and not ctx.option("force", False) and not item_changed(out, dst.name, sig):
                continue
            self.draw(exe, dst, base, visual, kind, w, h, length, font, codec, over=over, look=this_look,
                      motion=motion, enter=enter)
            save_item(out, dst.name, sig)
            made += 1
        keep = {f"{j[0]}.mp4" for j in jobs}
        for f in out.glob("*.mp4"):         # lines that were removed, gaps that closed
            if f.name not in keep:
                f.unlink()
        credit_file = root / "broll_credits.txt"
        if credits and not ctx.preview:
            credit_file.write_text("\n".join(credits) + "\n", encoding="utf-8")
        elif not ctx.preview:
            credit_file.unlink(missing_ok=True)
        if not exe:
            notes.append("cards have no text: they need an ffmpeg with libass (macOS: brew install ffmpeg-full)")
        report(1.0, f"{len(keep)} pictures, {made} new" + (" | " + " / ".join(notes) if notes else ""))

    @staticmethod
    def draw(exe, dst, base, visual, kind, w, h, length, font, codec, *, over=None, look="off",
             motion="none", enter="cut") -> None:
        """base: ("card",), ("stock", file), ("freeze", clip, "first" | "last") or ("hold", clip): the plain
        last frame with a slow push-in, for the end of a clip that is too short."""
        ass, tmp = dst.with_name(f".{dst.stem}.ass"), dst.with_name(f".{dst.stem}.partial.mp4")
        still = dst.with_name(f".{dst.stem}.png")
        mode, hold = base[0], base[0] == "hold"
        dark = ",vignette=PI/5" if look == "off" else ""       # a film look brings its own
        try:
            if mode == "stock":
                inputs = ["-stream_loop", "-1", "-i", str(base[1])]
                g = (f"[0:v]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},"
                     f"eq=brightness=-0.03:contrast=1.05:saturation=0.85{dark}[b0]")
            elif mode in ("freeze", "hold"):
                where = ["-i", str(base[1]), "-frames:v", "1"] if base[2:] == ("first",) else \
                        ["-sseof", "-0.6", "-i", str(base[1]), "-update", "1"]
                ffmpeg.run_quiet([*where, str(still)])
                inputs = ["-i", str(still)]
                n = max(2, round(length * FPS) + 2)
                # A held last frame always drifts a little, so the picture never stops dead.
                z = f"1+0.05*on/{n}" if hold else {"push_in": f"1+0.12*on/{n}", "pull_out": f"1.12-0.12*on/{n}"}.get(motion, "1")
                # Twice the size before zooming, so the slow move is smooth.
                g = (f"[0:v]scale={2 * w}:{2 * h},zoompan=z='{z}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
                     f"d={n}:s={w}x{h}:fps={FPS}")
                g += "[b0]" if hold else f",eq=brightness=0.02:contrast=1.04:saturation=0.55{dark}[b0]"
            else:
                inputs = ["-f", "lavfi", "-i", cards.background(kind, w, h, length)]
                g = f"[0:v]null{dark}[b0]"
            cur, n_in = "[b0]", 1
            move = film.motion_filter(motion, w, h, length) if motion == "shake" or mode == "stock" else ""
            if move:
                g += f";[b0]null{move}[bm]"
                cur = "[bm]"
            if over:
                name, file = over
                inputs += film.overlay_args(file)
                g += ";" + film.overlay_graph(cur, "[b1]", n_in, file, film.STRENGTH.get(name, 0.7), w, h)
                cur, n_in = "[b1]", n_in + 1
            if exe and not hold:
                cards.write_card(ass, visual, kind, w, h, length, font)
                g += f";{cur}subtitles='{ass}'[b2]"
                cur = "[b2]"
            if look != "off":
                inputs += film.look_args(look)
                g += ";" + film.look_graph(look, cur, "[b3]", n_in, w, h)
                cur = "[b3]"
            fade = "null" + film.enter_filter(enter)
            if enter == "fade":
                fade += f",fade=t=out:st={max(0.0, length - 0.25):.3f}:d=0.25"
            g += f";{cur}{fade},setsar=1,format=yuv420p[v]"
            ffmpeg.run_with(exe or "ffmpeg", [*inputs, "-an", "-filter_complex", g, "-map", "[v]", "-r", str(FPS),
                                              "-t", f"{length:.3f}", *codec, "-movflags", "+faststart", str(tmp)],
                            label=dst.stem)
            tmp.replace(dst)
        finally:
            for f in (ass, tmp, still):
                f.unlink(missing_ok=True)
