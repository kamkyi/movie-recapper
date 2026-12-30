import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { StoryDeleteDialog, StoryProjectMenu } from "../components/StoryProjectActions";
import { useStoryCamera } from "../components/useStoryCamera";
import { api, type BlooperClip, type StoryMakerProject as ApiStoryProject, type StoryMakerSuggestion } from "../api/client";

type ProjectStatus = "Draft" | "Preparing" | "Recording" | "Review" | "Exported";
type Scene = { id: string; title: string; text: string; note: string };
type StoryProject = { id: string; title: string; idea: string; status: ProjectStatus; updatedAt: string; scenes: Scene[]; recordings?: { id: string; file: string }[]; transcript?: ApiStoryProject["transcript"]; suggestions?: StoryMakerSuggestion[]; bloopers?: BlooperClip[]; editPlan?: Record<string, unknown>; render?: ApiStoryProject["render"] };

const STORAGE_KEY = "movie-recapper.story-maker.projects";
const sampleScene = (): Scene => ({ id: crypto.randomUUID(), title: "Opening", text: "Start with a surprising question that makes your viewer want to stay.", note: "Warm, curious delivery · pause after the question" });

function loadProjects(): StoryProject[] {
  try {
    const ids = JSON.parse(localStorage.getItem(`${STORAGE_KEY}.index`) || "null") as string[] | null;
    if (!ids) return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]") as StoryProject[];
    return ids.flatMap(id => { const project = JSON.parse(localStorage.getItem(`${STORAGE_KEY}.${id}`) || "null"); return project?.id === id ? [project] : []; });
  } catch { return []; }
}

function saveProjects(projects: StoryProject[]) {
  const previous = JSON.parse(localStorage.getItem(`${STORAGE_KEY}.index`) || "[]") as string[];
  previous.filter(id => !projects.some(p => p.id === id)).forEach(id => localStorage.removeItem(`${STORAGE_KEY}.${id}`));
  projects.forEach(project => localStorage.setItem(`${STORAGE_KEY}.${project.id}`, JSON.stringify(project)));
  localStorage.setItem(`${STORAGE_KEY}.index`, JSON.stringify(projects.map(p => p.id)));
  localStorage.removeItem(STORAGE_KEY);
}
function fromApi(project: ApiStoryProject): StoryProject { return { id: project.id, title: project.title, idea: project.idea, status: project.status as ProjectStatus, updatedAt: project.updated_at, scenes: project.scenes, recordings: project.recordings, transcript: project.transcript, suggestions: project.suggestions, bloopers: project.bloopers, editPlan: project.edit_plan, render: project.render }; }

