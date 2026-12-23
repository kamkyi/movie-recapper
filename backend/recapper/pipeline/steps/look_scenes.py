"""Look at scenes: one key frame per scene -> a vision model -> one line on what happens.

Project option look_scenes:
  "auto" (default)  only when the subtitles leave the story broken (long stretches with no lines,
                    or a low transcript score), and then only the scenes inside those holes.
  True              always, holes first, then scenes spread over the film (up to 120 frames).
  False             never.
The notes go to scene_notes.json, which story_check and plan read, so stretches with no
dialogue (action, music, broken transcription) still get described.
"""
from recapper.llm.base import LLMError
from recapper.llm.json_call import ask_json, vision_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import (SCENE_NOTES_FILE, SCENES_FILE, hms, load_json, save_json, silent_gaps,
                                     transcript_quality)
from recapper.pipeline.transcribe import srt

BATCH = 12              # frames per request for cloud models (Gemini, Claude, GPT)
LOCAL_BATCH = 1         # small local vision models (moondream, qwen2.5vl:3b) look at one picture at a time


def batch_size() -> int:
    """One frame per request when the scenes AI is a local Ollama model, 12 for cloud models."""
    from recapper.llm import tasks
    cands = tasks.candidates("scenes")
    return LOCAL_BATCH if cands and cands[0].name == "ollama" else BATCH
MAX_FRAMES = 120
GOOD_SCORE = 7          # transcript score (0-10) from which the story counts as readable without pictures


def mode(value) -> str:
    """'auto' | 'on' | 'off' from the option (old projects saved True / False)."""
    if value is True or str(value).lower() in ("true", "on", "always", "1"):
        return "on"
    if value is False or str(value).lower() in ("false", "off", "never", "0", ""):
        return "off"
    return "auto"


def story_broken(cues: list, duration: float) -> tuple[bool, str]:
    """Does the transcript leave holes in the story? (decision, reason shown to the user)"""
    if not cues:
        return True, "there are no subtitles at all"
    q = transcript_quality(cues, duration)
    holes = q["holes"]
    hole_min = sum(b - a for a, b in holes) / 60
    if holes:
        return True, (f"the subtitles have {len(holes)} gap(s) of a minute or more ({hole_min:.0f} min in all), "
                      f"score {q['score']}/10")
    if q["score"] < GOOD_SCORE:
        return True, f"the transcript score is low ({q['score']}/10)"
    return False, f"score {q['score']}/10, {round(q['coverage'] * 100)}% covered, no gaps"

SCHEMA = {
    "type": "object",
    "properties": {"notes": {"type": "array", "items": {
        "type": "object",
        "properties": {"index": {"type": "integer"}, "what": {"type": "string"}},
        "required": ["index", "what"], "additionalProperties": False}}},
    "required": ["notes"],
    "additionalProperties": False,
}

SYSTEM = """You describe key frames from a feature film so a writer can follow the plot where the
subtitles are missing. For each numbered frame write one short English sentence: who is there
(by appearance, e.g. "the man in the grey coat"), where, and what is happening. No guesses about names."""


# Small local vision models (moondream) break on long instructions or a system message: they loop
# ("Hogwarts, Hogwarts, ...") or start mid-word. This short prompt alone gives clean descriptions.
LOCAL_PROMPT = "Describe this image."


