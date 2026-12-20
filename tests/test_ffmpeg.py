from recapper.pipeline.steps.cut import parse_clip_list
from recapper.pipeline.steps.extract_audio import plan_cuts
from recapper.pipeline.steps.mirror_bg import build_filter
from recapper.services.ffmpeg import parse_progress_line


def test_progress_parser():
    state = {}
    assert parse_progress_line("frame=10", state) is None
    assert parse_progress_line("out_time_us=12500000", state) == 12.5
    parse_progress_line("progress=end", state)
    assert state["end"]


def test_plan_cuts_prefers_silence():
    cuts = plan_cuts(total=250, max_len=100, silences=[(70, 72), (90, 94), (185, 187)])
    assert cuts == [92, 186]
    assert plan_cuts(total=50, max_len=100, silences=[]) == []
    assert plan_cuts(total=250, max_len=100, silences=[]) == [100, 200]


def test_clip_list_from_legacy_format():
    text = 'CLIPS="\n00:05:03|00:06:27|01_prison_escape_tunnel\n00:06:40|00:07:31|02_letter\n"'
    assert parse_clip_list(text) == [
        {"start": "00:05:03", "end": "00:06:27", "name": "01_prison_escape_tunnel"},
        {"start": "00:06:40", "end": "00:07:31", "name": "02_letter"},
    ]


def test_mirror_filter_matches_legacy_script():
    # The exact filter mirror_bg_all.sh built with its default settings.
    expected = ("[0:v]crop=1080:1216:0:240,split=3[fg][t][b];"
                "[t]crop=1080:352:0:0,vflip,boxblur=12:1,eq=brightness=-0.15[top];"
                "[b]crop=1080:352:0:864,vflip,boxblur=12:1,eq=brightness=-0.15[bot];"
                "[top][fg][bot]vstack=inputs=3,format=yuv420p[v]")
    assert build_filter(240, 1456, 12, 0.15) == expected
