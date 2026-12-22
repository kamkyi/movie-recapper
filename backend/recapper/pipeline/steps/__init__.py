"""Importing this package registers every step in recapper.pipeline.base.REGISTRY."""
from recapper.pipeline.steps import (  # noqa: F401
    broll,
    cut,
    explain,
    extract_audio,
    face_focus,
    look_scenes,
    mirror_bg,
    narrate,
    plan,
    recap,
    reframe,
    scenes,
    story_check,
    stranger_read,
    transcribe,
    write_narration,
)

# The full "Recap now" pipeline, in order.
FULL_PIPELINE = ["extract_audio", "transcribe", "scenes", "look_scenes", "story_check", "plan", "write_narration",
                 "explain", "narrate", "cut", "reframe", "broll", "recap", "stranger_read"]
# The two buttons on the project page.
ANALYZE_PIPELINE = ["extract_audio", "transcribe", "scenes", "look_scenes", "story_check", "plan",
                    "write_narration", "explain"]
RECAP_PIPELINE = ["narrate", "cut", "reframe", "broll", "recap", "stranger_read"]
# A quick look before the full render: first clips, small and fast (params preview=True).
PREVIEW_PIPELINE = ["narrate", "cut", "reframe", "broll", "recap"]