export default function StoryMaker() {
  const [projects, setProjects] = useState<StoryProject[]>(loadProjects);
  const [params, setParams] = useSearchParams();
  const selectedId = params.get("project");
  type View = "projects" | "script" | "prepare" | "record" | "review" | "bloopers" | "render";
  const step = params.get("step");
  const view: View = ["script", "prepare", "record", "review", "bloopers", "render"].includes(step || "") ? step as View : "projects";
  const navigate = (id: string | null, nextView: View) => setParams(id ? { project: id, step: nextView } : {}, { replace: true });
  const setView = (nextView: View) => navigate(selectedId, nextView);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const saves = useRef(new Map<string, Promise<unknown>>());
  const selected = projects.find((project) => project.id === selectedId) ?? null;
  const deletingProject = projects.find(project => project.id === deletingId);
  const currentScreen = useRef("");
  currentScreen.current = `${selectedId}:${view}`;
  useEffect(() => { currentScreen.current = `${selectedId}:${view}`; return () => { currentScreen.current = ""; }; }, [selectedId, view]);
  const canOpen = (step: typeof view) => step === "projects" || (!!selected && (step === "script" || step === "prepare" || step === "record" || (!!selected.recordings?.length && ["review", "bloopers", "render"].includes(step))));
  const openStep = (step: typeof view) => { if (canOpen(step)) setView(step); };

  useEffect(() => { api.storyMakerProjects().then((items) => { const next = items.map(fromApi); setProjects(next); saveProjects(next); }).catch(() => setError("Could not load projects. Check the local server and retry.")).finally(() => setLoading(false)); }, []);

  useEffect(() => {
    if (!selectedId || selected?.render?.status !== "rendering") return;
    let cancelled = false;
    const timer = setInterval(() => {
      void api.storyMakerProject(selectedId).then(project => {
        if (cancelled || project.id !== selectedId) return;
        setProjects(current => { const next = current.map(p => p.id === selectedId ? fromApi(project) : p); saveProjects(next); return next; });
      }).catch(() => { if (!cancelled) setError("Render status unavailable. Reopen the project to retry."); });
    }, 2000);
    return () => { cancelled = true; clearInterval(timer); };
  }, [selectedId, selected?.render?.status]);

  const updateProject = (patch: Partial<StoryProject>) => {
    if (!selected) return;
    const id = selected.id;
    setProjects(current => { const next = current.map(project => project.id === id ? { ...project, ...patch, updatedAt: new Date().toISOString() } : project); saveProjects(next); return next; });
    // Render records belong to the server; never overwrite them with a stale UI copy.
    const { render: _render, ...editable } = patch;
    if ("render" in patch) delete editable.status;
    if (Object.keys(editable).length) {
      const pending = (saves.current.get(id) || Promise.resolve()).then(() => api.storyMakerUpdate(id, editable)).catch(() => setError("Project changes could not be saved to the server. Please retry."));
      saves.current.set(id, pending);
    }
  };

  const createProject = async () => {
    const project: StoryProject = { id: crypto.randomUUID(), title: "Untitled YouTube story", idea: "", status: "Draft", updatedAt: new Date().toISOString(), scenes: [sampleScene()] };
    try { const remote = await api.storyMakerCreate({ title: project.title }); Object.assign(project, fromApi(remote)); } catch { setError("Could not create project. Check the local server and retry."); return; }
    setProjects(current => { const next = [project, ...current]; saveProjects(next); return next; }); navigate(project.id, "script");
  };

  const openProject = (id: string) => navigate(id, "script");
  const deleteProject = async (id: string) => {
    await saves.current.get(id);
    await api.storyMakerDelete(id);
    saves.current.delete(id);
    setProjects(current => { const next = current.filter(project => project.id !== id); saveProjects(next); return next; });
    if (selectedId === id) navigate(null, "projects");
  };

  return (
    <div className="story-maker-shell overflow-hidden">
      <div className="flex min-h-[calc(100svh-7rem)] flex-col md:flex-row">
        <aside className="story-maker-sidebar w-full shrink-0 p-4 md:w-64">
          <div className="mb-6 flex items-center gap-3 px-2">
            <span className="app-icon app-icon--story h-10 w-10 rounded-xl"><span className="app-story text-xl">✦</span></span>
            <div><div className="font-semibold">StoryMaker</div><div className="text-xs text-zinc-500">YouTube storytelling studio</div></div>
          </div>
          <nav aria-label="StoryMaker" className="space-y-1">
            {([["projects", "⌂", "Projects"], ["script", "✎", "Script"], ["prepare", "◉", "Prepare"], ["record", "●", "Record"], ["review", "✓", "Review"], ["bloopers", "✦", "Bloopers"], ["render", "↗", "Render"]] as const).map(([key, icon, label]) => (
              <button key={key} disabled={!canOpen(key)} className="story-maker-tab flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-zinc-400 hover:bg-white/5 hover:text-white disabled:cursor-not-allowed disabled:opacity-30" aria-current={view === key ? "true" : "false"} onClick={() => openStep(key)} title={!canOpen(key) ? "Complete the previous step first" : undefined}>
                <span aria-hidden="true" className="w-5 shrink-0 text-center">{icon}</span><span>{label}</span>
              </button>
            ))}
          </nav>
          <div className="mt-8 rounded-xl border border-white/10 bg-white/[.03] p-3 text-xs text-zinc-500">
            <div className="mb-1 text-zinc-300">Local-first studio</div>
            Original recordings are preserved in local StoryMaker storage. Review and rendering decisions stay non-destructive.
          </div>
        </aside>
        <main key={selectedId} className="min-w-0 flex-1 p-5 sm:p-8">
          {error && <div role="alert" className="mb-4 rounded border border-red-800 p-3 text-red-300">{error}</div>}
          {loading ? <div role="status">Loading projects…</div> : <>
          {view === "projects" && <ProjectHome projects={projects} onCreate={createProject} onOpen={openProject} onDelete={setDeletingId} />}
          {view === "script" && <ScriptEditor project={selected} onCreate={createProject} onUpdate={updateProject} onNext={() => setView("prepare")} />}
          {view === "prepare" && <Preparation project={selected} onNext={() => { updateProject({ status: "Recording" }); setView("record"); }} />}
          {view === "record" && <Recorder project={selected} onSave={(status, recordingId) => { updateProject({ status, ...(recordingId ? { recordings: [...(selected?.recordings ?? []), { id: recordingId, file: "" }] } : {}) }); if (currentScreen.current === `${selectedId}:record`) setView(recordingId ? "review" : "projects"); }} />}
          {view === "review" && <Review project={selected} onUpdate={updateProject} onRender={() => { if (selected?.recordings?.length) setView("render"); }} />}
          {view === "bloopers" && <BloopersPanel project={selected} onUpdate={updateProject} />}
          {view === "render" && <RenderReview project={selected} onUpdate={updateProject} />}
          </>}
        </main>
      </div>
      {deletingProject && <StoryDeleteDialog title={deletingProject.title} onDelete={() => deleteProject(deletingProject.id)} onClose={() => setDeletingId(null)} />}
    </div>
  );
}

