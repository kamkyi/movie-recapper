"""StoryMaker API: project storage, local provider fallbacks, review, and rendering plans."""
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from recapper.services import storymaker

router = APIRouter(prefix="/api/story-maker", tags=["story-maker"])


class ProjectIn(BaseModel):
    title: str = Field(default="Untitled YouTube story", max_length=200)
    idea: str = Field(default="", max_length=20_000)


class ProjectPatch(BaseModel):
    title: str | None = None
    idea: str | None = None
    status: str | None = None
    settings: dict[str, Any] | None = None
    scenes: list[dict[str, Any]] | None = None
    edit_plan: dict[str, Any] | None = None
    suggestions: list[dict[str, Any]] | None = None
    bloopers: list[dict[str, Any]] | None = None
    exports: dict[str, Any] | None = None
    voice: dict[str, Any] | None = None


class ScriptGenerateIn(BaseModel):
    idea: str = Field(min_length=1, max_length=20_000)
    tone: str = "Conversational"
    language: str = "English"
    duration: str = "5 minutes"
    style: str = "Personal story"


class RenderIn(BaseModel):
    captions: bool = True
    eye_contact: str = "Off"
    recording_id: str | None = None
    voice: dict[str, Any] = Field(default_factory=dict)


class RefineIn(ScriptGenerateIn):
    provider: str


@router.post("/projects/{project_id}/refine")
def refine(project_id: str, body: RefineIn) -> dict[str, str]:
    _project(project_id)
    if body.provider not in {"ollama", "gemini"} or not body.idea.strip():
        raise HTTPException(400, "Choose Ollama or Gemini and enter a draft.")
    from recapper.llm import registry
    from recapper.llm.base import LLMError
    try:
        reply = registry.complete("Refine the supplied storytelling draft. Preserve its facts and language. Return only the refined dialogue.", body.idea, chosen=body.provider, max_tokens=1800)
        if not reply.text.strip():
            raise LLMError("Refinement returned empty text")
        return {"text": reply.text, "provider": body.provider}
    except LLMError as exc:
        raise HTTPException(502, "Refinement unavailable. Your original draft is unchanged.") from exc


def _project(project_id: str) -> dict[str, Any]:
    try:
        project = storymaker.get_project(project_id)
    except ValueError as exc:
        raise HTTPException(404, "StoryMaker project not found") from exc
    if not project:
        raise HTTPException(404, "StoryMaker project not found")
    return project


@router.get("/projects")
def projects() -> list[dict[str, Any]]:
    return storymaker.list_projects()


@router.post("/projects")
def create(body: ProjectIn) -> dict[str, Any]:
    return storymaker.create_project(body.title, body.idea)


@router.get("/projects/{project_id}")
def get(project_id: str) -> dict[str, Any]:
    return _project(project_id)


@router.put("/projects/{project_id}")
def update(project_id: str, body: ProjectPatch) -> dict[str, Any]:
    _project(project_id)
    return storymaker.update_project(project_id, body.model_dump(exclude_none=True))


@router.post("/projects/{project_id}/generate-script")
def generate_script(project_id: str, body: ScriptGenerateIn) -> dict[str, Any]:
    _project(project_id)
    result: dict[str, Any]
    provider = "mock-local"
    try:
        from recapper.llm.base import parse_json
        from recapper.llm.ollama import OllamaProvider
        from recapper.llm.models import effective
        ollama = OllamaProvider(model=effective("ollama"), thinking=False, context_tokens=2048, keep_alive=0)
        if ollama.configured():
            schema = {"type": "object", "properties": {"title": {"type": "string"}, "scenes": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}, "note": {"type": "string"}}, "required": ["title", "text", "note"]}}}, "required": ["title", "scenes"]}
            raw = ollama.complete("You write concise, factual YouTube storytelling scripts. Do not invent real-world claims; stay within the user's idea.", f"Idea: {body.idea}\nTone: {body.tone}\nLanguage: {body.language}\nDuration: {body.duration}\nStyle: {body.style}", json_schema=schema, max_tokens=1800)
            result = parse_json(raw)
            result["scenes"] = [{**scene, "id": scene.get("id") or storymaker.uuid4().hex} for scene in result.get("scenes", [])]
            provider = "ollama"
        else:
            result = storymaker.mock_script(body.idea, body.tone, body.language, body.duration, body.style)
    except Exception:
        result = storymaker.mock_script(body.idea, body.tone, body.language, body.duration, body.style)
    result["provider"] = provider
    storymaker.update_project(project_id, {"idea": body.idea, "settings": {"tone": body.tone, "language": body.language, "duration": body.duration, "style": body.style}, "title": result.get("title", "Untitled YouTube story"), "scenes": result.get("scenes", [])})
    return result


@router.delete("/projects/{project_id}")
def delete(project_id: str, confirmed: bool = False) -> dict[str, bool]:
    if not confirmed:
        raise HTTPException(400, "Explicit deletion confirmation is required")
    _project(project_id)
    if not storymaker.media_operation_lock.acquire(blocking=False):
        raise HTTPException(409, "A render is running. Retry deletion after it finishes.")
    try:
        if not storymaker.delete_project(project_id):
            raise HTTPException(404, "StoryMaker project not found")
        return {"deleted": True}
    except (RuntimeError, OSError) as exc:
        raise HTTPException(503, f"Project deletion failed; retry is available: {exc}") from exc
    finally:
        storymaker.media_operation_lock.release()


