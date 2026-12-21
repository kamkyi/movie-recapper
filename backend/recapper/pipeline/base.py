"""The pipeline step interface.

Every step is a class with a name and run(ctx, report). The same step runs from the web
dashboard (through the job runner), from the `recapper` CLI, and later inside a Celery
worker on AWS, without changes.
"""
import os
import signal
import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, ClassVar

from recapper.core import db
from recapper.core.paths import ensure_project_dirs

Report = Callable[[float, str], None]   # (progress 0..1, message)


class StepCancelled(Exception):
    pass


class StepSkipped(Exception):
    """Raise from run() when there is nothing to do; the message is shown to the user."""


@dataclass
class StepContext:
    slug: str
    params: dict[str, Any] = field(default_factory=dict)
    cancel: threading.Event = field(default_factory=threading.Event)
    paused: threading.Event = field(default_factory=threading.Event)
    procs: list[subprocess.Popen] = field(default_factory=list)

    @property
    def dir(self) -> Path:
        return ensure_project_dirs(self.slug)

    @property
    def project(self) -> db.Project:
        p = db.project_by_slug(self.slug)
        if p is None:
            raise RuntimeError(f"No project '{self.slug}'")
        return p

    def file(self, role: str) -> Path | None:
        """A file the project has recorded for a role (wav, srt, ...), if it exists."""
        rel = self.project.files.get(role)
        if not rel:
            return None
        p = self.dir / rel
        return p if p.exists() else None

    def set_file(self, role: str, path: Path) -> None:
        db.update_project(self.slug, files={role: str(path.relative_to(self.dir))})

    def option(self, key: str, default: Any = None) -> Any:
        """Job param > project config > app-wide defaults > built-in defaults (pipeline.options) > given default."""
        if key in self.params:
            return self.params[key]
        cfg = self.project.config
        if key in cfg:
            return cfg[key]
        from recapper.pipeline.options import default as app_default
        return app_default(key, default)

    @property
    def preview(self) -> bool:
        return bool(self.params.get("preview"))

    def out(self, name: str) -> Path:
        """A work folder (clips, vertical, final, recap_parts). Preview runs get their own copies
        under preview/, so a quick low-res test never replaces the real outputs."""
        d = self.dir / "preview" / name if self.preview else self.dir / name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def limit(self) -> int | None:
        n = self.params.get("limit") or (2 if self.preview else None)
        return int(n) if n else None

    def check_cancel(self) -> None:
        """Called often by steps: raises when cancelled, and blocks here while paused."""
        while self.paused.is_set() and not self.cancel.is_set():
            self.cancel.wait(0.2)
        if self.cancel.is_set():
            raise StepCancelled()

    # -- child processes (ffmpeg, whisper-cli): pause = SIGSTOP, resume = SIGCONT, cancel = kill

    def signal_procs(self, sig: int) -> None:
        for p in list(self.procs):
            if p.poll() is None:
                try:
                    os.kill(p.pid, sig)
                except ProcessLookupError:
                    pass

    def pause(self) -> None:
        self.paused.set()
        self.signal_procs(signal.SIGSTOP)

    def resume(self) -> None:
        self.paused.clear()
        self.signal_procs(signal.SIGCONT)

    def kill(self) -> None:
        self.cancel.set()
        self.paused.clear()
        self.signal_procs(signal.SIGCONT)
        for p in list(self.procs):
            if p.poll() is None:
                p.terminate()


_active = threading.local()


def set_active(ctx: "StepContext | None") -> None:
    """The job runner marks the context its thread is running, so helpers can register processes."""
    _active.ctx = ctx


def active() -> "StepContext | None":
    return getattr(_active, "ctx", None)


def track(proc: subprocess.Popen) -> subprocess.Popen:
    """Register a child process with the running job (no-op outside a job)."""
    ctx = active()
    if ctx is not None:
        ctx.procs[:] = [p for p in ctx.procs if p.poll() is None] + [proc]
        if ctx.paused.is_set():
            os.kill(proc.pid, signal.SIGSTOP)
        if ctx.cancel.is_set():
            proc.terminate()
    return proc


def run_tracked(cmd: list[str]) -> subprocess.CompletedProcess:
    """subprocess.run(capture_output=True, text=True), but pausable and cancellable from the job."""
    proc = track(subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True))
    out, err = proc.communicate()
    if cancelled():
        raise StepCancelled()
    return subprocess.CompletedProcess(cmd, proc.returncode, out, err)


def cancelled() -> bool:
    ctx = active()
    return bool(ctx and ctx.cancel.is_set())


class Step:
    name: ClassVar[str]
    title: ClassVar[str]

    def run(self, ctx: StepContext, report: Report) -> None:  # pragma: no cover - interface
        raise NotImplementedError


REGISTRY: dict[str, type[Step]] = {}


def register(cls: type[Step]) -> type[Step]:
    REGISTRY[cls.name] = cls
    return cls


def get_step(name: str) -> Step:
    from recapper.pipeline import steps  # noqa: F401  (fills REGISTRY)
    if name not in REGISTRY:
        raise KeyError(f"Unknown step '{name}'. Known: {', '.join(sorted(REGISTRY))}")
    return REGISTRY[name]()
