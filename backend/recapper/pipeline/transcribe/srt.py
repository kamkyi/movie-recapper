"""SRT parse / write / shift / merge."""
import re
from dataclasses import asdict, dataclass
from pathlib import Path

_TIME = re.compile(r"(\d+):(\d{2}):(\d{2})[,.](\d{1,3})")


@dataclass
class Cue:
    start: float   # seconds
    end: float
    text: str

    def to_dict(self) -> dict:
        return asdict(self)


def parse_time(s: str) -> float:
    m = _TIME.search(s)
    if not m:
        raise ValueError(f"bad SRT time: {s!r}")
    h, mi, se, ms = m.groups()
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000


def format_time(t: float) -> str:
    ms = max(0, round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def parse(text: str) -> list[Cue]:
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\ufeff", "").strip()):
        lines = block.strip().split("\n")
        idx = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if idx is None:
            continue
        start_s, _, end_s = lines[idx].partition("-->")
        try:
            cues.append(Cue(parse_time(start_s), parse_time(end_s), "\n".join(lines[idx + 1:]).strip()))
        except ValueError:
            continue
    return cues


def dumps(cues: list[Cue]) -> str:
    out = []
    for i, c in enumerate(cues, 1):
        out.append(f"{i}\n{format_time(c.start)} --> {format_time(c.end)}\n{c.text.strip()}\n")
    return "\n".join(out)


def read(path: Path) -> list[Cue]:
    return parse(path.read_text(encoding="utf-8", errors="replace"))


def write(path: Path, cues: list[Cue]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.partial")
    tmp.write_text(dumps(cues), encoding="utf-8")
    tmp.replace(path)


def shift(cues: list[Cue], offset: float) -> list[Cue]:
    return [Cue(c.start + offset, c.end + offset, c.text) for c in cues]


def merge_chunks(chunks: list[tuple[float, list[Cue]]]) -> list[Cue]:
    """Join per-chunk cues (offset, cues) into one timeline, sorted, without overlaps."""
    merged: list[Cue] = []
    for offset, cues in sorted(chunks, key=lambda c: c[0]):
        merged.extend(shift(cues, offset))
    merged.sort(key=lambda c: c.start)
    for a, b in zip(merged, merged[1:]):
        if a.end > b.start:
            a.end = b.start
    return [c for c in merged if c.text and c.end > c.start]
