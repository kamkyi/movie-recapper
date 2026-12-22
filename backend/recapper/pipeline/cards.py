"""Animated explaining cards (who is who, timeline, place, text), drawn with libass on a moving gradient.

libass shapes Burmese correctly, and everything here is our own artwork: no downloads."""
import re
from pathlib import Path

from recapper.pipeline.captions import _ass_time

# kind -> (dark background, second background, accent), RGB
COLORS = {
    "who": ("0B1B33", "1B4470", "5BB8FF"),
    "why": ("2B1608", "6B3A12", "FFB45B"),
    "skipped": ("06231F", "14594E", "5BE0C2"),
    "meaning": ("220E2E", "5A2358", "E58BFF"),
}
_MARK = re.compile(r"[\u102B-\u103E\u105E-\u1064\u1071-\u1074\u1082-\u108D\uAA7B\u200B-\u200D]")
# A Burmese syllable starts at a letter that is not stacked (after U+1039) and not a final (before U+103A / U+1039).
_BREAK = re.compile(r"(?<!\u1039)(?=[\u1000-\u102A\u103F](?![\u1037]?[\u103A\u1039]))")


def _bgr(rgb: str) -> str:
    return f"&H{rgb[4:6]}{rgb[2:4]}{rgb[0:2]}&"


def _safe(text: str) -> str:
    return text.replace("\\", "").replace("{", "(").replace("}", ")").replace("\n", " ")


def width(text: str) -> float:
    """Rough width in font sizes (libass counts a font's full height as its size)."""
    w = 0.0
    for c in text:
        if _MARK.match(c):
            w += 0.22 if c in "\u102B\u102C\u1031\u1038\u103B\u103C" else 0.0
        elif "\u1000" <= c <= "\u109F":
            w += 0.55
        else:
            w += 0.25 if c in " .,:;!il'|" else 0.95 if ord(c) > 0x2E80 else 0.5
    return w


def wrap(text: str, max_width: float) -> list[str]:
    """Break at spaces, and inside a long Burmese run only between syllables."""
    lines, cur = [], ""
    for k, word in enumerate(text.split()):
        for j, piece in enumerate(p for p in (_BREAK.split(word) if width(word) > max_width * 0.6 else [word]) if p):
            glue = " " if j == 0 and cur else ""
            if cur and width(cur + glue + piece) > max_width:
                lines.append(cur)
                cur = piece
            else:
                cur += glue + piece
    return lines + [cur] if cur else lines


def fit(text: str, box_w: float, size: float, max_lines: int) -> tuple[list[str], int]:
    """Lines and a font size (at most `size`) that fit the box width in max_lines."""
    s = size
    while s > size * 0.45:
        lines = wrap(text, box_w / s)
        if len(lines) <= max_lines:
            return lines, round(s)
        s *= 0.93
    return wrap(text, box_w / s), round(s)


def _box(w: int, h: int, r: int) -> str:
    k = round(r * 0.45)
    return (f"m {r} 0 l {w - r} 0 b {w - k} 0 {w} {k} {w} {r} l {w} {h - r} b {w} {h - k} {w - k} {h} {w - r} {h} "
            f"l {r} {h} b {k} {h} 0 {h - k} 0 {h - r} l 0 {r} b 0 {k} {k} 0 {r} 0")


def _circle(d: int) -> str:
    r, k = d // 2, round(d * 0.224)
    return (f"m {r} 0 b {r + r - k} 0 {d} {k} {d} {r} b {d} {d - k} {d - k} {d} {r} {d} "
            f"b {k} {d} 0 {d - k} 0 {r} b 0 {k} {k} 0 {r} 0")


