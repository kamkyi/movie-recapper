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
    spans = [m for m in marks if m.get("text", "").strip()] or [{"start": 0.0, "end": duration, "text": text}]
    events = []
    for m in spans:
        chunks = chunk_text(m["text"], max_chars)
        total = sum(len(c) for c in chunks) or 1
        t = float(m["start"])
        span = max(0.3, float(m["end"]) - t)
        for c in chunks:
            d = span * len(c) / total
            events.append((t, t + d, c))
            t += d
    return events


def _ass_time(t: float) -> str:
    cs = max(0, int(round(t * 100)))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def write_ass(path: Path, events: list[tuple[float, float, str]], offset: float, w: int, h: int, font: str) -> None:
    size = round(h * 0.04) if h >= w else round(h * 0.06)
    margin_v = round(h * 0.10)
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, "
        "Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, "
        "MarginR, MarginV, Encoding",
        f"Style: Cap,{font},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,"
        f"{max(2, size // 14)},1,2,{round(w * 0.06)},{round(w * 0.06)},{margin_v},1",
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for a, b, text in events:
        safe = text.replace("\\", "").replace("{", "(").replace("}", ")")
        lines.append(f"Dialogue: 0,{_ass_time(a + offset)},{_ass_time(b + offset)},Cap,,0,0,0,,{safe}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
