"""FastAPI app: the API, the WebSocket, and the built React dashboard."""
import asyncio
import logging
import re
from contextlib import asynccontextmanager
from importlib.metadata import version
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from recapper.api import bloopers, look, projects, settings, story, storymaker, studio, system, ws
from recapper.core import db, secrets
from recapper.core.config import ROOT
from recapper.jobs.events import bus
from recapper.jobs.runner import runner
from recapper.services.projects import register_demo

DIST = ROOT / "frontend" / "dist"
log = logging.getLogger("recapper")


def app_version() -> str:
    """Prefer the checked-in project version so source checkouts don't use stale editable metadata."""
    pyproject = ROOT / "pyproject.toml"
    try:
        match = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"), re.MULTILINE)
        if match:
            return match.group(1)
    except OSError:
        pass
    return version("recapper")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.engine()
    bus.bind(asyncio.get_running_loop())
    runner.start()
    try:
        if register_demo():
            log.info("Registered the demo project from data/projects/demo")
    except Exception:
        log.exception("Could not register the demo project")
    yield


_KEY_LIKE = re.compile(r"(sk-[A-Za-z0-9_\-]{8,}|sk-ant-[A-Za-z0-9_\-]{8,}|AIza[0-9A-Za-z_\-]{20,})")
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "testserver"}


class MaskSecrets(logging.Filter):
    """Never let an API key reach the log, even inside an error message."""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        masked = _KEY_LIKE.sub("[key]", msg)
        for v in secrets.all_values():
            masked = masked.replace(v, "[key]")
        if masked != msg:
            record.msg, record.args = masked, None
        return True


def host_allowed(host: str | None) -> bool:
    """Host header must be this machine (blocks DNS-rebinding pages)."""
    if not host:
        return False
    name = host.rsplit(":", 1)[0].strip("[]") if not host.startswith("[") else host[1:].split("]")[0]
    return name in LOCAL_HOSTS


def origin_allowed(origin: str | None) -> bool:
    """A browser sends Origin on cross-site requests; only our own page may change things."""
    if not origin or origin == "null":
        return origin is None
    return (urlparse(origin).hostname or "") in LOCAL_HOSTS


def create_app() -> FastAPI:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    for h in logging.getLogger().handlers:
        h.addFilter(MaskSecrets())
    app = FastAPI(title="Movie Recapper", version=app_version(), lifespan=lifespan)

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if not host_allowed(request.headers.get("host")):
            return JSONResponse({"detail": "Forbidden host"}, status_code=403)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not origin_allowed(request.headers.get("origin")):
            return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
        return await call_next(request)
    app.include_router(system.router)
    app.include_router(settings.router)
    app.include_router(projects.router)
    app.include_router(story.router)
    app.include_router(storymaker.router)
    app.include_router(bloopers.router)
    app.include_router(studio.router)
    app.include_router(look.router)
    app.include_router(ws.router)

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True}

    if (DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str):
        """Serve the React app; client-side routes all get index.html."""
        if path.startswith("api/"):
            return JSONResponse({"detail": "Not Found"}, status_code=404)
        f = DIST / path
        if path and f.is_file() and DIST in f.resolve().parents:
            return FileResponse(f)
        index = DIST / "index.html"
        if index.is_file():
            return FileResponse(index)
        return JSONResponse({"detail": "Frontend not built. Run ./recap.sh or: cd frontend && npm run build"},
                            status_code=503)

    return app


app = create_app()
