import { useEffect, useState } from "react";
import { api, type AiTask, type FaceStatus, type KeyInfo, type LlmStatus, type SettingsView } from "../api/client";
import { FIELDS, FieldInput, FieldLabel, type Value } from "../components/settingsFields";

type Test = Awaited<ReturnType<typeof api.testLlm>>;

const CATS: { id: string; title: string; blurb: string }[] = [
  { id: "story", title: "Story", blurb: "Planning the recap and writing / rewriting the narration." },
  { id: "scenes", title: "Scenes", blurb: "Finding scene cuts, describing scenes, and face tracking." },
  { id: "voice", title: "Voice", blurb: "The narrator's voice." },
  { id: "transcription", title: "Transcription", blurb: "Turning the film's dialogue into subtitles." },
  { id: "sound", title: "Sound & captions", blurb: "How the movie sound and the narration are mixed." },
  { id: "video", title: "Video", blurb: "Render quality and encoder. Shape, crop, logo and text stay in each project's Look tab." },
  { id: "keys", title: "AI keys & models", blurb: "API keys and which model each provider uses." },
];

export default function Settings() {
  const [s, setS] = useState<SettingsView | null>(null);
  const [cat, setCat] = useState("story");
  const [test, setTest] = useState<Test | null>(null);
  const [testing, setTesting] = useState(false);

  const apply = (v: SettingsView) => setS(v);
  useEffect(() => {
    api.settings().then(apply);
  }, []);

  if (!s) return <div className="text-sm text-zinc-500">Loading… (the first time this also measures face detection on CPU and GPU)</div>;
  const { llm, keys, backend } = s;

  const runTest = async (provider?: string) => {
    setTesting(true);
    setTest(null);
    try {
      setTest(await api.testLlm(provider));
    } finally {
      setTesting(false);
    }
  };
  const current = CATS.find((c) => c.id === cat)!;

  return (
    <div className="max-w-5xl">
      <h1 className="mb-4 text-xl font-semibold">Settings</h1>
      <div className="flex flex-col gap-6 md:flex-row">
        <nav className="flex shrink-0 flex-row flex-wrap gap-1 md:w-48 md:flex-col">
          {CATS.map((c) => (
            <button key={c.id} onClick={() => setCat(c.id)}
              className={`rounded px-3 py-2 text-left text-sm ${cat === c.id ? "bg-zinc-800 text-white" : "text-zinc-400 hover:bg-zinc-900"}`}>
              {c.title}
            </button>
          ))}
        </nav>

        <div className="min-w-0 flex-1 space-y-4">
          <p className="text-sm text-zinc-400">{current.blurb}</p>

          {cat === "story" && (
            <section className="card space-y-3 text-sm">
              <div className="h2">AI that writes the story</div>
              <AiPicker task={s.ai.story} llm={llm} onChange={apply}
                autoLabel="Auto: Gemini, then Claude (OpenAI or local only if neither has a key)" />
            </section>
          )}

          {cat === "scenes" && (
            <>
              <section className="card space-y-2 text-sm">
                <div className="h2">Scene cuts</div>
                <div className="text-zinc-300">Local: PySceneDetect on this computer (fast on any CPU, no GPU or internet needed).</div>
              </section>
              <section className="card space-y-3 text-sm">
                <div className="h2">AI that describes scenes (vision)</div>
                <AiPicker task={s.ai.scenes} llm={llm} onChange={apply}
                  autoLabel="Auto: local vision model on this computer, else Gemini, Claude, OpenAI" />
                <OllamaVision task={s.ai.scenes} onChange={apply} />
              </section>
              <FaceCard face={s.face} onChange={apply} />
            </>
          )}

          {cat === "voice" && (
            <section className="card space-y-1 text-sm">
              <div className="h2">Voice engine</div>
              <div className="text-zinc-300">edge-tts: Microsoft voices, online, free. Burmese voices: Thiha and Nilar. Every line has the same tone.</div>
              <div className="text-zinc-300">Gemini: reads with feeling. The AI picks the narrator and a tone for each line from the story. Your narration text is sent to Google, and it uses your Gemini key.</div>
            </section>
          )}

          {cat === "transcription" && (
            <section className="card space-y-3 text-sm">
              <div className="h2">Engine</div>
              <select className="input" value={s.transcribe_engine}
                onChange={async (e) => apply(await api.saveSettings({ transcribe_engine: e.target.value }))}>
                <option value="auto">Auto (best for this computer's hardware)</option>
                {s.engines.map((en) => (
                  <option key={en.name} value={en.name} disabled={!en.available}>
                    {en.title}{en.available ? "" : ` (${en.detail})`}
                  </option>
                ))}
              </select>
            </section>
          )}

          {cat === "keys" && (
            <section className="card space-y-4 text-sm">
              <p className="text-zinc-400">
                Keys are shared by every category. Which AI each job uses is chosen in <b>Story</b> and <b>Scenes</b>.
              </p>
              <div className="space-y-2">
                {llm.providers.map((p) =>
                  p.name === "ollama" ? (
                    <div key={p.name} className="flex items-center justify-between rounded border border-zinc-800 px-3 py-2">
                      <div>
                        <div>{p.title}</div>
                        <ModelPicker provider={p} onChange={apply} />
                        <div className="text-xs text-zinc-500">no key needed · runs on this computer's hardware</div>
                      </div>
                      <span className={`text-xs ${p.configured ? "text-emerald-400" : "text-zinc-500"}`}>{p.configured ? "● running" : "not running"}</span>
                    </div>
                  ) : (
                    <KeyRow key={p.name} provider={p} info={keys[p.name]} onChange={apply}
                      onTest={() => runTest(p.name)} testing={testing} />
                  ),
                )}
              </div>
              <div className="space-y-2">
                <div className="h2">Free stock video (B-roll)</div>
                <p className="text-xs text-zinc-500">
                  One free key is enough: <a className="underline" href="https://www.pexels.com/api/" target="_blank" rel="noreferrer">pexels.com/api</a> or{" "}
                  <a className="underline" href="https://pixabay.com/api/docs/" target="_blank" rel="noreferrer">pixabay.com/api/docs</a>. Without a key, the app draws cards instead.
                </p>
                <KeyRow provider={{ name: "pexels", title: "Pexels" }} info={keys.pexels} onChange={apply} />
                <KeyRow provider={{ name: "pixabay", title: "Pixabay" }} info={keys.pixabay} onChange={apply} />
              </div>
              <p className="text-xs text-zinc-500">
                🔒 Saved keys go into this computer's <b>{backend}</b>{backend === "Keychain" ? " (encrypted with your login password, under the name “recapper”)" : ""}, never into a
                file in the project. The app never shows a saved key again, only its last 4 characters, and only this computer can reach the
                settings. Keys in <code>.env</code> still work; a saved key wins over <code>.env</code>.
              </p>
              {test && (
                <div className={`rounded p-2 text-xs ${test.ok ? "bg-emerald-950/50 text-emerald-200" : "bg-red-950/50 text-red-200"}`}>
                  {test.ok ? `${test.provider} (${test.model}) replied: “${test.reply}”` : test.error}
                  {test.ok && test.fell_back_from && test.fell_back_from.length > 0 && (
                    <div className="mt-1 text-amber-200">Fell back after: {test.fell_back_from.join(" | ")}</div>
                  )}
                </div>
              )}
            </section>
          )}

          {s.categories[cat] && <DefaultsCard keys={s.categories[cat]} s={s} onChange={apply} />}
        </div>
      </div>
    </div>
  );
}

/** Which AI a category uses: Auto (with its order) or one provider. */
function AiPicker({ task, llm, onChange, autoLabel }: {
  task: AiTask; llm: LlmStatus; onChange: (s: SettingsView) => void; autoLabel: string;
}) {
  const [error, setError] = useState("");
  const choose = async (value: string) => {
    setError("");
    try {
      onChange(await api.saveSettings({ ai: { [task.task]: value } }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const active = task.options.find((o) => o.name === task.active);
  const provider = llm.providers.find((p) => p.name === task.active);
  return (
    <div className="space-y-2">
      <select className="input" value={task.choice} onChange={(e) => choose(e.target.value)}>
        <option value="auto">{autoLabel}</option>
        {task.options.map((o) => (
          <option key={o.name} value={o.name}>
            Only {o.title}{o.usable ? "" : o.configured ? " (no vision model)" : o.name === "ollama" ? " (not running)" : " (no key)"}
          </option>
        ))}
      </select>
      <div className="text-zinc-300">
        Using:{" "}
        {active ? (
          <b className="text-emerald-300">{active.title} · {task.active_model}</b>
        ) : (
          <b className="text-amber-300">{unavailable(task)}</b>
        )}
        {task.chain.length > 1 && <span className="text-xs text-zinc-500"> · if it fails: {task.chain.slice(1).join(" → ")}</span>}
      </div>
      {provider && provider.name !== "ollama" && task.task === "story" && (
        <div className="text-xs text-zinc-400">Model: <ModelPicker provider={provider} onChange={onChange} /></div>
      )}
      {error && <div className="text-xs text-red-400">{error}</div>}
    </div>
  );
}

/** Why nothing can do this job right now, in plain words. */
function unavailable(task: AiTask): string {
  const ollama = task.options.find((o) => o.name === "ollama");
  if (task.choice === "ollama") {
    if (!ollama?.configured) return "Ollama is not running: start the app with ./recap.sh (it starts Ollama), or pick Auto";
    if (task.task === "scenes" && !ollama.usable) return "Ollama has no vision model: run  ollama pull moondream  (or qwen2.5vl:3b)";
  }
  if (task.choice !== "auto") return `${task.options.find((o) => o.name === task.choice)?.title ?? task.choice} has no key: add one in “AI keys & models”, or pick Auto`;
  return `nothing available: add a key in “AI keys & models”${task.task === "scenes" ? " or run a vision model in Ollama" : ""}`;
}

/** The local vision model Ollama uses for scenes. */
function OllamaVision({ task, onChange }: { task: AiTask; onChange: (s: SettingsView) => void }) {
  const [models, setModels] = useState<string[] | null>(null);
  const running = task.options.find((o) => o.name === "ollama")?.configured;
  useEffect(() => {
    if (running) api.providerModels("ollama").then((r) => setModels(r.models)).catch(() => setModels([]));
  }, [running]);
  const choice = task.ollama_model_choice ?? "auto";
  const list = models ?? [];
  return (
    <div className="rounded border border-zinc-800 px-3 py-2">
      <div className="text-xs text-zinc-400">Local vision model (Ollama, uses this computer's GPU)</div>
      {running ? (
        <select className="input mt-1" value={choice}
          onChange={async (e) => onChange(await api.saveSettings({ ai_scenes_ollama_model: e.target.value }))}>
          <option value="auto">Auto ({task.ollama_model || "none installed"})</option>
          {choice !== "auto" && !list.includes(choice) && <option value={choice}>{choice}</option>}
          {list.map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
      ) : (
        <div className="mt-1 text-xs text-zinc-500">Ollama is not running, so scenes go to the cloud AI.</div>
      )}
      <div className="mt-1 text-xs text-zinc-500">
        No vision model yet? In a terminal: <code>ollama pull qwen2.5vl:3b</code> (small enough for a 4 GB GPU).
      </div>
    </div>
  );
}

function FaceCard({ face, onChange }: { face: FaceStatus; onChange: (s: SettingsView) => void }) {
  const speed = (fps: number | null) => (fps ? `${Math.round(fps)} frames/s` : "n/a");
  return (
    <section className="card space-y-2 text-sm">
      <div className="h2">Face tracking (MediaPipe)</div>
      <select className="input" value={face.choice}
        onChange={async (e) => onChange(await api.saveSettings({ face_device: e.target.value }))}>
        <option value="auto">Auto (measure CPU and GPU, use the faster)</option>
        <option value="gpu" disabled={!face.gpu_possible}>GPU{face.gpu_possible ? "" : " (not available on macOS)"}</option>
        <option value="cpu">CPU</option>
      </select>
      {face.error ? (
        <div className="text-xs text-red-400">{face.error}</div>
      ) : (
        <div className="text-xs text-zinc-400">
          Measured here: CPU {speed(face.cpu_fps)} · GPU {face.gpu_error ? `can't start (${face.gpu_error})` : speed(face.gpu_fps)}
          {face.auto && <> · Auto uses <b className="text-zinc-200">{face.auto.toUpperCase()}</b></>}
          {!face.model && <> · the face model downloads on first use (1 MB)</>}
        </div>
      )}
    </section>
  );
}

/** App-wide defaults for one category; every project starts from these. */
function DefaultsCard({ keys, s, onChange }: { keys: string[]; s: SettingsView; onChange: (v: SettingsView) => void }) {
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const [msg, setMsg] = useState("");
  const fields = keys.map((k) => FIELDS[k]).filter(Boolean);
  if (!fields.length) return null;
  const value = (k: string) => (k in draft ? draft[k] : s.defaults[k]) as Value;
  const save = async (changes: Record<string, Value | null>) => {
    try {
      onChange(await api.saveSettings({ defaults: changes }));
      setDraft({});
      setMsg("Saved. Projects use these unless they set their own value.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    }
  };
  return (
    <section className="card space-y-3 text-sm">
      <div className="h2">Defaults for every project</div>
      <div className="grid gap-x-6 gap-y-3 md:grid-cols-2">
        {fields.map((f) => (
          <FieldLabel key={f.key} field={f}
            note={f.key in s.custom && (
              <button type="button" className="ml-2 text-zinc-500 underline" title={`Built-in: ${String(s.builtin[f.key])}`}
                onClick={() => save({ [f.key]: null })}>reset</button>
            )}>
            <FieldInput field={f} value={value(f.key)} onChange={(v) => setDraft((d) => ({ ...d, [f.key]: v }))} />
          </FieldLabel>
        ))}
      </div>
      <div className="flex items-center gap-3">
        <button className="btn" disabled={!Object.keys(draft).length} onClick={() => save(draft)}>Save defaults</button>
        {msg && <span className="text-xs text-zinc-400">{msg}</span>}
      </div>
    </section>
  );
}

type ProviderStatus = LlmStatus["providers"][number];

/** Model choice for one provider: Auto, or one of the models the provider lists. */
function ModelPicker({ provider, onChange }: { provider: ProviderStatus; onChange: (s: SettingsView) => void }) {
  const [models, setModels] = useState<string[] | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const load = () => {
    if (models !== null || loading || !provider.configured) return;
    setLoading(true);
    api.providerModels(provider.name)
      .then((r) => setModels(r.models))
      .catch(() => setModels([]))
      .finally(() => setLoading(false));
  };
  const choose = async (model: string) => {
    setError("");
    try {
      onChange(await api.saveSettings({ llm_models: { [provider.name]: model } }));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const choice = provider.model_choice;
  const list = models ?? [];
  return (
    <div>
      <select
        className="mt-1 max-w-[16rem] rounded border border-zinc-800 bg-zinc-900 px-1 py-0.5 text-xs text-zinc-300"
        value={choice}
        disabled={!provider.configured}
        onFocus={load}
        onMouseDown={load}
        onChange={(e) => choose(e.target.value)}
        title="Which model this provider uses"
      >
        <option value="auto">Auto ({provider.auto_model})</option>
        {choice !== "auto" && !list.includes(choice) && <option value={choice}>{choice}</option>}
        {list.map((m) => (
          <option key={m} value={m}>{m}</option>
        ))}
        {loading && <option disabled>Loading models…</option>}
        {models !== null && list.length === 0 && <option disabled>Couldn't list models</option>}
      </select>
      {error && <div className="text-xs text-red-400">{error}</div>}
    </div>
  );
}

function KeyRow({ provider, info, onChange, onTest, testing }: {
  provider: ProviderStatus | { name: string; title: string }; info?: KeyInfo;
  onChange: (s: SettingsView) => void; onTest?: () => void; testing?: boolean;
}) {
  const { name, title } = provider;
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    setBusy(true);
    setError("");
    try {
      onChange(await api.saveKey(name, value));
      setValue("");
      onTest?.();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!window.confirm(`Remove the saved ${title} key from this computer?`)) return;
    onChange(await api.deleteKey(name));
  };
  return (
    <div className="rounded border border-zinc-800 px-3 py-2">
      <div className="flex flex-wrap items-center gap-3">
        <div className="w-56">
          <div>{title}</div>
          {"configured" in provider && <ModelPicker provider={provider} onChange={onChange} />}
        </div>
        <span className={`text-xs ${info?.set ? "text-emerald-400" : "text-zinc-500"}`}>
          {info?.set ? `● set (${info.hint}) · ${info.source}` : "no key"}
        </span>
        <form className="ml-auto flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); save(); }}>
          <input
            className="input w-56"
            type="password"
            autoComplete="off"
            spellCheck={false}
            placeholder={info?.set ? "Paste a new key to replace" : "Paste API key"}
            value={value}
            onChange={(e) => setValue(e.target.value)}
          />
          <button className="btn" disabled={busy || value.trim().length < 10}>{busy ? "Saving…" : "Save"}</button>
          {info?.set && onTest && <button type="button" className="btn-ghost" disabled={testing} onClick={onTest}>Test</button>}
          {info?.saved && <button type="button" className="btn-ghost text-red-300" onClick={remove}>Remove</button>}
        </form>
      </div>
      {error && <div className="mt-1 text-xs text-red-400">{error}</div>}
    </div>
  );
}
