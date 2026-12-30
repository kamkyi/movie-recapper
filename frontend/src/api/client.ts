export type StepRun = {
  id: number;
  name: string;
  title: string;
  status: "queued" | "running" | "done" | "failed" | "skipped" | "stopped" | "cancelled";
  progress: number;
  message: string;
  started_at?: string | null;
  finished_at?: string | null;
};

export type Job = {
  id: number;
  project_id: number;
  status: "queued" | "running" | "paused" | "done" | "failed" | "stopped" | "cancelled";
  error: string | null;
  params: Record<string, unknown>;
  created_at: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  steps: StepRun[];
};

export type AudioTrack = {
  index: number;
  codec: string;
  channels: number;
  sample_rate: number;
  language: string | null;
  title: string | null;
};

export type Project = {
  id: number;
  slug: string;
  name: string;
  source_path: string;
  meta: {
    duration?: number;
    size?: number;
    video?: { codec: string; width: number; height: number; fps: number } | null;
    audio?: AudioTrack[];
    language?: string;
    transcribed_with?: string;
  };
  cloud_chunks: number;
  files: Record<string, string>;
  counts: Record<string, number>;
  config: Record<string, unknown>;
  has_thumb: boolean;
  has_narration_text: boolean;
  has_extras: boolean;
  has_broll: boolean;
  has_plan: boolean;
  has_scenes: boolean;
  has_story_check: boolean;
  has_stranger_read: boolean;
  has_preview: boolean;
  has_final: boolean;
  source_inside: boolean;
  job: { id: number; status: string; kind: "analyze" | "render" } | null;
  stage: "new" | "analyzing" | "ready" | "rendering" | "done";
};

export type StoryMakerSuggestion = { id: string; kind: string; status: "pending" | "accepted" | "rejected"; title: string; reason: string; start?: number; end?: number; scene?: number };
export type BlooperClip = { id: string; start: number; end: number; transcript: string; category: string; confidence: number; included: boolean; title: string; captions: boolean; effects: { zoom: boolean; sound_effect: string; music: string; transition: string } };
export type VoiceStatus = { available: boolean; provider: string; model_configured: boolean; cli_configured: boolean; cloud_configured: boolean; memory_mode: string; presets: { id: string; label: string }[] };
export type StoryMakerProject = { id: string; title: string; idea: string; status: string; updated_at: string; settings: Record<string, string>; voice?: { provider: string; preset: string; volume: number }; scenes: { id: string; title: string; text: string; note: string }[]; recordings: { id: string; file: string; bytes: number; created_at: string }[]; transcript: { fillers: { word: string; start: number }[]; pauses: { seconds: number; start: number; end: number }[]; repeats: { text: string; start: number }[]; incomplete: { text: string; start: number }[] } | null; suggestions: StoryMakerSuggestion[]; bloopers?: BlooperClip[]; edit_plan: Record<string, unknown>; render: { projectId?: string; renderId?: string; status: string; original_preserved: boolean; provider: string; output?: string; warning?: string; voice?: { provider: string; preset: string; volume: number } } | null };

export type KeyInfo = { set: boolean; hint: string | null; source: string | null; saved: boolean; count?: number; hints?: string[] };
export type AiOption = { name: string; title: string; configured: boolean; usable: boolean; model: string };
export type AiTask = {
  task: string;
  title: string;
  choice: string;
  auto_order: string[];
  active: string | null;
  active_model: string | null;
  chain: string[];
  options: AiOption[];
  ollama_model_choice?: string;
  ollama_model?: string | null;
};
export type FaceStatus = {
  choice: string;
  gpu_possible: boolean;
  model: boolean;
  last_used: string | null;
  cpu_fps: number | null;
  gpu_fps: number | null;
  gpu_error: string | null;
  auto: string | null;
  error?: string;
};
export type SettingsView = {
  llm: LlmStatus;
  transcribe_engine: string;
  engines: EngineInfo[];
  backend: string;
  keys: Record<string, KeyInfo>;
  ai: Record<string, AiTask>;
  face: FaceStatus;
  defaults: Config;
  builtin: Config;
  custom: Config;
  categories: Record<string, string[]>;
};
export type SettingsIn = {
  llm_provider?: string;
  transcribe_engine?: string;
  llm_models?: Record<string, string>;
  ai?: Record<string, string>;
  ai_scenes_ollama_model?: string;
  face_device?: string;
  defaults?: Record<string, string | number | boolean | null>;
};
export type StudioOptions = {
  local: boolean;
  cloud: boolean;
  local_voice: boolean;
  gemini_voice: boolean;
  languages: Record<string, string>;
  writers: Record<string, boolean>;
  ratios: string[];
  looks: string[];
  motions: string[];
  overlays: string[];
};
type StudioDraftInput = { brief: string; provider: string; platform: string; language: string; seconds: number };
export type StudioRender = {
  id: string;
  status: "queued" | "running" | "failed" | "done";
  progress: number;
  message: string;
  ratio: string;
  captions: boolean;
};
export type LogoInfo = { project_logo: boolean; default_logo: boolean; has_logo: boolean; animated: boolean };
export type DeleteInfo = { folder: string; folder_bytes: number; source: string; source_inside: boolean; source_bytes: number };
export type ExportResult = { ok: boolean; path?: string; bytes?: number; cancelled?: boolean; need_path?: boolean; error?: string; default_dir?: string };
type Steps = { name: string; title: string }[];

