"""Shared helpers for the story steps: plan file, transcript compaction, time parsing,
segment validation (snap to scene cuts), the algorithm-only planner, and archiving."""
import json
import re
import shutil
import wave
from datetime import datetime
from pathlib import Path

import numpy as np

from recapper.pipeline.transcribe.srt import Cue

PLAN_FILE = "plan.json"
SCENES_FILE = "scenes.json"


# ---------------------------------------------------------------- files

def load_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    tmp = path.with_name(f".{path.name}.partial")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def load_plan(root: Path) -> dict | None:
    return load_json(root / PLAN_FILE)


def scene_cuts(root: Path) -> list[float]:
    """Start times of every scene after the first."""
    scenes = load_json(root / SCENES_FILE, {}) or {}
    return [s["start"] for s in scenes.get("scenes", [])[1:]]


def archive(root: Path, names: list[str], reason: str) -> Path | None:
    """Move outputs aside (never delete): archive/<time>-<reason>/<name>."""
    present = [n for n in names if (root / n).exists() and _not_empty(root / n)]
    if not present:
        return None
    dest = root / "archive" / f"{datetime.now():%Y%m%d-%H%M%S}-{reason}"
    dest.mkdir(parents=True, exist_ok=True)
    for n in present:
        shutil.move(str(root / n), str(dest / n))
    return dest


def _not_empty(p: Path) -> bool:
    return p.is_file() or any(p.iterdir())


# ---------------------------------------------------------------- time

def hms(t: float) -> str:
    t = max(0.0, t)
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:06.3f}"


