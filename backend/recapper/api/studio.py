"""Lip Sync Studio render jobs and optional script drafting."""

from pathlib import Path
import shutil
import threading
from typing import Literal
from urllib.parse import urlparse
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, BackgroundTasks, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from recapper.core import secrets
from recapper.core.config import get_settings
from recapper.llm import models, registry, tasks
from recapper.llm.base import LLMError, parse_json
from recapper.llm.ollama import OllamaProvider
from recapper.pipeline import film
from recapper.pipeline.options import RATIOS
from recapper.pipeline.story import load_json, save_json
from recapper.services import lip_sync

router = APIRouter(prefix="/api/studio", tags=["studio"])
_lock = threading.Lock()
_active: Path | None = None
MAX_PHOTO = 16 * 1024 * 1024
MAX_VOICE = 40 * 1024 * 1024
BURMESE_WRITER = "qwen3:0.6b"


def _renders() -> Path:
    return get_settings().data_dir / "studio" / "renders"


def _status(root: Path) -> dict:
    data = load_json(root / "status.json")
    if not data:
        raise HTTPException(404, "Render not found")
    if data["status"] in {"queued", "running"} and _active != root:
        data = {**data, "status": "failed", "message": "The server stopped during this render. Start a new render."}
    return data


def _writer_configured(name: str) -> bool:
    if name == "ollama" and urlparse(get_settings().ollama_host).hostname not in ("localhost", "127.0.0.1", "::1"):
        return False
    return registry.PROVIDERS[name].configured()


@router.get("/options")
def studio_options() -> dict:
    return {
        "local": lip_sync.local_engine() is not None,
        "cloud": secrets.get("did_api_key") is not None,
        "local_voice": shutil.which("espeak-ng") is not None,
        "gemini_voice": secrets.get("gemini_api_key") is not None,
        "languages": lip_sync.LANGUAGES,
        "writers": {name: _writer_configured(name) for name in ("ollama", "gemini", "claude", "openai")},
        "ratios": list(RATIOS),
        "looks": list(film.LOOKS), "motions": list(film.MOTIONS), "overlays": ["none", *film.names()],
    }


class DraftIn(BaseModel):
    brief: str = Field(min_length=1, max_length=2500)
    provider: Literal["ollama", "gemini", "claude", "openai"] = "ollama"
    platform: Literal["TikTok", "YouTube Shorts", "Facebook Reels"] = "TikTok"
    seconds: Literal[15, 30, 60] = 30
    language: str = "my"


def _writing_provider(body: DraftIn):
    if body.provider != "ollama":
        return None
    name = models.effective("ollama")
    if body.language == "my" and not models.pinned("ollama") and BURMESE_WRITER in models.list_models("ollama"):
        name = BURMESE_WRITER
    return {"ollama": OllamaProvider(model=name, thinking=False if name.startswith("qwen3:") else None,
                                     context_tokens=2048 if len(body.brief) <= 800 else 4096, keep_alive=0)}


@router.post("/draft")
def draft(body: DraftIn) -> dict:
    language = lip_sync.LANGUAGES.get(body.language)
    if not language or not body.brief.strip():
        raise HTTPException(400, "Choose a language and enter a title, brief or draft.")
    if not _writer_configured(body.provider):
        raise HTTPException(400, "Set up the chosen writing provider in Settings.")
    try:
        script_hint = " Use Burmese Unicode script (မြန်မာစာ)." if body.language == "my" else ""
        reply = registry.complete(
            "Write original dialogue for one speaker. Open with a concrete hook, keep sentences short and end with a payoff. "
            "Return only the words to speak. Skip headings, shot notes, formatting, and unverifiable claims." + script_hint,
            f"Write natural spoken {language} for a {body.seconds}-second {body.platform} video.\n\nBrief:\n{body.brief}",
            max_tokens={15: 340, 30: 560, 60: 960}[body.seconds], chosen=body.provider, providers=_writing_provider(body),
        )
    except LLMError as exc:
        raise HTTPException(502, str(exc)) from exc
    text = reply.text.strip()[:2500]
    if not text:
        raise HTTPException(502, "The writing model returned an empty draft.")
    if body.language == "my" and not any("\u1000" <= letter <= "\u102a" for letter in text):
        raise HTTPException(422, "The chosen model returned no Burmese dialogue. Try another writing model or paste a script.")
    return {"dialogue": text, "model": reply.model}


