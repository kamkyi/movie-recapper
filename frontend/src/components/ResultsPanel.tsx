import { useEffect, useState } from "react";
import { api, fileUrl, fmtTime, type Results } from "../api/client";
import { StrangerCard } from "./StoryPanel";

export default function ResultsPanel({ slug, version }: { slug: string; version: number }) {
  const [r, setR] = useState<Results | null>(null);
  useEffect(() => {
    api.results(slug).then(setR);
  }, [slug, version]);
  if (!r) return <div className="text-sm text-zinc-500">Loading…</div>;

  return (
    <div className="space-y-6 text-sm">
      <div className="grid gap-4 md:grid-cols-2">
        <Player slug={slug} path={r.final} label="Final recap" version={version} />
        <Player slug={slug} path={r.preview} label="Preview (first clips, low-res)" version={version} />
      </div>
      {r.stranger_read && <StrangerCard s={r.stranger_read} />}
      <div>
        <div className="h2">Clips ({r.segments.length})</div>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {r.segments.map((s) => (
            <div key={s.index} className="card space-y-2 p-3">
              <div className="flex justify-between text-xs text-zinc-400">
                <b className="text-zinc-200">{String(s.index).padStart(2, "0")} {s.act ?? ""}</b>
                <span>{fmtTime(s.start)}–{fmtTime(s.end)}</span>
              </div>
              {s.part ? (
                <video src={fileUrl(slug, s.part, version)} controls preload="none" className="max-h-72 w-full rounded bg-black" />
              ) : (
                <div className="flex h-24 items-center justify-center rounded bg-zinc-900 text-xs text-zinc-600">not rendered yet</div>
              )}
              {s.beat && <div className="text-xs text-zinc-400">{s.beat}</div>}
              {s.narration && <div className="whitespace-pre-wrap text-zinc-200">{s.narration}</div>}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Player({ slug, path, label, version }: { slug: string; path: string | null; label: string; version: number }) {
  return (
    <div className="card">
      <div className="h2 flex justify-between">
        <span>{label}</span>
        {path && (
          <a className="normal-case text-indigo-400 hover:underline" href={fileUrl(slug, path, version)} download>
            Download
          </a>
        )}
      </div>
      {path ? (
        <video src={fileUrl(slug, path, version)} controls preload="metadata" className="max-h-[70vh] w-full rounded bg-black" />
      ) : (
        <div className="text-zinc-600">Not made yet.</div>
      )}
    </div>
  );
}
