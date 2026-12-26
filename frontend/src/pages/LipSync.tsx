import { cloneElement, useEffect, useId, useState, type FormEvent, type ReactElement } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type StudioOptions, type StudioRender } from "../api/client";

const WRITERS = { ollama: "Ollama (local)", gemini: "Gemini", claude: "Claude", openai: "GPT" };
const UPLOAD = "block w-full max-w-full text-sm text-zinc-400 file:mr-3 file:cursor-pointer file:rounded-lg file:border-0 file:bg-zinc-800 file:px-3 file:py-2 file:font-medium file:text-zinc-100";
const labelFor = (value: string) => value === "off" ? "Clean" : value.replaceAll("_", " ").replace(/^./, (first) => first.toUpperCase());

function Field({ name, children }: { name: string; children: ReactElement<{ id?: string }> }) {
  const id = useId();
  return (
    <div className="grid min-w-0 gap-1.5 text-sm">
      <label htmlFor={id} className="font-medium text-zinc-200">{name}</label>
      {cloneElement(children, { id })}
    </div>
  );
}

export default function LipSync() {
  const [params, setParams] = useSearchParams();
  const renderId = params.get("render");
  const [options, setOptions] = useState<StudioOptions | null>(null);
  const [loadError, setLoadError] = useState("");
  const [portrait, setPortrait] = useState<File | null>(null);
  const [photoUrl, setPhotoUrl] = useState("");
  const [recording, setRecording] = useState<File | null>(null);
  const [engine, setEngine] = useState("local");
  const [speech, setSpeech] = useState("local");
  const [language, setLanguage] = useState("my");
  const [ratio, setRatio] = useState("9:16");
  const [captions, setCaptions] = useState(true);
  const [cloudAllowed, setCloudAllowed] = useState(false);
  const [dialogue, setDialogue] = useState("");
  const [brief, setBrief] = useState("");
  const [writer, setWriter] = useState("ollama");
  const [platform, setPlatform] = useState("TikTok");
  const [seconds, setSeconds] = useState(30);
  const [style, setStyle] = useState({ look: "off", motion: "none", overlay: "none", cutaway: "", cutaway_at: 50 });
  const [broll, setBroll] = useState<File | null>(null);
  const [gif, setGif] = useState<File | null>(null);
  const [planning, setPlanning] = useState(false);
  const [shot, setShot] = useState("");
  const [usedPortrait, setUsedPortrait] = useState(false);
  const [planError, setPlanError] = useState("");
  const [drafting, setDrafting] = useState(false);
  const [draftNote, setDraftNote] = useState("");
  const [draftError, setDraftError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [render, setRender] = useState<StudioRender | null>(null);
  const [error, setError] = useState("");

  const loadOptions = () => {
    setLoadError("");
    api.studioOptions().then(setOptions).catch((e: Error) => setLoadError(e.message));
  };
  useEffect(loadOptions, []);

  useEffect(() => {
    if (!portrait) { setPhotoUrl(""); return; }
    const url = URL.createObjectURL(portrait);
    setPhotoUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [portrait]);

  useEffect(() => {
    if (!renderId) return;
    let active = true;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const next = await api.studioRender(renderId);
        if (!active) return;
        setRender(next);
        setError("");
        if (next.status === "queued" || next.status === "running") timer = setTimeout(poll, 1000);
      } catch (e) {
        if (!active) return;
        setError((e as Error).message);
        if ((e as Error).message === "Render not found") setRender(null);
        else timer = setTimeout(poll, 1500);
      }
    };
    void poll();
    return () => { active = false; clearTimeout(timer); };
  }, [renderId]);

  const draft = async () => {
    setDrafting(true);
    setDraftNote("");
    setDraftError("");
    try {
      const next = await api.studioDraft({ brief: brief.trim(), provider: writer, platform, seconds, language });
      setDialogue(next.dialogue);
      setDraftNote(`Draft ready · ${next.model}`);
    } catch (e) {
      setDraftError((e as Error).message);
    } finally {
      setDrafting(false);
    }
  };

  const suggestEdits = async () => {
    setPlanning(true);
    setPlanError("");
    try {
      const body = new FormData();
      body.set("payload", JSON.stringify({ brief: dialogue.trim(), provider: writer, platform, seconds, language }));
      if (writer === "ollama" && portrait) body.set("portrait", portrait);
      const plan = await api.studioEditPlan(body);
      setStyle({ look: plan.look, motion: plan.motion, overlay: plan.overlay, cutaway: plan.cutaway, cutaway_at: plan.position });
      setShot(plan.broll);
      setUsedPortrait(plan.used_portrait);
    } catch (e) {
      setPlanError((e as Error).message);
    } finally {
      setPlanning(false);
    }
  };

  const busy = submitting || render?.status === "queued" || render?.status === "running";
  const ready = render?.status === "done";
  const canSubmit = portrait && (engine === "local" ? options?.local : options?.cloud && cloudAllowed)
    && (speech === "recording" ? recording : dialogue.trim() && (speech === "local" ? options?.local_voice : options?.gemini_voice));

  const start = async (event: FormEvent) => {
    event.preventDefault();
    if (!portrait || !canSubmit || busy) return;
    const form = new FormData();
    form.set("portrait", portrait);
    if (speech === "recording" && recording) form.set("recording", recording);
    if (broll) form.set("broll", broll);
    if (gif) form.set("gif", gif);
    for (const [key, value] of Object.entries({ dialogue, language, engine, speech, ratio, captions, cloud_allowed: cloudAllowed, ...style })) {
      form.set(key, String(value));
    }
    setSubmitting(true);
    setError("");
    try {
      const job = await api.startStudioRender(form);
      setRender(job);
      setParams({ render: job.id }, { replace: true });
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSubmitting(false);
    }
  };

  const result = render && `/api/studio/renders/${render.id}`;
  const previewRatio = (ready ? render.ratio : ratio).replace(":", " / ");

  return (
    <div className="mx-auto max-w-6xl space-y-6">
      <header>
        <h1 className="text-3xl font-semibold tracking-tight">Lip Sync Studio</h1>
        <p className="mt-1 text-sm text-zinc-400">Make a talking video from a portrait and your own dialogue.</p>
      </header>
      {loadError && <div className="flex items-center gap-3"><p role="alert" className="text-sm text-red-300">{loadError}</p>
        <button className="btn-ghost" onClick={loadOptions}>Retry</button></div>}
      {!options && !loadError && <p role="status" className="text-sm text-zinc-400">Checking Studio engines…</p>}
      {options && (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
          <form className="space-y-4" onSubmit={start}>
            <fieldset disabled={busy} className="card space-y-4">
              <h2 className="font-semibold">Photo & dialogue</h2>
              <Field name="Portrait">
                <input className={UPLOAD} type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPortrait(e.target.files?.[0] ?? null)} />
              </Field>
              <p className="text-xs text-zinc-400">Use a front-facing photo with one person and a relaxed, closed mouth.</p>
              <Field name="Dialogue">
                <textarea className="input min-h-28 w-full resize-y" value={dialogue} maxLength={2500} onChange={(e) => setDialogue(e.target.value)}
                  placeholder={speech === "recording" ? "Optional transcript to use for captions" : "Paste the words you want spoken"} />
              </Field>
              <details className="rounded-lg border border-zinc-800 px-3 py-2">
                <summary className="cursor-pointer text-sm font-medium text-indigo-200">Draft dialogue from a title or idea</summary>
                <div className="mt-3 space-y-3">
                  <Field name="Title or brief"><textarea className="input w-full" rows={3} maxLength={2500} value={brief}
                    onChange={(e) => setBrief(e.target.value)} placeholder="Add the subject, hook, or draft you want rewritten" /></Field>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <Field name="Writing model"><select className="input" value={writer} onChange={(e) => setWriter(e.target.value)}>
                      {Object.entries(WRITERS).map(([id, title]) => <option key={id} value={id}>{title}{options.writers[id] ? "" : " · setup needed"}</option>)}
                    </select></Field>
                    <Field name="Platform"><select className="input" value={platform} onChange={(e) => setPlatform(e.target.value)}>
                      <option>TikTok</option><option>YouTube Shorts</option><option>Facebook Reels</option>
                    </select></Field>
                    <Field name="Target length"><select className="input" value={seconds} onChange={(e) => setSeconds(Number(e.target.value))}>
                      {[15, 30, 60].map((value) => <option key={value} value={value}>{value} seconds</option>)}
                    </select></Field>
                  </div>
                  {writer !== "ollama" && <p className="text-xs text-zinc-400">Drafting sends the brief to {WRITERS[writer as keyof typeof WRITERS]}.</p>}
                  <button className="btn-ghost" type="button" disabled={drafting || !brief.trim() || !options.writers[writer]} onClick={draft}>
                    {drafting ? "Writing…" : "Draft dialogue"}
                  </button>
                  {draftNote && <p role="status" className="text-sm text-emerald-300">{draftNote}</p>}
                  {draftError && <p role="alert" className="text-sm text-red-300">{draftError}</p>}
                </div>
              </details>
            </fieldset>

            <fieldset disabled={busy} className="card space-y-4">
              <h2 className="font-semibold">Voice & render</h2>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field name="Speech source"><select className="input" value={speech} onChange={(e) => setSpeech(e.target.value)}>
                  <option value="local">Local voice · eSpeak NG</option>
                  <option value="recording">Voice recording</option>
                  <option value="gemini" disabled={!options.gemini_voice}>Gemini TTS (cloud)</option>
                </select></Field>
                <Field name="Language"><select className="input" value={language} onChange={(e) => setLanguage(e.target.value)}>
                  {Object.entries(options.languages).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
                </select></Field>
                <Field name="Lip sync engine"><select className="input" value={engine} onChange={(e) => { setEngine(e.target.value); setCloudAllowed(false); }}>
                  <option value="local">Local · TalkingHead</option>
                  <option value="cloud" disabled={!options.cloud}>Cloud · D-ID{options.cloud ? "" : " (key needed)"}</option>
                </select></Field>
                <Field name="Aspect ratio"><select className="input" value={ratio} onChange={(e) => setRatio(e.target.value)}>
                  {options.ratios.map((value) => <option key={value}>{value}</option>)}
                </select></Field>
              </div>
              {speech === "recording" && <Field name="Voice recording"><input className={UPLOAD} type="file" accept="audio/*"
                onChange={(e) => setRecording(e.target.files?.[0] ?? null)} /></Field>}
              {speech === "local" && !options.local_voice && <p className="text-sm text-amber-300">Install <code>espeak-ng</code> for local speech, or choose a voice recording.</p>}
              {speech === "gemini" && <p className="text-sm text-zinc-400">Gemini receives the dialogue text to synthesize speech.</p>}
              {engine === "local" && !options.local && <div className="rounded-lg border border-amber-400/20 bg-amber-500/5 p-3 text-sm text-amber-200">
                <p>Set up the local engine in Terminal with <code>./recap setup lip-sync</code>.</p>
                <button type="button" className="mt-2 underline" onClick={loadOptions}>Check again</button>
                <Link className="ml-4 underline" to="/settings?section=keys">Provider settings</Link>
              </div>}
              {engine === "cloud" && <label className="flex items-start gap-2 text-sm text-amber-200">
                <input className="mt-1" type="checkbox" checked={cloudAllowed} onChange={(e) => setCloudAllowed(e.target.checked)} />
                Send this photo and speech track to D-ID for rendering.
              </label>}
              <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={captions} onChange={(e) => setCaptions(e.target.checked)} /> Burn in captions</label>
            </fieldset>

            <fieldset disabled={busy} className="card space-y-4">
              <details>
                <summary className="cursor-pointer font-semibold">Cutaways & animation</summary>
                <div className="mt-4 space-y-4">
                  <div className="flex flex-wrap items-end gap-3">
                    <Field name="Edit planner"><select className="input" value={writer} onChange={(e) => setWriter(e.target.value)}>
                      {Object.entries(WRITERS).map(([id, title]) => <option key={id} value={id}>{title}{options.writers[id] ? "" : " · setup needed"}</option>)}
                    </select></Field>
                    <button type="button" className="btn-ghost" disabled={planning || !dialogue.trim() || !options.writers[writer]} onClick={suggestEdits}>
                      {planning ? "Planning…" : "Suggest edits from dialogue"}
                    </button>
                  </div>
                  {writer !== "ollama" && <p className="text-xs text-zinc-400">Edit planning sends the dialogue text to {WRITERS[writer as keyof typeof WRITERS]}.</p>}
                  {planError && <p role="alert" className="text-sm text-red-300">{planError}</p>}
                  {shot && <p role="status" className="rounded-lg bg-indigo-950/50 p-3 text-sm text-indigo-100">
                    Suggested B-roll · {shot}{usedPortrait && <span className="mt-1 block text-xs">Based on the dialogue and portrait</span>}
                  </p>}
                  <div className="grid gap-3 sm:grid-cols-3">
                    {([['look', 'Color filter', options.looks], ['motion', 'Camera motion', options.motions], ['overlay', 'Overlay preset', options.overlays]] as const).map(([key, title, values]) => (
                      <Field key={key} name={title}><select className="input" value={style[key]} onChange={(e) => setStyle({ ...style, [key]: e.target.value })}>
                        {values.map((value) => <option key={value} value={value}>{labelFor(value)}</option>)}
                      </select></Field>
                    ))}
                  </div>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <Field name="Cutaway card text"><input className="input" maxLength={90} value={style.cutaway} onChange={(e) => setStyle({ ...style, cutaway: e.target.value })} /></Field>
                    <Field name="Cutaway position (%)"><input className="input" type="number" min={0} max={90} value={style.cutaway_at}
                      onChange={(e) => setStyle({ ...style, cutaway_at: Number(e.target.value) })} /></Field>
                  </div>
                  <Field name="B-roll video (optional)"><input className={UPLOAD} type="file" accept="video/*" onChange={(e) => setBroll(e.target.files?.[0] ?? null)} /></Field>
                  <Field name="Animated GIF overlay (optional)"><input className={UPLOAD} type="file" accept="image/gif" onChange={(e) => setGif(e.target.files?.[0] ?? null)} /></Field>
                  <p className="text-xs text-zinc-400">Uploaded B-roll replaces the cutaway card. An uploaded GIF replaces the overlay preset.</p>
                </div>
              </details>
            </fieldset>
            <button className="btn px-4 py-2.5" disabled={!canSubmit || busy || drafting || planning}>{busy ? "Rendering…" : "Render video"}</button>
          </form>

          <section className="card space-y-4 self-start lg:sticky lg:top-6" aria-label="Video preview">
            <h2 className="font-semibold">Preview</h2>
            {ready ? <video className="mx-auto max-h-[65vh] w-full rounded-xl bg-black" controls playsInline src={`${result}/video`} /> : (
              <div className="mx-auto grid max-h-[60vh] max-w-full place-items-center overflow-hidden rounded-xl border border-zinc-800 bg-[#11111b]"
                style={{ aspectRatio: previewRatio, width: "min(100%, 24rem)" }}>
                {photoUrl ? <img className="h-full w-full object-contain" alt="Selected portrait" src={photoUrl} />
                  : <span className="px-4 text-center text-sm text-zinc-400">Your portrait preview appears here</span>}
              </div>
            )}
            {busy && render && <div className="space-y-2"><p role="status" className="text-sm text-indigo-200">{render.message}</p>
              <progress className="block w-full accent-indigo-500" aria-label="Render progress" max={1} value={render.progress} /></div>}
            {render?.status === "failed" && <p role="alert" className="text-sm text-red-300">{render.message}</p>}
            {error && <p role="alert" className="text-sm text-red-300">{error}</p>}
            {ready && <div className="flex flex-wrap gap-2">
              <a href={`${result}/download`} className="btn">Download MP4</a>
              {render.captions && <a href={`${result}/captions`} className="btn-ghost">Download SRT</a>}
            </div>}
          </section>
        </div>
      )}
    </div>
  );
}
