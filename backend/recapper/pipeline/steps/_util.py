from pathlib import Path


def list_videos(folder: Path) -> list[Path]:
    """.mp4/.mkv files directly in folder, sorted by name, hidden/partial files ignored."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir()
                  if p.is_file() and p.suffix.lower() in (".mp4", ".mkv") and not p.name.startswith("."))


def up_to_date(out: Path, *inputs: Path) -> bool:
    return out.is_file() and out.stat().st_size > 0 and all(out.stat().st_mtime > i.stat().st_mtime for i in inputs)


def settings_changed(folder: Path, sig: dict) -> bool:
    """True if outputs in folder were made with different settings (so they must be redone)."""
    import json
    f = folder / ".settings.json"
    if not f.is_file():
        return any(folder.glob("*.mp4"))   # made before settings were recorded: unknown, redo
    try:
        return json.loads(f.read_text()) != json.loads(json.dumps(sig))
    except ValueError:
        return True


def save_settings(folder: Path, sig: dict) -> None:
    import json
    (folder / ".settings.json").write_text(json.dumps(sig, sort_keys=True))


def item_changed(folder: Path, key: str, sig) -> bool:
    """Per-file version of settings_changed: True if `key` in folder was made from a different sig.
    Files made before fingerprints were recorded count as unchanged (they are kept)."""
    import json
    f = folder / ".items.json"
    try:
        seen = json.loads(f.read_text()) if f.is_file() else {}
    except ValueError:
        seen = {}
    return key in seen and seen[key] != json.loads(json.dumps(sig))


def save_item(folder: Path, key: str, sig) -> None:
    import json
    f = folder / ".items.json"
    try:
        seen = json.loads(f.read_text()) if f.is_file() else {}
    except ValueError:
        seen = {}
    seen[key] = sig
    f.write_text(json.dumps(seen, sort_keys=True, ensure_ascii=False))