export type Segment = {
  index: number;
  name?: string;
  start: number;
  end: number;
  act?: string;
  beat?: string;
  why?: string;
  narration?: string;
  part?: string | null;
  voice?: string | null;
};

export type HookCandidate = {
  id: string;
  type: string;
  emotion: string;
  spoiler_level: string;
  visual_keywords: string[];
  narration: string;
  scene_start: number;
  scene_end: number;
  overall_score: number;
  editor_reason: string;
  overlay: { text: string; start_time: number; end_time: number; position: string; style: string; animation: string; priority: number };
};
export type HookPlan = {
  status: string;
  reason?: string;
  strategy?: string;
  candidate_id?: string;
  type?: string;
  narration?: string;
  scene_start?: number;
  scene_end?: number;
  overall_score?: number;
  hook_score?: number;
  emotion?: string;
  spoiler_level?: string;
  visual_keywords?: string[];
  editor_reason?: string;
  overlay?: HookCandidate["overlay"];
  candidates: HookCandidate[];
};

export type Outline = {
  title: string;
  logline: string;
  setup: string;
  problem: string;
  turn: string;
  ending: string;
  characters: { name: string; role: string }[];
};

export type StoryCheck = {
  complete: boolean;
  score: number;
  language: string;
  summary: string;
  gaps: { start: string; end: string; reason: string }[];
  advice: string;
  checked_by?: string;
};

export type StrangerRead = {
  makes_sense: boolean;
  score: number;
  story_as_understood: string;
  confusing: { clip: number; issue: string }[];
  suggestions: string[];
  read_by?: string;
};

export type Quality = {
  lines: number;
  duration: number;
  coverage: number;
  speech_seconds: number;
  holes: [number, number][];
  repeats: { start: number; text: string }[];
  suspicious: { start: number; text: string }[];
  score: number;
};

/** Effects of a film clip or card, chosen by the AI from the story. */
export type Design = { look: string; overlay: string; motion: string; enter: string; why: string };
export type ClipDesign = Design & { title: string };
export type EffectKey = "look" | "overlay" | "motion" | "enter";
export type EffectNames = Record<EffectKey, string[]>;
export type ExtraLine = {
  id?: number;
  after: number;
  kind: "who" | "why" | "skipped" | "meaning";
  text: string;
  visual: { type: "people" | "timeline" | "place" | "text" | "stock" | "freeze"; title: string; items: { label: string; note: string }[]; search: string; } & Partial<Design>;
};
export type Extras = { written_by: string | null; items: ExtraLine[]; scenery: Record<string, string>; design: Record<string, ClipDesign> };

/** How the Gemini narrator reads the story. */
export type VoiceDirection = { written_by: string | null; voice: string | null; why: string; tones: Record<string, { text: string; tone: string; edited?: boolean }> };

export type StoryData = {
  voice: VoiceDirection;
  extras: Extras;
  stock: string[];
  effects: EffectNames;
  llm: LlmStatus;
  vision_ready: boolean;
  quality: Quality | null;
  scene_notes: { by: string; count: number; notes: { scene: number; start: number; end: number; what: string }[] } | null;
  story_check: StoryCheck | null;
  plan: { mode: string; planned_by: string; outline: Outline | null; hook?: HookPlan; first_minute?: { segments_in_first_minute: number; estimated_narration_seconds: number; estimated_total_seconds: number; overlong_sentences: string[] }; segments: Segment[]; notes: string[] } | null;
  stranger_read: StrangerRead | null;
  scenes: { count: number; sample: { start: number; end: number; frame?: string }[] };
  narration: string[];
  clips: { start: string; end: string; name: string }[];
};

