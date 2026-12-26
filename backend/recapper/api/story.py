"""Project config, story/plan data, narration editing, results and file serving."""
from pathlib import Path
import shutil
import tempfile

from fastapi.concurrency import run_in_threadpool
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from recapper.core import db
from recapper.core.paths import project_dir
from recapper.llm import registry
from recapper.pipeline import extras, film, options, voice
from recapper.pipeline.base import get_step
from recapper.pipeline.options import DEFAULTS, GLOBAL_KEYS, effective_defaults
from recapper.pipeline.steps import ANALYZE_PIPELINE, FULL_PIPELINE, PREVIEW_PIPELINE, RECAP_PIPELINE
from recapper.pipeline.steps._util import list_videos
from recapper.pipeline.steps.narrate import read_lines
from recapper.llm.json_call import vision_ready
from recapper.pipeline.story import (
    PLAN_FILE, SCENE_NOTES_FILE, archive, load_json, parse_ts, save_json, transcript_quality,
)
from recapper.pipeline.transcribe import srt
from recapper.services import ffmpeg, stock

router = APIRouter(prefix="/api", tags=["story"])


def _project(slug: str) -> db.Project:
    p = db.project_by_slug(slug)
    if not p:
        raise HTTPException(404, f"No project '{slug}'")
    return p


class ScenePreviewIn(BaseModel):
    clip: int
    design: dict


@router.post("/projects/{slug}/scene-preview")
async def scene_preview(slug: str, body: ScenePreviewIn):
    project = _project(slug)
    clips = project.config.get("clips") or []
    if not 1 <= body.clip <= len(clips):
        raise HTTPException(404, "Clip not found")
    source = clips[body.clip - 1]
    start, end = parse_ts(source["start"]), parse_ts(source["end"])
    length = max(0.2, min(3.0, end - start))
    design = film.clean_design(body.design)
    width, height = options.out_size(project.config.get("ratio", "9:16"), 360)
    work = Path(tempfile.mkdtemp(prefix="scene-"))

    def render():
        args = ["-ss", f"{start:.3f}", "-t", f"{length:.3f}", "-i", project.source_path]
        norm = (f"fps={film.FPS},scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1,format=yuv420p")
        base = f"[0:v]{norm}"
        cur = "[move]"
        graph = base + film.motion_filter(design["motion"], width, height, length) + cur
        overlay = film.overlay(design["overlay"])
        i = 1
        if overlay:
            name, path = overlay
            args.extend(film.overlay_args(path))
            graph += ";" + film.overlay_graph(cur, "[overlay]", i, path, film.STRENGTH.get(name, 0.7), width, height)
            cur, i = "[overlay]", i + 1
        args.extend(film.look_args(design["look"]))
        graph += ";" + film.look_graph(design["look"], cur, "[look]", i, width, height)
        graph += ";[look]null" + film.enter_filter(design["enter"]) + "[v]"
        output = work / "preview.mp4"
        ffmpeg.run_quiet([*args, "-filter_complex_threads", "1", "-filter_complex", graph, "-map", "[v]", "-an",
                          "-t", f"{length:.3f}", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                          "-movflags", "+faststart", str(output)])
        return output

    try:
        output = await run_in_threadpool(render)
    except Exception as exc:
        shutil.rmtree(work, ignore_errors=True)
        raise HTTPException(422, str(exc)) from exc
    return FileResponse(output, media_type="video/mp4", background=BackgroundTask(shutil.rmtree, work, ignore_errors=True))


@router.get("/pipelines")
async def pipelines() -> dict:
    def titled(names):
        return [{"name": n, "title": get_step(n).title} for n in names]
    return {"full": titled(FULL_PIPELINE), "preview": titled(PREVIEW_PIPELINE),
            "analyze": titled(ANALYZE_PIPELINE), "recap": titled(RECAP_PIPELINE)}


SHORT = {"gemini": "Gemini", "claude": "Claude", "openai": "GPT", "ollama": "Ollama"}
STORY_STEPS = ("story_check", "plan", "write_narration", "explain", "stranger_read")


