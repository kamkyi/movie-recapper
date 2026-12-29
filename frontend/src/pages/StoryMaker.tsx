import { useEffect, useRef, useState } from "react";

type ProjectStatus = "Draft" | "Preparing" | "Recording" | "Review" | "Exported";
type Scene = { id: string; title: string; text: string; note: string };
type StoryProject = { id: string; title: string; idea: string; status: ProjectStatus; updatedAt: string; scenes: Scene[] };

const STORAGE_KEY = "movie-recapper.story-maker.projects";
const sampleScene = (): Scene => ({ id: crypto.randomUUID(), title: "Opening", text: "Start with a surprising question that makes your viewer want to stay.", note: "Warm, curious delivery · pause after the question" });

function loadProjects(): StoryProject[] {
  try { return JSON.parse(localStorage.getItem(STORAGE_KEY) || "[]") as StoryProject[]; } catch { return []; }
}

function saveProjects(projects: StoryProject[]) { localStorage.setItem(STORAGE_KEY, JSON.stringify(projects)); }

export default function StoryMaker() {
  const [projects, setProjects] = useState<StoryProject[]>(loadProjects);
  const [selectedId, setSelectedId] = useState<string | null>(projects[0]?.id ?? null);
  const [view, setView] = useState<"projects" | "script" | "prepare" | "record">("projects");
  const selected = projects.find((project) => project.id === selectedId) ?? null;

  const updateProject = (patch: Partial<StoryProject>) => {
    if (!selected) return;
    const next = projects.map((project) => project.id === selected.id ? { ...project, ...patch, updatedAt: new Date().toISOString() } : project);
    setProjects(next); saveProjects(next);
  };

  const createProject = () => {
    const project: StoryProject = { id: crypto.randomUUID(), title: "Untitled YouTube story", idea: "", status: "Draft", updatedAt: new Date().toISOString(), scenes: [sampleScene()] };
    const next = [project, ...projects];
    setProjects(next); saveProjects(next); setSelectedId(project.id); setView("script");
  };

  const openProject = (id: string) => { setSelectedId(id); setView("script"); };

  return (
    <div className="story-maker-shell overflow-hidden">
      <div className="flex min-h-[calc(100svh-7rem)] flex-col md:flex-row">
        <aside className="story-maker-sidebar w-full shrink-0 p-4 md:w-64">
          <div className="mb-6 flex items-center gap-3 px-2">
            <span className="app-icon app-icon--story h-10 w-10 rounded-xl"><span className="app-story text-xl">✦</span></span>
            <div><div className="font-semibold">StoryMaker</div><div className="text-xs text-zinc-500">YouTube storytelling studio</div></div>
          </div>
          <nav aria-label="StoryMaker" className="space-y-1">
            {([["projects", "⌂", "Projects"], ["script", "✎", "Script"], ["prepare", "◉", "Prepare"], ["record", "●", "Record"]] as const).map(([key, icon, label]) => (
              <button key={key} className="story-maker-tab flex w-full items-center gap-3 rounded-lg px-3 py-2 text-left text-sm text-zinc-400 hover:bg-white/5 hover:text-white" aria-current={view === key ? "true" : "false"} onClick={() => setView(key)}>
                <span className="w-5 text-center">{icon}</span>{label}
              </button>
            ))}
          </nav>
          <div className="mt-8 rounded-xl border border-white/10 bg-white/[.03] p-3 text-xs text-zinc-500">
            <div className="mb-1 text-zinc-300">Local-first studio</div>
            Your original recordings stay in this browser during Phase 1. Backend recording storage and Whisper review arrive in Phase 2.
          </div>
        </aside>
        <main className="min-w-0 flex-1 p-5 sm:p-8">
          {view === "projects" && <ProjectHome projects={projects} onCreate={createProject} onOpen={openProject} />}
          {view === "script" && <ScriptEditor project={selected} onCreate={createProject} onUpdate={updateProject} onNext={() => setView("prepare")} />}
          {view === "prepare" && <Preparation project={selected} onNext={() => setView("record")} />}
          {view === "record" && <Recorder project={selected} onSave={(status) => { updateProject({ status }); setView("projects"); }} />}
        </main>
      </div>
    </div>
  );
}

