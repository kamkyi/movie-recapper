import { useEffect, useState } from "react";
import { api, type Config } from "../api/client";
import { FIELDS, FieldInput, FieldLabel, type Value } from "./settingsFields";

const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Quality", keys: ["resolution", "quality", "encoder"] },
  { title: "B-roll and film look", keys: ["film_look", "film_look_on", "effects", "gap_fill"] },
  { title: "Sound and captions", keys: ["movie_audio", "audio_mode", "duck_volume", "bg_volume", "align_narration", "tail", "captions", "caption_font", "caption_size", "caption_color", "caption_outline_color", "caption_stroke", "caption_shadow", "caption_position"] },
  { title: "Voice", keys: ["voice_engine", "gemini_voice", "voice", "rate", "pitch", "fx"] },
  { title: "Story", keys: ["recap_mode", "hook_strategy", "hook_avoid_ending_spoilers", "segments", "target_minutes", "language", "narration_language", "extra_lines", "extra_share"] },
];

export default function RenderSettings({ slug }: { slug: string }) {
  const [eff, setEff] = useState<Config | null>(null);
  const [defaults, setDefaults] = useState<Config>({});
  const [own, setOwn] = useState<Config>({});
  const [draft, setDraft] = useState<Config>({});
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.config(slug).then((c) => {
      setEff(c.effective);
      setDefaults(c.defaults);
      setOwn(c.config);
    });
  }, [slug]);
  if (!eff) return <div className="text-sm text-zinc-500">Loading…</div>;

  const value = (k: string) => (k in draft ? draft[k] : eff[k]);
  const set = (k: string, v: Value) => setDraft((d) => ({ ...d, [k]: v }));
  const save = async () => {
    try {
      const c = await api.saveConfig(slug, draft);
      setEff(c.effective);
      setOwn(c.config);
      setDraft({});
      setMsg("Saved. Steps whose settings changed are redone on the next run.");
    } catch (e) {
      setMsg(String(e));
    }
  };
  // null removes this project's own value, so the app-wide default (main Settings page) applies again
  const reset = async () => {
    const keys = GROUPS.flatMap((g) => g.keys);
    const c = await api.saveConfig(slug, Object.fromEntries(keys.map((k) => [k, null])));
    setEff(c.effective);
    setOwn(c.config);
    setDraft({});
    setMsg("Back to the defaults from Settings.");
  };
  const differs = (k: string) => k in own && own[k] !== defaults[k];

  return (
    <div className="space-y-5">
      <p className="text-xs text-zinc-500">Shape, crop, background, logo and copyright text are in the <b>Look</b> tab. The values
        here start from the defaults on the main <b>Settings</b> page; change one to use it for this project only.</p>
      {GROUPS.map((g) => (
        <div key={g.title}>
          <div className="h2">{g.title}</div>
          <div className="grid gap-x-6 gap-y-3 md:grid-cols-2">
            {g.keys.map((k) => FIELDS[k]).map((f) => (
              <FieldLabel key={f.key} field={f}
                note={differs(f.key) && <span className="ml-1 text-amber-400/80" title={`Default: ${String(defaults[f.key])}`}>· this project only</span>}>
                <FieldInput field={f} value={value(f.key) as Value} onChange={(v) => set(f.key, v)} />
              </FieldLabel>
            ))}
          </div>
        </div>
      ))}
      <div className="flex items-center gap-3">
        <button className="btn" disabled={!Object.keys(draft).length} onClick={save}>Save settings</button>
        <button className="btn-ghost" onClick={reset}>Defaults</button>
        {msg && <span className="text-xs text-zinc-400">{msg}</span>}
      </div>
    </div>
  );
}
