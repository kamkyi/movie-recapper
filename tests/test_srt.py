from recapper.pipeline.transcribe import srt
from recapper.pipeline.transcribe.srt import Cue

SAMPLE = """1
00:00:01,000 --> 00:00:02,500
Hello

2
00:01:02,040 --> 00:01:03,000
two
lines
"""


def test_roundtrip():
    cues = srt.parse(SAMPLE)
    assert [c.text for c in cues] == ["Hello", "two\nlines"]
    assert cues[1].start == 62.04
    assert srt.parse(srt.dumps(cues)) == cues


def test_time_format():
    assert srt.format_time(3661.5) == "01:01:01,500"
    assert srt.parse_time("00:00:02.5") == 2.5


def test_merge_chunks_shifts_and_fixes_overlap():
    a = [Cue(0, 5, "a1"), Cue(5, 9.9, "a2")]
    b = [Cue(0, 2, "b1")]
    merged = srt.merge_chunks([(9.5, b), (0, a)])
    assert [c.text for c in merged] == ["a1", "a2", "b1"]
    assert merged[1].end == 9.5          # trimmed so it doesn't overlap b1
    assert merged[2].start == 9.5 and merged[2].end == 11.5
