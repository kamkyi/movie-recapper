"""Create projects and describe them for the API."""
import json
import shutil
from pathlib import Path

from sqlmodel import select

from recapper.core import db
from recapper.core.paths import ensure_project_dirs, project_dir, projects_dir, unique_slug
from recapper.pipeline.steps._util import list_videos
from recapper.services import ffmpeg

VIDEO_EXT = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".m4v", ".ts"}


def create(name: str, source: Path, *, slug: str | None = None, files: dict | None = None,
           config: dict | None = None) -> db.Project:
    source = source.expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(f"No such file: {source}")
    if source.suffix.lower() not in VIDEO_EXT:
        raise ValueError(f"Not a video file: {source.name}")
    info = ffmpeg.probe(source)
    if not info["video"]:
        raise ValueError(f"{source.name} has no video stream")
    slug = slug or unique_slug(name)
    root = ensure_project_dirs(slug)
    thumb = root / "thumbs" / "cover.jpg"
    try:
        ffmpeg.thumbnail(source, thumb, at=max(1.0, info["duration"] * 0.1))
    except ffmpeg.FFmpegError:
        pass
    with db.session() as s:
        p = db.Project(slug=slug, name=name, source_path=str(source), meta_json=json.dumps(info),
                       files_json=json.dumps(files or {}), config_json=json.dumps(config or {}))
        s.add(p)
        s.commit()
        s.refresh(p)
        return p


def save_upload(name: str, filename: str, stream) -> db.Project:
    slug = unique_slug(name)
    dest = ensure_project_dirs(slug) / "source" / Path(filename).name
    partial = dest.with_name(f".{dest.name}.partial")
    with partial.open("wb") as f:
        shutil.copyfileobj(stream, f, length=8 * 1024 * 1024)
    partial.replace(dest)
    return create(name, dest, slug=slug)


def register_demo() -> db.Project | None:
    """Add data/projects/demo (moved from whisper/) to the database once, with its existing files."""
    root = project_dir("demo")
    src = root / "source" / "movie.mp4"
    if db.get_setting("demo_deleted") == "1" or db.project_by_slug("demo") or not src.is_file():
        return None
    files = {}
    if (root / "audio" / "output.wav").is_file():
        files["wav"] = "audio/output.wav"
    if (root / "srt" / "output.srt").is_file():
        files["srt"] = "srt/output.srt"
    if (root / "recap_final.mp4").is_file():
        files["recap"] = "recap_final.mp4"
    config = {}
    legacy_cut = Path(__file__).resolve().parents[3] / "legacy" / "scripts" / "cut_clips.sh"
    if legacy_cut.is_file():
        from recapper.pipeline.steps.cut import parse_clip_list
        config["clips"] = parse_clip_list(legacy_cut.read_text())
    return create("Demo (from whisper/)", src, slug="demo", files=files, config=config)


def to_dict(p: db.Project) -> dict:
    root = project_dir(p.slug)
    files = {role: rel for role, rel in p.files.items() if (root / rel).exists()}
    counts = {d: len(list_videos(root / d)) for d in ("clips", "vertical", "final", "recap_parts")}
    counts["narration"] = len(list((root / "narration").glob("*.mp3"))) if (root / "narration").is_dir() else 0
    meta = p.meta
    return {
        "id": p.id, "slug": p.slug, "name": p.name, "source_path": p.source_path,
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "meta": {k: v for k, v in meta.items() if k != "cloud_chunks"},
        "cloud_chunks": len(meta.get("cloud_chunks") or []),
        "files": files, "counts": counts, "config": p.config,
        "has_thumb": (root / "thumbs" / "cover.jpg").is_file(),
        "has_narration_text": (root / "narration.txt").is_file(),
        "has_extras": (root / "extras.json").is_file(),
        "has_broll": any((root / "broll").glob("*.mp4")),
        "has_plan": (root / "plan.json").is_file(),
        "has_scenes": (root / "scenes.json").is_file(),
        "has_story_check": (root / "story_check.json").is_file(),
        "has_stranger_read": (root / "stranger_read.json").is_file(),
        "has_preview": (root / "recap_preview.mp4").is_file(),
        "has_final": (root / "recap_final.mp4").is_file(),
        "source_inside": _inside(Path(p.source_path), root),
        "job": active_job(p.id),
        "stage": stage(p, root),
    }


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


