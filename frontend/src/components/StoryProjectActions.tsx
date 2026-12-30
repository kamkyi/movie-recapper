import { useEffect, useRef, useState } from "react";

export function StoryProjectMenu({ title, onDelete }: { title: string; onDelete: () => void }) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape") { setOpen(false); trigger.current?.focus(); }
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);
  return <div ref={root} className="absolute right-3 top-3 z-10">
    <button ref={trigger} type="button" aria-label={`Project options for ${title}`} aria-haspopup="menu" aria-expanded={open}
      className="flex h-9 w-9 items-center justify-center rounded-lg text-xl text-zinc-400 hover:bg-zinc-800 hover:text-white focus-visible:outline-2 focus-visible:outline-indigo-500"
      onClick={() => setOpen(value => !value)}>⋯</button>
    {open && <div role="menu" aria-label={`Actions for ${title}`} className="absolute right-0 top-10 w-44 rounded-lg border border-zinc-700 bg-zinc-900 p-1 shadow-xl">
      <button autoFocus role="menuitem" type="button" className="w-full rounded-md px-3 py-2 text-left text-sm text-red-300 hover:bg-red-950/60 focus:bg-red-950/60"
        onClick={() => { setOpen(false); trigger.current?.focus(); onDelete(); }}>Delete project</button>
    </div>}
  </div>;
}

export function StoryDeleteDialog({ title, onDelete, onClose }: { title: string; onDelete: () => Promise<void>; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const deleting = useRef(false);
  useEffect(() => {
    const element = dialog.current!;
    element.showModal();
    return () => element.close();
  }, []);
  const confirm = async () => {
    if (deleting.current) return;
    deleting.current = true; setBusy(true); setError("");
    try { await onDelete(); onClose(); }
    catch (cause) { setError(cause instanceof Error ? cause.message : "Deletion failed. Please retry."); }
    finally { deleting.current = false; setBusy(false); }
  };
  return <dialog ref={dialog} aria-labelledby="story-delete-title" aria-describedby="story-delete-description"
    onCancel={event => { event.preventDefault(); if (!busy) onClose(); }}
    className="card fixed inset-0 m-auto w-[calc(100%-2rem)] max-w-lg space-y-4 text-zinc-100 shadow-2xl backdrop:bg-black/70">
    <h2 id="story-delete-title" className="text-lg font-semibold">Delete “{title}”?</h2>
    <p id="story-delete-description" className="text-sm text-zinc-400">Delete this project and all of its local files? This includes drafts, recordings, rendered videos, and project settings. This action cannot be undone.</p>
    {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
    <div className="flex justify-end gap-2">
      <button autoFocus className="btn-ghost" disabled={busy} onClick={onClose}>Cancel</button>
      <button className="rounded-md bg-red-600 px-4 py-2 text-sm font-medium text-white hover:bg-red-500 disabled:opacity-50" disabled={busy} onClick={() => void confirm()}>{busy ? "Deleting…" : "Delete project"}</button>
    </div>
  </dialog>;
}
