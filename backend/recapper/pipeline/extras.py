"""Extra story lines: short spoken explanations between clips, each with its own picture (B-roll).

extras.json in the project folder:
  {"written_by": "...", "items": [{"id": 1, "after": 2, "kind": "who", "text": "...", "visual": {...}}],
   "scenery": {"3": "city rain night"}}

after    the clip this line follows (0 = before the first clip)
kind     who | why | skipped | meaning
visual   {"type": people | timeline | place | text | stock | freeze, "title": "...",
          "items": [{"label": "...", "note": "..."}], "search": "english stock-video words",
          "look", "overlay", "motion", "enter", "why": as in design}
scenery  search words per clip, for the seconds when a voice is longer than its clip
design   the effects of each film clip, chosen by the AI from the story:
         {"3": {"look", "overlay", "motion", "enter", "title", "why"}}; clips not listed stay plain (see film.py)
"""
from pathlib import Path

from recapper.pipeline.film import PLAIN, clean_design
from recapper.pipeline.story import load_json, save_json

EXTRAS_FILE = "extras.json"
KINDS = ("who", "why", "skipped", "meaning")
VISUALS = ("people", "timeline", "place", "text", "stock", "freeze")
MAX_ITEMS = 4


def _text(v, limit: int) -> str:
    return " ".join(str(v or "").split())[:limit].strip()


def clean_visual(raw) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    items = [{"label": _text(i.get("label"), 40), "note": _text(i.get("note"), 90)}
             for i in raw.get("items") or [] if isinstance(i, dict) and _text(i.get("label"), 40)][:MAX_ITEMS]
    v = {"type": raw.get("type") if raw.get("type") in VISUALS else "text", "title": _text(raw.get("title"), 90),
         "items": items, "search": _text(raw.get("search"), 60),
         **{k: x for k, x in clean_design(raw).items() if k != "title"}}
    if (v["type"] in ("people", "timeline") and not items) or (v["type"] == "stock" and not v["search"]):
        v["type"] = "text"      # nothing to draw that way
    return v


def clean_designs(raw, clips: int) -> dict[str, dict]:
    raw = raw if isinstance(raw, dict) else {}
    out = {str(i): clean_design(raw.get(str(i))) for i in range(1, clips + 1)}
    return {i: d for i, d in out.items() if any(d[k] != v for k, v in PLAIN.items())}


def clean_items(raw: list, clips: int, budget: float | None = None) -> tuple[list[dict], int]:
    """Valid items in playing order, with ids; and how many were dropped (bad, or over the length budget)."""
    good, dropped, used = [], 0, 0
    ids = {i["id"] for i in raw if isinstance(i, dict) and isinstance(i.get("id"), int) and i["id"] > 0}
    taken: set[int] = set()
    for r in raw:
        text = _text(r.get("text"), 1000) if isinstance(r, dict) else ""
        try:
            after = int(r.get("after"))
        except (TypeError, ValueError, AttributeError):
            after = -1
        if not text or not 0 <= after <= clips or (budget is not None and good and used + len(text) > budget):
            dropped += 1
            continue
        n = r.get("id") if isinstance(r.get("id"), int) and r["id"] > 0 else None
        if n is None or n in taken:
            n = max(ids | taken, default=0) + 1
        taken.add(n)
        used += len(text)
        good.append({"id": n, "after": after, "kind": r.get("kind") if r.get("kind") in KINDS else "why",
                     "text": text, "visual": clean_visual(r.get("visual"))})
    return sorted(good, key=lambda x: x["after"]), dropped      # sort is stable: same clip keeps its order


def load(root: Path) -> dict:
    data = load_json(root / EXTRAS_FILE) or {}
    return {"written_by": data.get("written_by"), "items": data.get("items") or [], "scenery": data.get("scenery") or {},
            "design": data.get("design") or {}}


def save(root: Path, data: dict) -> None:
    save_json(root / EXTRAS_FILE, data)


def wanted(ctx) -> list[dict]:
    """The lines this run uses: none if switched off; a preview takes only those between its clips."""
    if not ctx.option("extra_lines", True):
        return []
    n = ctx.limit()
    return [x for x in load(ctx.dir)["items"] if n is None or x["after"] < n]


def stem(item: dict) -> str:
    return f"x{item['id']:02d}"
