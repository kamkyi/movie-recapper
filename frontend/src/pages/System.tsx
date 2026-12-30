import { useEffect, useState } from "react";
import { api, type SystemInfo } from "../api/client";
import { usePreferences } from "../preferences";

export default function System() {
  const { t } = usePreferences();
  const [s, setS] = useState<SystemInfo | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    api.system().then(setS).catch((e) => setError(String(e)));
  }, []);
  if (!s) return <div className="text-sm text-zinc-500">{error || "Checking this machine…"}</div>;
  const h = s.hardware;
  const m = s.models;
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div><div className="text-xs font-semibold uppercase tracking-[0.2em] text-indigo-400">CREATOR SYSTEM DASHBOARD</div><h1 className="mt-1 text-3xl font-semibold tracking-tight">{t("system")}</h1><p className="mt-1 text-sm text-zinc-400">A clear view of the local engines powering your studio.</p></div>
        <span className="rounded-full border border-emerald-800 bg-emerald-950/40 px-3 py-1 text-xs text-emerald-300">● Local-first</span>
      </div>

      {h.warnings.map((w) => (
        <div key={w} className="rounded-md border border-red-800 bg-red-950/50 p-3 text-sm text-red-200">{w}</div>
      ))}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Metric icon="⌘" label="Machine" value={h.os.machine} detail={h.cpu.name} />
        <Metric icon="◌" label="Memory" value={h.ram_gb ? `${h.ram_gb} GB RAM` : "Unknown"} detail={`${h.cpu.cores} CPU cores`} />
        <Metric icon="▶" label="Video" value={h.best_encoder} detail="Best available encoder" />
        <Metric icon="✦" label="Speech" value={s.transcription.auto_pick ?? "Algorithm only"} detail={`${s.transcription.engines.filter((e) => e.available).length} engines available`} />
      </div>

      <div className="grid gap-4 md:grid-cols-2">
        <section className="card space-y-2 text-sm">
          <div className="h2">Machine</div>
          <KV k="OS" v={`${h.os.pretty} (${h.os.machine})`} />
          <KV k="CPU" v={`${h.cpu.name} · ${h.cpu.cores} cores`} />
          <KV k="RAM" v={h.ram_gb ? `${h.ram_gb} GB` : "?"} />
          {h.gpus.length === 0 && <KV k="GPU" v="none found" />}
          {h.gpus.map((g) => (
            <KV
              key={g.name}
              k="GPU"
              v={[g.name, g.cores && `${g.cores} cores`, g.vram_mb && `${g.vram_mb} MB VRAM`, g.driver && `driver ${g.driver}`, g.metal]
                .filter(Boolean)
                .join(" · ")}
            />
          ))}
          {h.cuda && <KV k="CUDA (max)" v={h.cuda} />}
          {h.ubuntu_recommended_driver && <KV k="Ubuntu recommends" v={h.ubuntu_recommended_driver} />}
        </section>

        <section className="card space-y-2 text-sm">
          <div className="h2">Video encoders</div>
          {h.encoders.map((e) => (
            <KV key={e.name} k={e.label} v={e.works ? (e.name === h.best_encoder ? "works · used" : "works") : "listed, but fails here"} ok={e.works} />
          ))}
          <div className="h2 pt-3">Suggested</div>
          <ul className="list-disc space-y-1 pl-5 text-zinc-300">
            {h.suggestions.map((t) => (
              <li key={t}>{t}</li>
            ))}
          </ul>
        </section>

        <section className="card space-y-2 text-sm">
          <div className="h2">Models on disk</div>
          <div className="text-xs text-zinc-500">{m.models_dir}</div>
          <KV k="whisper-cli" v={m.whisper_cpp.cli ?? "not installed (brew install whisper-cpp)"} ok={!!m.whisper_cpp.cli} />
          {m.whisper_cpp.models.map((x) => (
            <KV key={x.path} k="whisper.cpp model" v={`${x.path.split("/").pop()} · ${x.mb} MB`} ok />
          ))}
          <KV k="Silero VAD" v={m.whisper_cpp.vad ? m.whisper_cpp.vad.path.split("/").pop()! : "missing"} ok={!!m.whisper_cpp.vad} />
          <KV k="Face detector" v={m.face ? m.face.path.split("/").pop()! : "missing"} ok={!!m.face} />
          <KV k="mlx-whisper" v={`${m.mlx_whisper.installed ? "installed" : "not installed"} · cached: ${m.mlx_whisper.cached.join(", ") || "none"}`} ok={m.mlx_whisper.installed} />
          <KV k="faster-whisper" v={`${m.faster_whisper.installed ? "installed" : "not installed"} · cached: ${m.faster_whisper.cached.join(", ") || "none"}`} ok={m.faster_whisper.installed} />
          <KV k="edge-tts / MediaPipe" v={`${m.edge_tts ? "yes" : "no"} / ${m.mediapipe ? "yes" : "no"}`} ok={m.edge_tts && m.mediapipe} />
        </section>

        <section className="card space-y-2 text-sm">
          <div className="h2">Transcription engines</div>
          <KV k="Auto picks" v={s.transcription.auto_pick ?? "nothing available"} ok={!!s.transcription.auto_pick} />
          {s.transcription.engines.map((e) => (
            <KV key={e.name} k={e.title} v={e.detail} ok={e.available} />
          ))}
        </section>
      </div>

      {h.driver_help && (
        <section className="card space-y-2 text-sm">
          <div className="h2">GPU driver</div>
          <p className="text-zinc-300">{h.driver_help.note}</p>
          <div className="flex items-center gap-2">
            <code className="rounded bg-zinc-950 px-2 py-1">{h.driver_help.command}</code>
            <button className="btn-ghost" onClick={() => navigator.clipboard.writeText(h.driver_help!.command)}>Copy</button>
            <a className="text-indigo-400 hover:underline" href={h.driver_help.link} target="_blank" rel="noreferrer">NVIDIA's steps</a>
          </div>
        </section>
      )}
    </div>
  );
}

function KV({ k, v, ok }: { k: string; v: string; ok?: boolean }) {
  return (
    <div className="flex justify-between gap-4">
      <span className="shrink-0 text-zinc-400">{k}</span>
      <span className={`truncate text-right ${ok === undefined ? "text-zinc-200" : ok ? "text-emerald-300" : "text-zinc-500"}`} title={v}>
        {v}
      </span>
    </div>
  );
}

function Metric({ icon, label, value, detail }: { icon: string; label: string; value: string; detail: string }) {
  return <section className="rounded-xl border border-zinc-800 bg-gradient-to-br from-zinc-900 to-zinc-950 p-4 shadow-lg shadow-black/10"><div className="flex items-center gap-2 text-xs uppercase tracking-wider text-zinc-500"><span className="grid h-7 w-7 place-items-center rounded-lg bg-indigo-500/15 text-base text-indigo-300">{icon}</span>{label}</div><div className="mt-3 truncate text-lg font-semibold text-zinc-100" title={value}>{value}</div><div className="mt-1 truncate text-xs text-zinc-500" title={detail}>{detail}</div></section>;
}
