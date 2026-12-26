"""Run the production app with deterministic media inference for browser tests."""
import json
from unittest.mock import patch

import uvicorn

from recapper.api import studio
from recapper.llm.registry import Reply
from recapper.main import app
from recapper.pipeline.transcribe import engines
from recapper.pipeline.transcribe.srt import Cue
from recapper.services import ffmpeg, lip_sync


class FixtureTranscriber:
    name = "fixture"
    title = "Fixture transcription"

    def available(self):
        return True, "Synthetic subtitle cues"

    def transcribe(self, wav, language, report, *, cancel=None, chunks=None):
        return [Cue(0.5, 2.5, "The story begins."), Cue(3.0, 6.5, "The story ends.")], "en"


def fixture_portrait(photo, audio, output):
    ffmpeg.run_quiet(["-loop", "1", "-i", str(photo), "-i", str(audio), "-map", "0:v:0", "-map", "1:a:0",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(output)])


def fixture_writer(system, user, json_schema=None, **kwargs):
    edit = {"look": "pastel", "motion": "pan_right", "overlay": "none", "cutaway": "ဇာတ်လမ်း",
            "broll": "A slow shot of rain on a window", "position": 45}
    return Reply(json.dumps(edit) if json_schema else "မင်္ဂလာပါ။", "ollama", "fixture-writer", [])


if __name__ == "__main__":
    with (patch.object(engines, "all_engines", return_value={"fixture": FixtureTranscriber()}),
          patch.object(lip_sync, "local_engine", return_value="fixture"),
          patch.object(lip_sync, "render_local", new=fixture_portrait),
          patch.object(studio, "_writer_configured", side_effect=lambda name: name == "ollama"),
          patch.object(studio, "_portrait_note", return_value="Soft blue light"),
          patch.object(studio.registry, "complete", new=fixture_writer)):
        uvicorn.run(app, host="127.0.0.1", port=0, access_log=False)
