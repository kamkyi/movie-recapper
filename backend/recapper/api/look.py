"""The Look tab: live preview of crop/background/logo/text, logo upload, and export."""
import shutil
import tempfile
import threading
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from recapper.core import db
from recapper.core.paths import project_dir
from recapper.pipeline import brand
from recapper.pipeline.options import DEFAULTS, default, out_size
from recapper.pipeline.steps import reframe
from recapper.services import export as exporter
from recapper.services import ffmpeg

router = APIRouter(prefix="/api/projects", tags=["look"])

PREVIEW_SHORT = 360          # preview frames/clips: 360 px short side (360x640 for 9:16)
_bars_cache: dict[tuple[str, int], tuple | None] = {}
_preview_lock = threading.Lock()     # one preview render at a time keeps the Mac responsive


def _project(slug: str) -> db.Project:
    p = db.project_by_slug(slug)
    if not p:
        raise HTTPException(404, f"No project '{slug}'")
    return p


def _bars(src: Path):
    key = (str(src), src.stat().st_mtime_ns)
    if key not in _bars_cache:
        _bars_cache[key] = ffmpeg.detect_bars(src)
    return _bars_cache[key]


class PreviewIn(BaseModel):
    t: float = 0.0               # seconds into the source video
    seconds: float = 0.0         # 0 = one still frame; >0 = a short MP4
    options: dict = {}           # unsaved Look settings (override the project's config)


def render_sample(p: db.Project, t: float, seconds: float, options: dict) -> Path:
    """Cut a short piece of the source at t and run it through the real reframe code."""
    unknown = [k for k in options if k not in DEFAULTS]
    if unknown:
        raise ValueError(f"Unknown settings: {', '.join(unknown)}")
    o = {k: options.get(k, p.config.get(k, default(k))) for k in reframe.KEYS}
    src = Path(p.source_path)
    dur = p.meta.get("duration") or ffmpeg.duration(src)
    length = max(1.0, min(float(seconds) or 1.0, 10.0))
    t = max(0.0, min(float(t), max(0.0, dur - length)))
    root = project_dir(p.slug)
    work = Path(tempfile.mkdtemp(prefix="look-", dir=root))
    piece = work / "piece.mp4"
    ffmpeg.run_quiet(["-ss", f"{t:.2f}", "-i", str(src), "-t", f"{length:.2f}", "-map", "0:v:0", "-map", "0:a:0?",
                      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "18", "-c:a", "aac", str(piece)])
    out_w, out_h = out_size(o["ratio"], PREVIEW_SHORT)
    if o["subtitle_cover"] != "crop_band":
        o["_bars"] = _bars(src)          # detect once on the whole film, not on the 1 s piece
    else:
        o["_bars"] = None
    codec = ffmpeg.video_codec_args("libx264", 80, preview=True)
    dst = work / "look.mp4"
    reframe.render_one(piece, dst, o, out_w, out_h, codec, lambda *_: None, root, work)
    return dst


def _clean(path: Path) -> None:
    shutil.rmtree(path.parent, ignore_errors=True)


@router.post("/{slug}/look/preview")
async def look_preview(slug: str, body: PreviewIn):
    p = _project(slug)

    def work():
        with _preview_lock:
            clip = render_sample(p, body.t, body.seconds, body.options)
            try:
                if body.seconds > 0:
                    keep = project_dir(slug) / "brand" / "look_preview.mp4"
                    keep.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(clip, keep)
                    return None
                jpg = clip.with_suffix(".jpg")
                ffmpeg.run_quiet(["-ss", "0.4", "-i", str(clip), "-frames:v", "1", "-q:v", "3", str(jpg)])
                return jpg.read_bytes()
            finally:
                _clean(clip)

    try:
        data = await run_in_threadpool(work)
    except (ValueError, RuntimeError, ffmpeg.FFmpegError) as e:
        raise HTTPException(400, str(e)[:400]) from e
    if data is None:
        return {"clip": "brand/look_preview.mp4"}
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{slug}/look/source-frame")
async def source_frame(slug: str, t: float = 0.0):
    """A plain frame of the source (for placing the subtitle band)."""
    p = _project(slug)

    def work():
        with tempfile.TemporaryDirectory() as d:
            jpg = Path(d) / "f.jpg"
            ffmpeg.run_quiet(["-ss", f"{max(0.0, t):.2f}", "-i", p.source_path, "-frames:v", "1",
                              "-vf", "scale=640:-2", "-q:v", "3", str(jpg)])
            return jpg.read_bytes()

    try:
        data = await run_in_threadpool(work)
    except ffmpeg.FFmpegError as e:
        raise HTTPException(400, str(e)[:300]) from e
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ logo

MAX_LOGO = 10 * 1024 * 1024


