"""Local-first StoryMaker storage, transcript diagnostics, and provider seams."""
from __future__ import annotations

import json
import re
import shutil
from functools import wraps
from threading import RLock, Lock
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
from uuid import uuid4

from recapper.core.config import get_settings
from recapper.services import ffmpeg

FILLERS = {"um", "uh", "eh", "emm", "erm", "hmm"}
_WORD = re.compile(r"[\w']+", re.UNICODE)
_storage_lock = RLock()
# Only one heavy render at a time on low-memory computers. Deletion shares this
# gate so an in-flight render cannot recreate a deleted project directory.
media_operation_lock = Lock()


def serialized(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with _storage_lock:
            return function(*args, **kwargs)
    return wrapped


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
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", project_id):
        raise ValueError("Invalid project ID")
    path = root() / project_id
    if path.is_symlink():
        raise ValueError("Project directory cannot be a symbolic link")
    return path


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
    return data if isinstance(data, dict) and data.get("id") == project_id else None


@serialized
def update_project(project_id: str, patch: dict[str, Any]) -> dict[str, Any]:
    project = get_project(project_id)
    if not project:
        raise FileNotFoundError(project_id)
    allowed = {"title", "idea", "status", "settings", "scenes", "edit_plan", "suggestions", "render", "renders", "latest_successful_render_id", "bloopers", "exports", "voice"}
    for key, value in patch.items():
        if key in allowed:
            project[key] = value
    project["updated_at"] = _now()
    _write_json(project_dir(project_id) / "project.json", project)
    return project


@serialized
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


def _recording_path(project: dict[str, Any], recording_id: str | None = None) -> Path | None:
    recordings = project.get("recordings", [])
    entry = next((item for item in reversed(recordings) if recording_id is None or item.get("id") == recording_id), None)
    if not entry:
        return None
    path = (project_dir(project["id"]) / entry["file"]).resolve()
    return path if project_dir(project["id"]).resolve() in path.parents and path.is_file() else None


def transcribe_project(project: dict[str, Any], recording_id: str | None = None) -> dict[str, Any]:
    """Run the configured Whisper engine when available, otherwise use the deterministic fallback."""
    media = _recording_path(project, recording_id)
    if not media:
        return mock_transcript(project) | {"provider": "mock-whisper", "warning": "No recording file was found."}
    audio_dir = project_dir(project["id"]) / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    wav = audio_dir / f"{media.stem}.wav"
    try:
        if not wav.is_file():
            ffmpeg.run_quiet(["-i", str(media), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)])
        from recapper.pipeline.transcribe import engines
        engine = engines.pick("auto")
        cues, detected = engine.transcribe(wav, project.get("settings", {}).get("language", "auto"), lambda *_: None)
        if cues:
            cue_dicts = [cue.to_dict() for cue in cues]
            return analyze_transcript(cue_dicts) | {"provider": engine.name, "language": detected, "recording_id": recording_id}
    except Exception as exc:
        return mock_transcript(project) | {"provider": "mock-whisper", "warning": str(exc)[:240], "recording_id": recording_id}
    return mock_transcript(project) | {"provider": "mock-whisper", "warning": "Whisper returned no cues.", "recording_id": recording_id}


