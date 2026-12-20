"""Logo and copyright text on top of the reframed video.

Both are added inside the reframe encode (no extra pass):
- logo: a PNG overlaid in a corner, scaled to a share of the frame width, with opacity.
- copyright text: an ASS subtitle drawn by libass (so Burmese shapes correctly), optionally
  drifting slowly around the frame so it is hard to crop out.
"""
import re
from pathlib import Path

from recapper.core.config import get_settings
from recapper.pipeline.captions import _ass_time, myanmar_font

LOGO_POSITIONS = ("top-right", "top-left", "bottom-right", "bottom-left", "top", "bottom")
LOGO_SHAPES = ("original", "circle", "rounded", "star", "hexagon", "heart")
LOGO_FILES = ("logo.gif", "logo.png")      # an animated GIF wins over a still PNG
TEXT_POSITIONS = ("bottom", "top", "top-right", "top-left", "bottom-right", "bottom-left", "center")
_MYANMAR = re.compile(r"[\u1000-\u109F\uAA60-\uAA7F]")


def global_brand_dir() -> Path:
    return get_settings().data_dir / "brand"


def global_logo() -> Path | None:
    return find_logo(global_brand_dir())


def find_logo(folder: Path) -> Path | None:
    for name in LOGO_FILES:
        if (folder / name).is_file():
            return folder / name
    return None


def logo_file(project_dir: Path) -> Path | None:
    """The project's own logo, else the saved default (whether or not it is switched on)."""
    return find_logo(project_dir / "brand") or global_logo()


def logo_path(project_dir: Path, o: dict) -> Path | None:
    """The logo to draw: only if the logo is switched on."""
    return logo_file(project_dir) if o.get("logo") else None


def is_animated(path: Path | None) -> bool:
    return bool(path) and path.suffix.lower() == ".gif"


# ---------------------------------------------------------------- logo shapes

def _shape_points(shape: str, c: float, r: float):
    """Polygon points for star / hexagon / heart, centred at (c, c) with radius r."""
    import numpy as np
    if shape == "star":
        pts = []
        for k in range(10):
            a = -np.pi / 2 + k * np.pi / 5
            rr = r if k % 2 == 0 else r * 0.48
            pts.append((c + rr * np.cos(a), c + rr * np.sin(a)))
        return np.array(pts)
    if shape == "hexagon":
        return np.array([(c + r * np.cos(np.pi / 6 + k * np.pi / 3), c + r * np.sin(np.pi / 6 + k * np.pi / 3))
                         for k in range(6)])
    # heart: the classic parametric curve, scaled to fit
    t = np.linspace(0, 2 * np.pi, 200)
    x = 16 * np.sin(t) ** 3
    y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
    scale = r / 17.0
    return np.stack([c + x * scale, c + (y + 1.5) * scale], axis=1)