@router.get("/step-engines")
async def step_engines() -> dict:
    """What each AI step uses right now (from Settings), e.g. {"look_scenes": "Ollama · moondream"}."""
    def work():
        from recapper.core import db
        from recapper.llm import tasks
        from recapper.pipeline.transcribe import engines
        out: dict[str, str] = {}

        def ai(task: str) -> str:
            c = tasks.candidates(task)
            return f"{SHORT.get(c[0].name, c[0].title)} · {c[0].model().removesuffix(':latest')}" if c else "no AI set up"
        out["look_scenes"] = ai("scenes")
        story = ai("story")
        for step in STORY_STEPS:
            out[step] = story
        try:
            eng = engines.pick(db.get_setting("transcribe_engine", "auto") or "auto")
            label = eng.title.split(" (")[0]
            if eng.name == "faster_whisper":
                from recapper.pipeline.transcribe.faster import pick_device
                size = eng._model()
                device, ctype, _ = pick_device(size)
                label += f" · {size} · {device.upper()} {ctype}"
            out["transcribe"] = label
        except Exception as e:
            out["transcribe"] = f"unavailable ({str(e)[:60]})"
        return out
    return await run_in_threadpool(work)


@router.get("/projects/{slug}/config")
async def get_config(slug: str) -> dict:
    p = _project(slug)
    cfg = {k: v for k, v in p.config.items() if k != "clips"}
    defaults = effective_defaults()          # built-in + Settings page, before this project's own values
    return {"defaults": defaults, "builtin": DEFAULTS, "config": cfg, "effective": {**defaults, **cfg},
            "global_keys": sorted(GLOBAL_KEYS)}


@router.put("/projects/{slug}/config")
async def put_config(slug: str, body: dict) -> dict:
    _project(slug)
    unknown = [k for k in body if k not in DEFAULTS]
    if unknown:
        raise HTTPException(400, f"Unknown settings: {', '.join(unknown)}")
    db.update_project(slug, config=body)     # a null value removes the project's own value
    return await get_config(slug)


def _story_llm() -> dict:
    """The LLM status, with 'active' = the AI the Story category (Settings page) uses."""
    from recapper.llm import tasks
    st = registry.status()
    cands = tasks.candidates("story")
    return {**st, "active": cands[0].name if cands else None, "algorithm_only": not cands}


