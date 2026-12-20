import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { fmtTime, type Project } from "../api/client";

export function audioSummary(p: Project): string {
  const tracks = p.meta.audio ?? [];
  if (!tracks.length) return "no audio";
  return tracks
    .map((a) => `${a.language ?? "und"} ${a.channels === 1 ? "mono" : a.channels === 2 ? "stereo" : `${a.channels}ch`} ${a.codec}`)
    .join(", ");
}

export const STAGE: Record<Project["stage"], [string, string]> = {
  new: ["New", "bg-zinc-700 text-zinc-200"],
  analyzing: ["Analyzing…", "bg-indigo-600/80 text-white animate-pulse"],
  ready: ["Ready to edit", "bg-amber-600/80 text-white"],
  rendering: ["Rendering…", "bg-indigo-600/80 text-white animate-pulse"],
  done: ["Done", "bg-emerald-600/80 text-white"],
};

export function StageBadge({ p }: { p: Project }) {
  const [label, cls] = STAGE[p.stage] ?? STAGE.new;
  const paused = p.job?.status === "paused";
  return <span className={`rounded px-1.5 py-0.5 text-[11px] font-medium ${paused ? "bg-amber-700 text-white" : cls}`}>{paused ? "Paused" : label}</span>;
}

export default function VideoCard({ p, onDelete }: { p: Project; onDelete?: () => void }) {
  const v = p.meta.video;
  const [menu, setMenu] = useState(false);
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => !ref.current?.contains(e.target as Node) && setMenu(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menu]);

  return (
    <div className="card relative transition hover:border-zinc-600">
      <Link to={`/p/${p.slug}`} className="block">
        <div className="relative mb-3 aspect-video overflow-hidden rounded bg-zinc-800">
          {p.has_thumb && <img src={`/api/projects/${p.slug}/thumb`} alt="" className="h-full w-full object-cover" />}
          <span className="absolute left-2 top-2"><StageBadge p={p} /></span>
          {p.meta.duration && (
            <span className="absolute bottom-2 right-2 rounded bg-black/70 px-1.5 text-[11px] text-zinc-200">{fmtTime(p.meta.duration)}</span>
          )}
        </div>
        <div className="truncate pr-8 font-medium">{p.name}</div>
        <div className="mt-1 truncate text-xs text-zinc-400">
          {v ? `${v.width}×${v.height} ${v.fps}fps` : "no video"} · {audioSummary(p)}
        </div>
      </Link>
      {onDelete && (
        <div ref={ref} className="absolute bottom-3 right-3">
          <button className="rounded px-2 text-lg leading-none text-zinc-400 hover:bg-zinc-800 hover:text-white" aria-label="More" onClick={() => setMenu((m) => !m)}>
            ⋯
          </button>
          {menu && (
            <div className="absolute bottom-8 right-0 z-10 w-32 overflow-hidden rounded border border-zinc-700 bg-zinc-900 text-sm shadow-lg">
              <Link to={`/p/${p.slug}`} className="block px-3 py-2 hover:bg-zinc-800">Open</Link>
              <button className="block w-full px-3 py-2 text-left text-red-300 hover:bg-zinc-800" onClick={() => { setMenu(false); onDelete(); }}>
                Delete…
              </button>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
