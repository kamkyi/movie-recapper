"""Look at scenes: one key frame per scene -> a vision LLM -> one line on what happens.

Optional (project option look_scenes, off by default: it costs API credits). The notes go to
scene_notes.json, which story_check and plan read, so stretches with no dialogue (action,
music, broken transcription) still get described.
"""
from recapper.llm.json_call import ask_json, vision_ready
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.story import SCENE_NOTES_FILE, SCENES_FILE, hms, load_json, save_json, silent_gaps
from recapper.pipeline.transcribe import srt

BATCH = 12
MAX_FRAMES = 120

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
        if not ctx.option("look_scenes", False):
            raise StepSkipped("'Look at scenes' is off (Story tab)")
        if not vision_ready():
            raise StepSkipped("No configured LLM can look at pictures")
        out = ctx.dir / SCENE_NOTES_FILE
        if out.is_file() and not ctx.option("force", False):
            raise StepSkipped("Scenes already described (tick 'redo' to look again)")
        scenes = (load_json(ctx.dir / SCENES_FILE, {}) or {}).get("scenes") or []
        if not scenes:
            raise StepSkipped("No scenes yet (run 'Detect scenes')")
        srt_path = ctx.file("srt")
        cues = srt.read(srt_path) if srt_path else []
        duration = ctx.project.meta.get("duration") or scenes[-1]["end"]
        idx = pick_scenes(scenes, silent_gaps(cues, duration, 60.0))
        notes, who = [], ""
        for b in range(0, len(idx), BATCH):
            ctx.check_cancel()
            batch = idx[b:b + BATCH]
            images = [(ctx.dir / scenes[i]["frame"]).read_bytes() for i in batch]
            listing = "\n".join(f"Frame {k + 1}: at {hms(scenes[i]['start'])[:8]}" for k, i in enumerate(batch))
            report(b / len(idx), f"Looking at frames {b + 1}-{b + len(batch)} of {len(idx)}")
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
        report(1.0, f"Described {len(notes)} scenes ({who})")