def parse_ts(v) -> float:
    """'01:02:03.5', '02:03', '1:02:03,500' or a number of seconds."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    if re.fullmatch(r"\d+(\.\d+)?", s):
        return float(s)
    parts = s.split(":")
    if not 2 <= len(parts) <= 3:
        raise ValueError(f"bad time {v!r}")
    secs = 0.0
    for part in parts:
        secs = secs * 60 + float(part)
    return secs


# ---------------------------------------------------------------- transcript for the LLM

def compact_transcript(cues: list[Cue], start: float = 0.0, end: float | None = None) -> str:
    """One line per cue: [hh:mm:ss] text. Compact enough for a whole film."""
    lines = []
    for c in cues:
        if c.end < start or (end is not None and c.start > end):
            continue
        lines.append(f"[{hms(c.start)[:8]}] {' '.join(c.text.split())}")
    return "\n".join(lines)


def silent_gaps(cues: list[Cue], duration: float, min_gap: float = 180.0) -> list[tuple[float, float]]:
    """Stretches of the film with no subtitles at all: likely transcription holes (or long action)."""
    gaps, last = [], 0.0
    for c in sorted(cues, key=lambda c: c.start):
        if c.start - last >= min_gap:
            gaps.append((last, c.start))
        last = max(last, c.end)
    if duration - last >= min_gap:
        gaps.append((last, duration))
    return gaps


_HALLUCINATIONS = ("thank you for watching", "thanks for watching", "subscribe", "subtitles by", "amara.org",
                   "like and subscribe", "ご視聴ありがとうございました", "продолжение следует", "字幕")


def transcript_quality(cues: list[Cue], duration: float, min_hole: float = 60.0) -> dict:
    """How much of the film the subtitles cover, and where they are probably broken.

    holes: stretches of min_hole seconds or more with no lines (missed speech, or just action);
    repeats: the same line 3+ times in a row (a classic whisper loop);
    suspicious: lines whisper invents over music ("Thank you for watching", ...)."""
    cues = sorted(cues, key=lambda c: c.start)
    covered = 0.0
    last_end = 0.0
    for c in cues:
        a, b = max(c.start, last_end), c.end
        if b > a:
            covered += b - a
        last_end = max(last_end, c.end)
    # Speech is never continuous: count a line as covering 4 s around it, for a fairer "coverage".
    marked = set()
    for c in cues:
        for sec in range(int(c.start) - 2, int(c.end) + 3):
            if 0 <= sec < int(duration) + 1:
                marked.add(sec)
    coverage = len(marked) / max(1.0, duration)
    holes = [[round(a, 1), round(b, 1)] for a, b in silent_gaps(cues, duration, min_hole)]
    repeats, run = [], 1
    for prev, cur in zip(cues, cues[1:]):
        same = " ".join(prev.text.lower().split()) == " ".join(cur.text.lower().split())
        run = run + 1 if same else 1
        if run == 3:
            repeats.append({"start": round(prev.start, 1), "text": cur.text.strip()[:80]})
    suspicious = [{"start": round(c.start, 1), "text": c.text.strip()[:80]} for c in cues
                  if any(h in c.text.lower() for h in _HALLUCINATIONS)]
    hole_time = sum(b - a for a, b in holes)
    score = max(0, min(10, round(10 * min(1.0, coverage / 0.6) - len(repeats) - len(suspicious) * 0.5
                                 - 4 * hole_time / max(1.0, duration))))
    return {"lines": len(cues), "duration": round(duration, 1), "coverage": round(min(1.0, coverage), 3),
            "speech_seconds": round(covered, 1), "holes": holes, "repeats": repeats[:50],
            "suspicious": suspicious[:50], "score": score}


SCENE_NOTES_FILE = "scene_notes.json"


def story_extras(root: Path, option) -> str:
    """Extra prompt context that helps where the subtitles are broken: the film's title (and
    permission to use what the model knows about it) and picture notes from look_scenes."""
    parts = []
    title = (option("movie_title", "") or "").strip()
    if title:
        parts.append(f"The film is: {title}.")
        if option("use_film_knowledge", False):
            parts.append("You may use what you reliably know about this film's plot to fill holes where the "
                         "subtitles are missing or garbled. Mark anything taken from that knowledge, not from the "
                         "subtitles, with '(from film knowledge)'. If you are not sure you know this film, say so "
                         "and do not guess.")
    notes = (load_json(root / SCENE_NOTES_FILE, {}) or {}).get("notes") or []
    if notes:
        parts.append("What the pictures show (one key frame per scene, written by a vision model; use it for "
                     "stretches without subtitles):\n"
                     + "\n".join(f"[{hms(n['start'])[:8]}] {n['what']}" for n in notes if n.get("what")))
    return "\n\n".join(parts)


# ---------------------------------------------------------------- segments

def snap(t: float, cuts: list[float], tol: float) -> float | None:
    if not cuts:
        return None
    i = int(np.searchsorted(cuts, t))
    near = [c for c in cuts[max(0, i - 1): i + 1] if abs(c - t) <= tol]
    return min(near, key=lambda c: abs(c - t)) if near else None


def validate_segments(raw: list[dict], duration: float, cuts: list[float], *, tol: float = 1.5,
                      min_len: float = 4.0, max_len: float = 120.0) -> tuple[list[dict], list[str]]:
    """Check LLM (or algorithm) segment times; snap them to scene cuts; fix order and overlaps.

    A start near a cut moves just after it, an end near a cut moves just before it, so a clip
    never opens or closes on a stray frame of the neighbouring shot.
    """
    notes, segs = [], []
    for i, s in enumerate(raw, 1):
        try:
            a, b = parse_ts(s["start"]), parse_ts(s["end"])
        except (KeyError, ValueError) as e:
            notes.append(f"segment {i}: dropped, bad time ({e})")
            continue
        a, b = max(0.0, min(a, duration)), max(0.0, min(b, duration))
        if b < a:
            a, b = b, a
        if (c := snap(a, cuts, tol)) is not None:
            a = min(c + 0.04, duration)
        if (c := snap(b, cuts, tol)) is not None and c - 0.04 > a:
            b = c - 0.04
        if b - a > max_len:
            notes.append(f"segment {i}: cut to {max_len:.0f}s")
            b = a + max_len
        segs.append({**s, "start": round(a, 3), "end": round(b, 3)})
    segs.sort(key=lambda s: s["start"])
    for prev, nxt in zip(segs, segs[1:]):
        if prev["end"] > nxt["start"]:
            prev["end"] = nxt["start"]
    kept = []
    for s in segs:
        if s["end"] - s["start"] < min_len:
            notes.append(f"segment at {hms(s['start'])[:8]}: dropped, shorter than {min_len:.0f}s")
            continue
        kept.append(s)
    for i, s in enumerate(kept, 1):
        s["index"] = i
        s["name"] = f"{i:02d}_{_slug(s.get('act') or 'part')}"
    return kept, notes


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")[:24] or "part"


def clip_list(segments: list[dict]) -> list[dict]:
    """The cut step's clip list (same format as the old cut_clips.sh) from plan segments."""
    return [{"start": hms(s["start"]), "end": hms(s["end"]), "name": s["name"]} for s in segments]


