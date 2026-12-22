import { useEffect, useState } from "react";
import { api, type VoiceDirection } from "../api/client";

const label = (n: string) => (n.startsWith("x") ? `Extra ${Number(n.slice(1))}` : `Clip ${Number(n)}`);

/** How the Gemini narrator reads each line: chosen by the AI from the story, editable. */
export default function ToneEditor({ slug, voice, onSaved }: {
  slug: string; voice: VoiceDirection; onSaved: (v: VoiceDirection) => void;
}) {
  const [edits, setEdits] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState("");
  useEffect(() => setEdits({}), [voice]);
  const save = async () => {
    try {
      onSaved(await api.saveTones(slug, edits));
      setMsg("Saved. Changed lines are recorded again on the next render.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <section>
      <div className="h2">How the voice reads the story {voice.written_by && <span className="normal-case text-zinc-500">· {voice.written_by}</span>}</div>
      <p className="mb-2 text-xs text-zinc-500">
        Used by the Gemini voice. {voice.voice && <>The AI chose <b>{voice.voice}</b>. {voice.why}</>}
      </p>
      <div className="space-y-2">
        {Object.entries(voice.tones).map(([n, t]) => (
          <label key={n} className="block text-xs text-zinc-400">
            <span title={t.text}>{label(n)}: {t.text.length > 70 ? `${t.text.slice(0, 70)}…` : t.text}</span>
            <input className="input mt-1 w-full" value={edits[n] ?? t.tone} onChange={(e) => setEdits({ ...edits, [n]: e.target.value })} />
          </label>
        ))}
      </div>
      <div className="mt-3 flex items-center gap-3">
        <button className="btn" disabled={Object.keys(edits).length === 0} onClick={save}>Save tones</button>
        {msg && <span className="text-xs text-zinc-400">{msg}</span>}
      </div>
    </section>
  );
}