def shape_assets(shape: str, size: int, border: float, color: str, folder: Path) -> tuple[Path, Path | None]:
    """A grey mask (white = logo shows) and an optional coloured border ring, both size x size PNGs.
    Drawn 4x larger and scaled down, so the edges are smooth."""
    import cv2
    import numpy as np
    folder.mkdir(parents=True, exist_ok=True)
    c6 = (color or "#FFFFFF").lstrip("#")
    c6 = c6 if re.fullmatch(r"[0-9a-fA-F]{6}", c6) else "FFFFFF"
    bw = max(0.0, min(0.2, float(border)))
    key = f"{shape}_{size}_{round(bw * 1000)}_{c6.lower()}"
    mask_p, ring_p = folder / f".mask_{key}.png", folder / f".ring_{key}.png"
    if mask_p.is_file() and (bw == 0 or ring_p.is_file()):
        return mask_p, (ring_p if bw > 0 else None)
    S = size * 4
    thick = max(1, round(S * bw)) if bw > 0 else 0
    c = S / 2
    r = S / 2 - thick / 2 - 2
    mask = np.zeros((S, S), np.uint8)
    ring = np.zeros((S, S), np.uint8)
    if shape == "circle":
        cv2.circle(mask, (round(c), round(c)), round(r), 255, -1, cv2.LINE_AA)
        if thick:
            cv2.circle(ring, (round(c), round(c)), round(r), 255, thick, cv2.LINE_AA)
    elif shape == "rounded":
        rad = round(S * 0.2)
        x0 = y0 = round(thick / 2 + 2)
        x1 = y1 = S - x0
        cv2.rectangle(mask, (x0 + rad, y0), (x1 - rad, y1), 255, -1)
        cv2.rectangle(mask, (x0, y0 + rad), (x1, y1 - rad), 255, -1)
        for cx, cy in ((x0 + rad, y0 + rad), (x1 - rad, y0 + rad), (x0 + rad, y1 - rad), (x1 - rad, y1 - rad)):
            cv2.circle(mask, (cx, cy), rad, 255, -1, cv2.LINE_AA)
        if thick:
            edge = cv2.morphologyEx(mask, cv2.MORPH_GRADIENT, np.ones((thick, thick), np.uint8))
            ring = edge
    else:
        pts = np.round(_shape_points(shape, c, r) * 16).astype(np.int32)     # 4 fractional bits
        cv2.fillPoly(mask, [pts], 255, cv2.LINE_AA, shift=4)
        if thick:
            cv2.polylines(ring, [pts], True, 255, thick, cv2.LINE_AA, shift=4)
    mask = cv2.resize(mask, (size, size), interpolation=cv2.INTER_AREA)
    cv2.imwrite(str(mask_p), mask)
    if thick:
        ring = cv2.resize(ring, (size, size), interpolation=cv2.INTER_AREA)
        b, g, rr = int(c6[4:6], 16), int(c6[2:4], 16), int(c6[0:2], 16)
        rgba = np.dstack([np.full_like(ring, b), np.full_like(ring, g), np.full_like(ring, rr), ring])
        cv2.imwrite(str(ring_p), rgba)
        return mask_p, ring_p
    return mask_p, None