# ---------------------------------------------------------------- algorithm-only planner

def loudness_per_second(wav: Path) -> np.ndarray:
    """RMS level (dB) for each second of a 16-bit mono WAV, read in chunks."""
    out = []
    with wave.open(str(wav), "rb") as w:
        rate, width = w.getframerate(), w.getsampwidth()
        if width != 2:
            raise ValueError("expected 16-bit PCM")
        while True:
            frames = w.readframes(rate)
            if not frames:
                break
            x = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
            out.append(20 * np.log10(np.sqrt(np.mean(x * x)) + 1e-6))
    return np.array(out)


def speech_per_second(cues: list[Cue], seconds: int) -> np.ndarray:
    s = np.zeros(seconds)
    for c in cues:
        s[int(max(0, c.start)): int(min(seconds, c.end + 1))] = 1
    return s


def algorithm_segments(duration: float, cuts: list[float], cues: list[Cue], loud: np.ndarray | None,
                       n_segments: int, target_seconds: float) -> list[dict]:
    """Highlight cuts without an LLM: split the film into n bins (so the recap still runs start
    to end) and pick the best window in each by loudness, dialogue and scene-change density."""
    secs = int(duration)
    if secs < 10:
        return []
    win = float(np.clip(target_seconds / max(1, n_segments), 8, 45))

    def z(x):
        x = np.asarray(x, dtype=float)
        return (x - x.mean()) / (x.std() + 1e-9)

    lo = z(loud[:secs]) if loud is not None and len(loud) else np.zeros(secs)
    if len(lo) < secs:
        lo = np.pad(lo, (0, secs - len(lo)))
    sp = z(speech_per_second(cues, secs))
    cut_rate = np.zeros(secs)
    for c in cuts:
        if 0 <= int(c) < secs:
            cut_rate[int(c)] += 1
    cr = z(cut_rate)
    score = 0.5 * lo + 0.3 * sp + 0.2 * cr
    w = int(win)
    window = np.convolve(score, np.ones(w) / w, mode="valid")   # window[i] = mean score of [i, i+w)

    # Skip the first and last 2 % (logos and credits).
    first, last = int(secs * 0.02), int(secs * 0.98) - w
    if last <= first:
        first, last = 0, max(0, secs - w)
    bins = np.linspace(first, last, n_segments + 1)
    picks, prev_end = [], 0
    for a, b in zip(bins[:-1], bins[1:]):
        a = max(int(a), prev_end)                    # never overlap the previous pick
        b = min(max(a + 1, int(b)), len(window))
        if a >= len(window):
            break
        i = a + int(np.argmax(window[a:b]))
        prev_end = i + w
        picks.append({"start": float(i), "end": float(i + win), "act": "highlight",
                      "beat": "Highlight picked from loudness, dialogue and scene changes",
                      "why": f"score {window[min(i, len(window) - 1)]:.2f}"})
    return picks