def _portrait_note(photo: bytes) -> str:
    import cv2
    import numpy as np

    vision_model = tasks.providers("scenes")["ollama"].model()
    if not vision_model:
        return ""
    provider = OllamaProvider(model=vision_model, vision_only=True, context_tokens=2048, keep_alive=0)
    image = cv2.imdecode(np.frombuffer(photo, np.uint8), cv2.IMREAD_REDUCED_COLOR_4)
    if image is None:
        return ""
    height, width = image.shape[:2]
    if max(height, width) > 768:
        scale = 768 / max(height, width)
        image = cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)
    ok, jpeg = cv2.imencode(".jpg", image)
    if not ok:
        return ""
    try:
        return registry.complete(
            "Describe the image's lighting, colors and framing in one sentence. Skip identity and demographic guesses.",
            "What visible visual qualities should a video editor account for?", images=[jpeg.tobytes()],
            providers={"ollama": provider}, chosen="ollama", max_tokens=160,
        ).text.strip()[:400]
    except LLMError:
        return ""


def _edit_plan(body: DraftIn, photo: bytes) -> dict:
    language = lip_sync.LANGUAGES.get(body.language)
    if not language or not body.brief.strip():
        raise HTTPException(400, "Add dialogue before suggesting edits.")
    if not _writer_configured(body.provider):
        raise HTTPException(400, "Set up the chosen writing provider in Settings.")
    photo_note = _portrait_note(photo) if body.provider == "ollama" and photo else ""
    choices = ["none", *film.names()]
    fields = {"look": {"type": "string", "enum": list(film.LOOKS)},
              "motion": {"type": "string", "enum": list(film.MOTIONS)},
              "overlay": {"type": "string", "enum": choices}, "cutaway": {"type": "string"},
              "broll": {"type": "string"}, "position": {"type": "integer", "minimum": 0, "maximum": 90}}
    schema = {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}
    try:
        reply = registry.complete(
            "Design one short talking-portrait video. Use restrained color and movement. Pick one cutaway at an appropriate "
            "percentage of the speech, write a short headline for it, and suggest one generic shot a user could supply as B-roll. "
            "Use 'none' for the overlay when a clean frame suits the script. Return only the requested JSON.",
            f"Platform: {body.platform}. The headline and shot description should be in {language}.\n"
            f"Portrait lighting and framing: {photo_note or 'unspecified'}\nDialogue:\n{body.brief}",
            schema, max_tokens=500, chosen=body.provider, providers=_writing_provider(body),
        )
        data = parse_json(reply.text)
        style = film.clean_design(data)
        if style["overlay"] not in choices:
            style["overlay"] = "none"
        return {**style, "cutaway": str(data["cutaway"]).strip()[:90], "broll": str(data["broll"]).strip()[:220],
                "position": max(0, min(90, int(data["position"]))), "model": reply.model, "used_portrait": bool(photo_note)}
    except (LLMError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "The selected model did not return a usable edit plan.") from exc


@router.post("/edit-plan")
async def edit_plan(payload: str = Form(..., max_length=12000), portrait: UploadFile | None = None) -> dict:
    try:
        body = DraftIn.model_validate_json(payload)
    except ValueError as exc:
        raise HTTPException(400, "Choose valid edit planning options.") from exc
    photo = await portrait.read(MAX_PHOTO + 1) if portrait and body.provider == "ollama" else b""
    if len(photo) > MAX_PHOTO:
        raise HTTPException(413, "Use a portrait up to 16 MB.")
    return await run_in_threadpool(_edit_plan, body, photo)


async def _copy(upload: UploadFile, destination: Path, limit: int) -> None:
    if upload.size is not None and not 0 < upload.size <= limit:
        raise HTTPException(413, f"Use a file up to {limit // (1024 * 1024)} MB.")
    total = 0
    with destination.open("wb") as out:
        while chunk := await upload.read(256 * 1024):
            total += len(chunk)
            if total > limit:
                raise HTTPException(413, f"Use a file up to {limit // (1024 * 1024)} MB.")
            out.write(chunk)
    if not total:
        raise HTTPException(400, "The uploaded file is empty.")


