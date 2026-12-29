"""Non-destructive blooper detection, decisions, and compilation rendering."""
from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

from recapper.services import ffmpeg, storymaker

CATEGORIES = ("usable content", "retake", "hesitation", "speech mistake", "funny reaction", "unexpected interruption", "potential blooper")


def classify_cues(cues: list[dict[str, Any]]) -> list[dict[str, Any]]:
    result = []
    for index, cue in enumerate(cues):
        text = str(cue.get("text", "")).strip()
        lower = text.lower()
        category, confidence = "usable content", 0.58
        if any(token in lower for token in ("[laugh", "haha", "hehe", "😂", "laughing")):
            category, confidence = "funny reaction", 0.96
        elif any(token in lower for token in ("door", "phone", "noise", "interruption", "sorry,", "what was that")):
            category, confidence = "unexpected interruption", 0.86
        elif any(token in lower for token in ("um", "uh", "eh", "emm", "erm")):
            category, confidence = "hesitation", 0.91
        elif text.endswith(("...", "—", "-")):
            category, confidence = "speech mistake", 0.78
        elif index and text.lower() == str(cues[index - 1].get("text", "")).strip().lower():
            category, confidence = "retake", 0.94
        elif any(token in lower for token in ("again", "start over", "where was i")):
            category, confidence = "potential blooper", 0.88
        result.append({"id": uuid4().hex, "start": float(cue.get("start", 0)), "end": float(cue.get("end", 0)), "transcript": text,
                       "category": category, "confidence": confidence, "included": False, "title": category.title(),
                       "captions": True, "effects": {"zoom": False, "sound_effect": "none", "music": "none", "transition": "cut"}})
    return result


def analyze(project: dict[str, Any]) -> list[dict[str, Any]]:
    transcript = project.get("transcript") or storymaker.mock_transcript(project)
    cues = transcript.get("cues", [])
    heuristic = classify_cues(cues)
    # Ollama is optional and local-only; an unavailable model never blocks the timeline.
    try:
        from recapper.llm.base import parse_json
        from recapper.llm.models import effective
        from recapper.llm.ollama import OllamaProvider
        provider = OllamaProvider(model=effective("ollama"), thinking=False, context_tokens=4096, keep_alive=0)
        if provider.configured() and cues:
            schema = {"type": "array", "items": {"type": "object", "properties": {"index": {"type": "integer"}, "category": {"type": "string"}, "confidence": {"type": "number"}, "reason": {"type": "string"}}, "required": ["index", "category", "confidence", "reason"]}}
            raw = provider.complete("Classify each transcript segment for a creator's bloopers timeline. Do not invent events. Use only these categories: " + ", ".join(CATEGORIES), "Segments:\n" + "\n".join(f"{i}: {cue.get('text', '')}" for i, cue in enumerate(cues)), json_schema=schema, max_tokens=1800)
            decisions = parse_json(raw)
            for decision in decisions:
                index = int(decision.get("index", -1))
                if 0 <= index < len(heuristic) and decision.get("category") in CATEGORIES:
                    heuristic[index]["category"] = decision["category"]
                    heuristic[index]["confidence"] = max(0.0, min(1.0, float(decision.get("confidence", heuristic[index]["confidence"]))))
                    heuristic[index]["reason"] = str(decision.get("reason", ""))
            for clip in heuristic:
                clip["provider"] = "ollama"
            return heuristic
    except Exception:
        pass
    for clip in heuristic:
        clip["provider"] = "local classifier"
    return heuristic


def _source(project: dict[str, Any], recording_id: str | None = None) -> Path | None:
    recordings = project.get("recordings", [])
    entry = next((x for x in reversed(recordings) if recording_id is None or x.get("id") == recording_id), None)
    if not entry:
        return None
    path = (storymaker.project_dir(project["id"]) / entry["file"]).resolve()
    return path if path.is_file() else None


def render(project: dict[str, Any], clips: list[dict[str, Any]], vertical: bool = False, recording_id: str | None = None) -> dict[str, Any]:
    source = _source(project, recording_id)
    approved = [clip for clip in clips if clip.get("included") and float(clip.get("end", 0)) > float(clip.get("start", 0))]
    if not source or not approved:
        return {"status": "planned", "output": None, "clips": len(approved), "original_preserved": True, "warning": "Approve at least one blooper clip first."}
    out_dir = storymaker.project_dir(project["id"]) / "bloopers"
    out_dir.mkdir(parents=True, exist_ok=True)
    output = out_dir / ("bloopers-vertical.mp4" if vertical else "bloopers-compilation.mp4")
    parts = []
    for i, clip in enumerate(approved):
        start, end = float(clip["start"]), float(clip["end"])
        filters = []
        if clip.get("captions", True) and clip.get("transcript"):
            from recapper.pipeline.transcribe import srt
            caption_file = out_dir / f"clip-{i:03d}.srt"
            srt.write(caption_file, [srt.Cue(0, max(0.1, end - start), str(clip["transcript"]))])
            caption_path = caption_file.as_posix().replace(":", "\\:")
            filters.append(f"subtitles={caption_path}")
        if (clip.get("effects") or {}).get("zoom"):
            filters.append("scale=iw*1.08:ih*1.08,crop=iw/1.08:ih/1.08")
        if vertical:
            filters.append("scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280")
        vf = ("," + ",".join(filters)) if filters else ""
        parts.append(f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS{vf}[v{i}]")
        parts.append(f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{i}]")
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(approved)))
    parts.append(f"{joined}concat=n={len(approved)}:v=1:a=1[v][a]")
    args = ["-i", str(source), "-filter_complex", ";".join(parts), "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", str(output)]
    try:
        ffmpeg.run_quiet(args)
    except Exception as exc:
        return {"status": "failed", "output": None, "clips": len(approved), "original_preserved": True, "warning": str(exc)[:300]}
    return {"status": "done", "output": str(output.relative_to(storymaker.project_dir(project["id"]))), "clips": len(approved), "original_preserved": True, "vertical": vertical}
