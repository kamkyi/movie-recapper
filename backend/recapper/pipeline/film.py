"""The effects the AI can choose for a clip or card: film look, overlay, camera move, entrance, on-screen title.
Nothing here is applied unless the story design (extras.json) or a fixed setting asks for it.

Overlays are short seamless loops on black, drawn by this module and kept in data/overlays/. Put your own
files in that folder to use them by name: .mp4 / .mov on a black background, or .gif with transparency."""
import re
import subprocess
import tempfile
from pathlib import Path

from recapper.core.config import get_settings
from recapper.services import ffmpeg

LOOKS = {       # name -> when the AI should pick it
    "off": "clean picture: the normal choice, for the present and plain facts",
    "cinema": "fine film grain, warm light: a big or serious moment",
    "old": "sepia, scratches, flicker: the past, a flashback, a memory, old times",
    "noir": "black and white, hard contrast: crime, a secret, betrayal, death",
    "cold": "blue and pale: fear, loneliness, loss, danger",
    "warm": "golden: love, family, hope, home",
    "dream": "soft glow: a dream, imagination, a wish",
    "teal_orange": "cool shadows and amber highlights: energetic or cinematic scenes",
    "bleach": "desaturated contrast: gritty realism or confrontation",
    "pastel": "soft contrast and muted color: calm or reflective scenes",
}
GRAINY = ("cinema", "old", "noir")
BUILTIN = ("light_leak", "bokeh", "dust", "embers", "rain", "snow")
MOTIONS = {
    "none": "the picture stays as it is: the normal choice",
    "push_in": "slow zoom in: tension grows, a realisation, a close look at someone",
    "pull_out": "slow zoom out: loneliness, an ending, the bigger picture",
    "shake": "a short shake at the start: a hit, an explosion, a shock",
    "pan_left": "slow pan toward the left side of the shot",
    "pan_right": "slow pan toward the right side of the shot",
    "tilt_up": "slow tilt toward the top of the shot",
}
ENTERS = {
    "cut": "plain cut: the normal choice",
    "fade": "from black: time passes, a new chapter, after a death",
    "flash": "white flash: a sudden discovery, a photo, a memory strikes",
    "glitch": "broken picture for a moment: a lie, confusion, technology, danger",
    "blue_fade": "a quick fade from deep blue: a new mood or location",
    "rewind": "the scene runs backwards for a second, then plays: 'but how did it begin?', going back in time",
}
REWIND = 0.8        # seconds the rewind adds before a clip (twice as much film, at double speed)
STRENGTH = {"light_leak": 0.42, "bokeh": 0.45, "dust": 0.6, "embers": 0.8, "rain": 0.45, "snow": 0.7}
SIZE, FPS, FRAMES = 720, 25, 150        # a 6 s loop, scaled to cover the picture


def folder() -> Path:
    d = get_settings().data_dir / "overlays"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _own_files() -> dict[str, Path]:
    return {f.stem.lower(): f for f in sorted(folder().iterdir())
            if f.suffix.lower() in (".mp4", ".mov", ".gif") and re.fullmatch(r"[\w-]+", f.stem) and f.stem != "scratches"}


def names() -> list[str]:
    return sorted({*BUILTIN, *_own_files()})


