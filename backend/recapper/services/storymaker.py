"""Local-first StoryMaker storage, transcript diagnostics, and provider seams."""
from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from recapper.core.config import get_settings

FILLERS = {"um", "uh", "eh", "emm", "erm", "hmm"}
_WORD = re.compile(r"[\w']+", re.UNICODE)


class ScriptProvider(Protocol):
    name: str

    def generate(self, idea: str, tone: str, language: str, duration: str, style: str) -> dict[str, Any]: ...


class TranscriptionProvider(Protocol):
    name: str

    def transcribe(self, media: Path, language: str) -> dict[str, Any]: ...


class AnalysisProvider(Protocol):
    name: str

    def suggest(self, transcript: dict[str, Any], scenes: list[dict[str, Any]]) -> list[dict[str, Any]]: ...


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def root() -> Path:
    path = get_settings().data_dir / "storymaker"
    path.mkdir(parents=True, exist_ok=True)
    return path


def project_dir(project_id: str) -> Path:
    return root() / project_id


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.partial")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def list_projects() -> list[dict[str, Any]]:
    projects = [_read_json(path / "project.json", None) for path in root().iterdir() if path.is_dir()]
    return sorted((p for p in projects if p), key=lambda p: p.get("updated_at", ""), reverse=True)


def create_project(title: str = "Untitled YouTube story", idea: str = "") -> dict[str, Any]:
    project_id = uuid4().hex
    project = {
        "id": project_id, "title": title.strip() or "Untitled YouTube story", "idea": idea,
        "status": "Draft", "created_at": _now(), "updated_at": _now(),
        "settings": {"tone": "Conversational", "language": "English", "duration": "5 minutes", "style": "Personal story"},
        "scenes": [{"id": uuid4().hex, "title": "Opening", "text": "", "note": ""}],
        "recordings": [], "transcript": None, "suggestions": [], "edit_plan": {"cuts": [], "retakes": [], "effects": []},
        "render": None,
    }
    _write_json(project_dir(project_id) / "project.json", project)
    return project


def get_project(project_id: str) -> dict[str, Any] | None:
    data = _read_json(project_dir(project_id) / "project.json", None)
    return data if isinstance(data, dict) else None