def clean_sentence(text: str) -> str:
    """First one or two sentences of a small model's reply; '' if it is garbage (loops, wrong script)."""
    import re
    t = " ".join(text.split()).strip(' "')
    for lead in ("The image features ", "The image shows ", "The image depicts ", "This image shows "):
        if t.startswith(lead):            # "The image shows two men talking" -> "Two men talking"
            t = t[len(lead)].upper() + t[len(lead) + 1:]
            break
    if not t:
        return ""
    letters = [c for c in t if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.8:   # e.g. a loop of Thai letters
        return ""
    words = t.lower().split()
    if len(words) >= 8 and len(set(words)) / len(words) < 0.4:                # the same words over and over
        return ""
    parts = re.split(r"(?<=[.!?])\s+", t)
    return " ".join(parts[:2])[:300]


def describe_one(image: bytes) -> tuple[str, str]:
    """(sentence, 'provider/model') from the scenes AI for one frame, as plain text."""
    from recapper.llm import registry
    reply = registry.complete("", LOCAL_PROMPT, None, effort="low", max_tokens=120, images=[image], task="scenes")
    return clean_sentence(reply.text), f"{reply.provider}/{reply.model}"


def pick_scenes(scenes: list[dict], holes: list[tuple[float, float]], limit: int = MAX_FRAMES) -> list[int]:
    """Scene indexes to look at: every scene inside a subtitle hole first, then evenly spread others."""
    with_frame = [i for i, s in enumerate(scenes) if s.get("frame")]
    in_hole = [i for i in with_frame if any(a <= scenes[i]["start"] < b for a, b in holes)]
    chosen = in_hole[:limit]
    rest = [i for i in with_frame if i not in set(chosen)]
    room = limit - len(chosen)
    if room > 0 and rest:
        step = max(1, len(rest) / room)
        chosen += [rest[int(k * step)] for k in range(min(room, len(rest)))]
    return sorted(set(chosen))


@register
class LookScenes(Step):
    name = "look_scenes"
    title = "Look at scenes (AI vision)"

    def run(self, ctx: StepContext, report: Report) -> None:
        how = mode(ctx.option("look_scenes", "auto"))
        if how == "off":
            raise StepSkipped("'Look at scenes' is off (Story tab)")
        srt_path = ctx.file("srt")
        cues = srt.read(srt_path) if srt_path else []
        scenes = (load_json(ctx.dir / SCENES_FILE, {}) or {}).get("scenes") or []
        duration = ctx.project.meta.get("duration") or (scenes[-1]["end"] if scenes else 0)
        if how == "auto":
            broken, why = story_broken(cues, duration)
            if not broken:
                raise StepSkipped(f"Not needed: the story reads fine from the subtitles ({why})")
            report(0.0, f"Needed: {why}")
        if not vision_ready():
            raise StepSkipped("No vision model: install one in Ollama (e.g. qwen2.5vl) or add a Gemini key")
        out = ctx.dir / SCENE_NOTES_FILE
        if out.is_file() and not ctx.option("force", False):
            raise StepSkipped("Scenes already described (tick 'redo' to look again)")
        if not scenes:
            raise StepSkipped("No scenes yet (run 'Detect scenes')")
        holes = silent_gaps(cues, duration, 60.0)
        idx = pick_scenes(scenes, holes)
        if how == "auto" and holes:      # only the broken parts: fewer frames, less API credit
            idx = [i for i in idx if any(a <= scenes[i]["start"] < b for a, b in holes)] or idx
        notes, who, failed = [], "", 0
        size = batch_size()
        for b in range(0, len(idx), size):
            ctx.check_cancel()
            batch = idx[b:b + size]
            images = [(ctx.dir / scenes[i]["frame"]).read_bytes() for i in batch]
            listing = "\n".join(f"Frame {k + 1}: at {hms(scenes[i]['start'])[:8]}" for k, i in enumerate(batch))
            report(b / len(idx), f"Looking at frames {b + 1}-{b + len(batch)} of {len(idx)}")
            if size == 1:      # small local model: one plain sentence, no JSON (they break it)
                try:
                    what, who = describe_one(images[0])
                except LLMError:
                    failed += 1
                    if failed >= 3:     # not one bad picture: the model does not work
                        raise
                    what = ""
                data = {"notes": [{"index": 1, "what": what}] if what else []}
            else:
                data, who = ask_json(SYSTEM, f"{len(batch)} frames, in order:\n{listing}\n\n"
                                     "Return one note per frame; index is the frame number (1-based).",
                                     SCHEMA, effort="low", max_tokens=4000, required=("notes",), images=images)
            for n in data.get("notes", []):
                k = int(n.get("index", 0)) - 1
                if 0 <= k < len(batch):
                    s = scenes[batch[k]]
                    notes.append({"scene": batch[k], "start": s["start"], "end": s["end"],
                                  "what": str(n.get("what", "")).strip()[:300]})
        save_json(out, {"by": who, "count": len(notes), "notes": notes})
        report(1.0, f"Described {len(notes)} scenes ({who})" + (f"; {failed} left out (the model failed on them)" if failed else ""))
