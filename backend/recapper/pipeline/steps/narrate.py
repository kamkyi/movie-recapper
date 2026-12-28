"""Burmese narration (port of legacy/scripts/make_narration.sh).

One line of narration.txt -> narration/NN.mp3 (extra story lines: narration/xNN.mp3). Two engines:
- edge: edge-tts (my-MM-ThihaNeural, slower and deeper), then ffmpeg adds bass, a light echo and even loudness
- gemini: Gemini speech; the AI picks the narrator and a tone for each line from the story (pipeline/voice.py)
Existing files are kept.
"""
import asyncio
import json
import time
from pathlib import Path

from recapper.pipeline import extras, voice
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.steps._util import item_changed, save_item
from recapper.services import ffmpeg, gemini_tts

DEFAULTS = {
    "voice": "my-MM-ThihaNeural",
    "rate": "-15%",
    "pitch": "-8Hz",
    "fx": "bass=g=4:f=110,aecho=0.8:0.7:40:0.15,loudnorm",
}

LANGUAGE_VOICES = {
    "burmese": ("my-MM-", "my-MM-ThihaNeural"),
    "english": ("en-", "en-US-GuyNeural"),
    "chinese (mandarin)": ("zh-CN-", "zh-CN-YunxiNeural"),
    "mandarin chinese": ("zh-CN-", "zh-CN-YunxiNeural"),
    "chinese": ("zh-CN-", "zh-CN-YunxiNeural"),
    "thai": ("th-TH-", "th-TH-NiwatNeural"),
}


def voice_for_language(language: str, selected_voice: str) -> str:
    """Keep a matching chosen voice; otherwise use a sensible voice for the narration language."""
    match = LANGUAGE_VOICES.get(language.strip().casefold())
    if not match:
        return selected_voice
    prefix, fallback = match
    return selected_voice if selected_voice.startswith(prefix) else fallback


def read_lines(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


async def _speak(text: str, out: Path, voice: str, rate: str, pitch: str) -> list[dict]:
    """Write the mp3 and return sentence timings [{start, end, text}] in seconds (for captions)."""
    import edge_tts

    comm = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch, boundary="SentenceBoundary")
    marks = []
    with out.open("wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] in ("SentenceBoundary", "WordBoundary"):
                start = chunk["offset"] / 1e7
                marks.append({"start": round(start, 3), "end": round(start + chunk["duration"] / 1e7, 3),
                              "text": chunk["text"]})
    return marks


def tts(text: str, out: Path, voice: str, rate: str, pitch: str, attempts: int = 3) -> list[dict]:
    last: Exception | None = None
    for attempt in range(attempts):   # edge-tts is an online service: retry short network hiccups
        try:
            marks = asyncio.run(_speak(text, out, voice, rate, pitch))
            if out.is_file() and out.stat().st_size > 0:
                return marks
            last = RuntimeError("edge-tts wrote an empty file")
        except Exception as e:  # network errors come in many types
            last = e
        if attempt < attempts - 1:
            time.sleep(3)
    raise RuntimeError(f"edge-tts failed after {attempts} attempts: {last}")


@register
class Narrate(Step):
    name = "narrate"
    title = "Voice (Burmese TTS)"

    def run(self, ctx: StepContext, report: Report) -> None:
        text_file = ctx.dir / "narration.txt"
        if not text_file.is_file():
            raise StepSkipped("No narration.txt in the project yet")
        lines = read_lines(text_file)
        o = {k: ctx.option(k, v) for k, v in DEFAULTS.items()}
        language = str(ctx.option("narration_language", "Burmese"))
        o["voice"] = voice_for_language(language, str(o["voice"]))
        only = ctx.option("only", None) or list(range(1, len(lines) + 1))[: ctx.limit() or None]
        out_dir = ctx.dir / "narration"
        out_dir.mkdir(exist_ok=True)
        failed = [f"{i} (no such line)" for i in only if not 1 <= int(i) <= len(lines)]
        jobs = [(f"{int(i):02d}", lines[int(i) - 1]) for i in only if 1 <= int(i) <= len(lines)]
        if not ctx.option("only", None):
            jobs += [(extras.stem(x), x["text"]) for x in extras.wanted(ctx) if x["after"] <= len(lines)]
        gemini = ctx.option("voice_engine", "edge") == "gemini"
        note = ""
        if gemini:
            # In playing order, so the AI hears the story as the viewer will.
            place = {extras.stem(x): (x["after"], 1) for x in extras.wanted(ctx)}
            ordered = sorted(jobs, key=lambda j: place.get(j[0]) or (int(j[0]), 0))
            report(0.0, "Choosing the voice and tones from the story")
            direction, note = voice.direct(ctx, ordered, redo=ctx.option("force", False) and not ctx.option("only", None))
            chosen = ctx.option("gemini_voice", "auto")
            speaker = chosen if chosen in gemini_tts.VOICES else direction["voice"] or voice.FALLBACK_VOICE
        for k, (n, text) in enumerate(jobs):
            mp3 = out_dir / f"{n}.mp3"
            # Remake a voice when its text or the voice settings (voice, rate, pitch, effects) change.
            sig = {"text": text, "voice": o["voice"], "rate": o["rate"], "pitch": o["pitch"], "fx": o["fx"]}
            if gemini:
                sig = {"text": text, "engine": gemini_tts.model(), "voice": speaker,
                       "tone": voice.tone_for(direction, n, text)}
            if (mp3.is_file() and mp3.stat().st_size > 0 and not ctx.option("force", False)
                    and not item_changed(out_dir, mp3.name, sig)):
                continue
            report(k / len(jobs), f"{k + 1}/{len(jobs)} making {mp3.name}")
            raw, fx = out_dir / f".{n}.partial.mp3", out_dir / f".{n}.fx.mp3"
            try:
                if gemini:
                    gemini_tts.speak(text, raw, speaker, sig["tone"])
                    marks = voice.sentence_marks(text, ffmpeg.duration(raw), ffmpeg.silences(raw, min_len=0.2))
                else:
                    marks = tts(text, raw, o["voice"], o["rate"], o["pitch"])
                ffmpeg.run_quiet(["-i", str(raw), "-af", "loudnorm" if gemini else o["fx"], "-ar", "48000",
                                  "-c:a", "libmp3lame", "-b:a", "192k", str(fx)])
                fx.replace(mp3)
                save_item(out_dir, mp3.name, sig)
                (out_dir / f"{n}.json").write_text(json.dumps(marks, ensure_ascii=False), encoding="utf-8")
            except gemini_tts.GeminiVoiceError as e:
                failed.append(f"{n}: {e}")
                break       # the next lines would fail the same way
            except Exception as e:
                failed.append(f"{n}: {e}")
            finally:
                raw.unlink(missing_ok=True)
                fx.unlink(missing_ok=True)
        if failed:
            raise RuntimeError("Failed: " + "; ".join(failed))
        report(1.0, f"{len(jobs)} narration files in narration/" + (f" (Gemini · {speaker})" if gemini else "")
               + (f"; {note}" if note else ""))