function ProjectHome({ projects, onCreate, onOpen }: { projects: StoryProject[]; onCreate: () => void; onOpen: (id: string) => void }) {
  return <div className="mx-auto max-w-5xl space-y-8">
    <div className="flex flex-wrap items-end justify-between gap-4"><div><p className="mb-2 text-sm text-orange-300">AI YouTube storytelling studio</p><h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">Tell a story worth watching.</h1><p className="mt-2 max-w-xl text-zinc-400">Create the script, rehearse with a teleprompter, and record in one focused workspace.</p></div><button className="btn" onClick={onCreate}>＋ New video project</button></div>
    <section className="grid gap-4 sm:grid-cols-3"><Stat label="In progress" value={String(projects.filter((p) => p.status !== "Exported").length)} /><Stat label="Recordings" value="0" /><Stat label="Ready to export" value={String(projects.filter((p) => p.status === "Review").length)} /></section>
    <section><div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-medium">Your stories</h2><span className="text-xs text-zinc-500">{projects.length} project{projects.length === 1 ? "" : "s"}</span></div>{projects.length === 0 ? <div className="card border-dashed py-16 text-center"><div className="mb-2 text-3xl">✦</div><h3 className="font-medium">Your first story starts here</h3><p className="mx-auto mt-2 max-w-sm text-sm text-zinc-500">Begin with an idea, a rough script, or a story you already know you want to tell.</p><button className="btn mt-5" onClick={onCreate}>Create a story</button></div> : <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{projects.map((project) => <button key={project.id} onClick={() => onOpen(project.id)} className="card text-left transition hover:-translate-y-0.5 hover:border-indigo-500"><div className="mb-8 flex items-start justify-between"><span className="rounded-full bg-white/10 px-2 py-1 text-xs text-zinc-300">{project.status}</span><span className="text-zinc-600">•••</span></div><h3 className="truncate font-medium">{project.title}</h3><p className="mt-1 line-clamp-2 min-h-10 text-sm text-zinc-500">{project.idea || "No story idea yet"}</p><p className="mt-4 text-xs text-zinc-600">Updated {new Date(project.updatedAt).toLocaleDateString()}</p></button>)}</div>}</section>
  </div>;
}

function Stat({ label, value }: { label: string; value: string }) { return <div className="card"><div className="text-2xl font-semibold">{value}</div><div className="mt-1 text-xs text-zinc-500">{label}</div></div>; }

