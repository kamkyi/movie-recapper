import { useEffect, useState } from "react";
import { api, type ClipDesign, type Design, type EffectKey, type EffectNames, type ExtraLine, type Extras } from "../api/client";

const KINDS: [ExtraLine["kind"], string][] = [
  ["who", "Who"], ["why", "Why"], ["skipped", "What was skipped"], ["meaning", "What it means"],
];
const VISUALS: [ExtraLine["visual"]["type"], string][] = [
  ["people", "Who is who"], ["timeline", "Timeline"], ["place", "Place"], ["text", "Big text"], ["stock", "Stock video"], ["freeze", "Freeze frame + name"],
];
const EFFECTS: [EffectKey, string][] = [["look", "Look"], ["overlay", "Overlay"], ["motion", "Camera"], ["enter", "Start"]];
const NAMES: Record<string, string> = {
  off: "clean", cinema: "cinema grain", old: "old film", push_in: "slow zoom in", pull_out: "slow zoom out",
  fade: "from black", flash: "white flash", cut: "plain cut", teal_orange: "teal and orange", bleach: "bleach bypass",
};
const toText = (items: ExtraLine["visual"]["items"]) => items.map((i) => (i.note ? `${i.label} | ${i.note}` : i.label)).join("\n");
const toItems = (text: string) =>
  text.split("\n").filter((l) => l.trim()).map((l) => {
    const [label, ...note] = l.split("|");
    return { label: label.trim(), note: note.join("|").trim() };
  });

type Row = ExtraLine & { itemsText: string };
const rows = (x: Extras): Row[] => x.items.map((i) => ({ ...i, itemsText: toText(i.visual.items) }));

const PLAIN: Design = { look: "off", overlay: "none", motion: "none", enter: "cut", why: "" };

/** The four effect menus of one clip or card. */
function Effects({ value, names, onChange, skip }: {
  value: Partial<Design>; names: EffectNames; onChange: (v: Partial<Design>) => void; skip?: string;
}) {
  return (
    <>
      {EFFECTS.map(([key, label]) => (
        <select key={key} className="input" aria-label={label} title={label} value={value[key] ?? PLAIN[key]}
          onChange={(e) => onChange({ [key]: e.target.value })}>
          {names[key].filter((n) => n !== skip).map((n) => <option key={n} value={n}>{label}: {NAMES[n] ?? n.replace(/_/g, " ")}</option>)}
        </select>
      ))}
    </>
  );
}