function ProjectHome({ projects, onCreate, onOpen, onDelete }: { projects: StoryProject[]; onCreate: () => void; onOpen: (id: string) => void; onDelete: (id: string) => void }) {
  return <div className="mx-auto max-w-5xl space-y-8">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="mb-2 text-sm text-orange-300">AI YouTube storytelling studio</p><h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Tell a story worth watching.</h1><p className="mt-2 max-w-xl text-zinc-400">Create the script, rehearse with a teleprompter, and record in one focused workspace.</p></div><button className="btn" onClick={onCreate}>＋ New video project</button></div>
    <section className="grid gap-4 sm:grid-cols-3"><Stat label="In progress" value={String(projects.filter((p) => p.status !== "Exported").length)} /><Stat label="Recordings" value="0" /><Stat label="Ready to export" value={String(projects.filter((p) => p.status === "Review").length)} /></section>
    <section><div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-medium">Your stories</h2><span className="text-xs text-zinc-500">{projects.length} project{projects.length === 1 ? "" : "s"}</span></div>{projects.length === 0 ? <div className="card border-dashed py-16 text-center"><div className="mb-2 text-3xl">✦</div><h3 className="font-medium">Your first story starts here</h3><p className="mx-auto mt-2 max-w-sm text-sm text-zinc-500">Begin with an idea, a rough script, or a story you already know you want to tell.</p><button className="btn mt-5" onClick={onCreate}>Create a story</button></div> : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{projects.map((project) => <article key={project.id} className="card relative text-left transition hover:-translate-y-0.5 hover:border-indigo-500"><button onClick={() => onOpen(project.id)} className="block w-full text-left"><div className="mb-8 flex items-start justify-between"><span className="rounded-full bg-white/10 px-2 py-1 text-xs text-zinc-300">{project.status}</span></div><h3 className="truncate font-medium">{project.title}</h3><p className="mt-1 line-clamp-2 min-h-10 text-sm text-zinc-500">{project.idea || "No story idea yet"}</p><p className="mt-4 text-xs text-zinc-600">Updated {new Date(project.updatedAt).toLocaleDateString()}</p></button><StoryProjectMenu title={project.title} onDelete={() => onDelete(project.id)} /></article>)}</div>}</section>
  </div>;
}

function Stat({ label, value }: { label: string; value: string }) { return <div className="card"><div className="text-2xl font-semibold">{value}</div><div className="mt-1 text-xs text-zinc-500">{label}</div></div>; }

function ScriptEditor({ project, onCreate, onUpdate, onNext }: { project: StoryProject | null; onCreate: () => void; onUpdate: (patch: Partial<StoryProject>) => void; onNext: () => void }) {
  const [tone, setTone] = useState("Conversational"); const [duration, setDuration] = useState("5 minutes"); const [language, setLanguage] = useState("English");
  const [style, setStyle] = useState("Personal story"); const [generating, setGenerating] = useState(false); const [provider, setProvider] = useState("");
  const [refining, setRefining] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const active = useRef(true);
  const requestId = useRef(0);
  const draftRef = useRef(project?.idea);
  draftRef.current = project?.idea;
  useEffect(() => { active.current = true; return () => { active.current = false; }; }, []);
  const refine = async (provider: string) => {
    if (!project?.idea.trim()) { setNotice("Enter your story text first."); return; }
    if (refining) return;
    const original = project.idea; const id = ++requestId.current;
    setRefining(provider); setNotice("");
    try {
      const result = await api.storyMakerRefine(project.id, original, provider);
      if (active.current && id === requestId.current && draftRef.current === original) {
        onUpdate({ scenes: [{ id: crypto.randomUUID(), title: "Story", text: result.text, note: "" }] });
        setProvider(provider);
      }
    } catch { if (active.current) setNotice("Refinement failed. You can continue with your original draft."); }
    finally { if (active.current) setRefining(null); }
  };
  const continueToCamera = () => {
    if (!project?.idea.trim()) { setNotice("Enter your story text before continuing."); return; }
    requestId.current++;
    onUpdate({ status: "Preparing", scenes: provider ? project.scenes : [{ id: crypto.randomUUID(), title: "Story", text: project.idea, note: "" }] });
    onNext();
  };
  if (!project) return <div className="card text-center"><p className="text-zinc-400">Choose a project to edit its script.</p><button className="btn mt-4" onClick={onCreate}>New project</button></div>;
  const updateScene = (id: string, patch: Partial<Scene>) => onUpdate({ scenes: project.scenes.map((scene) => scene.id === id ? { ...scene, ...patch } : scene) });
  const generate = async () => { if (!project) return; const idea = project.idea || "A small act of courage changes an ordinary day."; setGenerating(true); try { const result = await api.storyMakerGenerate(project.id, { idea, tone, language, duration, style }); onUpdate({ idea, title: result.title, scenes: result.scenes }); setProvider(result.provider); } catch { onUpdate({ idea, scenes: [{ ...project.scenes[0], text: "What if the smallest brave choice you make today changes everything?", note: "Build curiosity · pause before the second sentence" }] }); setProvider("local fallback"); } finally { setGenerating(false); } };
  return <div className="mx-auto max-w-5xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Step 1 of 3 · Script</div><h1 className="mt-1 text-2xl font-semibold">Shape your story</h1></div><button className="btn" onClick={continueToCamera}>Continue to camera setup →</button></div><div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]"><section className="card space-y-4"><label className="block"><span className="mb-1 block text-xs text-zinc-400">Project title</span><input className="input w-full" value={project.title} onChange={(e) => onUpdate({ title: e.target.value })} /></label><label className="block"><span className="mb-1 block text-xs text-zinc-400">Story idea or existing draft</span><textarea className="input min-h-24 w-full resize-y" placeholder="What do you want to tell your audience?" value={project.idea} onChange={(e) => { setProvider(""); onUpdate({ idea: e.target.value }); }} /></label><p className="text-sm text-zinc-400">Refinement is optional. Continue uses your original draft unless refinement succeeds.</p>{notice && <p role="alert">{notice}</p>}<div className="flex gap-2">{["Ollama", "Gemini"].map((name) => <button className="btn-ghost" key={name} disabled={!!refining} onClick={() => void refine(name.toLowerCase())}>{refining === name.toLowerCase() ? "Refining…" : "Refine with " + name}</button>)}</div><div className="flex flex-wrap items-center gap-2"><button className="btn" disabled={generating} onClick={() => void generate()}>✦ {generating ? "Generating…" : "Generate with Ollama / local fallback"}</button><button className="btn-ghost" onClick={() => onUpdate({ scenes: [...project.scenes, { id: crypto.randomUUID(), title: `Section ${project.scenes.length + 1}`, text: "", note: "" }] })}>＋ Add section</button>{provider && <span className="text-xs text-zinc-500">Generated by {provider}</span>}</div>{project.scenes.map((scene, index) => <div key={scene.id} className="rounded-xl border border-zinc-800 bg-zinc-950/40 p-4"><div className="mb-3 flex items-center justify-between"><input className="bg-transparent text-sm font-medium outline-none" aria-label={`Section ${index + 1} title`} value={scene.title} onChange={(e) => updateScene(scene.id, { title: e.target.value })} /><span className="text-xs text-zinc-600">{index + 1}</span></div><textarea className="input min-h-36 w-full resize-y leading-7" aria-label={`Dialogue ${index + 1}`} placeholder="Write the dialogue for this section…" value={scene.text} onChange={(e) => updateScene(scene.id, { text: e.target.value })} /><input className="input mt-3 w-full text-xs" aria-label={`Delivery note ${index + 1}`} placeholder="Delivery note: emotion, emphasis, pause…" value={scene.note} onChange={(e) => updateScene(scene.id, { note: e.target.value })} /></div>)}</section><aside className="card h-fit space-y-4"><div className="h2">Story settings</div><Select label="Tone" value={tone} onChange={setTone} options={["Conversational", "Documentary", "Dramatic", "Playful"]} /><Select label="Language" value={language} onChange={setLanguage} options={["English", "Burmese", "Thai"]} /><Select label="Target duration" value={duration} onChange={setDuration} options={["60 seconds", "5 minutes", "10 minutes", "20 minutes"]} /><Select label="Style" value={style} onChange={setStyle} options={["Personal story", "Explainer", "True story", "Listicle"]} /></aside></div></div>;
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: string[] }) { return <label className="block text-sm"><span className="mb-1 block text-xs text-zinc-400">{label}</span><select className="input w-full" value={value} onChange={(e) => onChange(e.target.value)}>{options.map((option) => <option key={option}>{option}</option>)}</select></label>; }

