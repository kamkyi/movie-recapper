"""SQLite tables for projects, jobs, step runs and settings."""
import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import event
from sqlmodel import Field, Session, SQLModel, create_engine, select

from recapper.core.config import get_settings


def now() -> datetime:
    return datetime.now(timezone.utc)


class Project(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    slug: str = Field(index=True, unique=True)
    name: str
    source_path: str                      # absolute path of the movie (may live outside data/)
    created_at: datetime = Field(default_factory=now)
    meta_json: str = "{}"                 # ffprobe summary
    files_json: str = "{}"                # role -> path relative to the project dir (wav, srt, ...)
    config_json: str = "{}"               # per-project overrides of step settings

    @property
    def meta(self) -> dict[str, Any]:
        return json.loads(self.meta_json or "{}")

    @property
    def files(self) -> dict[str, str]:
        return json.loads(self.files_json or "{}")

    @property
    def config(self) -> dict[str, Any]:
        return json.loads(self.config_json or "{}")


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int = Field(foreign_key="project.id", index=True)
    status: str = "queued"                # queued | running | done | failed
    params_json: str = "{}"
    error: str | None = None
    created_at: datetime = Field(default_factory=now)
    started_at: datetime | None = None
    finished_at: datetime | None = None


class StepRun(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    job_id: int = Field(foreign_key="job.id", index=True)
    position: int
    name: str
    status: str = "queued"                # queued | running | done | failed | skipped
    progress: float = 0.0                 # 0..1
    message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None


class Setting(SQLModel, table=True):
    key: str = Field(primary_key=True)
    value: str


_engine = None


def engine():
    global _engine
    if _engine is None:
        data = get_settings().data_dir
        data.mkdir(parents=True, exist_ok=True)
        _engine = create_engine(f"sqlite:///{data / 'recapper.db'}",
                                connect_args={"check_same_thread": False})

        @event.listens_for(_engine, "connect")
        def _pragmas(conn, _):
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")

        SQLModel.metadata.create_all(_engine)
    return _engine


def session() -> Session:
    return Session(engine(), expire_on_commit=False)


def get_setting(key: str, default: str | None = None) -> str | None:
    with session() as s:
        row = s.get(Setting, key)
        return row.value if row else default


def set_setting(key: str, value: str) -> None:
    with session() as s:
        row = s.get(Setting, key) or Setting(key=key, value=value)
        row.value = value
        s.add(row)
        s.commit()


def project_by_slug(slug: str) -> Project | None:
    with session() as s:
        return s.exec(select(Project).where(Project.slug == slug)).first()


def update_project(slug: str, *, meta: dict | None = None, files: dict | None = None,
                   config: dict | None = None) -> Project:
    """Merge new values into a project's JSON columns."""
    with session() as s:
        p = s.exec(select(Project).where(Project.slug == slug)).one()
        if meta is not None:
            p.meta_json = json.dumps({**p.meta, **meta})
        if files is not None:
            p.files_json = json.dumps({**p.files, **files})
        if config is not None:
            merged = {**p.config, **config}
            p.config_json = json.dumps({k: v for k, v in merged.items() if v is not None})  # None = unset
        s.add(p)
        s.commit()
        s.refresh(p)
        return p