export type Results = {
  segments: Segment[];
  final: string | null;
  preview: string | null;
  outline: Outline | null;
  mode: string | null;
  stranger_read: StrangerRead | null;
};

export type Config = Record<string, string | number | boolean>;

export type Cue = { start: number; end: number; text: string };

export type EngineInfo = { name: string; title: string; available: boolean; detail: string };

export type LlmStatus = {
  mode: string;
  priority: string[];
  active: string | null;
  algorithm_only: boolean;
  providers: { name: string; title: string; configured: boolean; model: string; model_choice: string; auto_model: string }[];
};

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* not JSON */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

const json = (method: string, body: unknown): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  studioOptions: () => request<StudioOptions>("/api/studio/options"),
  studioDraft: (body: StudioDraftInput) =>
    request<{ dialogue: string; model: string }>("/api/studio/draft", json("POST", body)),
  studioEditPlan: (body: FormData) => request<{
    look: string; motion: string; overlay: string; cutaway: string; broll: string; position: number; model: string; used_portrait: boolean;
  }>("/api/studio/edit-plan", { method: "POST", body }),
  studioRender: (id: string) => request<StudioRender>(`/api/studio/renders/${id}`),
  startStudioRender: (body: FormData) => request<StudioRender>("/api/studio/renders", { method: "POST", body }),
  projects: () => request<Project[]>("/api/projects"),
  project: (slug: string) => request<Project>(`/api/projects/${slug}`),
  register: (path: string, name?: string) => request<Project>("/api/projects/register", json("POST", { path, name })),
  upload: (file: File, name: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("name", name);
    return request<Project>("/api/projects/upload", { method: "POST", body: form });
  },
  jobs: (slug: string) => request<Job[]>(`/api/projects/${slug}/jobs`),
  startJob: (slug: string, steps: string[], params: Record<string, unknown> = {}) =>
    request<Job>(`/api/projects/${slug}/jobs`, json("POST", { steps, params })),
  cancelJob: (slug: string, id: number) => request<{ cancelled: boolean }>(`/api/projects/${slug}/jobs/${id}/cancel`, { method: "POST" }),
  jobAction: (slug: string, id: number, action: "pause" | "resume" | "stop" | "continue") =>
    request<Record<string, unknown>>(`/api/projects/${slug}/jobs/${id}/${action}`, { method: "POST" }),
  deleteInfo: (slug: string) => request<DeleteInfo>(`/api/projects/${slug}/delete-info`),
  deleteProject: (slug: string, deleteSource: boolean) =>
    request<{ deleted: string; freed_bytes: number; removed_source: boolean }>(
      `/api/projects/${slug}?delete_source=${deleteSource}`, { method: "DELETE" }),
  exportRecap: (slug: string, which: "final" | "preview", dest?: string) =>
    request<ExportResult>(`/api/projects/${slug}/export`, json("POST", { which, dest })),
  reveal: (slug: string, path: string) => request<{ ok: boolean }>(`/api/projects/${slug}/export/reveal`, json("POST", { path })),
  lookPreview: async (slug: string, t: number, options: Config, signal?: AbortSignal): Promise<string> => {
    const res = await fetch(`/api/projects/${slug}/look/preview`, { ...json("POST", { t, options }), signal });
    if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail ?? res.statusText);
    return URL.createObjectURL(await res.blob());
  },
  lookClip: (slug: string, t: number, options: Config) =>
    request<{ clip: string }>(`/api/projects/${slug}/look/preview`, json("POST", { t, seconds: 5, options })),
  uploadLogo: (slug: string, file: File, asDefault: boolean) => {
    const form = new FormData();
    form.append("file", file);
    return request<LogoInfo>(`/api/projects/${slug}/logo?as_default=${asDefault}`, { method: "POST", body: form });
  },
  logoInfo: (slug: string) => request<LogoInfo>(`/api/projects/${slug}/logo/info`),
  deleteLogo: (slug: string) => request<LogoInfo>(`/api/projects/${slug}/logo`, { method: "DELETE" }),
  saveKey: (provider: string, key: string) => request<SettingsView>("/api/settings/keys", json("PUT", { provider, key })),
  saveGeminiKeys: (keys: string[]) => request<SettingsView>("/api/settings/keys/gemini", json("PUT", { keys })),
  addGeminiKeys: (keys: string[]) => request<SettingsView>("/api/settings/keys/gemini", json("POST", { keys })),
  deleteKey: (provider: string) => request<SettingsView>(`/api/settings/keys/${provider}`, { method: "DELETE" }),
  deleteGeminiKeys: () => request<SettingsView>("/api/settings/keys/gemini/all", { method: "DELETE" }),
  srt: (slug: string) => request<{ file: string | null; cues: Cue[] }>(`/api/projects/${slug}/srt`),
  saveSrt: (slug: string, cues: Cue[]) => request<{ saved: number }>(`/api/projects/${slug}/srt`, json("PUT", cues)),
  system: () => request<SystemInfo>("/api/system"),
  stepEngines: () => request<Record<string, string>>("/api/step-engines"),
  pipelines: () => request<{ full: Steps; preview: Steps; analyze: Steps; recap: Steps }>("/api/pipelines"),
  config: (slug: string) => request<{ defaults: Config; config: Config; effective: Config }>(`/api/projects/${slug}/config`),
  saveConfig: (slug: string, body: Record<string, string | number | boolean | null>) =>
    request<{ defaults: Config; config: Config; effective: Config }>(`/api/projects/${slug}/config`, json("PUT", body)),
  saveExtras: (slug: string, items: ExtraLine[] | null, design: Record<string, ClipDesign>) => request<Extras>(`/api/projects/${slug}/extras`, json("PUT", { items, design })),
  scenePreview: async (slug: string, clip: number, design: ClipDesign) => {
    const response = await fetch(`/api/projects/${slug}/scene-preview`, json("POST", { clip, design }));
    if (!response.ok) throw new Error((await response.json().catch(() => ({}))).detail ?? response.statusText);
    return response.blob();
  },
  saveTones: (slug: string, tones: Record<string, string>) => request<VoiceDirection>(`/api/projects/${slug}/voice`, json("PUT", { tones })),
  story: (slug: string) => request<StoryData>(`/api/projects/${slug}/story`),
  saveNarration: (slug: string, lines: string[]) =>
    request<{ saved: number; changed: number[]; archived: string | null }>(`/api/projects/${slug}/narration`, json("PUT", { lines })),
  results: (slug: string) => request<Results>(`/api/projects/${slug}/results`),
  settings: () => request<SettingsView>("/api/settings"),
  providerModels: (provider: string) =>
    request<{ models: string[]; choice: string; auto_model: string }>(`/api/settings/models/${provider}`),
  saveSettings: (body: SettingsIn) =>
    request<SettingsView>("/api/settings", json("PUT", body)),
  testLlm: (provider?: string) =>
    request<{ ok: boolean; provider?: string; model?: string; reply?: string; error?: string; fell_back_from?: string[] }>(
      `/api/settings/llm/test${provider ? `?provider=${provider}` : ""}`,
      { method: "POST" },
    ),
  storyMakerProjects: () => request<StoryMakerProject[]>("/api/story-maker/projects"),
  storyMakerProject: (id: string) => request<StoryMakerProject>(`/api/story-maker/projects/${id}`),
  storyMakerRefine: (id: string, idea: string, provider: string) => request<{ text: string; provider: string }>(`/api/story-maker/projects/${id}/refine`, json("POST", { idea, provider })),
  storyMakerCreate: (body: { title: string; idea?: string }) => request<StoryMakerProject>("/api/story-maker/projects", json("POST", body)),
  storyMakerDelete: (id: string) => request<{ deleted: boolean }>(`/api/story-maker/projects/${id}?confirmed=true`, { method: "DELETE" }),
  storyMakerUpdate: (id: string, body: Record<string, unknown>) => request<StoryMakerProject>(`/api/story-maker/projects/${id}`, json("PUT", body)),
  storyMakerGenerate: (id: string, body: { idea: string; tone: string; language: string; duration: string; style: string }) => request<{ provider: string; title: string; scenes: { id: string; title: string; text: string; note: string }[] }>(`/api/story-maker/projects/${id}/generate-script`, json("POST", body)),
  storyMakerUpload: (id: string, blob: Blob, filename: string, metadata: Record<string, unknown>) => {
    const form = new FormData(); form.append("file", blob, filename); form.append("metadata", JSON.stringify(metadata));
    return request<{ id: string; file: string }>(`/api/story-maker/projects/${id}/recordings`, { method: "POST", body: form });
  },
  storyMakerTranscribe: (id: string, recordingId?: string) => request<StoryMakerProject["transcript"]>(`/api/story-maker/projects/${id}/transcribe${recordingId ? `?recording_id=${recordingId}` : ""}`, { method: "POST" }),
  storyMakerSuggestions: (id: string) => request<StoryMakerSuggestion[]>(`/api/story-maker/projects/${id}/suggestions`, { method: "POST" }),
  storyMakerDecide: (id: string, suggestions: StoryMakerSuggestion[]) => request<{ accepted: number; rejected: number; edit_plan: Record<string, unknown> }>(`/api/story-maker/projects/${id}/suggestions`, json("PUT", suggestions)),
  storyMakerRender: (id: string, body: { captions: boolean; eye_contact: string; voice: { provider: string; preset: string; volume: number } }) => request<{ projectId: string; renderId: string; status: string; original_preserved: boolean; provider: string; output?: string; warning?: string; eye_contact?: { applied: boolean; frames_corrected: number; reason: string }; voice?: { provider: string; preset: string; volume: number } }>(`/api/story-maker/projects/${id}/render`, json("POST", body)),
  storyMakerVoiceStatus: () => request<VoiceStatus>("/api/story-maker/voice/status"),
  bloopersAnalyze: (id: string) => request<BlooperClip[]>(`/api/story-maker/projects/${id}/bloopers/analyze`, { method: "POST" }),
  bloopersSave: (id: string, clips: BlooperClip[]) => request<{ saved: number; approved: number }>(`/api/story-maker/projects/${id}/bloopers`, json("PUT", { clips })),
  bloopersExport: (id: string, vertical: boolean) => request<{ status: string; output?: string; clips: number; warning?: string }>(`/api/story-maker/projects/${id}/bloopers/export`, json("POST", { vertical })),
};