/** Extra story lines: spoken between two clips, each with a card or stock video. */
export default function ExtrasEditor({ slug, extras, clips, narrated, stock, effects, onSaved }: {
  slug: string; extras: Extras; clips: number; narrated: number; stock: string[]; effects: EffectNames; onSaved: (x: Extras) => void;
}) {
  const [list, setList] = useState<Row[]>(rows(extras));
  const [design, setDesign] = useState(extras.design);
  const [dirty, setDirty] = useState(false);
  const [msg, setMsg] = useState("");
  const [preview, setPreview] = useState<{ clip: number; url: string } | null>(null);
  const [previewing, setPreviewing] = useState<number | null>(null);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  useEffect(() => {
    setList(rows(extras));
    setDesign(extras.design);
    setDirty(false);
  }, [extras]);

  const change = (next: Row[]) => {
    setList(next);
    setDirty(true);
  };
  const edit = (i: number, v: Partial<Row>) => change(list.map((x, k) => (k === i ? { ...x, ...v } : x)));
  const look = (i: number, v: Partial<ExtraLine["visual"]>) => edit(i, { visual: { ...list[i].visual, ...v } });
  const save = async () => {
    try {
      const items = list.map(({ itemsText, ...x }) => ({ ...x, visual: { ...x.visual, items: toItems(itemsText) } }));
      onSaved(await api.saveExtras(slug, narrated ? items : null, design));
      setMsg("Saved. Voice and pictures of changed lines are made again on the next render.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  const previewClip = async (clip: number, value: ClipDesign) => {
    setPreviewing(clip);
    setMsg("");
    setPreview(null);
    try {
      setPreview({ clip, url: URL.createObjectURL(await api.scenePreview(slug, clip, value)) });
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setPreviewing(null);
    }
  };

  const applyToAll = ({ look, motion, enter, overlay }: ClipDesign) => {
    setDesign(Object.fromEntries(Array.from({ length: clips }, (_, index) => {
      const key = String(index + 1);
      const existing = design[key] ?? { ...PLAIN, title: "" };
      return [key, { ...existing, look, motion, enter, overlay }];
    })));
    setDirty(true);
  };

  return (
    <section>
      {narrated > 0 && <>
      <div className="h2">Extra story lines {extras.written_by && <span className="normal-case text-zinc-500">· {extras.written_by}</span>}</div>
      <p className="mb-2 text-xs text-zinc-500">
        Short lines spoken between the clips to explain who, why, or what was skipped.
        {stock.length === 0 && " Stock video needs a free Pexels or Pixabay key (Settings → AI keys & models); until then those lines show a text card."}
      </p>
      <div className="space-y-2">
        {list.map((x, i) => (
          <div key={x.id ?? `new${i}`} className="space-y-2 rounded border border-indigo-900/60 bg-indigo-950/20 p-2">
            <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
              <select className="input" aria-label="Position" value={x.after} onChange={(e) => edit(i, { after: Number(e.target.value) })}>
                {Array.from({ length: narrated + 1 }, (_, n) => <option key={n} value={n}>{n ? `After clip ${n}` : "Before clip 1"}</option>)}
              </select>
              <select className="input" aria-label="Explains" value={x.kind} onChange={(e) => edit(i, { kind: e.target.value as Row["kind"] })}>
                {KINDS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <select className="input" aria-label="Picture" value={x.visual.type} onChange={(e) => look(i, { type: e.target.value as Row["visual"]["type"] })}>
                {VISUALS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
              <Effects value={x.visual} names={effects} skip="rewind" onChange={(v) => look(i, v)} />
              <button className="btn-ghost ml-auto text-red-300" onClick={() => change(list.filter((_, k) => k !== i))}>Remove</button>
            </div>
            {x.visual.why && <div className="text-xs italic text-zinc-500">{x.visual.why}</div>}
            <textarea className="input w-full" rows={2} placeholder="Spoken line" value={x.text} onChange={(e) => edit(i, { text: e.target.value })} />
            <input className="input w-full" placeholder="Title on screen" value={x.visual.title} onChange={(e) => look(i, { title: e.target.value })} />
            {x.visual.type === "stock" ? (
              <input className="input w-full" placeholder="English search words, e.g. city rain night" value={x.visual.search}
                onChange={(e) => look(i, { search: e.target.value })} />
            ) : x.visual.type !== "text" && (
              <textarea className="input w-full" rows={3} placeholder={"One per line:  name | short note"} value={x.itemsText}
                onChange={(e) => edit(i, { itemsText: e.target.value })} />
            )}
          </div>
        ))}
      </div>
      </>}
      <div className="h2 mt-4">Design of the film clips</div>
      <div className="space-y-2">
        {Array.from({ length: clips }, (_, k) => k + 1).map((n) => {
          const d: ClipDesign = design[n] ?? { ...PLAIN, title: "" };
          const set = (v: Partial<ClipDesign>) => { setDesign({ ...design, [n]: { ...d, ...v } }); setDirty(true); };
          return (
            <div key={n} className="rounded border border-zinc-800 p-2">
              <div className="flex flex-wrap items-center gap-2 text-xs text-zinc-400">
                <b className="text-zinc-200">Clip {n}</b>
                <Effects value={d} names={effects} onChange={set} />
                <input className="input" placeholder="Words on the picture" value={d.title} onChange={(e) => set({ title: e.target.value })} />
                <button type="button" className="btn-ghost" disabled={previewing !== null} onClick={() => previewClip(n, d)}>
                  {previewing === n ? "Preparing…" : "Preview style"}
                </button>
                {clips > 1 && <button type="button" className="btn-ghost" onClick={() => applyToAll(d)}>Apply style to all</button>}
              </div>
              {d.why && <div className="mt-1 text-xs italic text-zinc-500">{d.why}</div>}
              {preview?.clip === n && <video className="mt-2 max-h-72 rounded bg-black" src={preview.url} controls playsInline />}
            </div>
          );
        })}
      </div>
      <div className="mt-3 flex items-center gap-3">
        <button className="btn" disabled={!dirty} onClick={save}>{narrated ? "Save lines and design" : "Save design"}</button>
        {narrated > 0 && <button className="btn-ghost" onClick={() => change([...list, {
          after: narrated, kind: "why", text: "", itemsText: "", visual: { type: "text", title: "", items: [], search: "", ...PLAIN },
        }])}>+ Add a line</button>}
        {msg && <span className="text-xs text-zinc-400">{msg}</span>}
      </div>
    </section>
  );
}