@router.get("/projects/{slug}/story")
async def story(slug: str) -> dict:
    p = _project(slug)
    root = project_dir(slug)
    scenes = load_json(root / "scenes.json", {}) or {}
    text = root / "narration.txt"
    quality = None
    rel = p.files.get("srt")
    if rel and (root / rel).is_file():
        cues = srt.read(root / rel)
        quality = transcript_quality(cues, p.meta.get("duration") or (cues[-1].end if cues else 0))
    return {
        "llm": _story_llm(),
        "vision_ready": vision_ready(),
        "quality": quality,
        "scene_notes": load_json(root / SCENE_NOTES_FILE),
        "story_check": load_json(root / "story_check.json"),
        "plan": load_json(root / PLAN_FILE),
        "stranger_read": load_json(root / "stranger_read.json"),
        "scenes": {"count": scenes.get("count", 0),
                   "sample": [s for s in scenes.get("scenes", []) if s.get("frame")][:: max(1, scenes.get("count", 1) // 24)][:24]},
        "narration": read_lines(text) if text.is_file() else [],
        "clips": p.config.get("clips", []),
        "extras": extras.load(root),
        "stock": stock.providers(),
        "voice": voice.load(root),
        "effects": {"look": list(film.LOOKS), "overlay": ["none", *film.names()], "motion": list(film.MOTIONS),
                    "enter": list(film.ENTERS)},
    }


class VoiceIn(BaseModel):
    tones: dict[str, str]       # "01" or "x01" -> how to read that line


@router.put("/projects/{slug}/voice")
async def put_voice(slug: str, body: VoiceIn) -> dict:
    """Save edited tones. 'Voice' records those lines again; the AI leaves them alone from now on."""
    _project(slug)
    root = project_dir(slug)
    data = voice.load(root)
    for n, tone in body.tones.items():
        t, tone = data["tones"].get(n), voice.clean_tone(tone)
        if t and tone and tone != t.get("tone"):
            data["tones"][n] = {**t, "tone": tone, "edited": True}
    voice.save(root, data)
    return data


class NarrationIn(BaseModel):
    lines: list[str]


@router.put("/projects/{slug}/narration")
async def put_narration(slug: str, body: NarrationIn) -> dict:
    """Save edited narration. Voice files of changed lines move to archive/ so 'Voice' remakes them."""
    _project(slug)
    root = project_dir(slug)
    lines = [" ".join(x.split()) for x in body.lines]
    if any(not x for x in lines):
        raise HTTPException(400, "Narration lines can't be empty")
    text = root / "narration.txt"
    old = read_lines(text) if text.is_file() else []
    changed = [i for i, x in enumerate(lines, 1) if i > len(old) or old[i - 1] != x]
    moved = archive(root, [f"narration/{i:02d}.{ext}" for i in changed for ext in ("mp3", "json")], "narration-edit")
    if text.is_file() and changed:
        archive(root, ["narration.txt"], "narration-edit")
    text.write_text("\n".join(lines) + "\n", encoding="utf-8")
    plan = load_json(root / PLAN_FILE)
    if plan:
        for s, x in zip(plan["segments"], lines):
            s["narration"] = x
        save_json(root / PLAN_FILE, plan)
    return {"saved": len(lines), "changed": changed, "archived": str(moved.relative_to(root)) if moved else None}


class ExtrasIn(BaseModel):
    items: list[dict] | None = None
    design: dict[str, dict] | None = None      # clip number -> effects


@router.put("/projects/{slug}/extras")
async def put_extras(slug: str, body: ExtrasIn) -> dict:
    """Save edited extra story lines. Voice and pictures of changed lines are remade on the next run."""
    project = _project(slug)
    root = project_dir(slug)
    text = root / "narration.txt"
    clips = len(read_lines(text)) if text.is_file() else 0
    data = extras.load(root)
    if body.items is not None:
        items, dropped = extras.clean_items(body.items, clips)
        if dropped:
            raise HTTPException(400, "Every extra line needs text and a clip to follow")
        data["items"] = items
    if body.design is not None:
        data["design"] = extras.clean_designs(body.design, len(project.config.get("clips") or []) or clips)
    extras.save(root, data)
    return data


@router.get("/projects/{slug}/results")
async def results(slug: str) -> dict:
    p = _project(slug)
    root = project_dir(slug)
    plan = load_json(root / PLAN_FILE) or {}
    segs = plan.get("segments") or [
        {"index": i, "start": parse_ts(c["start"]), "end": parse_ts(c["end"]), "name": c["name"]}
        for i, c in enumerate(p.config.get("clips", []), 1)]
    text = root / "narration.txt"
    lines = read_lines(text) if text.is_file() else []
    parts = {f.stem: f for f in list_videos(root / "recap_parts")}
    out = []
    for i, s in enumerate(segs, 1):
        nn = f"{i:02d}"
        out.append({**s, "index": i, "narration": lines[i - 1] if i <= len(lines) else s.get("narration"),
                    "part": f"recap_parts/{nn}.mp4" if nn in parts else None,
                    "voice": f"narration/{nn}.mp3" if (root / "narration" / f"{nn}.mp3").is_file() else None})
    return {
        "segments": out,
        "final": "recap_final.mp4" if (root / "recap_final.mp4").is_file() else None,
        "preview": "recap_preview.mp4" if (root / "recap_preview.mp4").is_file() else None,
        "outline": plan.get("outline"),
        "mode": plan.get("mode"),
        "stranger_read": load_json(root / "stranger_read.json"),
    }


@router.get("/projects/{slug}/files/{path:path}")
async def project_file(slug: str, path: str):
    _project(slug)
    root = project_dir(slug).resolve()
    f = (root / path).resolve()
    if root not in f.parents or not f.is_file() or any(part.startswith(".") for part in Path(path).parts):
        raise HTTPException(404)
    return FileResponse(f)