function ScriptEditor({ project, onCreate, onUpdate, onNext }: { project: StoryProject | null; onCreate: () => void; onUpdate: (patch: Partial<StoryProject>) => void; onNext: () => void }) {
  const [tone, setTone] = useState("Conversational"); const [duration, setDuration] = useState("5 minutes"); const [language, setLanguage] = useState("English");
  if (!project) return <div className="card text-center"><p className="text-zinc-400">Choose a project to edit its script.</p><button className="btn mt-4" onClick={onCreate}>New project</button></div>;
  const updateScene = (id: string, patch: Partial<Scene>) => onUpdate({ scenes: project.scenes.map((scene) => scene.id === id ? { ...scene, ...patch } : scene) });
  const generate = () => onUpdate({ idea: project.idea || "A small act of courage changes an ordinary day.", scenes: [{ ...project.scenes[0], text: "What if the smallest brave choice you make today changes everything?\n\nThis is the story of an ordinary day that became impossible to forget.", note: "Build curiosity · pause before the second sentence" }] });
  return <div className="mx-auto max-w-5xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Step 1 of 3 · Script</div><h1 className="mt-1 text-2xl font-semibold">Shape your story</h1></div><button className="btn" onClick={onNext}>Continue to camera setup →</button></div><div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_18rem]"><section className="card space-y-4"><label className="block"><span className="mb-1 block text-xs text-zinc-400">Project title</span><input className="input w-full" value={project.title} onChange={(e) => onUpdate({ title: e.target.value })} /></label><label className="block"><span className="mb-1 block text-xs text-zinc-400">Story idea or existing draft</span><textarea className="input min-h-24 w-full resize-y" placeholder="What do you want to tell your audience?" value={project.idea} onChange={(e) => onUpdate({ idea: e.target.value })} /></label><div className="flex flex-wrap gap-2"><button className="btn" onClick={generate}>✦ Generate with local AI</button><button className="btn-ghost" onClick={() => onUpdate({ scenes: [...project.scenes, { id: crypto.randomUUID(), title: `Section ${project.scenes.length + 1}`, text: "", note: "" }] })}>＋ Add section</button></div>{project.scenes.map((scene, index) => <div key={scene.id} className="rounded-xl border border-zinc-800 bg-zinc-950/40 p-4"><div className="mb-3 flex items-center justify-between"><input className="bg-transparent text-sm font-medium outline-none" aria-label={`Section ${index + 1} title`} value={scene.title} onChange={(e) => updateScene(scene.id, { title: e.target.value })} /><span className="text-xs text-zinc-600">{index + 1}</span></div><textarea className="input min-h-36 w-full resize-y leading-7" aria-label={`Dialogue ${index + 1}`} placeholder="Write the dialogue for this section…" value={scene.text} onChange={(e) => updateScene(scene.id, { text: e.target.value })} /><input className="input mt-3 w-full text-xs" aria-label={`Delivery note ${index + 1}`} placeholder="Delivery note: emotion, emphasis, pause…" value={scene.note} onChange={(e) => updateScene(scene.id, { note: e.target.value })} /></div>)}</section><aside className="card h-fit space-y-4"><div className="h2">Story settings</div><Select label="Tone" value={tone} onChange={setTone} options={["Conversational", "Documentary", "Dramatic", "Playful"]} /><Select label="Language" value={language} onChange={setLanguage} options={["English", "Burmese", "Thai"]} /><Select label="Target duration" value={duration} onChange={setDuration} options={["60 seconds", "5 minutes", "10 minutes", "20 minutes"]} /><Select label="Style" value="Personal story" onChange={() => {}} options={["Personal story", "Explainer", "True story", "Listicle"]} /></aside></div></div>;
}

function Select({ label, value, onChange, options }: { label: string; value: string; onChange: (value: string) => void; options: string[] }) { return <label className="block text-sm"><span className="mb-1 block text-xs text-zinc-400">{label}</span><select className="input w-full" value={value} onChange={(e) => onChange(e.target.value)}>{options.map((option) => <option key={option}>{option}</option>)}</select></label>; }

function Preparation({ project, onNext }: { project: StoryProject | null; onNext: () => void }) {
  const [fontSize, setFontSize] = useState(28); const [speed, setSpeed] = useState(2); const [autoScroll, setAutoScroll] = useState(true); const [camera, setCamera] = useState<MediaStream | null>(null); const videoRef = useRef<HTMLVideoElement>(null);
  useEffect(() => { navigator.mediaDevices?.getUserMedia({ video: true, audio: true }).then((stream) => { setCamera(stream); if (videoRef.current) videoRef.current.srcObject = stream; }).catch(() => setCamera(null)); return () => camera?.getTracks().forEach((track) => track.stop()); }, []);
  const dialogue = project?.scenes.map((scene) => scene.text).join("\n\n") || "Add a script to preview your teleprompter.";
  return <div className="mx-auto max-w-6xl space-y-5"><div className="flex flex-wrap items-center justify-between gap-3"><div><div className="text-sm text-orange-300">Step 2 of 3 · Prepare</div><h1 className="mt-1 text-2xl font-semibold">Set your stage</h1></div><button className="btn" onClick={onNext}>Start recording →</button></div><div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_20rem]"><section className="relative aspect-video overflow-hidden rounded-2xl border border-zinc-800 bg-zinc-950"><video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" />{!camera && <div className="absolute inset-0 grid place-items-center p-6 text-center text-sm text-zinc-400">Camera preview unavailable. Check camera and microphone permissions, then try again.</div>}<div className="absolute inset-x-5 top-5 max-h-40 overflow-hidden rounded-xl bg-black/45 p-4 text-center text-white/90" style={{ fontSize }}><div className={autoScroll ? "animate-pulse" : ""}>{dialogue}</div></div><div className="absolute bottom-4 left-4 rounded-full bg-black/60 px-3 py-1 text-xs text-zinc-300">{camera ? "● Camera and microphone ready" : "○ Camera not connected"}</div></section><aside className="card space-y-5"><div className="h2">Teleprompter</div><label className="block text-sm">Font size <input className="mt-2 w-full" type="range" min="18" max="48" value={fontSize} onChange={(e) => setFontSize(Number(e.target.value))} /></label><label className="block text-sm">Scroll speed <input className="mt-2 w-full" type="range" min="1" max="5" value={speed} onChange={(e) => setSpeed(Number(e.target.value))} /></label><label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={autoScroll} onChange={(e) => setAutoScroll(e.target.checked)} /> Auto-scroll dialogue</label><div className="border-t border-zinc-800 pt-4 text-xs text-zinc-500">Camera and microphone access is requested only for the preparation preview. Your original capture is preserved as the source for later editing.</div></aside></div></div>;
}

