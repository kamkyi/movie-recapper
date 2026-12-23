"""How the Gemini narrator reads the story: one voice for the film and a tone for every line, chosen by the AI.

voice.json: {"written_by", "voice", "why", "tones": {"01": {"text", "tone", "edited"?}, "x01": {...}}}
A tone stands while its line's text is the same, so only new or changed lines are directed (and recorded) again.
"""
import re
from pathlib import Path

from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline.story import load_json, load_plan, save_json, story_extras
from recapper.services.gemini_tts import VOICES

VOICE_FILE = "voice.json"
FALLBACK_VOICE = "Sulafat"
NEUTRAL = "natural and engaged, like telling a friend the story"

def schema(names: list[str]) -> dict:
    """The reply the AI must give. The line names are listed: without that it wrote the whole sentence instead."""
    return {
        "type": "object",
        "properties": {
            "why": {"type": "string", "description": "Why this voice fits the story, one short sentence"},
            "voice": {"type": "string", "enum": list(VOICES)},
            "tones": {"type": "array", "items": {
                "type": "object", "properties": {"line": {"type": "string", "enum": names}, "tone": {"type": "string"}},
                "required": ["line", "tone"], "additionalProperties": False}},
        },
        "required": ["why", "voice", "tones"],
        "additionalProperties": False,
    }

SYSTEM = """You direct the narrator of a short film video. One narrator reads every line, in the order given.
voice: choose the narrator whose character fits the whole film (its genre, mood and audience):
{voices}
tones: for every line, how to read it, in 3 to 12 English words: emotion, energy, pace, loudness. Examples:
"quiet and tense, slowly, almost whispering" / "warm, with a small smile" / "shocked, faster, out of breath".
The tone must come from what happens in the story at that line, not only from its words. Let it build: start with
interest, tighten towards the turning points, and leave room after a heavy moment. Neighbouring lines should flow
into each other like one person telling one story. Do not overact: strong emotion only at the strongest moments.
{mode}Describe only the delivery. Never put words to say, names or sound effects in a tone."""


def clean_tone(v) -> str:
    return re.sub(r"[<>\[\]{}]", "", " ".join(str(v or "").split()))[:160].strip()


def _line_name(v) -> str:
    """The AI may write line 01 as "1", "Line 01" or "line 1"."""
    m = re.search(r"(x?)(\d+)", str(v).lower())
    return f"{m[1]}{int(m[2]):02d}" if m else ""


def load(root: Path) -> dict:
    data = load_json(root / VOICE_FILE) or {}
    return {"written_by": data.get("written_by"), "voice": data.get("voice") if data.get("voice") in VOICES else None,
            "why": data.get("why") or "", "tones": data.get("tones") or {}}


def save(root: Path, data: dict) -> None:
    save_json(root / VOICE_FILE, data)


def direct(ctx, jobs: list[tuple[str, str]], redo: bool = False) -> tuple[dict, str]:
    """Voice and tones for the lines [(name, text)] in playing order; and a note for the user.
    Asks the AI only when a line has no tone yet. Without an AI every line gets a natural, neutral tone."""
    data = load(ctx.dir)
    old = data["tones"]
    keep = {n: t for n, t in old.items() if not redo or t.get("edited")}
    todo = {n for n, text in jobs if keep.get(n, {}).get("text") != text}
    if not todo and data["voice"]:
        return data, ""
    if not llm_ready():
        return data, "no AI is set up to choose the tones, so every line is read in a neutral tone"
    plan = load_plan(ctx.dir) or {}
    beats = {f"{i:02d}": s.get("beat") or "" for i, s in enumerate(plan.get("segments") or [], 1)}
    lines = "\n\n".join(f"Line {n}" + (f" (on screen: {beats[n]})" if beats.get(n) else "")
                        + (f" (already read as: {keep[n]['tone']})" if n not in todo else "") + f"\n{text}"
                        for n, text in jobs)
    system = SYSTEM.format(voices="\n".join(f"- {k}: {v}" for k, v in VOICES.items()),
                           mode="This is a review: sound like a thoughtful critic with an opinion.\n"
                           if plan.get("style") == "review" else "")
    ask = "\n\n".join(x for x in (f"Story outline:\n{plan.get('outline') or '(none)'}", story_extras(ctx.dir, ctx.option),
                                  f"The lines:\n{lines}") if x)
    try:
        reply, who = ask_json(system, ask, schema([n for n, _ in jobs]), effort="medium", max_tokens=8000, required=("tones",))
    except Exception as e:      # the voice still works without direction
        return data, f"the AI could not choose the tones ({str(e)[:120]}), so new lines are read in a neutral tone"
    by_text = {" ".join(text.split()): n for n, text in jobs}
    got = {by_text.get(" ".join(str(t.get("line")).split())) or _line_name(t.get("line")): clean_tone(t.get("tone"))
           for t in reply["tones"] or [] if isinstance(t, dict)}
    forgot = sum(not got.get(n) for n in todo)
    # A line the AI forgot gets the neutral tone, so it can be edited and the AI is not asked again on every run.
    tones = {**old, **{n: {"text": text, "tone": got.get(n) or NEUTRAL} for n, text in jobs if n in todo}}
    # The narrator stays the same person when only some lines are new.
    if redo or not data["voice"]:
        data["voice"] = reply.get("voice") if reply.get("voice") in VOICES else data["voice"] or FALLBACK_VOICE
        data["why"] = " ".join(str(reply.get("why") or "").split())[:200]
    data = {**data, "written_by": who, "tones": tones}
    save(ctx.dir, data)
    return data, f"the AI gave no tone for {forgot} line(s): read in a neutral tone" if forgot else ""


def tone_for(data: dict, name: str, text: str) -> str:
    t = data["tones"].get(name) or {}
    return t.get("tone") or NEUTRAL if t.get("text") == text else NEUTRAL


def sentence_marks(text: str, duration: float, quiet: list[tuple[float, float]]) -> list[dict]:
    """Caption timings for a voice that gives none: sentences share the time by length, then each border moves to
    the nearest pause in the recording."""
    parts = [p.strip() for p in re.split(r"(?<=[။!?])\s*", text) if p.strip()]
    start = quiet[0][1] if quiet and quiet[0][0] < 0.05 else 0.0
    end = quiet[-1][0] if quiet and quiet[-1][1] > duration - 0.05 and quiet[-1][0] > start else duration
    total, used, borders = sum(map(len, parts)) or 1, 0, [start]
    for p in parts[:-1]:
        used += len(p)
        t = start + (end - start) * used / total
        near = [m for m in ((a + b) / 2 for a, b in quiet) if borders[-1] + 0.3 < m < end and abs(m - t) < 1.5]
        borders.append(max(borders[-1], min(near, key=lambda m: abs(m - t)) if near else t))
    borders.append(end)
    return [{"start": round(a, 3), "end": round(b, 3), "text": p} for a, b, p in zip(borders, borders[1:], parts)]