function Preparation({ project, onNext }: { project: StoryProject | null; onNext: () => void }) {
  const [fontSize, setFontSize] = useState(28); const [speed, setSpeed] = useState(2); const [autoScroll, setAutoScroll] = useState(true);
  const { stream: camera, videoRef, requesting, error, acquire, release } = useStoryCamera();
  const dialogue = project?.scenes.map((scene) => scene.text).join("\n\n") || "Add a script to preview your teleprompter.";
  return <div className="mx-auto max-w-6xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Step 2 of 3 · Prepare</div><h1 className="mt-1 text-2xl font-semibold">Set your stage</h1></div><button className="btn" onClick={onNext}>Start recording →</button></div><div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]"><section className="relative aspect-video overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950"><video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" />{!camera && <div className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-zinc-400">Camera and microphone are off. Enable preview when you are ready.</div>}<div className="absolute inset-x-5 top-5 max-h-40 overflow-hidden rounded-xl bg-black/45 p-4 text-center text-white/90" style={{ fontSize }}><div className={autoScroll ? "animate-pulse" : ""}>{dialogue}</div></div><div className="absolute bottom-4 left-4 rounded-full bg-black/60 px-3 py-1 text-xs text-zinc-300">{camera ? "● Camera and microphone ready" : "○ Camera not connected"}</div></section><aside className="card space-y-5"><div className="space-y-2"><button className="btn-ghost w-full" disabled={requesting} onClick={() => camera ? release() : void acquire()}>{requesting ? "Connecting camera…" : camera ? "Turn off camera preview" : "Enable camera preview"}</button>{requesting && <button className="btn-ghost" onClick={release}>Cancel camera request</button>}{error && <p role="alert" className="text-sm text-red-300">{error}</p>}</div><div className="h2">Teleprompter</div><label className="block text-sm">Font size <input className="mt-2 w-full" type="range" min="18" max="48" value={fontSize} onChange={(e) => setFontSize(Number(e.target.value))} /></label><label className="block text-sm">Scroll speed <input className="mt-2 w-full" type="range" min="1" max="5" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} /></label><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={autoScroll} onChange={(e) => setAutoScroll(e.target.checked)} /> Auto-scroll dialogue</label><div className="border-t border-zinc-800 pt-4 text-xs text-zinc-500">Camera and microphone are enabled only when you request a preview or start recording. Leaving this screen or hiding the app turns them off.</div></aside></div></div>;
}