class _Sheet:
    def __init__(self, w: int, h: int, length: float, font: str):
        self.w, self.h, self.length, self.font, self.events = w, h, length, font, []

    def add(self, layer: int, at: float, tags: str, body: str) -> None:
        at = min(at, max(0.0, self.length - 0.5))
        self.events.append(f"Dialogue: {layer},{_ass_time(at)},{_ass_time(self.length + 1)},T,,0,0,0,,{{{tags}}}{body}")

    def shape(self, at: float, x: float, y: float, path: str, color: str, alpha: str = "00", slide: int = 0) -> None:
        self.add(0, at, f"\\an7\\move({x - slide:.0f},{y:.0f},{x:.0f},{y:.0f},0,350)\\fad(250,0)\\1c{_bgr(color)}"
                        f"\\1a&H{alpha}&\\bord0\\shad0\\p1", path + "{\\p0}")

    def text(self, at: float, x: float, y: float, lines: list[str], size: int, color: str = "FFFFFF",
             align: int = 7, bold: int = 1, slide: int = 0, rise: int = 0) -> None:
        self.add(1, at, f"\\an{align}\\move({x - slide:.0f},{y + rise:.0f},{x:.0f},{y:.0f},0,350)\\fad(300,0)"
                        f"\\fs{size}\\b{bold}\\1c{_bgr(color)}\\bord{max(1, size // 24)}\\3c&H000000&\\3a&H70&\\shad0",
                 "\\N".join(_safe(x) for x in lines))

    def corners(self, color: str) -> None:
        """Thin viewfinder corners: a quiet frame around the picture."""
        u = min(self.w, self.h)
        m, ln, t = round(u * 0.045), round(u * 0.07), max(2, round(u * 0.004))
        for x, y, sx, sy in ((m, m, 1, 1), (self.w - m, m, -1, 1), (m, self.h - m, 1, -1), (self.w - m, self.h - m, -1, -1)):
            path = (f"m 0 0 l {sx * ln} 0 l {sx * ln} {sy * t} l {sx * t} {sy * t} l {sx * t} {sy * ln} l 0 {sy * ln}")
            self.add(0, 0.15, f"\\an7\\pos({x},{y})\\fad(400,0)\\1c{_bgr(color)}\\1a&H50&\\bord0\\shad0\\p1", path + "{\\p0}")

    def lower_third(self, title: str, note: str, accent: str) -> None:
        """Name plate in the lower part of the picture, above the captions."""
        u, mx = min(self.w, self.h), round(self.w * 0.07)
        inner = self.w - 2 * mx
        l1, s1 = fit(title, inner - u * 0.1, u * 0.115, 2)
        l2, s2 = fit(note, inner - u * 0.1, u * 0.075, 2) if note else ([], 0)
        text_h = len(l1) * s1 + len(l2) * s2
        bw = min(inner, round(max([width(x) * s1 for x in l1] + [width(x) * s2 for x in l2]) * 1.15 + u * 0.1))
        bh = round(text_h + u * 0.05)
        y, slide = round(self.h * 0.80) - bh, round(self.w * 0.12)
        self.shape(0.25, mx, y, _box(bw, bh, round(u * 0.012)), "000000", "58", slide=slide)
        self.shape(0.15, mx, y, _box(round(u * 0.012), bh, 2), accent, slide=slide)
        self.text(0.45, mx + u * 0.045, y + u * 0.025, l1, s1, slide=slide // 2)
        if l2:
            self.text(0.65, mx + u * 0.045, y + u * 0.025 + len(l1) * s1, l2, s2, accent, bold=0, slide=slide // 2)

    def write(self, path: Path) -> None:
        head = ["[Script Info]", "ScriptType: v4.00+", f"PlayResX: {self.w}", f"PlayResY: {self.h}", "WrapStyle: 2", "",
                "[V4+ Styles]",
                "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
                "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
                "Alignment, MarginL, MarginR, MarginV, Encoding",
                f"Style: T,{self.font},40,&H00FFFFFF,&H00FFFFFF,&H00000000,&H00000000,1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1",
                "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
        path.write_text("\n".join(head + self.events) + "\n", encoding="utf-8")


def write_card(path: Path, visual: dict, kind: str, w: int, h: int, length: float, font: str) -> None:
    """The animated text and shapes of one card. The lowest fifth stays free for captions."""
    s = _Sheet(w, h, length, font)
    accent = COLORS.get(kind, COLORS["why"])[2]
    u = min(w, h)
    mx = round(w * 0.08)
    inner = w - 2 * mx
    top, bottom = round(h * 0.09), round(h * 0.80)
    items = visual.get("items") or []
    title = visual.get("title", "")

    s.corners(accent)
    if visual["type"] in ("stock", "freeze"):       # a name plate on top of the picture
        name = items[0]["label"] if visual["type"] == "freeze" and items else title
        note = (items[0]["note"] or title) if visual["type"] == "freeze" and items else ""
        if name:
            s.lower_third(name, note if note != name else "", accent)
        return s.write(path)

    if visual["type"] in ("text", "place") or not items:
        body = title or (items[0]["label"] if items else "")
        note = items[0]["note"] if items else ""
        lines, size = fit(body, inner, u * 0.13, 4) if body else ([], round(u * 0.1))
        nlines, nsize = fit(note, inner, u * 0.09, 3) if note else ([], 0)
        th, nh = len(lines) * size, len(nlines) * nsize
        y = top + max(0, (bottom - top - th - nh - u * 0.1) / 2)
        if visual["type"] == "place":       # a map pin above the name
            d = round(u * 0.13)
            s.shape(0.0, w / 2 - d / 2, y - d * 1.1, _circle(d), accent)
            s.shape(0.0, w / 2 - d * 0.36, y - d * 0.42, f"m 0 0 l {round(d * .72)} 0 l {round(d * .36)} {round(d * .75)}", accent)
            s.shape(0.1, w / 2 - d * 0.19, y - d * 0.79, _circle(round(d * 0.38)), "FFFFFF")
            y += d * 0.5
        s.text(0.2, w / 2, y, lines, size, align=8, rise=round(u * 0.04))
        bar = round(inner * 0.3)
        s.shape(0.5, w / 2 - bar / 2, y + th + u * 0.035, _box(bar, max(4, round(u * 0.01)), 2), accent, slide=round(w * 0.1))
        if nlines:
            s.text(0.8, w / 2, y + th + u * 0.08, nlines, nsize, "E8E8E8", align=8, bold=0)
        return s.write(path)

    y = top
    if title:
        lines, size = fit(title, inner, u * 0.115, 2)
        s.text(0.1, w / 2, y, lines, size, accent, align=8)
        y += len(lines) * size + u * 0.05
    n = len(items)
    step = min(1.6, max(0.25, length * 0.6 / n))         # cards arrive while the line is spoken
    wide = w > h * 1.2 and visual["type"] == "people" and n > 1       # landscape: two columns
    cols = 2 if wide else 1
    rows = (n + cols - 1) // cols
    gap = u * 0.03
    cw = (inner - gap * (cols - 1)) / cols
    ch = min((bottom - y - gap * (rows - 1)) / rows, u * 0.32)
    y += max(0, (bottom - y - rows * ch - gap * (rows - 1)) / 2)
    for i, it in enumerate(items):
        at = 0.4 + i * step
        x0, y0 = mx + (i % cols) * (cw + gap), y + (i // cols) * (ch + gap)
        d = round(min(ch * 0.55, u * 0.14))
        slide = round(w * 0.12)
        tx = x0 + d + u * 0.07
        if visual["type"] == "people":
            s.shape(at, x0, y0, _box(round(cw), round(ch), round(u * 0.03)), "000000", "78", slide)
            s.shape(at, x0 + u * 0.035, y0 + (ch - d) / 2, _circle(d), accent, slide=slide)        # head and shoulders
            hd = round(d * 0.34)
            s.shape(at, x0 + u * 0.035 + (d - hd) / 2, y0 + (ch - d) / 2 + d * 0.17, _circle(hd), "FFFFFF", slide=slide)
            sw, sh = round(d * 0.56), round(d * 0.28)
            s.shape(at, x0 + u * 0.035 + (d - sw) / 2, y0 + (ch - d) / 2 + d * 0.56,
                    f"m 0 {sh} b 0 0 {sw} 0 {sw} {sh}", "FFFFFF", slide=slide)
        else:                       # timeline: a dot per event, joined by a line
            d = round(u * 0.045)
            tx = x0 + d + u * 0.05
            if i < n - 1:
                s.shape(at + step * 0.5, x0 + d / 2 - 2, y0 + ch / 2 + d / 2, _box(4, round(ch + gap - d), 1), accent, "60")
            s.shape(at, x0, y0 + (ch - d) / 2, _circle(d), accent)
        tw = x0 + cw - tx - u * 0.03
        l1, s1 = fit(it["label"], tw, min(u * 0.105, ch * 0.4), 1)
        l2, s2 = fit(it["note"], tw, min(u * 0.082, ch * 0.28), 2) if it["note"] else ([], 0)
        ty = y0 + (ch - len(l1) * s1 - len(l2) * s2) / 2
        s.text(at + 0.1, tx, ty, l1, s1, accent if visual["type"] == "timeline" else "FFFFFF", slide=slide)
        if l2:
            s.text(at + 0.2, tx, ty + len(l1) * s1, l2, s2, "DDDDDD", bold=0, slide=slide)
    s.write(path)


def write_title(path: Path, title: str, w: int, h: int, start: float, length: float, font: str, seconds: float = 3.0) -> None:
    """A few words that pop up on a film clip, in the upper part of the picture, and fade out."""
    s = _Sheet(w, h, length, font)
    u = min(w, h)
    lines, size = fit(title, w * 0.84, u * 0.12, 2)
    end = min(length, start + seconds)
    y = round(h * 0.17)
    pop = "\\fscx70\\fscy70\\t(0,180,\\fscx106\\fscy106)\\t(180,300,\\fscx100\\fscy100)"
    s.events.append(f"Dialogue: 1,{_ass_time(start)},{_ass_time(end)},T,,0,0,0,,{{\\an8\\pos({w // 2},{y})\\fad(150,350)"
                    f"\\fs{size}\\b1\\bord{max(2, size // 14)}\\3c&H000000&\\3a&H40&\\shad0{pop}}}"
                    + "\\N".join(_safe(x) for x in lines))
    s.write(path)


def background(kind: str, w: int, h: int, length: float) -> str:
    """An ffmpeg lavfi source: a slowly turning gradient in the kind's colours."""
    a, b, _ = COLORS.get(kind, COLORS["why"])
    return f"gradients=s={w}x{h}:r=25:d={length:.3f}:c0=0x{a}:c1=0x{b}:nb_colors=2:speed=0.012:x0=0:y0=0:x1={w}:y1={h}"
