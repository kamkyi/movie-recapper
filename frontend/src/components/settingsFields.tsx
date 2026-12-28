/** Project settings fields, shared by the main Settings page and a project's Settings tab. */
import { useId } from "react";

export type Value = string | number | boolean;

export type Field =
  | { key: string; label: string; type: "select"; options: [string, string][]; help?: string; numeric?: boolean }
  | { key: string; label: string; type: "number"; step?: number; min?: number; max?: number; help?: string }
  | { key: string; label: string; type: "range"; min: number; max: number; help?: string }
  | { key: string; label: string; type: "bool"; help?: string }
  | { key: string; label: string; type: "text"; help?: string; suggestions?: string[] };

export const FIELDS: Record<string, Field> = {
  // video
  resolution: { key: "resolution", label: "Resolution", type: "select", numeric: true, options: [["1080", "1080p"], ["720", "720p"]] },
  quality: { key: "quality", label: "Quality", type: "range", min: 30, max: 95, help: "75 = the old scripts' x264 crf 20" },
  encoder: { key: "encoder", label: "Encoder", type: "select", options: [["auto", "Auto (GPU if it works)"], ["x264", "CPU x264 (smaller files)"]] },
  gap_fill: { key: "gap_fill", label: "When the voice is longer than its clip", type: "select", help: "B-roll needs a free Pexels or Pixabay key",
    options: [["broll", "Show B-roll (stock video)"], ["freeze", "Freeze the last frame (slow zoom)"]] },
  film_look: { key: "film_look", label: "Film look", type: "select",
    options: [["auto", "Auto: the AI picks per scene, from the story"], ["off", "Off"], ["cinema", "Always cinema (fine grain)"], ["old", "Always old film (sepia, scratches)"],
      ["noir", "Always noir (black and white)"], ["cold", "Always cold"], ["warm", "Always warm"], ["dream", "Always dream (soft glow)"],
      ["teal_orange", "Always teal and orange"], ["bleach", "Always bleach bypass"], ["pastel", "Always pastel"]] },
  film_look_on: { key: "film_look_on", label: "Where an “Always” look goes", type: "select", options: [["broll", "Cards and B-roll only"], ["all", "The whole video"]] },
  effects: { key: "effects", label: "Effects chosen by the AI from the story", type: "select", help: "overlays, camera moves, transitions, rewind, titles",
    options: [["off", "Off"], ["subtle", "Subtle"], ["medium", "Medium"], ["strong", "Strong"]] },
  // sound and captions
  movie_audio: { key: "movie_audio", label: "Movie audio", type: "select", help: "Dialogue only requires ./recap setup dialogue",
    options: [["original", "Original mix"], ["dialogue", "Dialogue only (local)"], ["mute", "Mute movie audio"]] },
  audio_mode: { key: "audio_mode", label: "Movie audio level", type: "select", options: [["duck", "Dips under the voice"], ["fixed", "Fixed low level"]] },
  duck_volume: { key: "duck_volume", label: "Movie level when nobody narrates", type: "number", step: 0.05, min: 0, max: 1 },
  bg_volume: { key: "bg_volume", label: "Fixed level under the voice", type: "number", step: 0.05, min: 0, max: 1 },
  align_narration: { key: "align_narration", label: "Start the voice in a dialogue gap", type: "bool" },
  tail: { key: "tail", label: "Seconds after the voice", type: "number", step: 0.1, min: 0, max: 5 },
  captions: { key: "captions", label: "Burn in narration captions", type: "bool" },
  caption_font: { key: "caption_font", label: "Caption font", type: "text", help: "auto = Pyidaungsu, Noto Sans Myanmar or Padauk" },
  caption_size: { key: "caption_size", label: "Caption size (% of frame height)", type: "number", step: 0.5, min: 2, max: 8 },
  caption_color: { key: "caption_color", label: "Caption color", type: "text", help: "Hex color, e.g. #FFFFFF" },
  caption_outline_color: { key: "caption_outline_color", label: "Caption outline color", type: "text", help: "Hex color, e.g. #000000" },
  caption_stroke: { key: "caption_stroke", label: "Caption outline thickness", type: "number", step: 1, min: 0, max: 12 },
  caption_shadow: { key: "caption_shadow", label: "Caption shadow", type: "number", step: 1, min: 0, max: 8 },
  caption_position: { key: "caption_position", label: "Caption position", type: "select", options: [["bottom", "Bottom safe area"], ["top", "Top safe area"], ["center", "Center"]] },
  // voice
  voice_engine: { key: "voice_engine", label: "Narrator engine", type: "select", help: "Gemini needs a Gemini API key",
    options: [["edge", "Microsoft edge-tts (free)"], ["gemini", "Gemini (acts the story, tone set by the AI)"]] },
  gemini_voice: { key: "gemini_voice", label: "Gemini voice", type: "select",
    options: [["auto", "Auto: the AI picks for the story"], ["Zephyr", "Zephyr (bright)"], ["Puck", "Puck (upbeat)"], ["Charon", "Charon (informative)"], ["Kore", "Kore (firm)"], ["Fenrir", "Fenrir (excitable)"], ["Leda", "Leda (youthful)"], ["Orus", "Orus (firm)"], ["Aoede", "Aoede (breezy)"], ["Callirrhoe", "Callirrhoe (easy-going)"], ["Autonoe", "Autonoe (bright)"], ["Enceladus", "Enceladus (breathy)"], ["Iapetus", "Iapetus (clear)"], ["Umbriel", "Umbriel (easy-going)"], ["Algieba", "Algieba (smooth)"], ["Despina", "Despina (smooth)"], ["Erinome", "Erinome (clear)"], ["Algenib", "Algenib (gravelly)"], ["Rasalgethi", "Rasalgethi (informative)"], ["Laomedeia", "Laomedeia (upbeat)"], ["Achernar", "Achernar (soft)"], ["Alnilam", "Alnilam (firm)"], ["Schedar", "Schedar (even)"], ["Gacrux", "Gacrux (mature)"], ["Pulcherrima", "Pulcherrima (forward)"], ["Achird", "Achird (friendly)"], ["Zubenelgenubi", "Zubenelgenubi (casual)"], ["Vindemiatrix", "Vindemiatrix (gentle)"], ["Sadachbia", "Sadachbia (lively)"], ["Sadaltager", "Sadaltager (knowledgeable)"], ["Sulafat", "Sulafat (warm)"]] },
  voice: { key: "voice", label: "edge-tts voice", type: "select", options: [
    ["my-MM-ThihaNeural", "Burmese · Thiha (male)"], ["my-MM-NilarNeural", "Burmese · Nilar (female)"],
    ["en-US-GuyNeural", "English · Guy (male)"], ["en-US-JennyNeural", "English · Jenny (female)"],
    ["en-US-AriaNeural", "English · Aria (female)"], ["en-GB-SoniaNeural", "English · Sonia (female)"],
    ["zh-CN-YunxiNeural", "Chinese (Mandarin) · Yunxi (male)"], ["zh-CN-XiaoxiaoNeural", "Chinese (Mandarin) · Xiaoxiao (female)"],
    ["th-TH-NiwatNeural", "Thai · Niwat (male)"], ["th-TH-PremwadeeNeural", "Thai · Premwadee (female)"],
  ] },
  rate: { key: "rate", label: "Rate (edge-tts)", type: "text", help: "e.g. -15%" },
  pitch: { key: "pitch", label: "Pitch (edge-tts)", type: "text", help: "e.g. -8Hz" },
  fx: { key: "fx", label: "Voice effects (edge-tts, ffmpeg -af)", type: "text" },
  // story
  recap_mode: { key: "recap_mode", label: "Kind of video", type: "select", help: "after a change, run Scan & analyze again with 'redo'",
    options: [["story", "Story recap: retell the film"], ["review", "Review: opinion and analysis, short clips"]] },
  hook_strategy: { key: "hook_strategy", label: "Opening hook strategy", type: "select", help: "The Story model compares three evidence-backed opening hooks",
    options: [["auto", "Auto: choose the strongest fit"], ["mystery", "Mystery / curiosity"], ["emotional", "Emotional"], ["shocking", "Shocking"],
      ["conflict", "Conflict / stakes"], ["character-focused", "Character-focused"], ["twist-focused", "Twist-focused"]] },
  hook_avoid_ending_spoilers: { key: "hook_avoid_ending_spoilers", label: "Avoid ending spoilers in the opening hook", type: "bool" },
  segments: { key: "segments", label: "Clips in the recap", type: "number", step: 1, min: 2, max: 40 },
  target_minutes: { key: "target_minutes", label: "Target length (minutes)", type: "number", step: 0.5, min: 0.5, max: 30 },
  narration_language: { key: "narration_language", label: "Narration language", type: "select",
    help: "Language used for the recap script and voice-over",
    options: [["Burmese", "Burmese"], ["English", "English"], ["Chinese (Mandarin)", "Chinese (Mandarin)"], ["Thai", "Thai"],
      ["Spanish", "Spanish"], ["French", "French"], ["Hindi", "Hindi"], ["Indonesian", "Indonesian"],
      ["Japanese", "Japanese"], ["Korean", "Korean"]] },
  chars_per_second: { key: "chars_per_second", label: "Narration speed (characters / second)", type: "number", step: 0.1, min: 5, max: 30, help: "used to fit the text to each clip" },
  use_film_knowledge: { key: "use_film_knowledge", label: "Let the AI fill holes from what it knows about the film", type: "bool" },
  extra_lines: { key: "extra_lines", label: "Add extra story lines (who, why, what was skipped)", type: "bool" },
  extra_share: { key: "extra_share", label: "Extra story lines: length", type: "number", step: 0.05, min: 0, max: 1, help: "share of the narration; 0.2 = up to 20% more" },
  // transcription
  language: { key: "language", label: "Speech language", type: "text", help: "auto, zh, en, ..." },
  // scenes
  scene_threshold: { key: "scene_threshold", label: "Scene cut sensitivity", type: "number", step: 1, min: 5, max: 80, help: "lower = more cuts (27 is the default)" },
  look_scenes: { key: "look_scenes", label: "Look at scenes (AI vision)", type: "select", help: "Auto: only when the story has holes",
    options: [["auto", "Auto: only where the subtitles leave holes"], ["true", "Always (up to 120 frames)"], ["false", "Off"]] },
};

