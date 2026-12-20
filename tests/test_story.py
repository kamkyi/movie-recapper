import numpy as np

from recapper.pipeline.captions import caption_events, chunk_text
from recapper.pipeline.options import out_size
from recapper.pipeline.steps.recap import voice_offset
from recapper.pipeline.steps.reframe import fit_filter, mirror_fill
from recapper.pipeline.story import algorithm_segments, parse_ts, silent_gaps, validate_segments
from recapper.pipeline.transcribe.srt import Cue


def test_parse_ts():
    assert parse_ts("01:02:03.5") == 3723.5
    assert parse_ts("02:03") == 123
    assert parse_ts("1:00:00,250") == 3600.25
    assert parse_ts(12) == 12.0


def test_validate_snaps_to_cuts_and_fixes_overlaps():
    cuts = [10.0, 30.0, 50.0, 80.0]
    raw = [
        {"start": "00:00:29", "end": "00:00:49.5", "act": "turn"},     # snaps to 30.04 .. 49.96
        {"start": "00:00:09.2", "end": "00:00:35", "act": "setup"},    # starts 10.04; overlaps next, trimmed
        {"start": "bad", "end": "00:01:00"},                            # dropped
        {"start": "00:01:10", "end": "00:01:12"},                       # too short, dropped
    ]
    segs, notes = validate_segments(raw, duration=100, cuts=cuts)
    assert [(s["start"], s["end"]) for s in segs] == [(10.04, 30.04), (30.04, 49.96)]
    assert [s["name"] for s in segs] == ["01_setup", "02_turn"]
    assert any("bad time" in n for n in notes) and any("shorter" in n for n in notes)


def test_algorithm_segments_cover_the_film_without_overlap():
    loud = np.random.default_rng(1).normal(-30, 5, 600)
    cues = [Cue(t, t + 2, "x") for t in range(0, 600, 7)]
    segs = algorithm_segments(600, [float(c) for c in range(0, 600, 13)], cues, loud, 5, 150)
    assert len(segs) == 5
    starts = [s["start"] for s in segs]
    assert starts == sorted(starts)
    assert all(a["end"] <= b["start"] for a, b in zip(segs, segs[1:]))


def test_silent_gaps():
    cues = [Cue(0, 5, "a"), Cue(400, 405, "b")]
    assert silent_gaps(cues, 1000) == [(5, 400), (405, 1000)]


def test_caption_chunks_and_timing():
    text = "တစ် နှစ် သုံး လေး ငါး ခြောက်။ ခုနစ် ရှစ်"
    chunks = chunk_text(text, 10)
    assert all(len(c) <= 10 or " " not in c for c in chunks)
    ev = caption_events(text, [], 10.0, max_chars=10)
    assert ev[0][0] == 0.0 and abs(ev[-1][1] - 10.0) < 1e-6


def test_voice_offset_waits_for_dialogue_gap():
    cues = [Cue(100.0, 101.2, "line")]          # dialogue at clip time 0.0-1.2
    assert voice_offset(100.0, cues) == 1.35
    assert voice_offset(None, cues) == 0.3
    assert voice_offset(100.0, [Cue(100.0, 110.0, "long")]) == 0.3   # too long to wait for


def test_out_size_and_filters():
    assert out_size("4:5", 1080) == (1080, 1350)
    assert "vstack" in mirror_fill(1080, 1920, 240, 1456)
    base = {"subtitle_cover": "off", "fill": "blur", "band_top": 0.1, "band_bottom": 0.8, "blur_top": 0.8, "blur_bottom": 0.95}
    f = fit_filter(1920, 1080, 1080, 1920, base)
    assert "overlay=0:" in f and f.endswith("[v]")
    f = fit_filter(1920, 1080, 1080, 1920, {**base, "fill": "black", "_bars": (1920, 800, 0, 140)})
    assert f.startswith("[0:v]crop=1920:800:0:140") and "pad=1080:1920" in f
