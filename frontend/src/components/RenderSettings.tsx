import { useEffect, useState } from "react";
import { api, type Config } from "../api/client";

type Field =
  | { key: string; label: string; type: "select"; options: [string, string][]; help?: string }
  | { key: string; label: string; type: "number"; step?: number; min?: number; max?: number; help?: string }
  | { key: string; label: string; type: "range"; min: number; max: number; help?: string }
  | { key: string; label: string; type: "bool"; help?: string }
  | { key: string; label: string; type: "text"; help?: string };

const GROUPS: { title: string; fields: Field[] }[] = [
  {
    title: "Quality",
    fields: [
      { key: "resolution", label: "Resolution", type: "select", options: [["1080", "1080p"], ["720", "720p"]] },
      { key: "quality", label: "Quality", type: "range", min: 30, max: 95, help: "75 = the old scripts' x264 crf 20" },
      { key: "encoder", label: "Encoder", type: "select", options: [["auto", "Auto (GPU if it works)"], ["x264", "CPU x264 (smaller files)"]] },
    ],
  },
  {
    title: "Sound and captions",
    fields: [
      { key: "audio_mode", label: "Movie sound", type: "select", options: [["duck", "Dips under the voice"], ["fixed", "Fixed low level"]] },
      { key: "duck_volume", label: "Movie level when nobody narrates", type: "number", step: 0.05, min: 0, max: 1 },
      { key: "bg_volume", label: "Fixed level under the voice", type: "number", step: 0.05, min: 0, max: 1 },
      { key: "align_narration", label: "Start the voice in a dialogue gap", type: "bool" },
      { key: "tail", label: "Seconds after the voice", type: "number", step: 0.1, min: 0, max: 5 },
      { key: "captions", label: "Burn in Burmese captions", type: "bool" },
      { key: "caption_font", label: "Caption font", type: "text", help: "auto = Pyidaungsu, Noto Sans Myanmar or Padauk" },
    ],
  },
  {
    title: "Voice",
    fields: [
      { key: "voice", label: "edge-tts voice", type: "select", options: [["my-MM-ThihaNeural", "Thiha (male)"], ["my-MM-NilarNeural", "Nilar (female)"]] },
      { key: "rate", label: "Rate", type: "text" },
      { key: "pitch", label: "Pitch", type: "text" },
      { key: "fx", label: "Voice effects (ffmpeg -af)", type: "text" },
    ],
  },
  {
    title: "Story",
    fields: [
      { key: "segments", label: "Clips in the recap", type: "number", step: 1, min: 2, max: 40 },
      { key: "target_minutes", label: "Target length (minutes)", type: "number", step: 0.5, min: 0.5, max: 30 },
      { key: "language", label: "Speech language", type: "text", help: "auto, zh, en, ..." },
      { key: "narration_language", label: "Narration language", type: "text" },
    ],
  },
];

export default function RenderSettings({ slug }: { slug: string }) {
  const [eff, setEff] = useState<Config | null>(null);
  const [defaults, setDefaults] = useState<Config>({});
  const [draft, setDraft] = useState<Config>({});
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.config(slug).then((c) => {
      setEff(c.effective);
      setDefaults(c.defaults);
    });
  }, [slug]);
  if (!eff) return <div className="text-sm text-zinc-500">Loading…</div>;

  const value = (k: string) => (k in draft ? draft[k] : eff[k]);
  const set = (k: string, v: string | number | boolean) => setDraft((d) => ({ ...d, [k]: v }));
  const save = async () => {
    try {
      const c = await api.saveConfig(slug, draft);
      setEff(c.effective);
      setDraft({});
      setMsg("Saved. Steps whose settings changed are redone on the next run.");
    } catch (e) {
      setMsg(String(e));
    }
  };
  const reset = async () => {
    const keys = GROUPS.flatMap((g) => g.fields.map((f) => f.key));
    const c = await api.saveConfig(slug, Object.fromEntries(keys.map((k) => [k, defaults[k]])));
    setEff(c.effective);
    setDraft({});
    setMsg("Back to defaults.");
  };

  return (
    <div className="space-y-5">
      <p className="text-xs text-zinc-500">Shape, crop, background, logo and copyright text are in the <b>Look</b> tab.</p>
      {GROUPS.map((g) => (
        <div key={g.title}>
          <div className="h2">{g.title}</div>
          <div className="grid gap-x-6 gap-y-3 md:grid-cols-2">
            {g.fields.map((f) => (
              <label key={f.key} className="flex flex-col gap-1 text-sm">
                <span className="text-xs text-zinc-400">
                  {f.label}
                  {f.help && <span className="ml-1 text-zinc-600">· {f.help}</span>}
                </span>
                {f.type === "select" ? (
                  <select
                    className="input"
                    value={String(value(f.key))}
                    onChange={(e) => set(f.key, f.key === "resolution" ? Number(e.target.value) : e.target.value)}
                  >
                    {f.options.map(([v, l]) => (
                      <option key={v} value={v}>{l}</option>
                    ))}
                  </select>
                ) : f.type === "bool" ? (
                  <input type="checkbox" className="h-4 w-4" checked={Boolean(value(f.key))} onChange={(e) => set(f.key, e.target.checked)} />
                ) : f.type === "range" ? (
                  <span className="flex items-center gap-2">
                    <input type="range" min={f.min} max={f.max} value={Number(value(f.key))} onChange={(e) => set(f.key, Number(e.target.value))} className="flex-1" />
                    <span className="w-8 text-right text-xs">{String(value(f.key))}</span>
                  </span>
                ) : f.type === "number" ? (
                  <input
                    className="input"
                    type="number"
                    step={f.step}
                    min={f.min}
                    max={f.max}
                    value={Number(value(f.key))}
                    onChange={(e) => set(f.key, Number(e.target.value))}
                  />
                ) : (
                  <input className="input" value={String(value(f.key))} onChange={(e) => set(f.key, e.target.value)} />
                )}
              </label>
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