def update_project(project_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    project = get_project(project_id)
    if not project:
        raise FileNotFoundError(project_id)
    allowed = {"title", "idea", "status", "settings", "scenes", "edit_plan", "suggestions", "render"}
    for key, value in patch.items():
        if key in allowed:
            project[key] = value
    project["updated_at"] = _now()
    _write_json(project_dir(project_id) / "project.json", project)
    return project


def save_recording(project_id: str, filename: str, data: bytes, metadata: dict[str, Any]) -> dict[str, Any]:
    project = get_project(project_id)
    if not project:
        raise FileNotFoundError(project_id)
    safe_name = Path(filename).name or "recording.webm"
    recordings_dir = project_dir(project_id) / "recordings"
    recordings_dir.mkdir(parents=True, exist_ok=True)
    recording_id = uuid4().hex
    destination = recordings_dir / f"{recording_id}-{safe_name}"
    partial = destination.with_name(f".{destination.name}.partial")
    partial.write_bytes(data)
    partial.replace(destination)
    entry = {"id": recording_id, "file": str(destination.relative_to(project_dir(project_id))), "bytes": len(data), "created_at": _now(), "metadata": metadata}
    project.setdefault("recordings", []).append(entry)
    project["status"] = "Review"
    project["updated_at"] = _now()
    _write_json(project_dir(project_id) / "project.json", project)
    return entry


def analyze_transcript(cues: list[dict[str, Any]]) -> dict[str, Any]:
    """Create review diagnostics without modifying the original transcript."""
    filler_hits: list[dict[str, Any]] = []
    repeats: list[dict[str, Any]] = []
    incomplete: list[dict[str, Any]] = []
    pauses: list[dict[str, Any]] = []
    for index, cue in enumerate(cues):
        text = str(cue.get("text", "")).strip()
        words = _WORD.findall(text.lower())
        for word in words:
            if word in FILLERS:
                filler_hits.append({"cue": index, "word": word, "start": cue.get("start", 0), "text": text})
        if text.endswith(("...", "—", "-")) or (text and text[-1] not in ".?!。！？"):
            incomplete.append({"cue": index, "start": cue.get("start", 0), "text": text, "reason": "sentence may be incomplete"})
        normalized_words = [word for word in words if word not in FILLERS]
        for prev in range(max(0, index - 2), index):
            previous_words = [word for word in _WORD.findall(str(cues[prev].get("text", "")).lower()) if word not in FILLERS]
            if len(normalized_words) >= 3 and normalized_words == previous_words:
                repeats.append({"cue": index, "start": cue.get("start", 0), "text": text, "repeats_cue": prev})
        if index and float(cue.get("start", 0)) - float(cues[index - 1].get("end", 0)) >= 1.25:
            pauses.append({"start": cues[index - 1].get("end", 0), "end": cue.get("start", 0), "seconds": round(float(cue["start"]) - float(cues[index - 1]["end"]), 3)})
    return {"cues": cues, "fillers": filler_hits, "pauses": pauses, "repeats": repeats, "incomplete": incomplete,
            "silence_start": float(cues[0]["start"]) if cues else 0, "silence_end": 0, "provider": "fixture-transcript-analyzer"}


def mock_transcript(project: dict[str, Any]) -> dict[str, Any]:
    cues = []
    cursor = 0.0
    for scene in project.get("scenes", []):
        text = str(scene.get("text", "")).strip()
        if not text:
            continue
        duration = max(1.0, len(_WORD.findall(text)) / 2.5)
        cues.append({"start": round(cursor, 3), "end": round(cursor + duration, 3), "text": text})
        cursor += duration + 0.4
    return analyze_transcript(cues) | {"provider": "mock-whisper", "language": project.get("settings", {}).get("language", "English")}


def mock_suggestions(transcript: dict[str, Any], scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    suggestions: list[dict[str, Any]] = []
    for hit in transcript.get("fillers", []):
        suggestions.append({"id": uuid4().hex, "kind": "cut", "status": "pending", "title": "Remove filler word", "reason": f"Remove “{hit['word']}” for a tighter delivery.", "cue": hit["cue"], "start": hit["start"], "end": hit["start"], "editable": True})
    for pause in transcript.get("pauses", []):
        suggestions.append({"id": uuid4().hex, "kind": "pause", "status": "pending", "title": "Tighten long pause", "reason": f"This pause is {pause['seconds']} seconds.", "start": pause["start"], "end": pause["end"], "editable": True})
    if scenes:
        suggestions.append({"id": uuid4().hex, "kind": "broll", "status": "pending", "title": "Consider B-roll", "reason": "A visual cutaway here could reinforce the story beat.", "scene": 0, "editable": True})
    return suggestions


def mock_script(idea: str, tone: str, language: str, duration: str, style: str) -> dict[str, Any]:
    return {"provider": "mock-local", "title": idea.strip()[:80] or "A story worth telling", "scenes": [
        {"id": uuid4().hex, "title": "Hook", "text": f"Have you ever wondered what one small choice can change?", "note": "Look into the lens; pause after the question."},
        {"id": uuid4().hex, "title": "The story", "text": f"This is a {tone.lower()} {style.lower()} in {language}. Start with the moment everything felt ordinary, then show the turn that made it matter.", "note": "Slow down on the turning point."},
        {"id": uuid4().hex, "title": "Conclusion", "text": "The lesson is simple: the moments we almost overlook are often the ones worth sharing.", "note": "Warm finish; leave a short pause before the final line."},
    ], "settings": {"tone": tone, "language": language, "duration": duration, "style": style}}


def delete_project(project_id: str) -> bool:
    path = project_dir(project_id)
    if not path.is_dir():
        return False
    shutil.rmtree(path)
    return True