export function FieldInput({ field: f, value, onChange }: { field: Field; value: Value; onChange: (v: Value) => void }) {
  const listId = useId();
  if (f.type === "select")
    return (
      <select className="input" value={String(value)}
        onChange={(e) => {
          const v = e.target.value;
          onChange(f.numeric ? Number(v) : v === "true" ? true : v === "false" ? false : v);
        }}>
        {f.options.map(([v, l]) => (
          <option key={v} value={v}>{l}</option>
        ))}
      </select>
    );
  if (f.type === "bool")
    return <input type="checkbox" className="h-4 w-4" checked={Boolean(value)} onChange={(e) => onChange(e.target.checked)} />;
  if (f.type === "range")
    return (
      <span className="flex items-center gap-2">
        <input type="range" min={f.min} max={f.max} value={Number(value)} onChange={(e) => onChange(Number(e.target.value))} className="flex-1" />
        <span className="w-8 text-right text-xs">{String(value)}</span>
      </span>
    );
  if (f.type === "number")
    return (
      <input className="input" type="number" step={f.step} min={f.min} max={f.max} value={Number(value)}
        onChange={(e) => onChange(Number(e.target.value))} />
    );
  return (
    <>
      <input className="input" list={f.suggestions ? listId : undefined} value={String(value ?? "")}
        onChange={(e) => onChange(e.target.value)} />
      {f.suggestions && <datalist id={listId}>{f.suggestions.map((language) => <option key={language} value={language} />)}</datalist>}
    </>
  );
}

export function FieldLabel({ field, children, note }: { field: Field; children: React.ReactNode; note?: React.ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-sm">
      <span className="text-xs text-zinc-400">
        {field.label}
        {field.help && <span className="ml-1 text-zinc-600">· {field.help}</span>}
        {note}
      </span>
      {children}
    </label>
  );
}