def _work(root: Path, settings: lip_sync.RenderOptions) -> None:
    global _active

    def update(status: str, progress: float, message: str) -> None:
        save_json(root / "status.json", {"id": root.name, "status": status, "progress": progress, "message": message,
                                        "ratio": settings.ratio, "captions": settings.captions})

    try:
        lip_sync.render(root, settings, lambda progress, message: update("running", progress, message))
        update("done", 1, "Video ready")
    except Exception as exc:
        if isinstance(exc, httpx.HTTPError):
            message = "The selected cloud service could not be reached or returned an incomplete file."
        elif isinstance(exc, OSError):
            message = exc.strerror or "A file operation failed."
        else:
            message = str(exc)
        for name in secrets.all_values():
            message = message.replace(name, "[key]")
        update("failed", 0, message[:900] or "Render failed")
    finally:
        try:
            for name in ("portrait.input", "portrait.jpg", "voice.input", "speech-raw.wav", "speech.wav", "phrase.wav",
                         "animated.mp4", "captions.ass", "render.partial.mp4", "broll.input", "overlay.gif", "cutaway.ass"):
                (root / name).unlink(missing_ok=True)
        finally:
            _active = None
            _lock.release()


@router.post("/renders", status_code=202)
async def start_render(background: BackgroundTasks, portrait: UploadFile, recording: UploadFile | None = None,
                       dialogue: str = Form("", max_length=2500), language: str = Form("my"),
                       engine: Literal["local", "cloud"] = Form("local"),
                       speech: Literal["local", "recording", "gemini"] = Form("local"),
                       ratio: str = Form("9:16"), captions: bool = Form(True), cloud_allowed: bool = Form(False),
                       look: str = Form("off"), motion: str = Form("none"), overlay: str = Form("none"),
                       cutaway: str = Form("", max_length=90), cutaway_at: int = Form(50, ge=0, le=90),
                       broll: UploadFile | None = None, gif: UploadFile | None = None) -> dict:
    global _active
    dialogue = dialogue.strip()
    if language not in lip_sync.LANGUAGES or ratio not in RATIOS:
        raise HTTPException(400, "Choose a valid language and aspect ratio.")
    if look not in film.LOOKS or motion not in film.MOTIONS or overlay not in {"none", *film.names()}:
        raise HTTPException(400, "Choose available look, motion and overlay presets.")
    if speech == "recording" and recording is None:
        raise HTTPException(400, "Choose a voice recording.")
    if speech != "recording" and not dialogue:
        raise HTTPException(400, "Enter dialogue for the voice to read.")
    if engine == "local" and not lip_sync.local_engine():
        raise HTTPException(409, "Run ./recap setup lip-sync to install the local engine.")
    if engine == "cloud" and (not cloud_allowed or not secrets.get("did_api_key")):
        raise HTTPException(400, "Set up D-ID and confirm the photo and speech upload.")
    if speech == "gemini" and not secrets.get("gemini_api_key"):
        raise HTTPException(400, "Add a Gemini key to generate speech with Gemini.")
    if speech == "local" and not shutil.which("espeak-ng"):
        raise HTTPException(409, "Install eSpeak NG or choose a voice recording.")
    if not _lock.acquire(blocking=False):
        raise HTTPException(409, "A Studio video is already rendering. Try again when it finishes.")
    root = _renders() / uuid4().hex
    try:
        root.mkdir(parents=True)
        await _copy(portrait, root / "portrait.input", MAX_PHOTO)
        if recording is not None and speech == "recording":
            await _copy(recording, root / "voice.input", MAX_VOICE)
        if broll is not None:
            await _copy(broll, root / "broll.input", 60 * 1024 * 1024)
        if gif is not None:
            if await gif.read(6) not in (b"GIF87a", b"GIF89a"):
                raise HTTPException(400, "Choose a valid GIF overlay.")
            await gif.seek(0)
            await _copy(gif, root / "overlay.gif", 12 * 1024 * 1024)
        job = {"id": root.name, "status": "queued", "progress": 0, "message": "Queued", "ratio": ratio, "captions": captions}
        save_json(root / "status.json", job)
        _active = root
        background.add_task(_work, root, lip_sync.RenderOptions(engine, speech, language, dialogue, ratio, captions,
                                                               look, motion, overlay, cutaway.strip(), cutaway_at))
        return job
    except BaseException:
        shutil.rmtree(root, ignore_errors=True)
        _lock.release()
        raise


@router.get("/renders/{job_id}")
def render_status(job_id: UUID) -> dict:
    return _status(_renders() / job_id.hex)


@router.get("/renders/{job_id}/{asset}")
def render_file(job_id: UUID, asset: Literal["video", "download", "captions"]):
    root = _renders() / job_id.hex
    if _status(root)["status"] != "done":
        raise HTTPException(404, "Render is not ready")
    filename = "captions.srt" if asset == "captions" else "render.mp4"
    path = root / filename
    if not path.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(path, media_type="application/x-subrip" if asset == "captions" else "video/mp4",
                        filename=f"lip-sync-{job_id.hex[:8]}.{path.suffix[1:]}" if asset != "video" else None)
