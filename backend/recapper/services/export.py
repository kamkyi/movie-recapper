"""Copy a finished recap to a folder the user picks."""
import platform
import re
import shutil
import subprocess
from pathlib import Path

from recapper.core import db


class PickerUnavailable(Exception):
    """No native folder picker here (not macOS, or no GUI session)."""


def choose_folder(default: str | None = None) -> Path | None:
    """Open the macOS 'Choose a folder' window. None if the user cancels."""
    if platform.system() != "Darwin":
        raise PickerUnavailable("The folder picker works on macOS only")
    script = 'POSIX path of (choose folder with prompt "Export the recap to…"'
    if default and Path(default).is_dir():
        script += f' default location (POSIX file "{_osa_escape(default)}")'
    script += ")"
    # Bring the dialog to the front: run it through System Events-free plain osascript.
    out = subprocess.run(["osascript", "-e", script], capture_output=True, text=True, timeout=600)
    if out.returncode != 0:
        if "-128" in out.stderr:          # user cancelled
            return None
        raise PickerUnavailable(out.stderr.strip()[:200] or "Folder picker failed")
    return Path(out.stdout.strip())


def _osa_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"')


def safe_name(name: str) -> str:
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', " ", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    return name[:120] or "recap"


def free_path(folder: Path, stem: str, suffix: str) -> Path:
    """folder/stem.suffix, or 'stem (2).suffix' and so on: never overwrite."""
    p = folder / f"{stem}{suffix}"
    n = 2
    while p.exists():
        p = folder / f"{stem} ({n}){suffix}"
        n += 1
    return p


def export(src: Path, folder: Path, title: str) -> Path:
    folder = folder.expanduser()
    if not folder.is_dir():
        raise FileNotFoundError(f"No such folder: {folder}")
    dst = free_path(folder, safe_name(title), src.suffix)
    partial = dst.with_name(f".{dst.name}.partial")
    shutil.copyfile(src, partial)
    partial.replace(dst)
    db.set_setting("export_dir", str(folder))
    return dst


def reveal(path: Path) -> None:
    if platform.system() == "Darwin":
        subprocess.run(["open", "-R", str(path)], check=False)
