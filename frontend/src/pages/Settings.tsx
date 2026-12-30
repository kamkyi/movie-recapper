import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type AiTask, type FaceStatus, type KeyInfo, type LlmStatus, type SettingsView } from "../api/client";
import { FIELDS, FieldInput, FieldLabel, type Value } from "../components/settingsFields";

type Test = Awaited<ReturnType<typeof api.testLlm>>;

const SECTIONS = [
  { id: "story", title: "Story & narration", blurb: "Choose the writing model and set the narration language, length and format." },
  { id: "voice", title: "Voice", blurb: "Choose the engine that reads the narration and adjust how it sounds." },
  { id: "transcription", title: "Transcription", blurb: "Choose how the film’s dialogue is turned into subtitles." },
  { id: "scenes", title: "Scenes & tracking", blurb: "Set how scene cuts, visual descriptions and face tracking are handled." },
  { id: "sound", title: "Sound & captions", blurb: "Set the default audio mix and caption style." },
  { id: "video", title: "Video", blurb: "Set default render quality and effects. Each project’s Look tab holds its crop and branding controls." },
  { id: "keys", title: "AI keys & models", blurb: "Manage provider keys, model choices and stock video connections." },
];
const ADVANCED = new Set([
  "chars_per_second", "use_film_knowledge", "extra_share", "rate", "pitch", "fx", "scene_threshold",
  "bg_volume", "duck_volume", "align_narration", "tail", "caption_font", "caption_color", "caption_outline_color",
  "caption_stroke", "caption_shadow", "encoder", "gap_fill", "film_look_on",
]);
const EXTRA_SEARCH: Record<string, string> = {
  story: "AI writing model Gemini Claude OpenAI Ollama algorithm",
  voice: "edge-tts Microsoft Gemini narrator",
  transcription: "Whisper transcription engine",
  scenes: "Ollama vision MediaPipe face GPU CPU",
  keys: "Gemini Claude OpenAI Ollama D-ID Lip Sync Pexels Pixabay B-roll API key",
};