function Recorder({ project, onSave }: { project: StoryProject | null; onSave: (status: ProjectStatus) => void }) {
  const [stream, setStream] = useState<MediaStream | null>(null); const [recording, setRecording] = useState(false); const [seconds, setSeconds] = useState(0); const [error, setError] = useState(""); const recorder = useRef<MediaRecorder | null>(null); const chunks = useRef<Blob[]>([]); const videoRef = useRef<HTMLVideoElement>(null);
  useEffect(() => { let live = true; navigator.mediaDevices?.getUserMedia({ video: true, audio: true }).then((next) => { if (live) { setStream(next); if (videoRef.current) videoRef.current.srcObject = next; } else next.getTracks().forEach((track) => track.stop()); }).catch((e: Error) => setError(e.message || "Camera or microphone permission was denied.")); return () => { live = false; stream?.getTracks().forEach((track) => track.stop()); }; }, []);
  useEffect(() => { if (!recording) return; const id = window.setInterval(() => setSeconds((value) => value + 1), 1000); return () => window.clearInterval(id); }, [recording]);
  const start = () => { if (!stream) return setError("Connect a camera and microphone before recording."); chunks.current = []; const next = new MediaRecorder(stream); next.ondataavailable = (event) => event.data.size && chunks.current.push(event.data); next.onstop = () => { const blob = new Blob(chunks.current, { type: next.mimeType || "video/webm" }); const url = URL.createObjectURL(blob); const link = document.createElement("a"); link.href = url; link.download = `${project?.title || "story"}.webm`; link.click(); URL.revokeObjectURL(url); }; recorder.current = next; next.start(); setSeconds(0); setRecording(true); };
  const stop = () => { recorder.current?.stop(); setRecording(false); onSave("Review"); };
  return <div className="mx-auto max-w-5xl space-y-5"><div className="flex items-center justify-between"><div><div className="text-sm text-orange-300">Step 3 of 3 · Record</div><h1 className="mt-1 text-2xl font-semibold">Tell it naturally</h1></div><div className="rounded-full border border-zinc-700 px-3 py-1 font-mono text-sm">{String(Math.floor(seconds / 60)).padStart(2, "0")}:{String(seconds % 60).padStart(2, "0")}</div></div><div className="relative aspect-video overflow-hidden rounded-2xl border border-zinc-800 bg-black"><video ref={videoRef} autoPlay muted playsInline className="h-full w-full object-cover" /><div className="absolute inset-x-8 top-6 rounded-xl bg-black/45 p-4 text-center text-lg text-white/90">{project?.scenes.map((scene) => scene.text).join("\n\n")}</div><div className="absolute bottom-5 left-0 right-0 flex justify-center">{recording ? <button className="rounded-full bg-red-600 px-6 py-3 font-medium text-white" onClick={stop}>■ Stop and save original</button> : <button className="rounded-full bg-red-600 px-6 py-3 font-medium text-white disabled:opacity-40" disabled={!stream} onClick={start}>● Start recording</button>}</div></div>{error && <div role="alert" className="rounded-lg border border-red-900 bg-red-950/30 p-3 text-sm text-red-300">{error}</div>}<div className="flex flex-wrap justify-between gap-3 text-sm text-zinc-500"><span>{recording ? "Recording original camera and microphone media" : "Ready when you are"}</span><button className="btn-ghost" onClick={() => onSave("Draft")}>Save and exit</button></div></div>;
}
