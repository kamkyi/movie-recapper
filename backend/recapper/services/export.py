"""Copy a finished recap to a folder the user picks."""
import os
import platform
import re
import shutil
import subprocess
from pathlib import Path

from recapper.core import db


class PickerUnavailable(Exception):
    """No native folder picker here (not macOS, or no GUI session)."""


def default_folder(last: str | None = None) -> Path:
    """Where the picker starts: the last export folder, else ~/Movies (macOS) / ~/Videos (Linux), else home."""
    if last and Path(last).expanduser().is_dir():
        return Path(last).expanduser()
    for name in (("Movies", "Videos") if platform.system() == "Darwin" else ("Videos", "Movies")):
        p = Path.home() / name
        if p.is_dir():
            return p
    return Path.home()


def choose_folder(default: str | None = None) -> Path | None:
    """Open the system's 'choose a folder' window. None if the user cancels."""
    system = platform.system()
    if system == "Linux":
        return _choose_folder_linux(default_folder(default))
    if system != "Darwin":
        raise PickerUnavailable("No folder picker on this system")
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


def _choose_folder_linux(start: Path) -> Path | None:
    """GNOME / GTK (zenity) or KDE (kdialog) folder chooser, on the desktop the app was started from."""
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        raise PickerUnavailable("No desktop session for a folder picker (the app was started without a display)")
    title = "Export the recap to…"
    if shutil.which("zenity"):
        cmd = ["zenity", "--file-selection", "--directory", f"--title={title}", f"--filename={start}/"]
    elif shutil.which("kdialog"):
        cmd = ["kdialog", "--getexistingdirectory", str(start), "--title", title]
    else:
        raise PickerUnavailable("No folder picker installed (sudo apt install zenity)")
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return None
    if out.returncode == 1:               # Cancel or closed
        return None
    if out.returncode != 0 or not out.stdout.strip():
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
        if folder.exists() or not folder.parent.is_dir():
            raise FileNotFoundError(f"No such folder: {folder}")
        folder.mkdir()                    # a typed new folder inside an existing one: make it
    dst = free_path(folder, safe_name(title), src.suffix)
    partial = dst.with_name(f".{dst.name}.partial")
    shutil.copyfile(src, partial)
    partial.replace(dst)
    db.set_setting("export_dir", str(folder))
    return dst


def reveal(path: Path) -> None:
    """Show the file in Finder (macOS) or the file manager (Linux)."""
    if platform.system() == "Darwin":
        subprocess.run(["open", "-R", str(path)], check=False)
    elif platform.system() == "Linux":
        if shutil.which("nautilus"):
            subprocess.Popen(["nautilus", "--select", str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        elif shutil.which("xdg-open"):
            subprocess.Popen(["xdg-open", str(path.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
