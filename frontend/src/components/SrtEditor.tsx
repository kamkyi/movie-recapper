import { useEffect, useMemo, useRef, useState } from "react";
import { api, fmtSrtTime, parseSrtTime, type Cue } from "../api/client";

/** Video next to the cue table. Click a cue to seek; edit text and times; save writes the SRT. */
export default function SrtEditor({ slug, version }: { slug: string; version: number }) {
  const video = useRef<HTMLVideoElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [file, setFile] = useState<string | null>(null);
  const [cues, setCues] = useState<Cue[]>([]);
  const [editing, setEditing] = useState<number | null>(null);
  const [now, setNow] = useState(0);
  const [dirty, setDirty] = useState(false);
  const [filter, setFilter] = useState("");
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.srt(slug).then((r) => {
      setFile(r.file);
      setCues(r.cues);
      setDirty(false);
    });
  }, [slug, version]);

  const current = useMemo(() => cues.findIndex((c) => now >= c.start && now < c.end), [cues, now]);

  useEffect(() => {
    if (current < 0 || editing !== null || filter) return;
    list.current?.querySelector(`[data-i="${current}"]`)?.scrollIntoView({ block: "nearest" });
  }, [current, editing, filter]);

  const seek = (i: number) => {
    if (video.current) {
      video.current.currentTime = cues[i].start;
      void video.current.play().catch(() => undefined);
    }
  };

  const update = (i: number, patch: Partial<Cue>) => {
    setCues((cs) => cs.map((c, k) => (k === i ? { ...c, ...patch } : c)));
    setDirty(true);
  };

  const save = async () => {
    const bad = cues.findIndex((c) => !(c.end > c.start));
    if (bad >= 0) {
      setMsg(`Cue ${bad + 1} ends before it starts`);
      return;
    }
    try {
      const r = await api.saveSrt(slug, cues);
      setDirty(false);
      setMsg(`Saved ${r.saved} cues`);
    } catch (e) {
      setMsg(String(e));
    }
  };

  const shown = cues.map((c, i) => ({ c, i })).filter(({ c }) => !filter || c.text.toLowerCase().includes(filter.toLowerCase()));

  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)]">
      <div>
        <video
          ref={video}
          src={`/api/projects/${slug}/video`}
          controls
          preload="metadata"
          onTimeUpdate={(e) => setNow(e.currentTarget.currentTime)}
          className="w-full rounded bg-black"
        />
        <div className="mt-2 min-h-[3rem] rounded bg-zinc-900 p-2 text-center text-sm">
          {current >= 0 ? cues[current].text : <span className="text-zinc-600">no subtitle here</span>}
        </div>
      </div>
      <div className="flex min-h-0 flex-col">
        <div className="mb-2 flex items-center gap-2">
          <span className="text-xs text-zinc-400">{file ?? "no SRT yet"} · {cues.length} cues</span>
          <input className="input ml-auto w-40" placeholder="Search text" value={filter} onChange={(e) => setFilter(e.target.value)} />
          <button className="btn" disabled={!dirty} onClick={save}>Save</button>
        </div>
        {msg && <div className="mb-2 text-xs text-zinc-400">{msg}</div>}
        <div ref={list} className="max-h-[60vh] overflow-y-auto rounded border border-zinc-800">
          {shown.map(({ c, i }) => (
            <div
              key={i}
              data-i={i}
              onClick={() => {
                if (editing !== i) seek(i);
                setEditing(i);
              }}
              className={`cursor-pointer border-b border-zinc-800/70 px-2 py-1.5 text-sm ${i === current ? "bg-indigo-950/60" : "hover:bg-zinc-900"}`}
            >
              {editing === i ? (
                <div className="space-y-1" onClick={(e) => e.stopPropagation()}>
                  <div className="flex gap-2">
                    <TimeInput value={c.start} onChange={(t) => update(i, { start: t })} />
                    <TimeInput value={c.end} onChange={(t) => update(i, { end: t })} />
                    <button className="btn-ghost ml-auto py-0.5" onClick={() => seek(i)}>▶</button>
                    <button className="btn-ghost py-0.5" onClick={() => setEditing(null)}>Done</button>
                  </div>
                  <textarea
                    className="input w-full"
                    rows={2}
                    value={c.text}
                    autoFocus
                    onChange={(e) => update(i, { text: e.target.value })}
                  />
                </div>
              ) : (
                <div className="flex gap-3">
                  <span className="shrink-0 font-mono text-xs text-zinc-500">{fmtSrtTime(c.start).slice(0, 8)}</span>
                  <span className="whitespace-pre-wrap">{c.text}</span>
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function TimeInput({ value, onChange }: { value: number; onChange: (t: number) => void }) {
  const [text, setText] = useState(fmtSrtTime(value));
  useEffect(() => setText(fmtSrtTime(value)), [value]);
  const ok = parseSrtTime(text) !== null;
  return (
    <input
      className={`input w-32 font-mono text-xs ${ok ? "" : "border-red-500"}`}
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={() => {
        const t = parseSrtTime(text);
        if (t !== null) onChange(t);
        else setText(fmtSrtTime(value));
      }}
    />
  );
}
