"""Gemini narrator: voice and tones from the story (fake AI and fake API, no network)."""
import base64
import io
import json
import math
import struct
import wave

import httpx
import pytest

from recapper.core import db
from recapper.pipeline import voice
from recapper.pipeline.base import StepContext
from recapper.pipeline.steps.narrate import Narrate, voice_for_language
from recapper.services import gemini_tts


def wav(seconds=1.0) -> bytes:
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(24000)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.sin(i / 9))) for i in range(int(24000 * seconds))))
    return b.getvalue()


@pytest.fixture()
def ctx(tmp_path):
    db.engine()
    slug = f"voice-{tmp_path.name}".lower().replace("_", "-")[:60]
    with db.session() as s:
        s.add(db.Project(slug=slug, name="X", source_path="/nowhere.mp4", meta_json="{}"))
        s.commit()
    c = StepContext(slug)
    (c.dir / "narration.txt").write_text("one။ two။\nthree\n")
    (c.dir / "extras.json").write_text(json.dumps({"items": [
        {"id": 1, "after": 1, "kind": "why", "text": "because", "visual": {"type": "text", "title": "T"}}]}))
    c.params["voice_engine"] = "gemini"
    return c


@pytest.fixture()
def api(monkeypatch):
    sent, asked = [], []

    def post(url, json, timeout, headers):
        sent.append(json)
        return httpx.Response(200, json={"steps": [{"type": "model_output", "content": [
            {"type": "audio", "data": base64.b64encode(wav()).decode()}]}]})

    def ask(system, user, *a, **k):
        asked.append(user)
        return {"voice": "Algenib", "why": "a dark crime film", "tones": [
            {"line": n, "tone": f"tone {len(asked)} {n}"} for n in ("01", "x01", "02")]}, "Fake"
    monkeypatch.setattr(gemini_tts.secrets, "get", lambda name: "k")
    monkeypatch.setattr(gemini_tts.httpx, "post", post)
    monkeypatch.setattr(gemini_tts.time, "sleep", lambda s: None)
    monkeypatch.setattr(voice, "llm_ready", lambda: True)
    monkeypatch.setattr(voice, "ask_json", ask)
    return sent, asked


def run(ctx):
    out = []
    Narrate().run(ctx, lambda p, m: out.append(m))
    return out[-1]


def spoken(body):
    part = body["input"][0]["content"][0]
    return part["text"], part["annotations"][0]["style"], body["generation_config"]["speech_config"][0]["voice"]


@pytest.mark.parametrize(("language", "expected"), [
    ("Burmese", "my-MM-ThihaNeural"),
    ("English", "en-US-GuyNeural"),
    ("Chinese (Mandarin)", "zh-CN-YunxiNeural"),
    ("Thai", "th-TH-NiwatNeural"),
])
def test_edge_voice_follows_narration_language(language, expected):
    assert voice_for_language(language, "my-MM-ThihaNeural") == expected


def test_edge_voice_keeps_selected_voice_when_language_matches():
    assert voice_for_language("Thai", "th-TH-PremwadeeNeural") == "th-TH-PremwadeeNeural"


def test_story_sets_voice_and_tones(ctx, api):
    sent, asked = api
    assert "Algenib" in run(ctx)
    assert sorted(map(spoken, sent)) == [("because", "tone 1 x01", "Algenib"), ("one။ two။", "tone 1 01", "Algenib"),
                                         ("three", "tone 1 02", "Algenib")]
    assert asked[0].index("Line 01") < asked[0].index("Line x01") < asked[0].index("Line 02")
    assert [m["text"] for m in json.loads((ctx.dir / "narration/01.json").read_text())] == ["one။", "two။"]

    run(ctx)                                        # nothing changed: nothing asked, nothing recorded
    assert len(sent) == 3 and len(asked) == 1
    (ctx.dir / "narration.txt").write_text("one။ two။\nfour\n")
    run(ctx)                                        # one new line: only that one
    assert [spoken(b)[:2] for b in sent[3:]] == [("four", "tone 2 02")]

    data = voice.load(ctx.dir)                      # a tone the user wrote survives 'redo'
    data["tones"]["01"].update(tone="mine", edited=True)
    voice.save(ctx.dir, data)
    ctx.params.update(force=True, gemini_voice="Kore")
    run(ctx)
    assert {spoken(b) for b in sent[4:]} == {("one။ two။", "mine", "Kore"), ("four", "tone 3 02", "Kore"),
                                             ("because", "tone 3 x01", "Kore")}


def test_neutral_without_ai_and_directed_later(ctx, api, monkeypatch):
    monkeypatch.setattr(voice, "llm_ready", lambda: False)
    assert "neutral" in run(ctx)
    assert {spoken(b)[1] for b in api[0]} == {voice.NEUTRAL}


def test_usage_limit_stops_and_keeps_finished_lines(ctx, api, monkeypatch):
    calls, good = [], gemini_tts.httpx.post

    def post(*a, **k):
        calls.append(1)
        return good(*a, **k) if len(calls) == 1 else httpx.Response(429, json={})
    monkeypatch.setattr(gemini_tts.httpx, "post", post)
    with pytest.raises(RuntimeError, match="usage limit"):
        run(ctx)
    assert (ctx.dir / "narration/01.mp3").is_file() and not (ctx.dir / "narration/02.mp3").exists()
    assert len(calls) == 1 + 1 + len(gemini_tts.RETRY_WAITS)


def test_no_key(tmp_path, monkeypatch):
    monkeypatch.setattr(gemini_tts.secrets, "get", lambda name: None)
    with pytest.raises(gemini_tts.GeminiVoiceError, match="API key"):
        gemini_tts.speak("x", tmp_path / "a.wav", "Kore", "calm")


def test_sentence_borders_snap_to_pauses():
    marks = voice.sentence_marks("aaaa။ bbbb။", 4.0, [(0.0, 0.2), (2.3, 2.7), (3.8, 4.0)])
    assert [(m["start"], m["end"]) for m in marks] == [(0.2, 2.5), (2.5, 3.8)]


def test_line_names_as_the_ai_writes_them(ctx, api, monkeypatch):
    assert [voice._line_name(v) for v in ("01", "1", 1, "Line 12", "x1", "Line x01", "?")] == \
        ["01", "01", "01", "12", "x01", "x01", ""]
    monkeypatch.setattr(voice, "ask_json", lambda *a, **k: ({"voice": "Kore", "why": "", "tones": [
        {"line": "1", "tone": "sad"}, {"line": "because", "tone": "calm"}]}, "Fake"))       # or the sentence itself
    assert "no tone for 1 line" in run(ctx)
    assert {n: t["tone"] for n, t in voice.load(ctx.dir)["tones"].items()} == {"01": "sad", "x01": "calm", "02": voice.NEUTRAL}
