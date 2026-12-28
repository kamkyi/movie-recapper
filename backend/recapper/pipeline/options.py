"""Default project settings.

Order, last wins: DEFAULTS below < the app-wide defaults from the Settings page (by category, for
GLOBAL_KEYS only) < a project's own config (Project page -> Settings) < a job's params.
The old scripts' values are the defaults where they exist."""
import json

DEFAULTS: dict = {
    # ---- story / plan
    "language": "auto",              # speech language for transcription
    "recap_mode": "story",           # story: retell the film | review: opinion and analysis, little footage
    "hook_strategy": "auto",          # auto | mystery | emotional | shocking | conflict | character-focused | twist-focused
    "hook_avoid_ending_spoilers": True,
    "target_minutes": 5,             # total recap length the planner aims for
    "segments": 12,                  # number of clips in the recap
    "plot_summary": "",              # given by the user when the SRT has gaps
    "ignore_gaps": False,            # continue even if the story check says the SRT is broken
    "narration_language": "Burmese",
    "chars_per_second": 14.3,        # measured on the demo: my-MM-ThihaNeural at -15 % rate

    # ---- extra story lines and B-roll
    "extra_lines": True,             # short explaining lines between clips, with cards or stock video
    "extra_share": 0.2,              # their length, as a share of the narration
    "gap_fill": "broll",             # voice longer than its clip: broll (stock video, needs a key) | freeze
    "film_look": "auto",             # auto: the AI picks one per clip and card, from the story | off | one fixed look
    "film_look_on": "broll",         # a fixed look goes on: broll (cards and B-roll) | all (the film clips too)
    "effects": "medium",             # how much the AI may use effects: off | subtle | medium | strong

    # ---- voice
    "voice_engine": "edge",          # edge (Microsoft, free) | gemini (acts the story; the AI picks a tone per line)
    "gemini_voice": "auto",          # auto: the AI picks the narrator for the film | a name from services/gemini_tts.py
    # edge only:
    "voice": "my-MM-ThihaNeural",
    "rate": "-15%",
    "pitch": "-8Hz",
    "fx": "bass=g=4:f=110,aecho=0.8:0.7:40:0.15,loudnorm",

    # ---- video
    "ratio": "9:16",                 # 9:16 | 1:1 | 4:5 | 16:9
    "fill": "crop",                  # crop (full-height crop) | fit the whole picture on a background:
                                     #   blur | darkblur | fog | zoom | mirror | black | color
    "fill_color": "#000000",         # fill=color
    "fill_strength": 0.5,            # 0..1: blur amount / fog density / zoom darkening
    "tracking": "face",              # face | center   (crop fill only)
    "smooth_seconds": 0.6,
    "subtitle_cover": "crop_band",   # off | blur_band | crop_band
    "band_top": 0.125,               # crop_band keeps this band of the picture height (240/1920 ...
    "band_bottom": 0.758,            # ... 1456/1920, measured on the demo); mirror fills the rest
    "blur_top": 0.80,                # blur_band blurs this band of the picture height
    "blur_bottom": 0.95,
    "resolution": 1080,              # short side: 1080 or 720
    "quality": 75,                   # 0-100; 75 = x264 crf 20
    "encoder": "auto",               # auto (VideoToolbox / NVENC if they work) | x264

    # ---- brand: logo and copyright text (drawn inside the reframe encode)
    "logo": False,                   # use brand/logo.gif|png (project) or data/brand/ (default); GIFs animate
    "logo_pos": "top-right",         # top-right | top-left | bottom-right | bottom-left | top | bottom
    "logo_size": 0.18,               # share of the frame width
    "logo_opacity": 0.9,
    "logo_margin": 0.03,
    "logo_shape": "original",        # original | circle | rounded | star | hexagon | heart
    "logo_border": 0.0,              # border width as a share of the logo size (0 = none)
    "logo_border_color": "#FFFFFF",
    "watermark_text": "",            # e.g. "© MyChannel - do not reupload" (empty = none)
    "watermark_pos": "bottom",       # bottom | top | corners | center
    "watermark_size": 0.025,         # share of the frame height
    "watermark_opacity": 0.6,
    "watermark_color": "#FFFFFF",
    "watermark_drift": False,        # wander slowly around the frame (harder to crop out)

    # ---- story helpers
    "movie_title": "",               # e.g. "The Dark Knight (2008)"
    "use_film_knowledge": False,     # let the AI fill holes from what it knows about this film
    "look_scenes": "auto",           # auto: only when the subtitles have holes, and only there | True | False
    "scene_threshold": 27.0,         # PySceneDetect ContentDetector: lower = more cuts

    # ---- audio / render
    "movie_audio": "original",      # original | dialogue (Bandit) | mute
    "audio_mode": "duck",            # duck (movie dips under the voice) | fixed (movie at bg_volume)
    "bg_volume": 0.15,               # fixed mode: movie level under narration (old scripts: 15 %)
    "duck_volume": 0.6,              # duck mode: movie level where nobody narrates
    "tail": 0.5,                     # seconds after the narration ends
    "align_narration": True,         # start the voice in a gap in the dialogue
    "captions": False,               # burn Burmese narration captions into the video
    "caption_font": "auto",
    "caption_size": 4.0,              # share of frame height, percent
    "caption_color": "#FFFFFF",
    "caption_outline_color": "#000000",
    "caption_stroke": 3,
    "caption_shadow": 2,
    "caption_position": "bottom",
}

