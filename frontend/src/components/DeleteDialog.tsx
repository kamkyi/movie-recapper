import { useEffect, useState } from "react";
import { api, fmtBytes, type DeleteInfo, type Project } from "../api/client";

/** Confirm deleting a project: lists what goes, asks about the original movie, needs the name typed. */
export default function DeleteDialog({ p, onClose, onDeleted }: { p: Project; onClose: () => void; onDeleted: () => void }) {
  const [info, setInfo] = useState<DeleteInfo | null>(null);
  const [withSource, setWithSource] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api.deleteInfo(p.slug).then(setInfo).catch((e) => setError(String(e)));
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [p.slug, onClose]);

  const go = async () => {
    setBusy(true);
    setError("");
    try {
      await api.deleteProject(p.slug, withSource);
      onDeleted();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4" onClick={onClose}>
      <div className="card w-full max-w-lg space-y-3 text-sm" onClick={(e) => e.stopPropagation()}>
        <div className="text-base font-semibold text-red-300">Delete “{p.name}”?</div>
        {!info ? (
          <div className="text-zinc-500">{error || "Checking…"}</div>
        ) : (
          <>
            <p className="text-zinc-300">
              This removes everything the app made for this project: audio, subtitles, scenes, story, narration, clips, renders and the
              archive folder ({fmtBytes(info.folder_bytes)}). It can't be undone.
            </p>
            <div className="truncate rounded bg-zinc-950 px-2 py-1 font-mono text-xs text-zinc-400" title={info.folder}>{info.folder}</div>
            {info.source_inside ? (
              <div className="rounded bg-red-950/50 p-2 text-xs text-red-200">
                The movie file itself is inside this project ({fmtBytes(info.source_bytes)}), so it will be deleted too.
                {p.slug === "demo" && " This is the demo's movie.mp4, moved here from the whisper folder."}
              </div>
            ) : (
              <label className="flex items-start gap-2 rounded border border-zinc-800 p-2 text-xs text-zinc-300">
                <input type="checkbox" className="mt-0.5" checked={withSource} onChange={(e) => setWithSource(e.target.checked)} />
                <span>
                  Also delete the original video file ({fmtBytes(info.source_bytes)})
                  <span className="block truncate font-mono text-zinc-500" title={info.source}>{info.source}</span>
                </span>
              </label>
            )}
            <label className="flex flex-col gap-1">
              <span className="text-xs text-zinc-400">Type the project name to confirm</span>
              <input className="input" autoFocus value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={p.name} />
            </label>
            {error && <div className="text-xs text-red-400">{error}</div>}
            <div className="flex justify-end gap-2">
              <button className="btn-ghost" onClick={onClose}>Keep it</button>
              <button
                className="rounded-md bg-red-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-red-500 disabled:opacity-40"
                disabled={busy || typed.trim() !== p.name.trim()}
                onClick={go}
              >
                {busy ? "Deleting…" : "Delete forever"}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
