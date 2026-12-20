"""Where a project's files live on disk."""
import re
from pathlib import Path

from recapper.core.config import get_settings

# Sub-folders of data/projects/<slug>/. The names match the old whisper/ layout.
SUBDIRS = ("source", "audio", "srt", "thumbs", "clips", "vertical", "final", "narration", "recap_parts")


def projects_dir() -> Path:
    return get_settings().data_dir / "projects"


def project_dir(slug: str) -> Path:
    return projects_dir() / slug


def ensure_project_dirs(slug: str) -> Path:
    root = project_dir(slug)
    for sub in SUBDIRS:
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def slugify(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return s[:48] or "project"


def unique_slug(name: str) -> str:
    base = slugify(name)
    slug, n = base, 2
    while project_dir(slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


def models_dir() -> Path:
    return get_settings().models_dir
