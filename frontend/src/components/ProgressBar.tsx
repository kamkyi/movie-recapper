const COLORS: Record<string, string> = {
  running: "bg-indigo-500",
  done: "bg-emerald-500",
  failed: "bg-red-500",
  skipped: "bg-zinc-600",
  queued: "bg-zinc-700",
  paused: "bg-amber-500",
  stopped: "bg-zinc-500",
  cancelled: "bg-red-800",
};

export default function ProgressBar({ value, status = "running" }: { value: number; status?: string }) {
  return (
    <div className="h-2 w-full overflow-hidden rounded bg-zinc-800">
      <div
        className={`h-full transition-[width] duration-300 ${COLORS[status] ?? COLORS.running}`}
        style={{ width: `${Math.round(Math.max(0, Math.min(1, value)) * 100)}%` }}
      />
    </div>
  );
}
