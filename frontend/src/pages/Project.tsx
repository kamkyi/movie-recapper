import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, fmtTime, type EngineInfo, type ExportResult, type Job, type Project as P } from "../api/client";
import { useEvents } from "../api/events";
import DeleteDialog from "../components/DeleteDialog";
import JobTimeline from "../components/JobTimeline";
import LookPanel from "../components/LookPanel";
import RenderSettings from "../components/RenderSettings";
import ResultsPanel from "../components/ResultsPanel";
import SrtEditor from "../components/SrtEditor";
import StepList from "../components/StepList";
import StoryPanel from "../components/StoryPanel";
import { StageBadge, audioSummary } from "../components/VideoCard";

const TABS = [
  ["run", "Progress"],
  ["story", "Story"],
  ["look", "Look"],
  ["subtitles", "Subtitles"],
  ["settings", "Settings"],
  ["results", "Results"],
] as const;

type Step = { name: string; title: string };
const LIVE = ["queued", "running", "paused"];
const ANALYZE = new Set(["extract_audio", "transcribe", "scenes", "look_scenes", "story_check", "plan", "write_narration", "explain"]);

export default function Project() {
  const { slug = "" } = useParams();
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab = params.get("tab") ?? "run";
  const [p, setP] = useState<P | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [using, setUsing] = useState<Record<string, string>>({});   // step -> "Gemini · model" (from Settings)
  const [pipes, setPipes] = useState<{ full: Step[]; preview: Step[]; analyze: Step[]; recap: Step[] } | null>(null);
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [engine, setEngine] = useState("auto");
  const [redo, setRedo] = useState(false);
  const [version, setVersion] = useState(0);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const [exporting, setExporting] = useState(false);
  const [exported, setExported] = useState<ExportResult | null>(null);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  const reload = useCallback(() => {
    api.project(slug).then(setP).catch((e) => setError(String(e)));
    api.jobs(slug).then(setJobs);
    api.stepEngines().then(setUsing).catch(() => {});
  }, [slug]);

  useEffect(() => {
    reload();
    api.pipelines().then(setPipes);
    api.settings().then((s) => {
      setEngines(s.engines);
      setEngine(s.transcribe_engine);
    });
  }, [reload]);

  // WebSockets are live updates, not the source of truth. Rehydrate from the
  // persisted job rows while work is active so navigation, reconnects, or a
  // missed event cannot make progress look lost.
  useEffect(() => {
    if (!jobs.some((j) => LIVE.includes(j.status))) return;
    const timer = window.setInterval(reload, 5000);
    return () => window.clearInterval(timer);
  }, [jobs, reload]);

  useEffect(() => {
    if (!menu) return;
    const close = (e: MouseEvent) => !menuRef.current?.contains(e.target as Node) && setMenu(false);
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [menu]);

  useEvents((e) => {
    if (!p) return;
    if (e.type === "job" && e.job.project_id === p.id) {
      setJobs((js) => [e.job, ...js.filter((j) => j.id !== e.job.id)].sort((a, b) => b.id - a.id));
      if (!LIVE.includes(e.job.status)) {
        setNote("");
        reload();
        setVersion((v) => v + 1);
      }
    } else if (e.type === "step") {
      setJobs((js) =>
        js.map((j) =>
          j.id !== e.job_id
            ? j
            : {
                ...j,
                steps: j.steps.map((s) =>
                  s.id === e.id
                    ? { ...s, status: e.status as never, progress: e.progress, message: e.message,
                        started_at: e.started_at ?? s.started_at, finished_at: e.finished_at ?? s.finished_at }
                    : s,
                ),
              },
        ),
      );
    } else if (e.type === "job_note" && jobs.some((j) => j.id === e.job_id)) {
      setNote(e.note);
    }
  });

  if (!p || !pipes) return <div className="text-sm text-zinc-500">{error || "Loading…"}</div>;

  const running = jobs.find((j) => LIVE.includes(j.status));
  const latest = jobs[0];
  const canRecap = p.has_plan || (Array.isArray(p.config?.clips) && p.config.clips.length > 0);
  const start = async (names: string[], extra: Record<string, unknown> = {}) => {
    setError("");
    setExported(null);
    try {
      const job = await api.startJob(slug, names, { force: redo, engine, ...extra });
      setJobs((js) => [job, ...js]);
      setParams({ tab: "run" });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const act = (action: "pause" | "resume" | "stop" | "continue") => async () => {
    if (!latest) return;
    try {
      const r = await api.jobAction(slug, latest.id, action);
      if (action === "continue") setJobs((js) => [r as unknown as Job, ...js]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const doExport = async () => {
    setExporting(true);
    setError("");
    try {
      let r = await api.exportRecap(slug, "final");
      if (r.need_path) {
        const dest = window.prompt(`${r.error ?? "No folder picker here"}. Type a folder to save the recap in:`, r.default_dir ?? "~");
        r = dest ? await api.exportRecap(slug, "final", dest) : { ok: false, cancelled: true };
      }
      if (r.ok) setExported(r);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setExporting(false);
    }
  };

  const v = p.meta.video;
  const lastKind = latest && latest.steps.every((s) => ANALYZE.has(s.name)) ? "analyze" : "render";
  const hints: Record<string, boolean> = {
    extract_audio: !!p.files.wav,
    transcribe: !!p.files.srt,
    scenes: p.has_scenes,
    story_check: p.has_story_check,
    plan: p.has_plan || p.counts.clips > 0,
    write_narration: p.has_narration_text,
    explain: p.has_extras,
    broll: p.has_broll,
    narrate: p.counts.narration > 0,
    cut: p.counts.clips > 0,
    reframe: p.counts.final > 0,
    recap: !!p.files.recap,
    stranger_read: p.has_stranger_read,
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-start gap-4">
        {p.has_thumb && <img src={`/api/projects/${slug}/thumb`} alt="" className="h-16 rounded" />}
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <h1 className="truncate text-xl font-semibold">{p.name}</h1>
            <StageBadge p={p} />
          </div>
          <div className="mt-1 text-xs text-zinc-400">
            {fmtTime(p.meta.duration)} · {v ? `${v.width}×${v.height} ${v.codec} ${v.fps}fps` : "no video"} · audio: {audioSummary(p)}
            {p.meta.language && <> · speech: {p.meta.language}</>}
          </div>
          <div className="mt-0.5 truncate text-xs text-zinc-500" title={p.source_path}>{p.source_path}</div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-ghost" disabled={!!running} onClick={() => start(pipes.analyze.map((s) => s.name))}
            title="Audio, subtitles, scenes, story check, clip plan and narration">
            🔍 Scan & analyze
          </button>
          <button className="btn" disabled={!!running || !canRecap} onClick={() => start(pipes.recap.map((s) => s.name))}
            title={canRecap ? "Voice, cut, look, mix and join" : "Scan & analyze first"}>
            🎬 Recap now
          </button>
          <button
            className="rounded-md bg-emerald-600 px-3 py-1.5 text-sm font-medium text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:bg-zinc-800 disabled:text-zinc-500"
            disabled={!p.has_final || !!running || exporting}
            onClick={doExport}
            title={p.has_final ? "Save the recap to a folder you choose" : "Available when the recap is done"}
          >
            {exporting ? "Choose a folder…" : "⬇ Export"}
          </button>
          <div ref={menuRef} className="relative">
            <button className="btn-ghost px-2" aria-label="More" onClick={() => setMenu((m) => !m)}>⋯</button>
            {menu && (
              <div className="absolute right-0 top-9 z-20 w-52 overflow-hidden rounded border border-zinc-700 bg-zinc-900 text-sm shadow-lg">
                {p.has_final && <a className="block px-3 py-2 hover:bg-zinc-800" href={`/api/projects/${slug}/recap`} download>Download in the browser</a>}
                <button className="block w-full px-3 py-2 text-left hover:bg-zinc-800" disabled={!!running}
                  onClick={() => { setMenu(false); start(pipes.preview.map((s) => s.name), { preview: true, limit: 2 }); }}>
                  Quick preview (2 clips, low-res)
                </button>
                <button className="block w-full px-3 py-2 text-left text-red-300 hover:bg-zinc-800" onClick={() => { setMenu(false); setDeleting(true); }}>
                  Delete project…
                </button>
              </div>
            )}
          </div>
        </div>
      </div>

      {exported?.ok && (
        <div className="flex items-center gap-3 rounded border border-emerald-800 bg-emerald-950/40 px-3 py-2 text-sm text-emerald-200">
          Exported to <span className="truncate font-mono text-xs">{exported.path}</span>
          <button className="btn-ghost ml-auto" onClick={() => api.reveal(slug, exported.path!)}>{navigator.platform.startsWith("Mac") ? "Show in Finder" : "Show in folder"}</button>
          <button className="text-zinc-400 hover:text-white" onClick={() => setExported(null)}>✕</button>
        </div>
      )}
      {error && <div className="rounded bg-red-950/40 p-2 text-sm text-red-300">{error}</div>}

      <div className="flex gap-1 overflow-x-auto border-b border-zinc-800">
        {TABS.map(([k, label]) => (
          <button
            key={k}
            onClick={() => setParams({ tab: k })}
            className={`-mb-px border-b-2 px-3 py-2 text-sm ${tab === k ? "border-indigo-500 text-white" : "border-transparent text-zinc-400 hover:text-zinc-200"}`}
          >
            {label}
            {k === "run" && running && <span className="ml-1.5 inline-block h-2 w-2 animate-pulse rounded-full bg-indigo-400" />}
          </button>
        ))}
      </div>

      {tab === "run" && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
          <section className="card space-y-4">
            {latest ? (
              <>
                <JobTimeline job={latest} note={note} using={using} onPause={act("pause")} onResume={act("resume")} onStop={act("stop")}
                  onCancel={() => api.cancelJob(slug, latest.id)} onContinue={act("continue")} />
                {latest.status === "done" && lastKind === "analyze" && (
                  <div className="flex items-center gap-3 rounded border border-indigo-800 bg-indigo-950/30 p-3 text-sm">
                    Analysis done. Read and edit the story and narration, set the look, then press <b>Recap now</b>.
                    <button className="btn ml-auto" onClick={() => setParams({ tab: "story" })}>Go to Story →</button>
                  </div>
                )}
                {latest.status === "done" && lastKind === "render" && p.has_final && (
                  <div className="flex items-center gap-3 rounded border border-emerald-800 bg-emerald-950/30 p-3 text-sm">
                    Your recap is ready.
                    <button className="btn-ghost ml-auto" onClick={() => setParams({ tab: "results" })}>Watch</button>
                    <button className="btn" onClick={doExport}>⬇ Export</button>
                  </div>
                )}
              </>
            ) : (
              <div className="space-y-2 py-6 text-center text-sm text-zinc-400">
                <div className="text-base text-zinc-200">Start with <b>Scan & analyze</b></div>
                <div>It extracts the sound, writes subtitles, finds scenes, checks the story and plans the clips and narration.</div>
                <div>Then edit the story, choose a look, and press <b>Recap now</b>.</div>
              </div>
            )}

            <details className="rounded border border-zinc-800 p-3">
              <summary className="cursor-pointer text-sm text-zinc-300">Advanced: run single steps</summary>
              <div className="mt-3 mb-4 flex flex-wrap items-end gap-3 text-sm">
                <label className="flex flex-col gap-1">
                  <span className="text-xs text-zinc-400">Transcription</span>
                  <select className="input" aria-label="Transcription engine" value={engine} onChange={(e) => setEngine(e.target.value)}>
                    <option value="auto">Auto (by hardware)</option>
                    {engines.map((en) => (
                      <option key={en.name} value={en.name} disabled={!en.available}>
                        {en.title}{en.available ? "" : " (not available)"}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="flex items-center gap-2 pb-1.5">
                  <input type="checkbox" checked={redo} onChange={(e) => setRedo(e.target.checked)} />
                  <span className="text-xs text-zinc-300">redo steps that are already done</span>
                </label>
              </div>
              {redo && (
                <div className="mb-3 rounded bg-amber-950/40 p-2 text-xs text-amber-200">
                  Redo makes every step again (also for the two big buttons). Planning again moves the current clips, narration and recap to archive/.
                </div>
              )}
              <StepList steps={pipes.full} jobs={jobs} using={using} doneHints={hints} busy={!!running} onRun={(name) => start([name])} />
            </details>
          </section>

          <section className="card space-y-2 text-sm">
            <div className="h2">Files</div>
            <Row k="16 kHz WAV" v={p.files.wav} />
            <Row k="Cloud audio" v={p.cloud_chunks ? `${p.cloud_chunks} chunk(s)` : undefined} />
            <Row k="SRT" v={p.files.srt} />
            <Row k="Scenes" v={p.has_scenes ? "scenes.json" : undefined} />
            <Row k="Plan" v={p.has_plan ? "plan.json" : p.counts.clips ? "hand-made clip list" : undefined} />
            <Row k="Narration" v={p.has_narration_text ? `${p.counts.narration} voice file(s)` : undefined} />
            <Row k="Clips" v={p.counts.clips || undefined} />
            <Row k="Reframed" v={p.counts.final || undefined} />
            <Row k="Recap" v={p.files.recap} />
            {p.files.recap && (
              <video src={`/api/projects/${slug}/recap?v=${version}`} controls preload="metadata" className="mt-2 max-h-80 w-full rounded bg-black" />
            )}
          </section>
        </div>
      )}

      {tab === "story" && (
        <section className="card">
          <StoryPanel slug={slug} version={version} onChanged={reload} />
        </section>
      )}
      {tab === "look" && (
        <section className="card">
          <LookPanel p={p} onSaved={reload} />
        </section>
      )}
      {tab === "subtitles" && (
        <section className="card">
          <SrtEditor slug={slug} version={version} />
        </section>
      )}
      {tab === "settings" && (
        <section className="card">
          <RenderSettings slug={slug} />
        </section>
      )}
      {tab === "results" && <ResultsPanel slug={slug} version={version} />}

      {deleting && <DeleteDialog p={p} onClose={() => setDeleting(false)} onDeleted={() => nav("/projects")} />}
    </div>
  );
}

function Row({ k, v }: { k: string; v?: string | number }) {
  return (
    <div className="flex justify-between gap-3">
      <span className="text-zinc-400">{k}</span>
      <span className={`truncate ${v ? "text-zinc-200" : "text-zinc-600"}`}>{v ?? "—"}</span>
    </div>
  );
}