export default function Settings() {
  const [s, setS] = useState<SettingsView | null>(null);
  const [params, setParams] = useSearchParams();
  const current = SECTIONS.find((section) => section.id === params.get("section")) ?? SECTIONS[0];
  const cat = current.id;
  const [search, setSearch] = useState("");
  const [draft, setDraft] = useState<Record<string, Value>>({});
  const [test, setTest] = useState<Test | null>(null);
  const [testing, setTesting] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [attempt, setAttempt] = useState(0);

  const apply = (v: SettingsView) => setS(v);
  useEffect(() => {
    let active = true;
    api.settings().then((v) => { if (active) apply(v); })
      .catch((e: Error) => { if (active) setLoadError(e.message); });
    return () => { active = false; };
  }, [attempt]);

  if (!s) return (
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">Settings</h1>
      {loadError ? <><p role="alert" className="text-sm text-red-300">{loadError}</p>
        <button className="btn-ghost" onClick={() => { setLoadError(""); setAttempt((n) => n + 1); }}>Try again</button></>
        : <p role="status" className="text-sm text-zinc-400">Loading settings…</p>}
    </div>
  );
  const { llm, keys, backend } = s;

  const runTest = async (provider?: string) => {
    setTesting(true);
    setTest(null);
    try {
      setTest(await api.testLlm(provider));
    } catch (e) {
      setTest({ ok: false, error: (e as Error).message });
    } finally {
      setTesting(false);
    }
  };
  const query = search.trim().toLowerCase();
  const results = query ? SECTIONS.flatMap((section) => {
    const fields = (s.categories[section.id] ?? []).filter((key) => {
      const field = FIELDS[key];
      return field && `${field.label} ${field.help ?? ""}`.toLowerCase().includes(query);
    });
    const haystack = `${section.title} ${section.blurb} ${EXTRA_SEARCH[section.id] ?? ""}`.toLowerCase();
    return fields.length || haystack.includes(query) ? [{ section, fields }] : [];
  }) : [];

  return (
    <div className="mx-auto max-w-6xl">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold">Settings</h1>
        <div className="flex min-w-0 gap-2">
          <input className="input w-56 min-w-0" type="search" aria-label="Search settings" placeholder="Search settings"
            value={search} onChange={(e) => setSearch(e.target.value)} />
          {search && <button className="btn-ghost" onClick={() => setSearch("")}>Clear</button>}
        </div>
      </header>
      {query ? (
        <section aria-label="Search results" className="space-y-2">
          {results.length ? results.map(({ section, fields }) => (
            <button key={section.id} className="card block w-full text-left hover:border-zinc-600" onClick={() => {
              setSearch("");
              setParams({ section: section.id, ...(fields.some((key) => ADVANCED.has(key)) ? { advanced: "1" } : {}) });
            }}>
              <span className="block font-medium">{section.title}</span>
              <span className="text-sm text-zinc-400">{fields.map((key) => FIELDS[key].label).join(" · ") || section.blurb}</span>
            </button>
          )) : <p role="status" className="text-sm text-zinc-400">No settings match “{search}”.</p>}
        </section>
      ) : (
      <div className="grid gap-8 md:grid-cols-[13rem_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="flex flex-wrap content-start gap-1 self-start rounded-xl border border-zinc-800 bg-zinc-900/60 p-1.5 md:flex-col">
          {SECTIONS.map((section) => (
            <Link key={section.id} to={`?section=${section.id}`} aria-current={cat === section.id ? "page" : undefined}
              className={`block rounded-lg px-3 py-2 text-sm ${cat === section.id ? "bg-indigo-500/15 font-medium text-indigo-100" : "text-zinc-400 hover:bg-zinc-800"}`}>
              {section.title}
              {(s.categories[section.id] ?? []).some((key) => key in draft) && <span className="ml-2 text-xs text-amber-300">Unsaved</span>}
            </Link>
          ))}
        </nav>

        <div className="min-w-0 flex-1 space-y-4">
          <div>
            <h2 className="text-xl font-semibold">{current.title}</h2>
            <p className="mt-1 text-sm text-zinc-400">{current.blurb}</p>
          </div>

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
              <div className="h2">Voice services</div>
              <p className="text-zinc-300">Microsoft edge-tts provides Burmese, English, Mandarin Chinese, and Thai voices. It follows the narration language unless you choose a matching voice. Gemini uses your Google API key and can vary the tone for each line.</p>
            </section>
          )}

          {cat === "transcription" && (
            <section className="card space-y-3 text-sm">
              <div className="h2">Engine</div>
              <select className="input" aria-label="Transcription engine" value={s.transcribe_engine}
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
              <p className="text-zinc-400">Choose which providers to use in <Link to="?section=story" className="underline">Story &amp; narration</Link>
                {" and "}<Link to="?section=scenes" className="underline">Scenes &amp; tracking</Link>.</p>
              <div className="space-y-2">
                <div className="h2">Lip Sync Studio</div>
                <KeyRow provider={{ name: "did", title: "D-ID (cloud)" }} info={keys.did} onChange={apply} />
              </div>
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
                  ) : p.name === "gemini" ? (
                    <GeminiKeys key={p.name} info={keys.gemini} onChange={apply} onTest={() => runTest("gemini")} testing={testing} />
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

          {s.categories[cat] && <DefaultsCard key={`${cat}-${params.get("advanced") ?? ""}`} keys={s.categories[cat]}
            s={s} onChange={apply} draft={draft} setDraft={setDraft} showAdvanced={params.get("advanced") === "1"} />}
        </div>
      </div>
      )}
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
      <select className="input w-full sm:w-auto" aria-label={task.task === "story" ? "Story provider" : "Scene vision provider"}
        value={task.choice} onChange={(e) => choose(e.target.value)}>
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
      {provider && task.task === "story" && (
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
        <select className="input mt-1" aria-label="Ollama vision model" value={choice}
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
      <select className="input" aria-label="Face tracking device" value={face.choice}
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
function DefaultsCard({ keys, s, onChange, draft, setDraft, showAdvanced }: {
  keys: string[]; s: SettingsView; onChange: (v: SettingsView) => void;
  draft: Record<string, Value>; setDraft: React.Dispatch<React.SetStateAction<Record<string, Value>>>;
  showAdvanced: boolean;
}) {
  const [msg, setMsg] = useState("");
  const [saving, setSaving] = useState(false);
  const fields = keys.map((k) => FIELDS[k]).filter(Boolean);
  if (!fields.length) return null;
  const value = (k: string) => (k in draft ? draft[k] : s.defaults[k]) as Value;
  const changes = Object.fromEntries(keys.filter((k) => k in draft).map((k) => [k, draft[k]]));
  const clear = (keys: string[]) => setDraft((previous) => Object.fromEntries(
    Object.entries(previous).filter(([key]) => !keys.includes(key)),
  ));
  const save = async (changes: Record<string, Value | null>) => {
    setSaving(true);
    setMsg("");
    try {
      onChange(await api.saveSettings({ defaults: changes }));
      clear(Object.keys(changes));
      setMsg("Saved. Projects use these unless they set their own value.");
    } catch (e) {
      setMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };
  const renderField = (field: (typeof fields)[number]) => (
    <div key={field.key} className="min-w-0 space-y-1">
      <FieldLabel field={field}>
        <FieldInput field={field} value={value(field.key)} onChange={(v) => {
          setMsg("");
          setDraft((d) => ({ ...d, [field.key]: v }));
        }} />
      </FieldLabel>
      {field.key in s.custom && (
        <button type="button" className="text-xs text-zinc-400 underline" aria-label={`Reset ${field.label}`}
          title={`Built-in: ${String(s.builtin[field.key])}`} onClick={() => save({ [field.key]: null })}>Reset</button>
      )}
    </div>
  );
  const advanced = fields.filter((field) => ADVANCED.has(field.key));
  const grid = "grid gap-x-6 gap-y-4 sm:grid-cols-2";
  return (
    <form className="card text-sm" onSubmit={(e) => { e.preventDefault(); if (Object.keys(changes).length) void save(changes); }}>
      <fieldset disabled={saving} className="min-w-0 space-y-4">
        <legend className="h2">Defaults for every project</legend>
        <div className={grid}>{fields.filter((field) => !ADVANCED.has(field.key)).map(renderField)}</div>
        {advanced.length > 0 && (
          <details open={showAdvanced || undefined} className="rounded-md border border-zinc-800 px-3 py-2">
            <summary className="cursor-pointer text-sm font-medium text-zinc-300">Advanced options</summary>
            <div className={`${grid} py-3`}>{advanced.map(renderField)}</div>
          </details>
        )}
        <div className="flex flex-wrap items-center gap-3">
          <button className="btn" disabled={!Object.keys(changes).length}>{saving ? "Saving…" : "Save defaults"}</button>
          {Object.keys(changes).length > 0 && <button type="button" className="btn-ghost"
            onClick={() => { clear(keys); setMsg(""); }}>Discard changes</button>}
          {msg && <span role="status" className="text-xs text-zinc-400">{msg}</span>}
        </div>
      </fieldset>
    </form>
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
        aria-label={`${provider.title} model`}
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

function GeminiKeys({ info, onChange, onTest, testing }: {
  info?: KeyInfo; onChange: (s: SettingsView) => void; onTest: () => void; testing: boolean;
}) {
  const [values, setValues] = useState([""]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const count = info?.count ?? (info?.set ? 1 : 0);
  const add = async () => {
    const keys = values.map((value) => value.trim()).filter(Boolean);
    if (!keys.length) return;
    setBusy(true); setError("");
    try {
      onChange(await api.addGeminiKeys(keys));
      setValues([""]);
      onTest();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  };
  return (
    <div className="rounded border border-indigo-900/60 bg-indigo-950/20 p-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div><div className="font-medium">Gemini (Google) · key rotation</div><div className="text-xs text-zinc-400">{count ? `${count} key${count === 1 ? "" : "s"} saved` : "No keys saved yet"}. Keys are encrypted and never shown again.</div></div>
        <span className="text-xs text-emerald-300">{count ? "● ready" : "not configured"}</span>
      </div>
      {info?.hints?.length ? <div className="mt-2 flex flex-wrap gap-1.5">{info.hints.map((hint, index) => <span key={`${hint}-${index}`} className="rounded bg-zinc-900 px-2 py-1 font-mono text-[11px] text-zinc-400">API {index + 1} {hint}</span>)}</div> : null}
      <div className="mt-3 space-y-2">
        {values.map((value, index) => <input key={index} className="input w-full" type="password" autoComplete="off" placeholder={`Paste Gemini API key ${count + index + 1}`} value={value} onChange={(e) => setValues((old) => old.map((v, i) => i === index ? e.target.value : v))} />)}
      </div>
      <div className="mt-2 flex flex-wrap gap-2">
        <button type="button" className="btn-ghost" onClick={() => setValues((old) => [...old, ""])}>＋ Add another key</button>
        <button type="button" className="btn" disabled={busy || !values.some(Boolean)} onClick={add}>{busy ? "Saving…" : "Save keys"}</button>
        {count > 0 && <button type="button" className="btn-ghost text-red-300" onClick={async () => onChange(await api.deleteGeminiKeys())}>Remove all</button>}
        <button type="button" className="btn-ghost" disabled={testing || !count} onClick={onTest}>{testing ? "Testing…" : "Test rotation"}</button>
      </div>
      <p className="mt-2 text-xs text-zinc-500">When Gemini returns quota or key errors, the next key is tried automatically. Work then falls back to another configured provider if all Gemini keys are unavailable.</p>
      {error && <div role="alert" className="mt-2 text-xs text-red-300">{error}</div>}
    </div>
  );
}
