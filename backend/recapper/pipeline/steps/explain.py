"""Extra story lines and story design: the AI reads the recap as someone who never saw the film, finds what is unclear
(who, why, what was skipped, what it means) and adds short spoken lines, each with a picture to show.
It also designs every film clip and card: look, overlay, camera move, entrance, title, each with a story reason."""
from recapper.llm.json_call import ask_json, llm_ready
from recapper.pipeline import extras, film
from recapper.pipeline.base import Report, Step, StepContext, StepSkipped, register
from recapper.pipeline.steps.narrate import read_lines
from recapper.pipeline.story import compact_transcript, hms, load_plan, story_extras
from recapper.pipeline.transcribe import srt

_S = {"type": "string"}
_DESIGN = {
    "why": {"type": "string", "description": "The story reason for these effects, one short English sentence"},
    "look": {"type": "string", "enum": list(film.LOOKS)},
    "overlay": {"type": "string", "description": "An overlay name from the list, or none"},
    "motion": {"type": "string", "enum": list(film.MOTIONS)},
    "enter": {"type": "string", "enum": list(film.ENTERS)},
}
SCHEMA = {
    "type": "object",
    "properties": {
        "lines": {"type": "array", "items": {
            "type": "object",
            "properties": {
                "after": {"type": "integer", "description": "Clip number this line follows; 0 = before clip 1"},
                "kind": {"type": "string", "enum": list(extras.KINDS)},
                "text": {"type": "string", "description": "The spoken line, 1-2 sentences"},
                "visual": {
                    "type": "object",
                    "properties": {
                        "type": {"type": "string", "enum": list(extras.VISUALS)},
                        "title": _S,
                        "items": {"type": "array", "items": {
                            "type": "object", "properties": {"label": _S, "note": _S},
                            "required": ["label", "note"], "additionalProperties": False}},
                        "search": {"type": "string", "description": "2-4 English words for a stock video site"},
                        **_DESIGN,
                    },
                    "required": ["type", "title", "items", "search", *_DESIGN], "additionalProperties": False},
            },
            "required": ["after", "kind", "text", "visual"], "additionalProperties": False}},
        "clips": {"type": "array", "items": {
            "type": "object", "properties": {"clip": {"type": "integer"}, "search": _S, **_DESIGN, "title": _S},
            "required": ["clip", "search", *_DESIGN, "title"], "additionalProperties": False}},
    },
    "required": ["lines", "clips"],
    "additionalProperties": False,
}

SYSTEM = """You improve a short narrated film recap for viewers who have never seen the film.
Read the narration as such a viewer. Where something is unclear, add a short spoken line between two clips:
- who: who a person is and how they relate to the others
- why: the reason a character acts
- skipped: what happened in the film between two clips
- meaning: the narrator's own comment on what a moment means or shows
Add a line only where it really helps; never repeat what the narration already says. Fewer is better.
Every fact must come from the outline, the clip notes, the subtitles or the summary given. Never invent events.
A 'meaning' line is an opinion and must sound like one.
Write each line in natural spoken {language}, in Unicode (never Zawgyi), as a storyteller talking to a friend.

Each line has a picture shown while it is spoken. Choose the type that explains it best:
- people: who is who; items = 1-4 people, label = name, note = role in a few words
- timeline: events in order; items = 2-4 events, label = when, note = what
- place: where we are; title = the place, one item may add a note
- text: one strong short statement in title
- stock: mood footage (weather, city, road, sea, night); search = 2-4 plain English words. No names of
  people, films or characters in search, and nothing that must look like the film itself
- freeze: the film's picture stops on the last frame before this line, with a name plate; items = one person or
  thing, label = name, note = who or what it is. Good for introducing someone who is on screen at that moment; use
  it at most twice

You are also the video's designer. Decide the effects of every film clip and of every line's picture. Every effect
must come from the story: first write in 'why' what happens or is felt at that moment, then choose what shows it.
If the moment needs nothing, choose the plain option (off / none / none / cut); plain is a good choice.
look:
{looks}
overlay, a light animated layer: {overlays}, or none. It must fit the scene (no rain on a sunny day; embers for
fire or war; light_leak or bokeh for memories and feelings) and never hide faces or text.
motion:
{motions}
enter, how it begins:
{enters}
  rewind works only on film clips. For a freeze picture, flash feels like a photo being taken.
title (clips only): a few words that appear on the picture when the viewer needs them, such as a new time, a new
place or a turning point; otherwise empty.
Be consistent, so viewers learn what an effect means: the same time or place keeps the same look, and neighbouring
clips and lines that belong together share it. Save the strongest effects for the most important moments, and do
not put several strong effects on one clip.
Titles, labels and notes are in {language} and short (labels under 20 characters, notes under 50)."""