def _frames(name: str):
    """BGR frames of a loop. Every movement is a whole number of turns, so the end meets the start."""
    import cv2
    import numpy as np
    rng = np.random.default_rng(sum(map(ord, name)))
    S, tau = SIZE, 2 * np.pi
    n = {"rain": 170, "snow": 130, "embers": 70, "dust": 60, "bokeh": 16}.get(name, 0)
    x0, y0, ph, size = (rng.random(n) for _ in range(4))
    turns = rng.integers(*{"rain": (9, 14), "snow": (1, 3), "embers": (1, 4)}.get(name, (1, 2)), size=n)
    gy, gx = np.mgrid[0:90, 0:90] / 90.0
    scratch = [(int(rng.integers(0, FRAMES)), int(rng.integers(6, 30)), float(rng.random())) for _ in range(5)]
    for k in range(FRAMES):
        t = k / FRAMES
        img = np.zeros((S, S, 3), np.uint8)
        if name == "light_leak":
            f = np.zeros((90, 90, 3))
            for cx, cy, r, col, p in ((0.0, 0.25, 0.42, (20, 90, 255), 0), (1.0, 0.7, 0.36, (60, 40, 230), 2), (0.9, 0.0, 0.3, (40, 170, 255), 4)):
                a, b = cx + 0.12 * np.sin(tau * t + p), cy + 0.18 * np.cos(tau * t + p)
                g = np.exp(-((gx - a) ** 2 + (gy - b) ** 2) / (r * r / 2)) * (0.75 + 0.25 * np.sin(tau * 2 * t + p))
                f += g[..., None] * np.array(col)
            img = cv2.resize(np.clip(f, 0, 255).astype(np.uint8), (S, S), interpolation=cv2.INTER_CUBIC)
        elif name == "scratches":
            r = np.random.default_rng(1000 + k)
            for start, length, x in scratch:
                if start <= k < start + length:
                    px = int(x * S + r.normal(0, 1.5))
                    cv2.line(img, (px, 0), (px + 2, S), (90, 90, 90), 1, cv2.LINE_AA)
            for _ in range(int(r.integers(0, 5))):
                c = (int(r.integers(0, S)), int(r.integers(0, S)))
                cv2.ellipse(img, c, (int(r.integers(1, 5)), int(r.integers(1, 3))), int(r.integers(0, 180)), 0, 360,
                            (int(r.integers(120, 230)),) * 3, -1, cv2.LINE_AA)
        else:
            for i in range(n):
                y = (y0[i] + t * turns[i]) % 1.0
                sway = 0.03 * np.sin(tau * (t + ph[i]))
                pulse = 0.55 + 0.45 * np.sin(tau * (t * turns[i] + ph[i]))
                if name == "rain":
                    px, py, ln = int((x0[i] * 1.15 - 0.05 - y * 0.08) * S), int((y * 1.2 - 0.15) * S), int(30 + 50 * size[i])
                    v = int(70 + 90 * size[i])
                    cv2.line(img, (px, py), (px - ln // 12, py + ln), (v, v, int(v * 0.92)), 1, cv2.LINE_AA)
                elif name == "snow":
                    v = int(130 + 120 * size[i])
                    cv2.circle(img, (int((x0[i] + sway) * S), int((y * 1.1 - 0.05) * S)), 1 + int(4 * size[i] ** 2), (v, v, v), -1, cv2.LINE_AA)
                elif name == "embers":
                    c = (int(30 * pulse), int(120 * pulse), int(255 * pulse))
                    cv2.circle(img, (int((x0[i] + sway * 1.5) * S), int((1.05 - y * 1.1) * S)), 1 + int(3 * size[i]), c, -1, cv2.LINE_AA)
                elif name == "dust":
                    v = int(190 * max(0.0, pulse - 0.1))
                    cv2.circle(img, (int((x0[i] + sway * 2) * S), int((y0[i] + 0.04 * np.cos(tau * (t + ph[i]))) * S)),
                               1 + int(2.4 * size[i]), (v, v, v), -1, cv2.LINE_AA)
                else:   # bokeh
                    c = np.array([(60, 130, 255), (200, 90, 150), (90, 200, 255)][i % 3]) * pulse * 0.45
                    disc = np.zeros_like(img)
                    cv2.circle(disc, (int((x0[i] + sway) * S), int((y0[i] + sway) * S)), int(S * (0.03 + 0.06 * size[i])), c.tolist(), -1, cv2.LINE_AA)
                    img = cv2.add(img, disc)
            if name == "embers":
                img = cv2.add(img, cv2.GaussianBlur(img, (0, 0), 5))
            elif name in ("bokeh", "snow", "dust"):
                img = cv2.GaussianBlur(img, (0, 0), 5 if name == "bokeh" else 1.1)
        yield img


def _make(name: str) -> Path:
    """Drawn once per computer (a few seconds), then reused."""
    out = folder() / ".made" / f"{name}_1.mp4"
    if out.is_file():
        return out
    out.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as scratch:
        tmp = Path(scratch) / "overlay.mp4"
        cmd = [*ffmpeg.BASE[:1], *ffmpeg.BASE[2:], "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{SIZE}x{SIZE}",
               "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", str(tmp)]
        with tempfile.TemporaryFile() as errors, subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errors) as proc:
            try:
                with proc.stdin as stream:
                    for frame in _frames(name):
                        stream.write(frame.tobytes())
            except BrokenPipeError:
                pass
            if proc.wait() != 0:
                errors.seek(0)
                raise ffmpeg.FFmpegError(f"overlay {name}: {errors.read().decode(errors='replace')[-300:]}")
        tmp.replace(out)
    return out


def overlay(name: str) -> tuple[str, Path] | None:
    """(name, file) of an overlay; None for 'none', '' or a name that does not exist."""
    own = _own_files()
    if name not in own and name not in BUILTIN:
        return None
    return name, own.get(name) or _make(name)


def overlay_args(file: Path) -> list[str]:
    return [*(["-ignore_loop", "0"] if file.suffix.lower() == ".gif" else ["-stream_loop", "-1"]), "-i", str(file)]


def overlay_graph(src: str, dst: str, idx: int, file: Path, strength: float, w: int, h: int) -> str:
    cover = f"[{idx}:v]fps={FPS},scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}"
    if file.suffix.lower() == ".gif":
        return f"{cover},format=rgba[ov{idx}];{src}[ov{idx}]overlay=0:0:format=auto,format=yuv420p{dst}"
    # 'screen' adds light and leaves black untouched; it needs RGB to keep the colours right
    return (f"{cover},format=gbrp[ov{idx}];{src}format=gbrp[ba{idx}];"
            f"[ba{idx}][ov{idx}]blend=all_mode=screen:all_opacity={strength:.2f},format=yuv420p{dst}")


PLAIN = {"look": "off", "overlay": "none", "motion": "none", "enter": "cut", "title": ""}


def clean_design(raw) -> dict:
    """A safe effect choice: unknown names become the plain option."""
    raw = raw if isinstance(raw, dict) else {}
    pick = lambda key, known: raw.get(key) if raw.get(key) in known else PLAIN[key]  # noqa: E731
    return {"look": pick("look", LOOKS), "motion": pick("motion", MOTIONS), "enter": pick("enter", ENTERS),
            "overlay": re.sub(r"[^\w-]", "", str(raw.get("overlay") or "").lower())[:40] or "none",
            "title": " ".join(str(raw.get("title") or "").split())[:60],
            "why": " ".join(str(raw.get("why") or "").split())[:200]}


def clip_design(option: str, where: str, effects: str, design: dict, i: int) -> dict:
    """The effects film clip i really gets, after the settings (without the reason)."""
    d = clean_design(design.get(str(i)))
    d.pop("why")
    if effects == "off":
        d = {**PLAIN, "look": d["look"]}
    if option != "auto":        # one fixed look, or none
        d["look"] = option if where == "all" and option in LOOKS else "off"
    return d


def motion_filter(motion: str, w: int, h: int, length: float) -> str:
    """Filter chain (starts with ',') for a camera move, or ''."""
    if motion in ("push_in", "pull_out"):
        n = max(2, round(length * FPS))
        z = f"1+0.10*on/{n}" if motion == "push_in" else f"1.10-0.10*min(on/{n},1)"
        bw, bh = round(w * 0.75) * 2, round(h * 0.75) * 2       # enlarged first, so the slow move is smooth
        return (f",scale={bw}:{bh}:flags=bilinear,zoompan=z='{z}':x='(iw-iw/zoom)/2':y='(ih-ih/zoom)/2':"
                f"d=1:s={w}x{h}:fps={FPS}")
    if motion == "shake":
        ow, oh, a = w + w // 40 * 2, h + h // 40 * 2, min(w, h) / 50
        return (f",scale={ow}:{oh},crop={w}:{h}:x='(iw-ow)/2+{a:.1f}*exp(-3*t)*sin(t*61)'"
                f":y='(ih-oh)/2+{a:.1f}*exp(-3*t)*sin(t*47+1)'")
    if motion in ("pan_left", "pan_right", "tilt_up"):
        ow, oh = round(w * 0.55) * 2, round(h * 0.55) * 2
        progress = f"clip(t/{max(length, 0.1):.3f},0,1)"
        x, y = "(iw-ow)/2", "(ih-oh)/2"
        if motion == "tilt_up":
            y = f"(ih-oh)*(1-{progress})"
        else:
            x = f"(iw-ow)*({progress})" if motion == "pan_right" else f"(iw-ow)*(1-{progress})"
        return f",scale={ow}:{oh},crop={w}:{h}:x='{x}':y='{y}'"
    return ""


def enter_filter(enter: str) -> str:
    """Filter chain (starts with ',') for how a clip or card begins. A rewind is made by the render step."""
    return {"fade": ",fade=t=in:d=0.5",
            "flash": ",fade=t=in:d=0.28:color=white",
            "glitch": ",format=gbrp,rgbashift=rh=22:bh=-22:gv=6:enable='lt(t,0.45)*lt(mod(t,0.15),0.09)',format=yuv420p",
            "blue_fade": ",fade=t=in:d=0.45:color=0x162b49",
            }.get(enter, "")


def line_look(option: str, visual: dict) -> str:
    """The look of an extra line's picture."""
    look = visual.get("look") or "off" if option == "auto" else option
    return look if look in LOOKS else "off"


def look_args(look: str) -> list[str]:
    return overlay_args(_make("scratches")) if look == "old" else []


def grain(src: str, dst: str, idx: int, w: int, h: int, strength: int) -> str:
    """Moving film grain. Drawn at a lower resolution and enlarged: noise as fine as one pixel is smoothed
    away by the video encoder, clumps of about two pixels at 1080p survive like real film grain."""
    k = max(1.0, min(w, h) / 480)
    gw, gh = round(w / k / 2) * 2, round(h / k / 2) * 2
    return (f"color=c=0x808080:s={gw}x{gh}:r={FPS},format=yuv420p,noise=c0s={strength}:c0f=t,"
            f"scale={w}:{h}:flags=bicubic,format=yuv420p[gr{idx}];{src}format=yuv420p[gb{idx}];"
            f"[gb{idx}][gr{idx}]blend=c0_mode=grainmerge:shortest=1{dst}")


def look_graph(look: str, src: str, dst: str, idx: int, w: int, h: int) -> str:
    """Filter graph src -> dst for a film look; idx is the input made by look_args()."""
    if look == "cinema":        # fine grain, warm highlights, cool shadows
        return (f"{src}eq=contrast=1.06:saturation=0.92,colorbalance=rs=-0.03:bs=0.05:rh=0.05:bh=-0.05,"
                f"vignette=PI/6[lk{idx}];" + grain(f"[lk{idx}]", dst, idx, w, h, 9))
    if look == "old":           # faded sepia, flicker, unsteady picture, heavy grain, scratches
        ow, oh, a = w + w // 100 * 2, h + h // 100 * 2, max(1.0, min(w, h) / 360)
        g = (f"{src}scale={ow}:{oh},crop={w}:{h}:x='(iw-ow)/2+{a:.1f}*sin(t*7.3)':y='(ih-oh)/2+{a:.1f}*sin(t*11.7)',"
             "eq=saturation=0.18:contrast=1.12:eval=frame:brightness='0.02*sin(t*41)+0.015*sin(t*67)',"
             f"colorbalance=rm=0.10:gm=0.03:bm=-0.10:rh=0.06:bh=-0.10,vignette=PI/5[lk{idx}];")
        g += grain(f"[lk{idx}]", f"[lg{idx}]", idx, w, h, 18) + ";"
        return g + overlay_graph(f"[lg{idx}]", dst, idx, Path("x.mp4"), 0.7, w, h)
    if look == "noir":
        return (f"{src}eq=saturation=0:contrast=1.28:brightness=0.02,vignette=PI/5[lk{idx}];"
                + grain(f"[lk{idx}]", dst, idx, w, h, 9))
    if look == "cold":
        return f"{src}eq=saturation=0.7:contrast=1.04,colorbalance=rs=-0.06:bs=0.08:rm=-0.06:bm=0.08:rh=-0.03:bh=0.05,vignette=PI/6{dst}"
    if look == "warm":
        return f"{src}eq=saturation=1.08:brightness=0.015,colorbalance=rm=0.07:gm=0.02:bm=-0.08:rh=0.05:bh=-0.07{dst}"
    if look == "dream":
        r = max(4, round(min(w, h) / 60))
        return (f"{src}eq=saturation=0.9,format=gbrp,split[da{idx}][db{idx}];[db{idx}]gblur=sigma={r}[dc{idx}];"
                f"[da{idx}][dc{idx}]blend=all_mode=screen:all_opacity=0.45,format=yuv420p{dst}")
    grades = {
        "teal_orange": "eq=contrast=1.08:saturation=1.05,colorbalance=rs=-0.12:gs=0.06:bs=0.08:rh=0.10:gh=0.03:bh=-0.10",
        "bleach": "eq=contrast=1.24:saturation=0.46:brightness=0.025",
        "pastel": "eq=contrast=0.90:saturation=0.76:brightness=0.035,colorbalance=rh=0.04:bh=0.03",
    }
    if look in grades:
        return f"{src}{grades[look]}{dst}"
    return f"{src}null{dst}"
