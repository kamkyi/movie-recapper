import type { Job, StepRun } from "../api/client";
import ProgressBar from "./ProgressBar";

const BADGE: Record<string, string> = {
  running: "text-indigo-300",
  done: "text-emerald-400",
  failed: "text-red-400",
  skipped: "text-zinc-400",
  queued: "text-zinc-500",
  stopped: "text-zinc-400",
  cancelled: "text-red-400",
};

function latestRuns(jobs: Job[]): Record<string, StepRun> {
  // jobs come newest first; keep the newest run of each step
  const out: Record<string, StepRun> = {};
  for (const job of jobs) for (const s of job.steps) if (!out[s.name]) out[s.name] = s;
  return out;
}

export default function StepList({
  steps,
  jobs,
  doneHints,
  onRun,
  busy,
  using = {},
}: {
  steps: { name: string; title: string }[];
  jobs: Job[];
  doneHints: Record<string, boolean>;
  onRun: (step: string) => void;
  busy: boolean;
  using?: Record<string, string>;
}) {
  const runs = latestRuns(jobs);
  return (
    <ol className="space-y-3">
      {steps.map((p, i) => {
        const run = runs[p.name];
        const status = run?.status ?? (doneHints[p.name] ? "done" : undefined);
        return (
          <li key={p.name}>
            <div className="mb-1 flex items-center justify-between gap-3 text-sm">
              <span>
                <span className="mr-2 text-zinc-500">{i + 1}.</span>
                {p.title}
                {using[p.name] && <span className="text-indigo-300/80"> / {using[p.name]}</span>}
              </span>
              <span className="flex items-center gap-3">
                {status && <span className={`text-xs ${BADGE[status]}`}>{status}</span>}
                <button
                  className="rounded px-1.5 text-xs text-zinc-400 hover:bg-zinc-800 hover:text-white disabled:opacity-30"
                  title={`Run only "${p.title}"`}
                  disabled={busy}
                  onClick={() => onRun(p.name)}
                >
                  ▶
                </button>
              </span>
            </div>
            {run && (
              <>
                <ProgressBar value={run.status === "done" ? 1 : run.progress} status={run.status} />
                {run.message && (
                  <div className="mt-1 truncate text-xs text-zinc-400" title={run.message}>
                    {run.message}
                  </div>
                )}
              </>
            )}
          </li>
        );
      })}
    </ol>
  );
}