function Recorder({ project, onSave }: { project: StoryProject | null; onSave: (status: ProjectStatus, recordingId?: string) => void }) {
  const [recording, setRecording] = useState(false);
  const [saving, setSaving] = useState(false);
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState("");
  const recorder = useRef<MediaRecorder | null>(null);
  const chunks = useRef<Blob[]>([]);
  const pending = useRef<Blob | null>(null);
  const startedAt = useRef(0);
  const { videoRef, requesting, error: cameraError, acquire, release } = useStoryCamera(() => {
    const current = recorder.current;
    if (current && current.state !== "inactive") { setSaving(true); setRecording(false); current.stop(); }
  });
  useEffect(() => { if (!recording) return; const id = window.setInterval(() => setSeconds((value) => value + 1), 1000); return () => window.clearInterval(id); }, [recording]);

  const saveOriginal = async (blob: Blob) => {
    if (!project) { setError("Choose a StoryMaker project before recording."); return; }
    setSaving(true); setError(""); pending.current = blob;
    try {
      const saved = await api.storyMakerUpload(project.id, blob, `${project.title || "story"}.webm`, { duration_seconds: (performance.now() - startedAt.current) / 1000, mime_type: blob.type, script: project.scenes });
      pending.current = null;
      onSave("Review", saved.id);
    } catch (e) {
      setError(`${e instanceof Error ? e.message : "Upload failed"}. The original capture is still held in memory; retry before leaving this screen.`);
    } finally { setSaving(false); }
  };
  const start = async () => {
    if (recording || saving || pending.current || requesting) return;
    const stream = await acquire();
    if (!stream) return;
    try {
    chunks.current = [];
    const next = new MediaRecorder(stream);
    next.ondataavailable = (event) => event.data.size && chunks.current.push(event.data);
    next.onstop = () => { release(); setRecording(false); void saveOriginal(new Blob(chunks.current, { type: next.mimeType || "video/webm" })); };
    recorder.current = next; next.start(); startedAt.current = performance.now(); setSeconds(0); setError(""); setRecording(true);
    } catch (cause) { release(); setError(cause instanceof Error ? cause.message : "Could not start recording."); }
  };
  const stop = () => { release(); setRecording(false); };
  const downloadBackup = () => {
    if (!pending.current) return;
    const url = URL.createObjectURL(pending.current); const link = document.createElement("a"); link.href = url; link.download = `${project?.title || "story"}-backup.webm`; link.click(); URL.revokeObjectURL(url);
  };
  return <div className="mx-auto max-w-5xl space-y-5"><div className="flex items-center justify-between"><div><div className="text-sm text-orange-300">Step 3 of 3 · Record</div><h1 className="mt-1 text-2xl font-semibold">Tell it naturally</h1></div><div className="rounded-full border border-zinc-700 px-3 py-1 font-mono text-sm">{String(Math.floor(seconds / 60)).padStart(2, "0")}:{String(seconds % 60).padStart(2, "0")}</div></div><div className="relative aspect-video overflow-hidden rounded-2xl border border-zinc-800 bg-black"><video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" /><div className="absolute inset-x-8 top-6 rounded-xl bg-black/45 p-4 text-center text-lg text-white/90">{project?.scenes.map((scene) => scene.text).join("\n\n")}</div><div className="absolute bottom-5 left-0 right-0 flex justify-center">{recording ? <button className="rounded-full bg-red-600 px-6 py-3 font-medium text-white" onClick={stop}>■ Stop and save original</button> : <button className="rounded-full bg-red-600 px-6 py-3 font-medium text-white disabled:opacity-40" disabled={requesting || saving || !!pending.current} onClick={() => void start()}>{requesting ? "Connecting camera…" : saving ? "Saving original…" : "● Start recording"}</button>}</div></div>{(error || cameraError) && <div role="alert" className="rounded-lg border border-red-900 bg-red-950/30 p-3 text-sm text-red-300"><div>{error || cameraError}</div>{pending.current && <div className="mt-3 flex gap-2"><button className="btn" onClick={() => void saveOriginal(pending.current!)} disabled={saving}>{saving ? "Uploading…" : "Retry upload"}</button><button className="btn-ghost" onClick={downloadBackup}>Download backup</button></div>}</div>}<div className="flex flex-wrap justify-between gap-3 text-sm text-zinc-500"><span>{recording ? "Recording original camera and microphone media" : saving ? "Saving the original recording locally…" : pending.current ? "Recording captured; upload it before continuing" : "Ready when you are"}</span><button className="btn-ghost" disabled={recording || saving || !!pending.current} onClick={() => { release(); onSave("Draft"); }}>Save and exit</button></div></div>;
}