class LogoSpec:
    """The extra ffmpeg inputs for a logo, and the filter that turns them into [lg]."""

    def __init__(self, logo: Path, o: dict, out_w: int, folder: Path):
        self.logo, self.animated = logo, is_animated(logo)
        self.size = max(16, round(out_w * float(o.get("logo_size", 0.18))) // 2 * 2)
        self.shape = o.get("logo_shape", "original")
        if self.shape not in LOGO_SHAPES:
            self.shape = "original"
        self.mask = self.ring = None
        if self.shape != "original":
            self.mask, self.ring = shape_assets(self.shape, self.size, float(o.get("logo_border", 0.0)),
                                                o.get("logo_border_color", "#FFFFFF"), folder)

    def args(self) -> list[str]:
        a = (["-ignore_loop", "0"] if self.animated else []) + ["-i", str(self.logo)]
        if self.mask:
            a += ["-i", str(self.mask)]
        if self.ring:
            a += ["-i", str(self.ring)]
        return a

    @property
    def count(self) -> int:
        return 1 + bool(self.mask) + bool(self.ring)

    def filter(self, first: int, opacity: float) -> str:
        """[first:v] (+ mask, ring) -> [lg]."""
        S = self.size
        if self.shape == "original":
            return f"[{first}:v]format=rgba,scale={S}:-1,colorchannelmixer=aa={opacity:.2f}[lg]"
        # A GIF needs the (single-frame) mask and ring repeated for every GIF frame; a still logo doesn't.
        rep = ",loop=loop=-1:size=1" if self.animated else ""
        g = (f"[{first}:v]scale={S}:{S}:force_original_aspect_ratio=increase,crop={S}:{S},format=rgba[lg0];"
             f"[{first + 1}:v]format=gray{rep}[lm];[lg0][lm]alphamerge=shortest=1[lg1]")
        cur = "[lg1]"
        if self.ring:
            g += f";[{first + 2}:v]format=rgba{rep}[lr];{cur}[lr]overlay=0:0:shortest=1:format=auto[lg2]"
            cur = "[lg2]"
        return g + f";{cur}colorchannelmixer=aa={opacity:.2f}[lg]"


def _hex_to_ass(color: str, opacity: float) -> str:
    c = (color or "#FFFFFF").lstrip("#")
    if not re.fullmatch(r"[0-9a-fA-F]{6}", c):
        c = "FFFFFF"
    r, g, b = c[0:2], c[2:4], c[4:6]
    alpha = max(0, min(255, round((1 - float(opacity)) * 255)))
    return f"&H{alpha:02X}{b}{g}{r}".upper()


def _text_xy(pos: str, w: int, h: int) -> tuple[int, int, int]:
    """(alignment, x, y) for an ASS \\pos."""
    mx, my = round(w * 0.04), round(h * 0.035)
    return {
        "top": (8, w // 2, my), "bottom": (2, w // 2, h - my), "center": (5, w // 2, h // 2),
        "top-left": (7, mx, my), "top-right": (9, w - mx, my),
        "bottom-left": (1, mx, h - my), "bottom-right": (3, w - mx, h - my),
    }.get(pos, (2, w // 2, h - my))


def write_watermark_ass(path: Path, o: dict, w: int, h: int, duration: float) -> None:
    text = str(o.get("watermark_text") or "").strip()
    text = text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")
    size = max(10, round(h * float(o.get("watermark_size", 0.025))))
    font = myanmar_font(o.get("caption_font") or "auto") if _MYANMAR.search(text) else "Helvetica"
    colour = _hex_to_ass(o.get("watermark_color", "#FFFFFF"), float(o.get("watermark_opacity", 0.6)))
    outline_alpha = _hex_to_ass("#000000", float(o.get("watermark_opacity", 0.6)) * 0.6)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: WM,{font},{size},{colour},{colour},{outline_alpha},&HFF000000,1,0,0,0,100,100,0,0,1,"
        f"{max(1, size // 16)},0,2,0,0,0,1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    end = max(duration, 0.5) + 1.0
    if o.get("watermark_drift"):
        # Wander between the four quarters of the frame, 10 s per leg.
        pts = [(0.28, 0.2), (0.72, 0.35), (0.7, 0.78), (0.3, 0.62)]
        leg, t, k = 10.0, 0.0, 0
        while t < end:
            (x1, y1), (x2, y2) = pts[k % 4], pts[(k + 1) % 4]
            a, b = t, min(t + leg, end)
            lines.append(f"Dialogue: 0,{_ass_time(a)},{_ass_time(b)},WM,,0,0,0,,"
                         f"{{\\an5\\move({round(x1 * w)},{round(y1 * h)},{round(x2 * w)},{round(y2 * h)})}}{text}")
            t, k = b, k + 1
    else:
        an, x, y = _text_xy(o.get("watermark_pos", "bottom"), w, h)
        lines.append(f"Dialogue: 0,{_ass_time(0)},{_ass_time(end)},WM,,0,0,0,,{{\\an{an}\\pos({x},{y})}}{text}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def needs_libass(o: dict) -> bool:
    return bool(str(o.get("watermark_text") or "").strip())


def add_brand(graph: str, out_w: int, out_h: int, o: dict, logo_input: int | None,
              ass: Path | None, spec: "LogoSpec | None" = None) -> str:
    """Append logo and text to a filter graph that ends in [v]; the result ends in [v] again.
    logo_input is the index of the logo's first ffmpeg input; spec describes shape, border, GIF."""
    if logo_input is None and ass is None:
        return graph
    assert graph.endswith("[v]"), graph
    g, cur = graph[:-3] + "[pre]", "[pre]"
    if logo_input is not None:
        m = round(out_w * float(o.get("logo_margin", 0.03)))
        op = max(0.0, min(1.0, float(o.get("logo_opacity", 0.9))))
        pos = o.get("logo_pos", "top-right")
        x = {"top-left": f"{m}", "bottom-left": f"{m}", "top": "(W-w)/2", "bottom": "(W-w)/2"}.get(pos, f"W-w-{m}")
        y = f"H-h-{m}" if pos.startswith("bottom") else f"{m}"
        if spec is None:   # plain still logo
            lw = max(16, round(out_w * float(o.get("logo_size", 0.18))) // 2 * 2)
            g += f";[{logo_input}:v]format=rgba,scale={lw}:-1,colorchannelmixer=aa={op:.2f}[lg]"
            shortest = ""
        else:
            g += ";" + spec.filter(logo_input, op)
            # An animated logo loops forever: end with the video. (A still logo is held, so no shortest.)
            shortest = ":shortest=1" if spec.animated else ""
        g += f";{cur}[lg]overlay={x}:{y}:format=auto{shortest}[lo]"
        cur = "[lo]"
    if ass is not None:
        g += f";{cur}subtitles='{ass}'[wm]"
        cur = "[wm]"
    return g + f";{cur}format=yuv420p[v]"