RATIOS = {"9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5), "16:9": (16, 9)}


def out_size(ratio: str, short_side: int) -> tuple[int, int]:
    """Output width x height (even numbers) for a ratio, e.g. 9:16 at 1080 -> 1080x1920."""
    rw, rh = RATIOS.get(ratio, (9, 16))
    if rw <= rh:
        w, h = short_side, short_side * rh / rw
    else:
        w, h = short_side * rw / rh, short_side
    return int(round(w / 2) * 2), int(round(h / 2) * 2)


# ---------------------------------------------------------------- app-wide defaults (Settings page)
# Keys the Settings page may set for every project, by category. Look-tab keys (shape, crop,
# background, logo, text) stay per project and are not here.
CATEGORIES: dict[str, list[str]] = {
    "story": ["recap_mode", "narration_language", "hook_strategy", "hook_avoid_ending_spoilers", "segments", "target_minutes", "chars_per_second", "use_film_knowledge",
              "extra_lines", "extra_share"],
    "scenes": ["scene_threshold", "look_scenes"],
    "voice": ["voice_engine", "gemini_voice", "voice", "rate", "pitch", "fx"],
    "transcription": ["language"],
    "sound": ["movie_audio", "audio_mode", "duck_volume", "bg_volume", "align_narration", "tail", "captions", "caption_font",
              "caption_size", "caption_color", "caption_outline_color", "caption_stroke", "caption_shadow", "caption_position"],
    "video": ["resolution", "quality", "encoder", "gap_fill", "film_look", "film_look_on", "effects"],
}
GLOBAL_KEYS = {k for keys in CATEGORIES.values() for k in keys}
_SETTING = "project_defaults"


def global_defaults() -> dict:
    from recapper.core import db
    try:
        data = json.loads(db.get_setting(_SETTING) or "{}")
    except ValueError:
        data = {}
    return {k: v for k, v in data.items() if k in GLOBAL_KEYS}


def set_global_defaults(changes: dict) -> dict:
    """Merge changes into the app-wide defaults; a None value goes back to the built-in default."""
    from recapper.core import db
    bad = [k for k in changes if k not in GLOBAL_KEYS]
    if bad:
        raise ValueError(f"Not an app-wide setting: {', '.join(bad)}")
    merged = {**global_defaults(), **changes}
    merged = {k: v for k, v in merged.items() if v is not None}
    db.set_setting(_SETTING, json.dumps(merged))
    return merged


def effective_defaults() -> dict:
    return {**DEFAULTS, **global_defaults()}


def default(key: str, fallback=None):
    g = global_defaults()
    return g[key] if key in g else DEFAULTS.get(key, fallback)
