from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import select

from recapper.core import db
from recapper.core.paths import project_dir
from recapper.jobs.runner import job_dict, runner
from recapper.pipeline.transcribe import srt
from recapper.services import projects

router = APIRouter(prefix="/api/projects", tags=["projects"])


def _get(slug: str) -> db.Project:
    p = db.project_by_slug(slug)
    if not p:
        raise HTTPException(404, f"No project '{slug}'")
    return p


@router.get("")
async def list_projects() -> list[dict]:
    return [projects.to_dict(p) for p in projects.all_projects()]


class RegisterIn(BaseModel):
    path: str
    name: str | None = None


@router.post("/register")
async def register(body: RegisterIn) -> dict:
    """Use a video where it is (no copy): good for big files already on disk."""
    path = Path(body.path)
    try:
        p = await run_in_threadpool(projects.create, body.name or path.stem, path)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return projects.to_dict(p)


@router.post("/upload")
async def upload(file: UploadFile = File(...), name: str = Form("")) -> dict:
    if not file.filename or Path(file.filename).suffix.lower() not in projects.VIDEO_EXT:
        raise HTTPException(400, "Please upload a video file")
    try:
        p = await run_in_threadpool(projects.save_upload, name or Path(file.filename).stem, file.filename, file.file)
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    return projects.to_dict(p)


@router.get("/{slug}")
async def get_project(slug: str) -> dict:
    return projects.to_dict(_get(slug))


@router.get("/{slug}/thumb")
async def thumb(slug: str):
    path = project_dir(slug) / "thumbs" / "cover.jpg"
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


@router.get("/{slug}/video")
async def video(slug: str):
    """The source video, with Range support so the browser can seek."""
    p = _get(slug)
    return FileResponse(p.source_path)


@router.get("/{slug}/recap")
async def recap_video(slug: str):
    path = project_dir(slug) / "recap_final.mp4"
    if not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


# ----------------------------------------------------------------------- jobs

class JobIn(BaseModel):
    steps: list[str]
    params: dict = {}


@router.post("/{slug}/jobs")
async def start_job(slug: str, body: JobIn) -> dict:
    p = _get(slug)
    try:
        return await run_in_threadpool(runner.submit, p.id, body.steps, body.params)
    except KeyError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/{slug}/jobs")
async def list_jobs(slug: str) -> list[dict]:
    p = _get(slug)
    with db.session() as s:
        jobs = list(s.exec(select(db.Job).where(db.Job.project_id == p.id).order_by(db.Job.id.desc()).limit(20)))
        out = []
        for j in jobs:
            runs = list(s.exec(select(db.StepRun).where(db.StepRun.job_id == j.id).order_by(db.StepRun.position)))
            out.append(job_dict(j, runs))
    return out


def _job_of(slug: str, job_id: int) -> db.Job:
    p = _get(slug)
    with db.session() as s:
        job = s.get(db.Job, job_id)
    if not job or job.project_id != p.id:
        raise HTTPException(404, "No such job")
    return job


@router.post("/{slug}/jobs/{job_id}/cancel")
async def cancel_job(slug: str, job_id: int) -> dict:
    _job_of(slug, job_id)
    return {"cancelled": runner.cancel(job_id)}


@router.post("/{slug}/jobs/{job_id}/pause")
async def pause_job(slug: str, job_id: int) -> dict:
    _job_of(slug, job_id)
    return {"paused": runner.pause(job_id)}


@router.post("/{slug}/jobs/{job_id}/resume")
async def resume_job(slug: str, job_id: int) -> dict:
    _job_of(slug, job_id)
    return {"resumed": runner.resume(job_id)}


@router.post("/{slug}/jobs/{job_id}/stop")
async def stop_job(slug: str, job_id: int) -> dict:
    """Finish the current step, then stop. 'Continue' picks up from there."""
    _job_of(slug, job_id)
    return {"stopping": runner.stop(job_id)}


@router.post("/{slug}/jobs/{job_id}/continue")
async def continue_job(slug: str, job_id: int) -> dict:
    _job_of(slug, job_id)
    job = await run_in_threadpool(runner.continue_job, job_id)
    if job is None:
        raise HTTPException(409, "Nothing left to continue")
    return job


# ----------------------------------------------------------------------- delete

@router.get("/{slug}/delete-info")
async def delete_info(slug: str) -> dict:
    return await run_in_threadpool(projects.delete_plan, _get(slug))


@router.delete("/{slug}")
async def delete_project(slug: str, delete_source: bool = False) -> dict:
    _get(slug)
    try:
        return await run_in_threadpool(lambda: projects.delete(slug, delete_source=delete_source))
    except projects.DeleteRefused as e:
        raise HTTPException(409, str(e)) from e


# ----------------------------------------------------------------------- SRT

class CueIn(BaseModel):
    start: float
    end: float
    text: str


@router.get("/{slug}/srt")
async def get_srt(slug: str) -> dict:
    p = _get(slug)
    rel = p.files.get("srt")
    path = project_dir(slug) / rel if rel else None
    if not path or not path.is_file():
        return {"file": None, "cues": []}
    return {"file": rel, "cues": [c.to_dict() for c in srt.read(path)]}


@router.put("/{slug}/srt")
async def put_srt(slug: str, cues: list[CueIn]) -> dict:
    p = _get(slug)
    rel = p.files.get("srt")
    if not rel:
        raise HTTPException(400, "This project has no SRT yet")
    for c in cues:
        if c.end <= c.start:
            raise HTTPException(400, f"Cue at {srt.format_time(c.start)} ends before it starts")
    path = project_dir(slug) / rel
    orig = path.with_name(path.stem + ".orig.srt")
    if path.is_file() and not orig.exists():
        path.replace(orig)          # keep the engine's original output once
    srt.write(path, sorted((srt.Cue(c.start, c.end, c.text) for c in cues), key=lambda c: c.start))
    return {"file": rel, "saved": len(cues)}
