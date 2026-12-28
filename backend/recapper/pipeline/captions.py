"""Burmese narration captions: timed chunks from edge-tts sentence marks -> an ASS file for libass."""
import re
import subprocess
from functools import lru_cache
from pathlib import Path

PREFERRED_FONTS = ["Pyidaungsu", "Noto Sans Myanmar", "Padauk", "Myanmar Sangam MN", "Myanmar MN"]


@lru_cache
def myanmar_font(choice: str = "auto") -> str:
    if choice and choice != "auto":
        return choice
    try:
        out = subprocess.run(["fc-list", ":lang=my", "family"], capture_output=True, text=True).stdout
    except OSError:
        out = ""
    families = {f.strip() for line in out.splitlines() for f in line.split(",")}
    for name in PREFERRED_FONTS:
        if name in families:
            return name
    return "Noto Sans Myanmar"


def chunk_text(text: str, max_chars: int) -> list[str]:
    """Split at Burmese sentence marks, then pack words (space-separated) into chunks <= max_chars."""
    pieces = [p.strip() for p in re.split(r"(?<=[။၊.!?])\s*", text) if p.strip()]
    chunks: list[str] = []
    for piece in pieces:
        cur = ""
        for word in piece.split():
            if cur and len(cur) + 1 + len(word) > max_chars:
                chunks.append(cur)
                cur = word
            else:
                cur = f"{cur} {word}".strip()
        if cur:
            chunks.append(cur)
    return chunks


def caption_events(text: str, marks: list[dict], duration: float, max_chars: int = 34) -> list[tuple[float, float, str]]:
    """(start, end, text) in seconds from the start of the narration."""
    spans = [m for m in marks if str(m.get("text", "")).strip()] or [{"start": 0.0, "end": duration, "text": text}]
    events = []
    for m in spans:
        chunks = chunk_text(m["text"], max_chars)
        start = min(duration, max(0.0, float(m.get("start", 0.0))))
        end = min(duration, max(start, float(m.get("end", duration))))
        if end <= start or not chunks:
            continue
        total = sum(len(c) for c in chunks) or 1
        t = start
        span = end - start
        for c in chunks:
            d = span * len(c) / total
            events.append((t, t + d, c))
            t += d
    return events


def _ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(path: Path, events: list[tuple[float, float, str]], offset: float, w: int, h: int, font: str,
              *, size_percent: float = 4.0, color: str = "#FFFFFF", outline_color: str = "#000000",
              stroke: int = 3, shadow: int = 2, position: str = "bottom") -> None:
    size = round(h * max(2.0, min(8.0, size_percent)) / 100)
    margin_v = round(h * (0.12 if position == "top" else 0.08 if position == "bottom" else 0))
    alignment = {"top": 8, "center": 5, "bottom": 2}.get(position, 2)
    primary, outline = _ass_color(color), _ass_color(outline_color)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{size},{primary},{primary},{outline},&H80000000,1,0,0,0,100,100,0,0,1,"
        f"{max(0, min(12, stroke))},{max(0, min(8, shadow))},{alignment},{round(w * 0.07)},{round(w * 0.07)},{margin_v},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for a, b, text in events:
        safe = text.replace("\\", "").replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(a + offset)},{_ass_time(b + offset)},Cap,,0,0,0,,{safe}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _ass_color(value: str) -> str:
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", value.strip())
    if not match:
        raise ValueError(f"Expected a six-digit hex color, got {value!r}")
    red, green, blue = match.group(1)[0:2], match.group(1)[2:4], match.group(1)[4:6]
    return f"&H00{blue}{green}{red}&"


def write_overlay_ass(path: Path, overlay: dict, offset: float, w: int, h: int, font: str) -> None:
    """Write one short, high-contrast mobile overlay in a safe area of the frame."""
    text = " ".join(str(overlay.get("text", "")).split())[:48]
    if not text:
        raise ValueError("Overlay text cannot be empty")
    max_chars = max(14, round(w / 34))
    words, lines, current = text.split(), [], ""
    for word in words:
        nxt = f"{current} {word}".strip()
        if current and len(nxt) > max_chars:
            lines.append(current)
            current = word
        else:
            current = nxt
    if current:
        lines.append(current)
    if len(lines) > 2:
        lines = [" ".join(lines[:-1]), lines[-1]]
    text = r"\N".join(lines)
    position = str(overlay.get("position", "top"))
    alignment, y = {"top": (8, round(h * 0.12)), "center": (5, round(h * 0.47)),
                    "bottom": (2, round(h * 0.72))}.get(position, (8, round(h * 0.12)))
    size = round(min(w * 0.085, h * 0.06))
    animation = str(overlay.get("animation", "fade"))
    tags = r"\an" + str(alignment) + rf"\pos({w // 2},{y})\fs{size}\b1\1c&HFFFFFF&\3c&H000000&"
    tags += rf"\bord{max(3, size // 10)}\shad2"
    if animation == "fade":
        tags += r"\fad(120,160)"
    elif animation == "pop":
        tags += r"\fscx80\fscy80\t(0,180,\fscx100\fscy100)"
    elif animation == "slide":
        tags = tags.replace(rf"\pos({w // 2},{y})", rf"\move({w // 2},{round(y * 0.7)},{w // 2},{y},0,220)")
    start = max(0.0, float(overlay.get("start_time", 0.15)) + offset)
    end = max(start + 0.1, float(overlay.get("end_time", 3.0)) + offset)
    safe = text.replace("{", "(").replace("}", ")")
    lines_out = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 2", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Hook,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,{max(3, size // 10)},2,{alignment},{round(w * 0.07)},{round(w * 0.07)},{round(h * 0.08)},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
        f"Dialogue: 2,{_ass_time(start)},{_ass_time(end)},Hook,,0,0,0,,{{{tags}}}{safe}",
    ]
    path.write_text("\n".join(lines_out) + "\n", encoding="utf-8")
