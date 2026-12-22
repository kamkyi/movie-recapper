import { useEffect, useState } from "react";
import type { Job, StepRun } from "../api/client";
import ProgressBar from "./ProgressBar";

/** What each step is doing, in plain words. */
const DOING: Record<string, string> = {
  extract_audio: "Pulling the sound out of the movie",
  transcribe: "Listening to the dialogue and writing subtitles",
  scenes: "Finding where each scene starts",
  look_scenes: "Looking at one picture from each scene",
  story_check: "Checking if the subtitles tell the whole story",
  plan: "Choosing the clips that tell the story",
  write_narration: "Writing the Burmese narration",
  explain: "Adding explaining lines and designing each clip from the story",
  broll: "Drawing the cards and fetching stock video",
  narrate: "Recording the Burmese voice",
  cut: "Cutting the clips out of the movie",
  reframe: "Cropping, background, logo and copyright text",
  recap: "Mixing voice and movie sound, joining the parts",
  stranger_read: "A fresh reader checks the recap makes sense",
};

const ICON: Record<string, string> = {
  done: "✓", running: "●", failed: "✕", skipped: "–", queued: "○", stopped: "■", cancelled: "✕",
};
const COLOR: Record<string, string> = {
  done: "text-emerald-400", running: "text-indigo-300", failed: "text-red-400", skipped: "text-zinc-500",
  queued: "text-zinc-600", stopped: "text-zinc-400", cancelled: "text-red-400",
};

function elapsed(s: StepRun, now: number): string {
  if (!s.started_at) return "";
  const end = s.finished_at ? Date.parse(s.finished_at) : now;
  const sec = Math.max(0, Math.round((end - Date.parse(s.started_at)) / 1000));
  return sec >= 60 ? `${Math.floor(sec / 60)}m ${sec % 60}s` : `${sec}s`;
}

export default function JobTimeline({
  job,
  using = {},
  onPause,
  onResume,
  onStop,
  onCancel,
  onContinue,
  note,
}: {
  job: Job;
  using?: Record<string, string>;
  onPause: () => void;
  onResume: () => void;
  onStop: () => void;
  onCancel: () => void;
  onContinue: () => void;
  note?: string;
}) {
  const live = ["queued", "running", "paused"].includes(job.status);
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    if (!live) return;
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, [live]);
  const paused = job.status === "paused";
  const done = job.steps.filter((s) => ["done", "skipped"].includes(s.status)).length;

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <div className="mr-auto text-sm">
          {job.status === "queued" && <span className="text-zinc-400">Waiting to start…</span>}
          {job.status === "running" && <span className="text-indigo-300">Working… step {Math.min(done + 1, job.steps.length)} of {job.steps.length}</span>}
          {paused && <span className="text-amber-300">Paused</span>}
          {job.status === "done" && <span className="text-emerald-400">Done ✓</span>}
          {job.status === "stopped" && <span className="text-zinc-300">Stopped. Finished steps are kept.</span>}
          {job.status === "cancelled" && <span className="text-red-300">Cancelled</span>}
          {job.status === "failed" && <span className="text-red-300">Failed</span>}
          {note && live && <span className="ml-2 text-xs text-zinc-500">· {note}</span>}
        </div>
        {live && (
          <>
            {paused ? (
              <button className="btn-ghost" onClick={onResume}>▶ Resume</button>
            ) : (
              <button className="btn-ghost" onClick={onPause} disabled={job.status === "queued"} title="Freeze the work now; resume later">❚❚ Pause</button>
            )}
            <button className="btn-ghost" onClick={onStop} title="Let the current step finish, then stop">■ Stop after this step</button>
            <button className="btn-ghost text-red-300" onClick={onCancel} title="Stop right now">✕ Cancel</button>
          </>
        )}
        {["stopped", "cancelled", "failed"].includes(job.status) && job.steps.some((s) => ["stopped", "cancelled", "failed", "queued"].includes(s.status)) && (
          <button className="btn" onClick={onContinue}>Continue from here</button>
        )}
      </div>
      {job.error && job.status === "failed" && <div className="rounded bg-red-950/40 p-2 text-xs text-red-200">{job.error}</div>}
      <ol className="space-y-2.5">
        {job.steps.map((s) => (
          <li key={s.id} className={`rounded border px-3 py-2 ${s.status === "running" ? "border-indigo-800 bg-indigo-950/30" : "border-zinc-800"}`}>
            <div className="flex items-center gap-3 text-sm">
              <span className={`w-4 text-center ${COLOR[s.status]} ${s.status === "running" && !paused ? "animate-pulse" : ""}`}>{ICON[s.status]}</span>
              <span className="font-medium">
                {s.title}
                {using[s.name] && <span className="font-normal text-indigo-300/80"> / {using[s.name]}</span>}
              </span>
              <span className="ml-auto text-xs text-zinc-500">{elapsed(s, now)}</span>
            </div>
            {s.status === "running" || s.status === "queued" ? (
              <div className="ml-7 mt-1 text-xs text-zinc-400">{DOING[s.name] ?? ""}</div>
            ) : null}
            {s.status === "running" && (
              <div className="ml-7 mt-1.5">
                <ProgressBar value={s.progress} status={paused ? "paused" : "running"} />
              </div>
            )}
            {s.message && s.status !== "queued" && (
              <div className="ml-7 mt-1 truncate text-xs text-zinc-500" title={s.message}>{s.message}</div>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}
