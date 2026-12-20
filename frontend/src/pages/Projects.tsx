import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, type Project } from "../api/client";
import { useEvents } from "../api/events";
import DeleteDialog from "../components/DeleteDialog";
import VideoCard from "../components/VideoCard";

function NewProjectCard() {
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const nav = useNavigate();

  const pick = (f: File | null) => {
    setFile(f);
    if (f) {
      setPath("");
      if (!name) setName(f.name.replace(/\.[^.]+$/, ""));
    }
  };
  const create = async () => {
    setBusy(true);
    setError("");
    try {
      const p = file ? await api.upload(file, name.trim()) : await api.register(path.trim(), name.trim() || undefined);
      nav(`/p/${p.slug}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div
      className={`card flex flex-col gap-2 border-dashed ${drag ? "border-indigo-500 bg-indigo-950/30" : "border-zinc-700"}`}
      onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => { e.preventDefault(); setDrag(false); pick(e.dataTransfer.files?.[0] ?? null); }}
    >
      <div className="flex items-center gap-2 text-base font-semibold">
        <span className="flex h-7 w-7 items-center justify-center rounded-full bg-indigo-600 text-lg leading-none">+</span>
        New project
      </div>
      <input className="input" placeholder="Project name" value={name} onChange={(e) => setName(e.target.value)} />
      <label className="flex cursor-pointer flex-col items-center justify-center rounded border border-zinc-800 bg-zinc-950/60 px-2 py-4 text-center text-xs text-zinc-400 hover:border-zinc-600">
        <input type="file" accept="video/*" className="hidden" onChange={(e) => pick(e.target.files?.[0] ?? null)} />
        {file ? <span className="truncate text-zinc-200">{file.name}</span> : <>Drop a video here or <u>choose a file</u> (copied into the project)</>}
      </label>
      <input
        className="input text-xs"
        placeholder="…or paste a path, e.g. /Volumes/portable/Movie/film.mp4 (used in place)"
        value={path}
        disabled={!!file}
        onChange={(e) => setPath(e.target.value)}
      />
      {error && <div className="text-xs text-red-400">{error}</div>}
      <div className="mt-auto flex gap-2">
        <button className="btn flex-1" disabled={busy || (!file && !path.trim())} onClick={create}>
          {busy ? (file ? "Uploading…" : "Reading…") : "Create"}
        </button>
        {file && <button className="btn-ghost" onClick={() => pick(null)}>Clear</button>}
      </div>
    </div>
  );
}

export default function Projects() {
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api.projects().then(setProjects).catch((e) => setError(String(e))), []);

  useEffect(() => {
    load();
  }, [load]);
  useEvents((e) => {
    if (e.type === "job" && ["queued", "done", "failed", "stopped", "cancelled", "paused"].includes(e.job.status)) load();
  });

  return (
    <div className="space-y-5">
      <div className="flex items-baseline justify-between">
        <h1 className="text-xl font-semibold">Projects</h1>
        {projects && <span className="text-xs text-zinc-500">{projects.length} project{projects.length === 1 ? "" : "s"}</span>}
      </div>
      {error && <div className="text-sm text-red-400">{error}</div>}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <NewProjectCard />
        {projects === null ? (
          <div className="text-sm text-zinc-500">Loading…</div>
        ) : (
          projects.map((p) => <VideoCard key={p.slug} p={p} onDelete={() => setDeleting(p)} />)
        )}
      </div>
      {deleting && (
        <DeleteDialog
          p={deleting}
          onClose={() => setDeleting(null)}
          onDeleted={() => {
            setDeleting(null);
            load();
          }}
        />
      )}
    </div>
  );
}
