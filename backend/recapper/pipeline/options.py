"""Default project settings. A project's config (Project page -> Settings) overrides these,
and a job's params override both. The old scripts' values are the defaults where they exist."""

DEFAULTS: dict = {
    # ---- story / plan
    "language": "auto",              # speech language for transcription
    "target_minutes": 5,             # total recap length the planner aims for
    "segments": 12,                  # number of clips in the recap
    "plot_summary": "",              # given by the user when the SRT has gaps
    "ignore_gaps": False,            # continue even if the story check says the SRT is broken
    "narration_language": "Burmese",
    "chars_per_second": 14.3,        # measured on the demo: my-MM-ThihaNeural at -15 % rate

    # ---- voice (edge-tts)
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
    "look_scenes": False,            # send one frame per scene to a vision LLM (costs credits)

    # ---- audio / render
    "audio_mode": "duck",            # duck (movie dips under the voice) | fixed (movie at bg_volume)
    "bg_volume": 0.15,               # fixed mode: movie level under narration (old scripts: 15 %)
    "duck_volume": 0.6,              # duck mode: movie level where nobody narrates
    "tail": 0.5,                     # seconds after the narration ends
    "align_narration": True,         # start the voice in a gap in the dialogue
    "captions": False,               # burn Burmese narration captions into the video
    "caption_font": "auto",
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