REVIEW = """

This video is a review, so most lines are 'meaning': after nearly every clip add a comment of 2-4 sentences that
judges or interprets what the clip just showed, with a reason. Use who / why / skipped only where viewers would be
lost. Do not retell the film. Prefer cards and stock video; use freeze only to point at something in the picture.
Keep the effects quieter than in a story recap: they must not hide what you are judging."""
AMOUNT = {
    "off": "Use no effects except the look: everything else stays plain.",
    "subtle": "Keep it subtle: most clips plain, at most one or two noticeable effects in the whole video.",
    "medium": "Use a moderate amount: about half of the clips plain.",
    "strong": "Make it lively, but every effect still needs a story reason.",
}
REVIEW_SHARE = 1.5      # comments may be this much longer than the narration over the clips


@register
class Explain(Step):
    name = "explain"
    title = "Story lines and design"

    def run(self, ctx: StepContext, report: Report) -> None:
        effects = ctx.option("effects", "medium")
        if not ctx.option("extra_lines", True) and effects == "off" and ctx.option("film_look", "auto") != "auto":
            raise StepSkipped("Extra story lines and effects are switched off in Settings")
        if (ctx.dir / extras.EXTRAS_FILE).is_file() and not ctx.option("force", False):
            raise StepSkipped("Already written (tick 'redo' to write them again)")
        if not llm_ready():
            raise StepSkipped("No LLM configured (Algorithm only)")
        text_file = ctx.dir / "narration.txt"
        plan = load_plan(ctx.dir)
        if not plan or not text_file.is_file():
            raise StepSkipped("No plan and narration to explain yet")
        lines = read_lines(text_file)
        segs = plan["segments"][: len(lines)]
        cues = srt.read(ctx.file("srt")) if ctx.file("srt") else []
        language = ctx.option("narration_language", "Burmese")
        review = plan.get("style") == "review"
        share = REVIEW_SHARE if review else max(0.0, float(ctx.option("extra_share", 0.2)))
        budget = sum(map(len, lines)) * share

        clips = "\n\n".join(f"Clip {i} ({hms(s['start'])[:8]}-{hms(s['end'])[:8]})\nNote: {s.get('beat', '')}\n"
                            f"Narration: {line}" for i, (s, line) in enumerate(zip(segs, lines), 1))
        summary = (ctx.option("plot_summary", "") or "").strip()
        ask = "\n\n".join(x for x in (
            f"Story outline:\n{plan.get('outline') or '(none)'}",
            story_extras(ctx.dir, ctx.option),
            f"Plot summary from the user:\n{summary}" if summary else "",
            f"The recap:\n{clips}",
            f"The film's subtitles:\n{compact_transcript(cues)}" if cues else "",
            (f"Add the lines this recap needs, at most {round(budget)} {language} characters in total."
             if ctx.option("extra_lines", True) else "Add no lines: return an empty list."),
            f"Then design all {len(lines)} clips. {AMOUNT.get(effects, AMOUNT['medium'])} For each clip also give search "
            "words for generic mood footage (plain English).") if x)
        system = SYSTEM.format(language=language, overlays=", ".join(film.names()),
                               **{k: "\n".join(f"  - {a}: {b}" for a, b in v.items()) for k, v in
                                  (("looks", film.LOOKS), ("motions", film.MOTIONS), ("enters", film.ENTERS))}) + (REVIEW if review else "")
        report(0.1, f"Reading {len(lines)} clips as a new viewer")
        data, who = ask_json(system, ask, SCHEMA, effort="medium", max_tokens=24000,
                             required=("lines",))
        items, dropped = extras.clean_items(data["lines"] or [], len(lines), budget * 1.15)
        clips_out = {str(c.get("clip")): c for c in data.get("clips") or [] if isinstance(c, dict)}
        scenery = {i: c["search"] for i, c in clips_out.items() if c.get("search")}
        design = extras.clean_designs(clips_out, len(lines))
        extras.save(ctx.dir, {"written_by": who, "items": items if ctx.option("extra_lines", True) else [],
                              "scenery": scenery, "design": design})
        styled = f", effects on {len(design)} of {len(lines)} clips"
        report(1.0, f"{len(items)} extra lines{styled} ({who})" + (f"; {dropped} left out (too long or not usable)" if dropped else ""))
