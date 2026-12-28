import { useEffect, useState } from "react";
import ExtrasEditor from "./ExtrasEditor";
import ToneEditor from "./ToneEditor";
import { api, fileUrl, fmtTime, type StoryData, type StrangerRead } from "../api/client";

export function StrangerCard({ s }: { s: StrangerRead }) {
  return (
    <div className={`rounded border p-3 text-sm ${s.makes_sense ? "border-emerald-800 bg-emerald-950/30" : "border-amber-800 bg-amber-950/30"}`}>
      <div className="mb-1 font-medium">
        Stranger read: {s.makes_sense ? "the story makes sense" : "confusing"} · {s.score}/10
        {s.read_by && <span className="ml-2 text-xs text-zinc-500">{s.read_by}</span>}
      </div>
      <p className="text-zinc-300">{s.story_as_understood}</p>
      {s.confusing.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-amber-200/90">
          {s.confusing.map((c, i) => (
            <li key={i}>Clip {c.clip}: {c.issue}</li>
          ))}
        </ul>
      )}
      {s.suggestions.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-zinc-400">
          {s.suggestions.map((x, i) => (
            <li key={i}>{x}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

export default function StoryPanel({ slug, version, onChanged }: { slug: string; version: number; onChanged: () => void }) {
  const [d, setD] = useState<StoryData | null>(null);
  const [summary, setSummary] = useState("");
  const [ignore, setIgnore] = useState(false);
  const [title, setTitle] = useState("");
  const [knowledge, setKnowledge] = useState(false);
  const [look, setLook] = useState("auto");
  const [seek, setSeek] = useState<number | null>(null);
  const [lines, setLines] = useState<string[]>([]);
  const [msg, setMsg] = useState("");

  useEffect(() => {
    api.story(slug).then((x) => {
      setD(x);
      setLines(x.narration);
    });
    api.config(slug).then((c) => {
      setSummary(String(c.effective.plot_summary ?? ""));
      setIgnore(Boolean(c.effective.ignore_gaps));
      setTitle(String(c.effective.movie_title ?? ""));
      setKnowledge(Boolean(c.effective.use_film_knowledge));
      const v = c.effective.look_scenes;
      setLook(v === true ? "true" : v === false ? "false" : String(v ?? "auto"));
    });
  }, [slug, version]);

  if (!d) return <div className="text-sm text-zinc-500">Loading…</div>;
  const sc = d.story_check;
  const plan = d.plan;
  const segs = plan?.segments ?? [];
  const dirty = lines.some((l, i) => l !== d.narration[i]);

  const saveStoryInput = async () => {
    await api.saveConfig(slug, {
      plot_summary: summary, ignore_gaps: ignore, movie_title: title, use_film_knowledge: knowledge,
      look_scenes: look === "true" ? true : look === "false" ? false : "auto",
    });
    setMsg("Saved. Press Scan & analyze again (with 'redo' ticked) to rewrite the story with this help.");
  };
  const saveLines = async () => {
    try {
      const r = await api.saveNarration(slug, lines);
      setMsg(`Saved narration. ${r.changed.length ? `Voice for line(s) ${r.changed.join(", ")} will be made again on the next 'Voice' run.` : ""}`);
      onChanged();
      setD({ ...d, narration: lines });
    } catch (e) {
      setMsg(String(e));
    }
  };

  return (
    <div className="space-y-6 text-sm">
      <div className="text-zinc-400">
        Brain:{" "}
        {d.llm.algorithm_only ? (
          <b className="text-amber-300">Algorithm only (no LLM key): highlights without narration</b>
        ) : (
          <b className="text-emerald-300">{d.llm.providers.find((p) => p.name === d.llm.active)?.title}</b>
        )}
        {" · "}scenes: {d.scenes.count || "not detected yet"}
      </div>

      {d.scenes.sample.length > 0 && (
        <div className="flex gap-1 overflow-x-auto pb-1">
          {d.scenes.sample.map((s) => (
            <figure key={s.start} className="shrink-0">
              <img src={fileUrl(slug, s.frame!)} alt="" className="h-16 rounded" />
              <figcaption className="text-[10px] text-zinc-500">{fmtTime(s.start)}</figcaption>
            </figure>
          ))}
        </div>
      )}

      {plan?.hook && (
        <section className="rounded-xl border border-indigo-500/30 bg-indigo-950/20 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="h2">Cold open · {plan.hook.strategy ?? "auto"}</div>
            {plan.hook.status === "selected" && plan.hook.scene_start !== undefined && (
              <button className="btn-ghost" onClick={() => setSeek(plan.hook!.scene_start!)}>Preview selected scene</button>
            )}
          </div>
          {plan.hook.status === "selected" ? <>
            <p className="mt-2 text-lg font-semibold text-white">{plan.hook.narration}</p>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-400">
              <span>{fmtTime(plan.hook.scene_start ?? 0)}–{fmtTime(plan.hook.scene_end ?? 0)}</span>
              <span>·</span><span>{plan.hook.type}</span><span>·</span><span>editor score {plan.hook.hook_score}/10</span>
              {plan.hook.overlay && <span className="rounded bg-black/70 px-2 py-1 text-white">Overlay: {plan.hook.overlay.text}</span>}
              {plan.hook.visual_keywords?.map((word) => <span key={word} className="rounded bg-zinc-800 px-1.5 py-0.5">{word}</span>)}
            </div>
            <p className="mt-2 text-xs text-zinc-400">{plan.hook.editor_reason}</p>
            <div className="mt-3 grid gap-2 md:grid-cols-3">
              {plan.hook.candidates.map((candidate) => (
                <div key={candidate.id} className={`rounded border p-2 ${candidate.id === plan.hook?.candidate_id ? "border-indigo-400/50 bg-indigo-400/10" : "border-zinc-800"}`}>
                  <div className="text-[10px] uppercase text-zinc-500">{candidate.id} · {candidate.type} · {candidate.overall_score}/10</div>
                  <p className="mt-1 text-xs text-zinc-300">{candidate.narration}</p>
                </div>
              ))}
            </div>
          </> : <p className="mt-2 text-xs text-zinc-400">No safe transcript-supported hook was selected. {plan.hook.reason}</p>}
          {plan.first_minute && <p className="mt-3 text-xs text-zinc-400">Opening pace: about {plan.first_minute.segments_in_first_minute} clip(s) in the first minute · estimated narration {Math.round(plan.first_minute.estimated_total_seconds)}s.</p>}
        </section>
      )}

      {d.quality && (
        <section>
          <div className="h2">Transcript quality</div>
          <div className="mb-2 flex flex-wrap gap-4 text-zinc-300">
            <span>Score <b className={d.quality.score >= 7 ? "text-emerald-300" : d.quality.score >= 4 ? "text-amber-300" : "text-red-300"}>{d.quality.score}/10</b></span>
            <span>Dialogue covers <b>{Math.round(d.quality.coverage * 100)}%</b> of the film</span>
            <span>{d.quality.lines} lines</span>
            <span className={d.quality.holes.length ? "text-amber-300" : ""}>{d.quality.holes.length} hole(s) of 1 min+</span>
            {d.quality.repeats.length > 0 && <span className="text-amber-300">{d.quality.repeats.length} repeated-line loop(s)</span>}
            {d.quality.suspicious.length > 0 && <span className="text-amber-300">{d.quality.suspicious.length} made-up line(s)</span>}
          </div>
          <div className="relative h-4 w-full overflow-hidden rounded bg-emerald-900/50" title="Green: subtitles. Red: no subtitles for a minute or more. Click a red part to watch it.">
            {d.quality.holes.map(([a, b]) => (
              <button
                key={a}
                className="absolute top-0 h-full bg-red-500/80 hover:bg-red-400"
                style={{ left: `${(a / d.quality!.duration) * 100}%`, width: `${Math.max(0.4, ((b - a) / d.quality!.duration) * 100)}%` }}
                title={`${fmtTime(a)}–${fmtTime(b)}: no subtitles`}
                onClick={() => setSeek(a)}
              />
            ))}
          </div>
          {seek !== null && (
            <video
              key={seek}
              src={`/api/projects/${slug}/video#t=${seek}`}
              controls
              autoPlay
              muted
              className="mt-2 max-h-56 rounded bg-black"
            />
          )}
          {[...d.quality.repeats, ...d.quality.suspicious].length > 0 && (
            <ul className="mt-2 list-disc pl-5 text-xs text-amber-200/80">
              {[...d.quality.repeats, ...d.quality.suspicious].slice(0, 6).map((r, i) => (
                <li key={i}>{fmtTime(r.start)} “{r.text}”</li>
              ))}
            </ul>
          )}
          <p className="mt-2 text-xs text-zinc-500">
            Holes can be real silence (action, music) or speech whisper missed. Fix wrong lines in the Subtitles tab, or help the AI below.
          </p>
        </section>
      )}

      <section className="rounded border border-zinc-800 p-3">
        <div className="h2">Help the AI where the subtitles are weak</div>
        <div className="grid gap-3 md:grid-cols-2">
          <label className="flex flex-col gap-1">
            <span className="text-xs text-zinc-400">Movie title and year</span>
            <input className="input" placeholder="e.g. The Shawshank Redemption (1994)" value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
          <div className="flex flex-col justify-end gap-2 text-xs text-zinc-300">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={knowledge} onChange={(e) => setKnowledge(e.target.checked)} />
              Let the AI use what it knows about this film (marked “from film knowledge”)
            </label>
            <label className="flex flex-wrap items-center gap-2" title={d.vision_ready ? "" : "Needs a vision model: a local one in Ollama, or a Gemini / Claude / OpenAI key (Settings → Scenes)"}>
              Look at scenes (AI vision):
              <select className="rounded border border-zinc-800 bg-zinc-900 px-1 py-0.5" value={look} onChange={(e) => setLook(e.target.value)}>
                <option value="auto">Auto: only where the subtitles leave holes</option>
                <option value="true">Always: up to 120 frames over the whole film</option>
                <option value="false">Off</option>
              </select>
              {!d.vision_ready && <span className="text-amber-300/80">· no vision AI set up</span>}
            </label>
          </div>
        </div>
        {d.scene_notes && d.scene_notes.notes.length > 0 && (
          <details className="mt-2 text-xs text-zinc-400">
            <summary className="cursor-pointer">What the AI saw in {d.scene_notes.count} scenes ({d.scene_notes.by})</summary>
            <ul className="mt-1 max-h-48 overflow-y-auto">
              {d.scene_notes.notes.map((n) => (
                <li key={n.scene}>{fmtTime(n.start)} {n.what}</li>
              ))}
            </ul>
          </details>
        )}
      </section>

      <section>
        <div className="h2">Story check</div>
        {sc ? (
          <div className={`rounded border p-3 ${sc.complete ? "border-emerald-800 bg-emerald-950/30" : "border-amber-800 bg-amber-950/30"}`}>
            <div className="font-medium">
              {sc.complete ? "The subtitles tell the story" : "The subtitles have gaps"} · {sc.score}/10 · {sc.language}
              {sc.checked_by && <span className="ml-2 text-xs text-zinc-500">{sc.checked_by}</span>}
            </div>
            <p className="mt-1 text-zinc-300">{sc.summary}</p>
            {sc.gaps.length > 0 && (
              <ul className="mt-2 list-disc pl-5 text-amber-200/90">
                {sc.gaps.map((g, i) => (
                  <li key={i}>{g.start}–{g.end}: {g.reason}</li>
                ))}
              </ul>
            )}
            {sc.advice && <p className="mt-2 text-zinc-400">{sc.advice}</p>}
          </div>
        ) : (
          <div className="text-zinc-500">Not checked yet.</div>
        )}
        <div className="mt-3 space-y-2">
          <textarea
            className="input w-full"
            rows={4}
            placeholder="Plot summary (optional). If the story check finds gaps, write what happens in the film here and the planner will trust it."
            value={summary}
            onChange={(e) => setSummary(e.target.value)}
          />
          <div className="flex items-center gap-3">
            <label className="flex items-center gap-2 text-xs text-zinc-300">
              <input type="checkbox" checked={ignore} onChange={(e) => setIgnore(e.target.checked)} /> continue anyway if there are gaps
            </label>
            <button className="btn-ghost ml-auto" onClick={saveStoryInput}>Save</button>
          </div>
        </div>
      </section>

      {plan?.outline && (
        <section>
          <div className="h2">Outline · {plan.outline.title}</div>
          <p className="mb-2 italic text-zinc-300">{plan.outline.logline}</p>
          <div className="grid gap-2 md:grid-cols-2">
            {(["setup", "problem", "turn", "ending"] as const).map((k) => (
              <div key={k} className="rounded border border-zinc-800 p-2">
                <div className="text-xs uppercase text-zinc-500">{k}</div>
                <div className="text-zinc-300">{plan.outline![k]}</div>
              </div>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="h2">
          Clips and narration {plan && <span className="normal-case text-zinc-500">· {plan.mode} · {plan.planned_by}</span>}
        </div>
        {plan?.notes && plan.notes.length > 0 && <div className="mb-2 text-xs text-zinc-500">{plan.notes.join(" · ")}</div>}
        {segs.length === 0 && d.clips.length === 0 && <div className="text-zinc-500">Not planned yet.</div>}
        <div className="space-y-2">
          {(segs.length ? segs : d.clips.map((c, i) => ({ index: i + 1, name: c.name, start: 0, end: 0, beat: `${c.start} – ${c.end}` }))).map((s, i) => (
            <div key={i} className="rounded border border-zinc-800 p-2">
              <div className="mb-1 flex flex-wrap gap-x-3 text-xs text-zinc-400">
                <b className="text-zinc-200">{String(s.index).padStart(2, "0")}</b>
                {s.end > 0 && <span>{fmtTime(s.start)}–{fmtTime(s.end)} ({(s.end - s.start).toFixed(0)}s)</span>}
                {"act" in s && s.act && <span className="uppercase">{s.act}</span>}
                <span className="text-zinc-300">{s.beat}</span>
              </div>
              {i < lines.length ? (
                <textarea
                  className="input w-full"
                  rows={3}
                  value={lines[i]}
                  onChange={(e) => setLines((ls) => ls.map((l, k) => (k === i ? e.target.value : l)))}
                />
              ) : (
                <div className="text-xs text-zinc-600">no narration</div>
              )}
            </div>
          ))}
        </div>
        {lines.length > 0 && (
          <button className="btn mt-3" disabled={!dirty} onClick={saveLines}>Save narration</button>
        )}
      </section>

      {(d.clips.length > 0 || lines.length > 0) && (
        <ExtrasEditor slug={slug} extras={d.extras} clips={d.clips.length || lines.length} narrated={lines.length} stock={d.stock} effects={d.effects}
          onSaved={(extras) => { setD({ ...d, extras }); onChanged(); }} />
      )}

      {Object.keys(d.voice.tones).length > 0 && (
        <ToneEditor slug={slug} voice={d.voice} onSaved={(voice) => { setD({ ...d, voice }); onChanged(); }} />
      )}

      {d.stranger_read && <StrangerCard s={d.stranger_read} />}
      {msg && <div className="text-xs text-zinc-400">{msg}</div>}
    </div>
  );
}