@router.post("/projects/{project_id}/recordings")
async def recording(project_id: str, file: UploadFile = File(...), metadata: str = "{}") -> dict[str, Any]:
    _project(project_id)
    try:
        import json
        details = json.loads(metadata)
    except json.JSONDecodeError as exc:
        raise HTTPException(400, "Recording metadata must be JSON") from exc
    data = await file.read()
    if not data:
        raise HTTPException(400, "Recording is empty")
    return storymaker.save_recording(project_id, file.filename or "recording.webm", data, details)


@router.get("/projects/{project_id}/recordings/{recording_id}")
def recording_file(project_id: str, recording_id: str) -> FileResponse:
    project = _project(project_id)
    entry = next((item for item in project.get("recordings", []) if item.get("id") == recording_id), None)
    if not entry:
        raise HTTPException(404, "Recording not found")
    path = (storymaker.project_dir(project_id) / entry["file"]).resolve()
    root = storymaker.project_dir(project_id).resolve()
    if root not in path.parents or not path.is_file():
        raise HTTPException(404, "Recording not found")
    media_type = "video/mp4" if path.suffix.lower() == ".mp4" else "video/webm"
    return FileResponse(path, media_type=media_type)


@router.post("/projects/{project_id}/transcribe")
def transcribe(project_id: str, recording_id: str | None = None) -> dict[str, Any]:
    project = _project(project_id)
    transcript = storymaker.transcribe_project(project, recording_id)
    storymaker.update_project(project_id, {"transcript": transcript, "status": "Review"})
    return transcript


@router.post("/projects/{project_id}/suggestions")
def suggestions(project_id: str) -> list[dict[str, Any]]:
    project = _project(project_id)
    transcript = project.get("transcript") or storymaker.mock_transcript(project)
    result = storymaker.mock_suggestions(transcript, project.get("scenes", []))
    storymaker.update_project(project_id, {"suggestions": result})
    return result


@router.put("/projects/{project_id}/suggestions")
def decide_suggestions(project_id: str, body: list[dict[str, Any]]) -> dict[str, Any]:
    project = _project(project_id)
    accepted = [item for item in body if item.get("status") == "accepted"]
    rejected = [item for item in body if item.get("status") == "rejected"]
    plan = {
        "cuts": [item for item in accepted if item.get("kind") in {"cut", "pause"}],
        "retakes": [item for item in accepted if item.get("kind") == "retake"],
        "effects": [item for item in accepted if item.get("kind") not in {"cut", "pause", "retake"}],
    }
    storymaker.update_project(project_id, {"suggestions": body, "edit_plan": plan, "status": "Review"})
    return {"accepted": len(accepted), "rejected": len(rejected), "edit_plan": plan}


@router.post("/projects/{project_id}/render")
def render(project_id: str, body: RenderIn | None = None) -> dict[str, Any]:
    project = _project(project_id)
    body = body or RenderIn()
    if not storymaker._recording_path(project, body.recording_id):
        raise HTTPException(409, "No saved recording is available. Return to Record, retry the upload, and then render.")
    if not storymaker.media_operation_lock.acquire(blocking=False):
        raise HTTPException(409, "Another render is running. Retry after it finishes.")
    try:
        project = _project(project_id)
        render_id = storymaker.uuid4().hex
        record = {"projectId": project_id, "renderId": render_id, "createdAt": storymaker._now(), "status": "rendering", "outputFileId": None, "outputFileUrl": None, "provider": "ffmpeg", "original_preserved": True}
        history = [*project.get("renders", []), record]
        storymaker.update_project(project_id, {"render": record, "renders": history, "status": "Processing"})
        try:
            result = storymaker.render_project(project, captions=body.captions, recording_id=body.recording_id, eye_contact=body.eye_contact, voice=body.voice, render_id=render_id)
        except Exception:
            result = {"status": "failed", "warning": "Rendering failed. Retry the render; original footage is preserved."}
        record = {**record, **result, "edit_plan": project.get("edit_plan", {})}
        patch: dict[str, Any] = {}
        if record["status"] == "done":
            record.update(outputFileId=record["output"], outputFileUrl=f"/api/story-maker/projects/{project_id}/rendered?render_id={render_id}")
            patch["latest_successful_render_id"] = render_id
        storymaker.update_project(project_id, {**patch, "render": record, "renders": [*history[:-1], record], "status": "Exported" if record["status"] == "done" else "Review"})
        return record
    finally:
        storymaker.media_operation_lock.release()


@router.get("/projects/{project_id}/renders")
def render_history(project_id: str) -> list[dict[str, Any]]:
    return _project(project_id).get("renders", [])


@router.get("/voice/status")
def voice_status() -> dict[str, Any]:
    from recapper.services import voice_rvc
    return voice_rvc.status()


@router.get("/projects/{project_id}/rendered")
def rendered(project_id: str, render_id: str | None = None) -> FileResponse:
    project = _project(project_id)
    record = next((r for r in project.get("renders", []) if r.get("renderId") == render_id and r.get("projectId") == project_id), None) if render_id else project.get("render")
    if not record or record.get("status") != "done":
        raise HTTPException(404, "Rendered video is not available")
    output = (storymaker.project_dir(project_id) / (record.get("output") or "")).resolve()
    root = storymaker.project_dir(project_id).resolve()
    if root not in output.parents or not output.is_file():
        raise HTTPException(404, "Rendered video is not available")
    return FileResponse(output, media_type="video/mp4", filename=output.name, headers={"Cache-Control": "no-store"})