def render_project(project: dict[str, Any], *, captions: bool = True, recording_id: str | None = None,
                   eye_contact: str = "Off", voice: dict[str, Any] | None = None, render_id: str | None = None) -> dict[str, Any]:
    """Render a new file from the original recording; never replaces the source."""
    source = _recording_path(project, recording_id)
    if not source:
        return {"status": "planned", "provider": "non-destructive-plan", "original_preserved": True, "output": None, "warning": "No recording is available to render."}
    render_dir = project_dir(project["id"]) / "renders" / (render_id or uuid4().hex)
    render_dir.mkdir(parents=True, exist_ok=True)
    output = render_dir / "storymaker-final.mp4"
    processed_source = source
    eye_meta = {"applied": False, "reason": "disabled", "frames_corrected": 0}
    if eye_contact.lower() != "off":
        from recapper.services.eye_contact import correct_video
        eye_path = render_dir / "eye-contact-video.mp4"
        eye_meta = correct_video(source, eye_path, eye_contact)
        if eye_meta.get("applied") and eye_path.is_file():
            processed_source = eye_path
    audio_source = processed_source
    voice_meta: dict[str, Any] = {"provider": "original", "preset": "natural", "volume": 1.0}
    requested_voice = voice or project.get("voice") or {}
    if requested_voice and (str(requested_voice.get("preset", "natural")).lower() != "natural" or float(requested_voice.get("volume", 1.0)) != 1.0):
        from recapper.services import voice_rvc
        voice_file = render_dir / "voice-mix.wav"
        try:
            voice_meta = voice_rvc.process(processed_source, voice_file, preset=str(requested_voice.get("preset", "natural")), volume=float(requested_voice.get("volume", 1.0)), provider=str(requested_voice.get("provider", "local")))
            audio_source = voice_file
        except Exception as exc:
            return {"status": "failed", "provider": "ffmpeg", "original_preserved": True, "output": None, "warning": f"Voice processing failed: {str(exc)[:240]}"}
    args: list[str] = ["-i", str(processed_source)]
    if audio_source != processed_source:
        args += ["-i", str(audio_source)]
    audio_input = "1:a" if audio_source != processed_source else "0:a"
    filter_complex: str | None = None
    maps = ["-map", "0:v:0", "-map", f"{audio_input}?" ]
    try:
        duration = ffmpeg.probe(processed_source).get("duration", 0.0)
    except Exception as exc:
        return {"status": "failed", "provider": "ffmpeg", "original_preserved": True, "output": None, "warning": str(exc)[:300]}
    cuts = sorted((item for item in (project.get("edit_plan") or {}).get("cuts", []) if item.get("end", 0) > item.get("start", 0)), key=lambda item: item["start"])
    if cuts and duration > 0:
        keep: list[tuple[float, float]] = []
        cursor = 0.0
        for cut in cuts:
            start, end = max(cursor, float(cut["start"])), min(duration, float(cut["end"]))
            if start > cursor: keep.append((cursor, start))
            cursor = max(cursor, end)
        if cursor < duration: keep.append((cursor, duration))
        if keep:
            parts = []
            for index, (start, end) in enumerate(keep):
                parts += [f"[0:v]trim=start={start:.3f}:end={end:.3f},setpts=PTS-STARTPTS[v{index}]", f"[{audio_input}]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS[a{index}]"]
            joined = "".join(f"[v{i}][a{i}]" for i in range(len(keep)))
            parts.append(f"{joined}concat=n={len(keep)}:v=1:a=1[vout][aout]")
            filter_complex = ";".join(parts)
            maps = ["-map", "[vout]", "-map", "[aout]"]
    vf: list[str] = []
    transcript = project.get("transcript") or {}
    if captions and transcript.get("cues"):
        from recapper.pipeline.transcribe import srt
        subtitle_file = project_dir(project["id"]) / "transcript.srt"
        srt.write(subtitle_file, [srt.Cue(float(c["start"]), float(c["end"]), str(c["text"])) for c in transcript["cues"]])
        subtitle_path = subtitle_file.as_posix().replace(":", "\\:")
        vf.append(f"subtitles={subtitle_path}")
    if vf and not filter_complex:
        args += ["-vf", ",".join(vf)]
    if filter_complex:
        args += ["-filter_complex", filter_complex]
    args += [*maps, "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-c:a", "aac", "-movflags", "+faststart", str(output)]
    try:
        ffmpeg.run_quiet(args)
    except Exception as exc:
        return {"status": "failed", "provider": "ffmpeg", "original_preserved": True, "output": None, "warning": str(exc)[:300]}
    return {"status": "done", "provider": "ffmpeg", "original_preserved": True, "output": str(output.relative_to(project_dir(project["id"]))), "eye_contact": eye_meta, "voice": voice_meta}


@serialized
def delete_project(project_id: str) -> bool:
    path = project_dir(project_id)
    if not path.is_dir():
        return False
    project = get_project(project_id)
    if not project:
        return False
    # Keep the manifest until all media has been removed so partial filesystem
    # failures remain visible and retryable in the project list.
    for child in path.iterdir():
        if child.name == "project.json":
            continue
        if child.is_dir() and not child.is_symlink():
            shutil.rmtree(child)
        else:
            child.unlink()
    (path / "project.json").unlink()
    path.rmdir()
    return True