def _frames(path: Path) -> int:
    import subprocess
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                          "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True)
    try:
        return int(out.stdout.strip().split(",")[0])
    except ValueError:
        return 0


def _save_logo(src: Path, folder: Path) -> None:
    """An animated GIF is kept as logo.gif (it loops in the video); anything else becomes logo.png."""
    folder.mkdir(parents=True, exist_ok=True)
    animated = src.suffix.lower() == ".gif" and _frames(src) > 1
    for name in brand.LOGO_FILES:
        (folder / name).unlink(missing_ok=True)
    if animated:
        shutil.copyfile(src, folder / "logo.gif")
    else:   # normalise any still image to PNG with alpha; also proves it really is an image
        ffmpeg.run_quiet(["-i", str(src), "-frames:v", "1", "-vf", "scale='min(1024,iw)':-2,format=rgba",
                          str(folder / "logo.png")])


@router.post("/{slug}/logo")
async def upload_logo(slug: str, file: UploadFile = File(...), as_default: bool = False) -> dict:
    _project(slug)
    data = await file.read(MAX_LOGO + 1)
    if len(data) > MAX_LOGO:
        raise HTTPException(400, "Logo must be under 10 MB")
    root = project_dir(slug)
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        raise HTTPException(400, "Use a PNG, JPG, WebP or GIF image")

    def work():
        tmp = root / "brand" / f".upload{suffix}"
        tmp.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(data)
        try:
            if _frames(tmp) < 1:
                raise ffmpeg.FFmpegError("not an image")
            _save_logo(tmp, root / "brand")
            if as_default:
                _save_logo(tmp, brand.global_brand_dir())
        finally:
            tmp.unlink(missing_ok=True)
        db.update_project(slug, config={"logo": True})

    try:
        await run_in_threadpool(work)
    except ffmpeg.FFmpegError as e:
        raise HTTPException(400, "That file is not an image ffmpeg can read") from e
    return logo_info(slug)


def logo_info(slug: str) -> dict:
    own = brand.find_logo(project_dir(slug) / "brand")
    shown = brand.logo_file(project_dir(slug))
    return {"project_logo": own is not None, "default_logo": brand.global_logo() is not None,
            "has_logo": shown is not None, "animated": brand.is_animated(shown)}


@router.get("/{slug}/logo/info")
async def get_logo_info(slug: str) -> dict:
    _project(slug)
    return logo_info(slug)


@router.get("/{slug}/logo")
async def get_logo(slug: str):
    _project(slug)
    path = brand.logo_file(project_dir(slug))
    if not path:
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "no-store"})


@router.delete("/{slug}/logo")
async def delete_logo(slug: str) -> dict:
    _project(slug)
    for name in brand.LOGO_FILES:
        (project_dir(slug) / "brand" / name).unlink(missing_ok=True)
    return logo_info(slug)


# ------------------------------------------------------------------ export

class ExportIn(BaseModel):
    which: str = "final"          # final | preview
    dest: str | None = None       # a folder; omitted = open the system folder picker (macOS / Linux)


@router.post("/{slug}/export")
async def export(slug: str, body: ExportIn) -> dict:
    p = _project(slug)
    name = {"final": "recap_final.mp4", "preview": "recap_preview.mp4"}.get(body.which)
    if not name:
        raise HTTPException(400, "which must be final or preview")
    src = project_dir(slug) / name
    if not src.is_file():
        raise HTTPException(409, "Nothing to export yet: make the recap first")
    folder: Path | None
    if body.dest:
        folder = Path(body.dest).expanduser()
    else:
        try:
            folder = await run_in_threadpool(exporter.choose_folder, db.get_setting("export_dir"))
        except exporter.PickerUnavailable as e:
            return {"ok": False, "need_path": True, "error": str(e),
                    "default_dir": str(exporter.default_folder(db.get_setting("export_dir")))}
        if folder is None:
            return {"ok": False, "cancelled": True}
    title = f"{p.name} recap" if body.which == "final" else f"{p.name} preview"
    try:
        dst = await run_in_threadpool(exporter.export, src, folder, title)
    except (FileNotFoundError, PermissionError, OSError) as e:
        raise HTTPException(400, str(e)) from e
    return {"ok": True, "path": str(dst), "bytes": dst.stat().st_size}


class RevealIn(BaseModel):
    path: str


@router.post("/{slug}/export/reveal")
async def reveal(slug: str, body: RevealIn) -> dict:
    _project(slug)
    path = Path(body.path)
    if not path.is_file() or path.suffix.lower() != ".mp4":
        raise HTTPException(404)
    exporter.reveal(path)
    return {"ok": True}


@router.get("/export/last-dir")
async def last_dir() -> dict:
    return {"dir": db.get_setting("export_dir")}
