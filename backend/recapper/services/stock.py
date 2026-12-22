"""Free stock video from Pexels and Pixabay, kept in a local library (data/broll/) so nothing is downloaded twice.

Needs a free API key from either site (Settings -> AI keys & models). library.json records where every
clip came from: source page, author and license page. Only generic search words are sent out."""
import re
import threading
from pathlib import Path

import httpx

from recapper.core import secrets
from recapper.core.config import get_settings
from recapper.pipeline.story import load_json, save_json

LICENSES = {"pexels": "https://www.pexels.com/license/", "pixabay": "https://pixabay.com/service/license-summary/"}
MAX_MB = 80
_lock = threading.Lock()


class StockError(RuntimeError):
    pass


def folder() -> Path:
    d = get_settings().data_dir / "broll"
    d.mkdir(parents=True, exist_ok=True)
    return d


def providers() -> list[str]:
    return [p for p in ("pexels", "pixabay") if secrets.get(f"{p}_api_key")]


def _get(url: str, **kw) -> dict:
    try:
        r = httpx.get(url, timeout=30, **kw)
    except httpx.HTTPError as e:
        raise StockError(f"no connection ({type(e).__name__})") from None     # the URL may hold the key: never show it
    if r.status_code != 200:
        raise StockError({400: "bad request or key", 401: "bad API key", 403: "bad API key",
                          429: "too many searches, try later"}.get(r.status_code, f"HTTP {r.status_code}"))
    return r.json()


def _pexels(words: str, tall: bool) -> list[dict]:
    data = _get("https://api.pexels.com/videos/search", headers={"Authorization": secrets.get("pexels_api_key")},
                params={"query": words, "per_page": 15, "orientation": "portrait" if tall else "landscape"})
    return [{"id": f"pexels-{v['id']}", "page": v.get("url"), "author": (v.get("user") or {}).get("name"),
             "duration": v.get("duration") or 0,
             "files": [{"url": f["link"], "w": f.get("width") or 0, "h": f.get("height") or 0}
                       for f in v.get("video_files", []) if f.get("file_type") == "video/mp4"]}
            for v in data.get("videos", [])]


def _pixabay(words: str, tall: bool) -> list[dict]:
    data = _get("https://pixabay.com/api/videos/",
                params={"key": secrets.get("pixabay_api_key"), "q": words, "per_page": 15, "safesearch": "true"})
    return [{"id": f"pixabay-{v['id']}", "page": v.get("pageURL"), "author": v.get("user"),
             "duration": v.get("duration") or 0,
             "files": [{"url": f["url"], "w": f.get("width") or 0, "h": f.get("height") or 0}
                       for f in (v.get("videos") or {}).values() if f.get("url")]}
            for v in data.get("hits", [])]


def _best_file(files: list[dict], short_side: int) -> dict | None:
    """The smallest file that is still sharp enough, else the biggest."""
    files = sorted((f for f in files if f["w"] and f["h"]), key=lambda f: min(f["w"], f["h"]))
    return next((f for f in files if min(f["w"], f["h"]) >= short_side * 0.95), files[-1] if files else None)


def _download(url: str, dst: Path) -> None:
    part = dst.with_name(f".{dst.name}.part")
    try:
        with httpx.stream("GET", url, timeout=60, follow_redirects=True) as r:
            if r.status_code != 200:
                raise StockError(f"download failed: HTTP {r.status_code}")
            size = 0
            with part.open("wb") as f:
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > MAX_MB * 1_000_000:
                        raise StockError(f"file is over {MAX_MB} MB")
                    f.write(chunk)
        part.replace(dst)
    except httpx.HTTPError as e:
        raise StockError(f"download failed ({type(e).__name__})") from None
    finally:
        part.unlink(missing_ok=True)


def find(words: str, w: int, h: int, length: float, avoid: set[str] = frozenset()) -> dict | None:
    """A clip for these words: {"path", "id", "page", "author", "provider", "license"}, or None if there is none.
    avoid: ids already used in this video. The library is searched first."""
    words = " ".join(re.sub(r"[^a-z0-9 ]", " ", words.lower()).split()[:6])
    if not words:
        return None
    tall = h > w
    key = f"{words}|{'tall' if tall else 'wide'}"
    with _lock:
        root = folder()
        lib = load_json(root / "library.json", {}) or {}
        for cid, c in lib.items():
            if key in c["for"] and cid not in avoid and (root / c["file"]).is_file():
                return {**c, "id": cid, "path": root / c["file"]}
        errors = []
        for name in providers():
            try:
                hits = [v for v in {"pexels": _pexels, "pixabay": _pixabay}[name](words, tall)
                        if v["files"] and v["id"] not in avoid]
                # Long enough first; otherwise keep the site's own order (best match first).
                for v in sorted(hits, key=lambda v: v["duration"] < length)[:3]:
                    f = _best_file(v["files"], min(w, h))
                    if not f:
                        continue
                    old = lib.get(v["id"])
                    file = old["file"] if old else f"{v['id']}.mp4"
                    if not (root / file).is_file():
                        try:
                            _download(f["url"], root / file)
                        except StockError as e:
                            errors.append(f"{name}: {e}")
                            continue
                    lib[v["id"]] = {"file": file, "provider": name, "page": v["page"], "author": v["author"],
                                    "license": LICENSES[name], "for": sorted({*(old or {}).get("for", []), key})}
                    save_json(root / "library.json", lib)
                    return {**lib[v["id"]], "id": v["id"], "path": root / file}
            except StockError as e:
                errors.append(f"{name}: {e}")
        if errors:
            raise StockError("; ".join(errors))
        return None