function Review({ project, onUpdate, onRender }: { project: StoryProject | null; onUpdate: (patch: Partial<StoryProject>) => void; onRender: () => void }) {
  const [busy, setBusy] = useState(false); const [message, setMessage] = useState(""); const suggestions = project?.suggestions ?? [];
  const analyze = async () => { if (!project) return; setBusy(true); setMessage(""); try { await api.storyMakerTranscribe(project.id, project.recordings?.at(-1)?.id); const next = await api.storyMakerSuggestions(project.id); onUpdate({ transcript: await api.storyMakerTranscribe(project.id), suggestions: next }); setMessage("Transcript analyzed and edit suggestions are ready."); } catch (error) { setMessage(error instanceof Error ? error.message : "Analysis failed"); } finally { setBusy(false); } };
  const decide = async (id: string, status: "accepted" | "rejected") => { if (!project) return; const next = suggestions.map((suggestion) => suggestion.id === id ? { ...suggestion, status } : suggestion); onUpdate({ suggestions: next }); try { const result = await api.storyMakerDecide(project.id, next); onUpdate({ editPlan: result.edit_plan }); } catch { /* local decision remains available */ } };
  return <div className="mx-auto max-w-5xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Post-production · Review</div><h1 className="mt-1 text-2xl font-semibold">Make the good take great</h1></div><button className="btn" onClick={onRender}>Continue to render →</button></div><div className="card flex flex-wrap items-center justify-between gap-4"><div><div className="font-medium">AI transcript and edit suggestions</div><div className="mt-1 text-sm text-zinc-500">Whisper-compatible transcript analysis detects fillers, pauses, repeats, and incomplete sentences without changing the original recording.</div></div><button className="btn-ghost" disabled={busy} onClick={analyze}>{busy ? "Analyzing…" : "Transcribe and analyze"}</button></div>{message && <div role="status" className="rounded border border-indigo-800 bg-indigo-950/30 p-3 text-sm text-indigo-200">{message}</div>}{project?.transcript && <div className="grid gap-4 sm:grid-cols-4"><Stat label="Filler words" value={String(project.transcript.fillers.length)} /><Stat label="Long pauses" value={String(project.transcript.pauses.length)} /><Stat label="Repeated phrases" value={String(project.transcript.repeats.length)} /><Stat label="Incomplete lines" value={String(project.transcript.incomplete.length)} /></div>}<section className="card"><div className="mb-4 flex items-center justify-between"><div className="h2 mb-0">Suggestions</div><span className="text-xs text-zinc-500">Accept, reject, or edit before rendering</span></div>{suggestions.length === 0 ? <div className="py-8 text-center text-sm text-zinc-500">Run transcription analysis to see suggestions.</div> : <div className="space-y-3">{suggestions.map((suggestion) => <div key={suggestion.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-zinc-800 p-3"><span className="rounded bg-white/10 px-2 py-1 text-xs text-zinc-300">{suggestion.kind}</span><div className="min-w-48 flex-1"><div className="text-sm font-medium">{suggestion.title}</div><div className="text-xs text-zinc-500">{suggestion.reason}</div></div><span className="text-xs text-zinc-500">{suggestion.status}</span><button className="btn-ghost px-2 py-1 text-xs" onClick={() => void decide(suggestion.id, "accepted")}>Accept</button><button className="btn-ghost px-2 py-1 text-xs" onClick={() => void decide(suggestion.id, "rejected")}>Reject</button><button className="btn-ghost px-2 py-1 text-xs" onClick={() => onUpdate({ suggestions: suggestions.map((item) => item.id === suggestion.id ? { ...item, reason: `${item.reason} (edited)` } : item) })}>Edit</button></div>)}</div>}</section></div>;
}

