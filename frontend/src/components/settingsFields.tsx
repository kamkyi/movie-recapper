/** Project settings fields, shared by the main Settings page (app-wide defaults) and a project's Settings tab. */
export type Value = string | number | boolean;

export type Field =
  | { key: string; label: string; type: "select"; options: [string, string][]; help?: string; numeric?: boolean }
  | { key: string; label: string; type: "number"; step?: number; min?: number; max?: number; help?: string }
  | { key: string; label: string; type: "range"; min: number; max: number; help?: string }
  | { key: string; label: string; type: "bool"; help?: string }
  | { key: string; label: string; type: "text"; help?: string };

export const FIELDS: Record<string, Field> = {
  // video
  resolution: { key: "resolution", label: "Resolution", type: "select", numeric: true, options: [["1080", "1080p"], ["720", "720p"]] },
  quality: { key: "quality", label: "Quality", type: "range", min: 30, max: 95, help: "75 = the old scripts' x264 crf 20" },
  encoder: { key: "encoder", label: "Encoder", type: "select", options: [["auto", "Auto (GPU if it works)"], ["x264", "CPU x264 (smaller files)"]] },
  // sound and captions
  audio_mode: { key: "audio_mode", label: "Movie sound", type: "select", options: [["duck", "Dips under the voice"], ["fixed", "Fixed low level"]] },
  duck_volume: { key: "duck_volume", label: "Movie level when nobody narrates", type: "number", step: 0.05, min: 0, max: 1 },
  bg_volume: { key: "bg_volume", label: "Fixed level under the voice", type: "number", step: 0.05, min: 0, max: 1 },
  align_narration: { key: "align_narration", label: "Start the voice in a dialogue gap", type: "bool" },
  tail: { key: "tail", label: "Seconds after the voice", type: "number", step: 0.1, min: 0, max: 5 },
  captions: { key: "captions", label: "Burn in Burmese captions", type: "bool" },
  caption_font: { key: "caption_font", label: "Caption font", type: "text", help: "auto = Pyidaungsu, Noto Sans Myanmar or Padauk" },
  // voice
  voice: { key: "voice", label: "edge-tts voice", type: "select", options: [["my-MM-ThihaNeural", "Thiha (male)"], ["my-MM-NilarNeural", "Nilar (female)"]] },
  rate: { key: "rate", label: "Rate", type: "text", help: "e.g. -15%" },
  pitch: { key: "pitch", label: "Pitch", type: "text", help: "e.g. -8Hz" },
  fx: { key: "fx", label: "Voice effects (ffmpeg -af)", type: "text" },
  // story
  segments: { key: "segments", label: "Clips in the recap", type: "number", step: 1, min: 2, max: 40 },
  target_minutes: { key: "target_minutes", label: "Target length (minutes)", type: "number", step: 0.5, min: 0.5, max: 30 },
  narration_language: { key: "narration_language", label: "Narration language", type: "text" },
  chars_per_second: { key: "chars_per_second", label: "Narration speed (characters / second)", type: "number", step: 0.1, min: 5, max: 30, help: "used to fit the text to each clip" },
  use_film_knowledge: { key: "use_film_knowledge", label: "Let the AI fill holes from what it knows about the film", type: "bool" },
  // transcription
  language: { key: "language", label: "Speech language", type: "text", help: "auto, zh, en, ..." },
  // scenes
  scene_threshold: { key: "scene_threshold", label: "Scene cut sensitivity", type: "number", step: 1, min: 5, max: 80, help: "lower = more cuts (27 is the default)" },
  look_scenes: { key: "look_scenes", label: "Look at scenes (AI vision)", type: "select", help: "Auto: only when the story has holes",
    options: [["auto", "Auto: only where the subtitles leave holes"], ["true", "Always (up to 120 frames)"], ["false", "Off"]] },
};

export function FieldInput({ field: f, value, onChange }: { field: Field; value: Value; onChange: (v: Value) => void }) {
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
  return <input className="input" value={String(value ?? "")} onChange={(e) => onChange(e.target.value)} />;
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