ANALYZE_STEPS = {"extract_audio", "transcribe", "scenes", "look_scenes", "story_check", "plan", "write_narration",
                 "explain"}


def active_job(project_id: int) -> dict | None:
    """The project's queued, running or paused job, if any: {id, status, kind}."""
    with db.session() as s:
        job = s.exec(select(db.Job).where(db.Job.project_id == project_id,
                                          db.Job.status.in_(["queued", "running", "paused"]))
                     .order_by(db.Job.id.desc())).first()
        if not job:
            return None
        names = [r.name for r in s.exec(select(db.StepRun).where(db.StepRun.job_id == job.id))]
    kind = "analyze" if names and all(n in ANALYZE_STEPS for n in names) else "render"
    return {"id": job.id, "status": job.status, "kind": kind}


def stage(p: db.Project, root: Path) -> str:
    """new | analyzing | ready | rendering | done (for the project card badge)."""
    job = active_job(p.id)
    if job:
        return "analyzing" if job["kind"] == "analyze" else "rendering"
    if (root / "recap_final.mp4").is_file():
        return "done"
    if (root / "plan.json").is_file() or p.config.get("clips"):
        return "ready"
    return "new"


def delete_plan(p: db.Project) -> dict:
    """What deleting would remove: sizes, for the confirm dialog."""
    root = project_dir(p.slug)
    size = sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) if root.is_dir() else 0
    src = Path(p.source_path)
    inside = _inside(src, root)
    return {"folder": str(root), "folder_bytes": size, "source": str(src), "source_inside": inside,
            "source_bytes": src.stat().st_size if src.is_file() else 0}


class DeleteRefused(Exception):
    pass


def delete(slug: str, *, delete_source: bool = False) -> dict:
    """Remove a project: its whole folder, its database rows, and (if asked) an outside source file."""
    p = db.project_by_slug(slug)
    if p is None:
        raise FileNotFoundError(slug)
    if active_job(p.id):
        raise DeleteRefused("A job is still running for this project. Cancel it first.")
    base = projects_dir().resolve()
    root = project_dir(slug).resolve()
    if root.parent != base:                      # never rmtree anything but data/projects/<slug>
        raise DeleteRefused(f"Refusing to delete {root}: not a project folder")
    plan = delete_plan(p)
    src = Path(p.source_path)
    removed_source = False
    if delete_source and not plan["source_inside"] and src.is_file():
        src.unlink()
        removed_source = True
    if root.is_dir():
        shutil.rmtree(root)
    from sqlmodel import delete as sql_delete
    with db.session() as s:   # children first: the foreign keys are enforced
        job_ids = list(s.exec(select(db.Job.id).where(db.Job.project_id == p.id)))
        if job_ids:
            s.exec(sql_delete(db.StepRun).where(db.StepRun.job_id.in_(job_ids)))
            s.exec(sql_delete(db.Job).where(db.Job.id.in_(job_ids)))
        s.exec(sql_delete(db.Project).where(db.Project.id == p.id))
        s.commit()
    if slug == "demo":
        db.set_setting("demo_deleted", "1")
    return {"deleted": slug, "freed_bytes": plan["folder_bytes"] + (plan["source_bytes"] if removed_source else 0),
            "removed_source": removed_source}


def all_projects() -> list[db.Project]:
    with db.session() as s:
        return list(s.exec(select(db.Project).order_by(db.Project.created_at.desc())))
