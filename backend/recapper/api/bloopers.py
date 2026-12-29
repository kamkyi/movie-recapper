"""Bloopers & Outtakes API. Decisions are always separate from raw recordings."""
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from recapper.services import bloopers, storymaker

router = APIRouter(prefix="/api/story-maker", tags=["bloopers"])


def project(project_id: str) -> dict[str, Any]:
    value = storymaker.get_project(project_id)
    if not value:
        raise HTTPException(404, "StoryMaker project not found")
    return value


class ClipsIn(BaseModel):
    clips: list[dict[str, Any]]


class ExportIn(BaseModel):
    vertical: bool = False
    recording_id: str | None = None


@router.post("/projects/{project_id}/bloopers/analyze")
def analyze(project_id: str) -> list[dict[str, Any]]:
    value = project(project_id)
    clips = bloopers.analyze(value)
    storymaker.update_project(project_id, {"bloopers": clips})
    return clips


@router.get("/projects/{project_id}/bloopers")
def get(project_id: str) -> list[dict[str, Any]]:
    return project(project_id).get("bloopers", [])


@router.put("/projects/{project_id}/bloopers")
def update(project_id: str, body: ClipsIn) -> dict[str, int]:
    project(project_id)
    storymaker.update_project(project_id, {"bloopers": body.clips})
    return {"saved": len(body.clips), "approved": sum(1 for clip in body.clips if clip.get("included"))}


@router.post("/projects/{project_id}/bloopers/export")
def export(project_id: str, body: ExportIn | None = None) -> dict[str, Any]:
    value = project(project_id)
    body = body or ExportIn()
    result = bloopers.render(value, value.get("bloopers", []), body.vertical, body.recording_id)
    key = "bloopers_vertical" if body.vertical else "bloopers"
    existing = value.get("exports", {})
    storymaker.update_project(project_id, {"exports": {**existing, key: result}})
    return result


@router.get("/projects/{project_id}/bloopers/file")
def file(project_id: str, vertical: bool = False) -> FileResponse:
    value = project(project_id)
    result = (value.get("exports", {}) or {}).get("bloopers_vertical" if vertical else "bloopers", {})
    output = (storymaker.project_dir(project_id) / (result.get("output") or "")).resolve()
    root = storymaker.project_dir(project_id).resolve()
    if root not in output.parents or not output.is_file():
        raise HTTPException(404, "Bloopers export is not available")
    return FileResponse(output, media_type="video/mp4", filename=output.name)