function BloopersPanel({ project, onUpdate }: { project: StoryProject | null; onUpdate: (patch: Partial<StoryProject>) => void }) {
  const [busy, setBusy] = useState(false); const [message, setMessage] = useState(""); const [selected, setSelected] = useState<string | null>(null);
  const clips = project?.bloopers ?? [];
  const analyze = async () => { if (!project) return; setBusy(true); try { const next = await api.bloopersAnalyze(project.id); onUpdate({ bloopers: next }); setMessage(`${next.length} timeline clips detected. Nothing was deleted.`); } catch (error) { setMessage(error instanceof Error ? error.message : "Blooper analysis failed"); } finally { setBusy(false); } };
  const save = async (next: BlooperClip[]) => { if (!project) return; onUpdate({ bloopers: next }); try { await api.bloopersSave(project.id, next); } catch { setMessage("Saved locally; server sync will retry on the next edit."); } };
  const change = (id: string, patch: Partial<BlooperClip>) => void save(clips.map((clip) => clip.id === id ? { ...clip, ...patch } : clip));
  const move = (index: number, direction: -1 | 1) => { const next = [...clips]; const target = index + direction; if (target < 0 || target >= next.length) return; [next[index], next[target]] = [next[target], next[index]]; void save(next); };
  const effect = (name: keyof BlooperClip["effects"], value: string) => { if (!selected) return; const clip = clips.find((item) => item.id === selected); if (!clip) return; change(selected, { effects: { ...clip.effects, [name]: name === "zoom" ? value !== "Off" : value.toLowerCase() } as BlooperClip["effects"] }); };
  const exportVideo = async (vertical: boolean) => { if (!project) return; setBusy(true); try { const result = await api.bloopersExport(project.id, vertical); setMessage(result.status === "done" ? `${vertical ? "Vertical" : "Bloopers"} video exported with ${result.clips} approved clips.` : result.warning || "Approve clips before exporting."); } catch (error) { setMessage(error instanceof Error ? error.message : "Bloopers export failed"); } finally { setBusy(false); } };
  const rawUrl = project?.recordings?.[project.recordings.length - 1]?.id ? `/api/story-maker/projects/${project.id}/recordings/${project.recordings[project.recordings.length - 1].id}` : "";
  const active = clips.find((clip) => clip.id === selected); const effects = active?.effects ?? { zoom: false, sound_effect: "none", music: "none", transition: "cut" };
  return <div className="mx-auto max-w-6xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Post-production · Bloopers & Outtakes</div><h1 className="mt-1 text-2xl font-semibold">Keep the moments that made you laugh</h1><p className="mt-2 text-sm text-zinc-400">Every detected clip needs your approval. Raw footage is never deleted.</p></div><div className="flex gap-2"><button className="btn-ghost" disabled={busy} onClick={analyze}>{busy ? "Analyzing…" : "Analyze with Whisper + Ollama"}</button><button className="btn" disabled={busy} onClick={() => void exportVideo(false)}>Export bloopers</button><button className="btn" disabled={busy} onClick={() => void exportVideo(true)}>Export vertical</button></div></div>{message && <div role="status" className="rounded border border-indigo-800 bg-indigo-950/30 p-3 text-sm text-indigo-200">{message}</div>}<div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]"><section className="card"><div className="mb-4 flex items-center justify-between"><div className="h2 mb-0">Bloopers timeline</div><span className="text-xs text-zinc-500">{clips.filter((clip) => clip.included).length} approved / {clips.length} detected</span></div>{clips.length === 0 ? <div className="py-12 text-center text-sm text-zinc-500">Run analysis after recording to find retakes, hesitations, mistakes, laughter, interruptions, and potential bloopers.</div> : <div className="space-y-3">{clips.map((clip, index) => <div key={clip.id} className={`rounded-lg border p-3 ${selected === clip.id ? "border-orange-500 bg-orange-950/10" : "border-zinc-800"}`} onClick={() => setSelected(clip.id)}><div className="flex flex-wrap items-center gap-2"><input type="checkbox" aria-label={`Approve ${clip.title}`} checked={clip.included} onChange={(e) => change(clip.id, { included: e.target.checked })} /><input className="min-w-32 flex-1 bg-transparent text-sm font-medium outline-none" value={clip.title} onChange={(e) => change(clip.id, { title: e.target.value })} /><span className="rounded bg-white/10 px-2 py-1 text-xs text-zinc-300">{clip.category}</span><span className="font-mono text-xs text-zinc-500">{clip.start.toFixed(2)}–{clip.end.toFixed(2)}s</span><button className="btn-ghost px-2 py-1 text-xs" onClick={() => move(index, -1)} aria-label="Move clip earlier">↑</button><button className="btn-ghost px-2 py-1 text-xs" onClick={() => move(index, 1)} aria-label="Move clip later">↓</button></div><p className="mt-2 text-sm text-zinc-300">{clip.transcript || "[no transcript]"}</p><div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-zinc-500"><span>confidence {(clip.confidence * 100).toFixed(0)}%</span><label>start <input className="input w-20 px-1 py-0.5 text-xs" type="number" step="0.1" value={clip.start} onChange={(e) => change(clip.id, { start: Number(e.target.value) })} /></label><label>end <input className="input w-20 px-1 py-0.5 text-xs" type="number" step="0.1" value={clip.end} onChange={(e) => change(clip.id, { end: Number(e.target.value) })} /></label><label className="flex items-center gap-1"><input type="checkbox" checked={clip.captions} onChange={(e) => change(clip.id, { captions: e.target.checked })} /> captions</label><button className="btn-ghost px-2 py-1 text-xs" onClick={() => setMessage(`Preview ${clip.start.toFixed(2)}s–${clip.end.toFixed(2)}s from the raw recording.`)}>Preview clip</button></div></div>)}</div>}</section><aside className="card space-y-4"><div className="h2">Clip tools</div>{rawUrl ? <video controls className="w-full rounded bg-black" src={rawUrl} /> : <div className="rounded bg-zinc-950 p-5 text-center text-xs text-zinc-500">Raw recording appears here after upload.</div>}<Select label="Zoom effect" value={effects.zoom ? "Punch in" : "Off"} onChange={(value) => effect("zoom", value)} options={["Off", "Punch in", "Bounce"]} /><Select label="Sound effect" value={effects.sound_effect === "none" ? "None" : effects.sound_effect} onChange={(value) => effect("sound_effect", value)} options={["None", "Pop", "Record scratch", "Laugh track"]} /><Select label="Background music" value={effects.music === "none" ? "None" : effects.music} onChange={(value) => effect("music", value)} options={["None", "Light", "Playful"]} /><Select label="Transition" value={effects.transition === "cut" ? "Cut" : effects.transition} onChange={(value) => effect("transition", value)} options={["Cut", "Fade", "Whip"]} /><div className="border-t border-zinc-800 pt-3 text-xs text-zinc-500">Select a clip to edit effects. Audio beds and simple transitions are rendered locally; the original recording remains untouched.</div></aside></div></div>;
}

function RenderReview({ project, onUpdate }: { project: StoryProject | null; onUpdate: (patch: Partial<StoryProject>) => void }) {
  const [strength, setStrength] = useState("Low"); const [preset, setPreset] = useState(project?.render?.voice?.preset || "warm"); const [provider, setProvider] = useState(project?.render?.voice?.provider || "local"); const [volume, setVolume] = useState(project?.render?.voice?.volume ?? 1); const [busy, setBusy] = useState(false); const [message, setMessage] = useState(""); const [voiceInfo, setVoiceInfo] = useState<{ cloud_configured: boolean; available: boolean } | null>(null);
  useEffect(() => { api.storyMakerVoiceStatus().then(setVoiceInfo).catch(() => setVoiceInfo(null)); }, []);
  const hasRecording = !!project?.recordings?.length;
  const rawRecordingUrl = hasRecording ? `/api/story-maker/projects/${project!.id}/recordings/${project!.recordings!.at(-1)!.id}` : "";
  const render = async () => {
    if (!project || busy) return;
    setBusy(true); setMessage(""); onUpdate({ render: { status: "rendering", projectId: project.id, provider: "ffmpeg", original_preserved: true } });
    try {
      const result = await api.storyMakerRender(project.id, { captions: true, eye_contact: strength, voice: { provider, preset, volume } });
      if (result.projectId !== project.id) throw new Error("Render response belongs to a different project.");
      onUpdate({ render: result, status: result.status === "done" ? "Exported" : "Review" });
      setMessage(result.status === "done" ? "Render completed. Download your new video below." : result.warning || "Render failed. Please retry.");
    } catch (error) { onUpdate({ render: null }); setMessage(error instanceof Error ? error.message : "Render failed"); }
    finally { setBusy(false); }
  };
  const preview = !busy && project?.render?.status === "done" && (!project.render.projectId || project.render.projectId === project.id) ? project.render : null;
  const previewUrl = preview ? `/api/story-maker/projects/${project!.id}/rendered${preview.renderId ? `?render_id=${encodeURIComponent(preview.renderId)}` : ""}` : "";

  return <div className="mx-auto max-w-5xl space-y-5"><div><div className="text-sm text-orange-300">Post-production · Render</div><h1 className="mt-1 text-2xl font-semibold">Preview and export</h1><p className="mt-2 text-sm text-zinc-400">Your original is preserved. Choose the final file below after rendering.</p></div><div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]"><section className="card">{preview ? <video key={previewUrl} className="mb-3 aspect-video w-full rounded-xl bg-black" controls src={previewUrl} /> : <div className="mb-3 aspect-video rounded-xl bg-zinc-950 p-6 text-center text-sm text-zinc-500">Your rendered YouTube video will appear here.<div className="mt-3 text-xs">Original recording preserved · voice mix, accepted decisions, and captions applied on export</div></div>}<div className="flex flex-wrap gap-2"><button className="btn" disabled={busy || project?.render?.status === "rendering" || !hasRecording} onClick={render}>{busy || project?.render?.status === "rendering" ? "Rendering…" : hasRecording ? "Render YouTube video" : "Record and save first"}</button>{preview && <a className="btn-ghost" href={previewUrl} download>Download final MP4</a>}{rawRecordingUrl && <a className="btn-ghost" href={rawRecordingUrl} download>Download original</a>}</div>{!hasRecording && <div role="status" className="mt-4 rounded border border-amber-800 bg-amber-950/30 p-3 text-sm text-amber-200">No saved recording yet. Return to Record, stop the capture, and wait for “saved” before rendering.</div>}{message && <div role="status" className="mt-4 rounded border border-emerald-800 bg-emerald-950/30 p-3 text-sm text-emerald-200">{message}</div>}{project?.render?.warning && <div role="alert" className="mt-4 rounded border border-amber-800 bg-amber-950/30 p-3 text-sm text-amber-200">{project.render.warning}</div>}</section><aside className="card space-y-5"><div><div className="h2 mb-1">Audio mixer</div><p className="text-xs text-zinc-500">Local voice shaping is optimized for Apple Silicon and uses low memory.</p></div><Select label="Voice engine" value={provider === "cloud" ? "Cloud enhancement" : provider === "rvc" ? "RVC model" : "Local optimized"} onChange={(value) => setProvider(value === "Cloud enhancement" ? "cloud" : value === "RVC model" ? "rvc" : "local")} options={["Local optimized", "RVC model", ...(voiceInfo?.cloud_configured ? ["Cloud enhancement"] : [])]} /><Select label="Voice color" value={preset[0].toUpperCase() + preset.slice(1)} onChange={(value) => setPreset(value.toLowerCase())} options={["Natural", "Warm", "Cold", "Deep", "Bright"]} /><label className="block text-sm">Voice volume <span className="float-right text-zinc-400">{Math.round(volume * 100)}%</span><input aria-label="Voice volume" className="mt-2 w-full accent-indigo-500" type="range" min="0" max="1.4" step="0.05" value={volume} onChange={(e) => setVolume(Number(e.target.value))} /></label><div className="rounded-lg border border-indigo-900/50 bg-indigo-950/20 p-3 text-xs text-indigo-200">Warm adds gentle low presence for a more intimate creator voice. RVC/cloud providers are optional; if unavailable, the local engine safely keeps working.</div><div className="border-t border-zinc-800 pt-4"><div className="h2">Video settings</div><div className="space-y-3"><Select label="Output" value="1080p MP4" onChange={() => {}} options={["720p MP4", "1080p MP4"]} /><div className="rounded-xl border border-indigo-900/60 bg-indigo-950/20 p-3"><div className="mb-2 text-sm font-medium text-indigo-100">Eye-contact correction</div><div className="grid grid-cols-4 gap-1.5">{["Off", "Low", "Medium", "High"].map((option) => <button key={option} type="button" className={`rounded-md px-2 py-2 text-xs ${strength === option ? "bg-indigo-600 text-white" : "bg-zinc-900 text-zinc-400 hover:text-white"}`} onClick={() => setStrength(option)}>{option}</button>)}</div><p className="mt-2 text-[11px] leading-4 text-zinc-500">Applied after recording only. Low is recommended for a natural gaze; the original stays untouched.</p></div><label className="flex items-center gap-2 text-sm"><input type="checkbox" defaultChecked /> Captions</label></div></div></aside></div></div>;
}