export type SystemInfo = {
  hardware: {
    os: { pretty: string; machine: string };
    cpu: { name: string; cores: number };
    ram_gb: number | null;
    gpus: { vendor: string; name: string; vram_mb: number | null; driver: string | null; cores?: number; metal?: string }[];
    cuda: string | null;
    ubuntu_recommended_driver: string | null;
    encoders: { name: string; label: string; works: boolean }[];
    best_encoder: string;
    warnings: string[];
    suggestions: string[];
    driver_help: { command: string; link: string; note: string } | null;
  };
  models: {
    models_dir: string;
    whisper_cpp: { cli: string | null; models: { path: string; mb: number }[]; vad: { path: string; mb: number } | null };
    mlx_whisper: { installed: boolean; cached: string[] };
    faster_whisper: { installed: boolean; cached: string[] };
    face: { path: string; mb: number } | null;
    edge_tts: boolean;
    mediapipe: boolean;
  };
  transcription: { choice: string; auto_pick: string | null; engines: EngineInfo[] };
};

export function fmtTime(t: number | undefined): string {
  if (t === undefined || !isFinite(t)) return "-";
  const s = Math.floor(t);
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  return `${h > 0 ? `${h}:` : ""}${String(m).padStart(h > 0 ? 2 : 1, "0")}:${String(s % 60).padStart(2, "0")}`;
}

export function fmtSrtTime(t: number): string {
  const ms = Math.max(0, Math.round(t * 1000));
  const h = Math.floor(ms / 3600000);
  const m = Math.floor((ms % 3600000) / 60000);
  const s = Math.floor((ms % 60000) / 1000);
  const r = ms % 1000;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")},${String(r).padStart(3, "0")}`;
}

export function parseSrtTime(s: string): number | null {
  const m = s.trim().match(/^(\d+):(\d{2}):(\d{2})[,.](\d{1,3})$/);
  if (!m) return null;
  return +m[1] * 3600 + +m[2] * 60 + +m[3] + +m[4].padEnd(3, "0") / 1000;
}

export const fileUrl = (slug: string, path: string, bust?: number) =>
  `/api/projects/${slug}/files/${path}${bust ? `?v=${bust}` : ""}`;

export function fmtBytes(n: number): string {
  if (n >= 1e9) return `${(n / 1e9).toFixed(1)} GB`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(0)} MB`;
  return `${Math.round(n / 1e3)} KB`;
}
