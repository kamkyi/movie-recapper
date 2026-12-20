import { useEffect, useState } from "react";
import { api, type EngineInfo, type KeyInfo, type LlmStatus, type SettingsView } from "../api/client";

type Test = Awaited<ReturnType<typeof api.testLlm>>;

export default function Settings() {
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [engine, setEngine] = useState("auto");
  const [engines, setEngines] = useState<EngineInfo[]>([]);
  const [test, setTest] = useState<Test | null>(null);
  const [testing, setTesting] = useState(false);
  const [keys, setKeys] = useState<Record<string, KeyInfo>>({});
  const [backend, setBackend] = useState("");

  const apply = (s: SettingsView) => {
    setLlm(s.llm);
    setEngine(s.transcribe_engine);
    setEngines(s.engines);
    setKeys(s.keys);
    setBackend(s.backend);
  };
  useEffect(() => {
    api.settings().then(apply);
  }, []);

  if (!llm) return <div className="text-sm text-zinc-500">Loading…</div>;

  const runTest = async (provider?: string) => {
    setTesting(true);
    setTest(null);
    try {
      setTest(await api.testLlm(provider));
    } finally {
      setTesting(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-6">
      <h1 className="text-xl font-semibold">Settings</h1>

      <section className="card space-y-4 text-sm">
        <div className="h2">Brain (LLM)</div>
        <p className="text-zinc-400">
          Add a key for any of Claude, OpenAI or Gemini (or run Ollama). On <b>Auto</b> the app uses the first one that is set, in the
          order <code>{llm.priority.join(" → ")}</code>, and moves to the next if a call fails.
        </p>
        <div className="space-y-2">
          {llm.providers.map((p) =>
            p.name === "ollama" ? (
              <div key={p.name} className="flex items-center justify-between rounded border border-zinc-800 px-3 py-2">
                <div>
                  <div>{p.title}</div>
                  <ModelPicker provider={p} onChange={apply} />
                  <div className="text-xs text-zinc-500">no key needed</div>
                </div>
                <span className={`text-xs ${p.configured ? "text-emerald-400" : "text-zinc-500"}`}>{p.configured ? "● running" : "not running"}</span>
              </div>
            ) : (
              <KeyRow key={p.name} provider={p} info={keys[p.name]} onChange={apply}
                onTest={() => runTest(p.name)} testing={testing} />
            ),
          )}
        </div>
        <p className="text-xs text-zinc-500">
          🔒 Saved keys go into your Mac's <b>{backend}</b>{backend === "Keychain" ? " (encrypted with your login password, under the name “recapper”)" : ""}, never into a
          file in the project. The app never shows a saved key again, only its last 4 characters, and only this computer can reach the
          settings. Keys in <code>.env</code> still work; a saved key wins over <code>.env</code>.
        </p>
        <div className="flex flex-wrap items-center gap-3">
          <select
            className="input"
            value={llm.mode}
            onChange={async (e) => apply(await api.saveSettings({ llm_provider: e.target.value }))}
          >
            <option value="auto">Auto (first available, with fallback)</option>
            {llm.providers.map((p) => (
              <option key={p.name} value={p.name}>Only {p.title}</option>
            ))}
          </select>
          <span className="text-zinc-300">
            Active:{" "}
            {llm.algorithm_only ? (
              <b className="text-amber-300">Algorithm only</b>
            ) : (
              <b className="text-emerald-300">{llm.providers.find((p) => p.name === llm.active)?.title}</b>
            )}
          </span>
          <button className="btn-ghost ml-auto" disabled={testing || llm.algorithm_only} onClick={() => runTest()}>
            {testing ? "Testing…" : "Test auto-pick"}
          </button>
        </div>
        {llm.algorithm_only && (
          <p className="text-xs text-amber-200/80">
            Algorithm only can't write a story or narration; it will make highlight cuts from dialogue, scene changes and loud moments.
          </p>
        )}
        {test && (
          <div className={`rounded p-2 text-xs ${test.ok ? "bg-emerald-950/50 text-emerald-200" : "bg-red-950/50 text-red-200"}`}>
            {test.ok ? `${test.provider} (${test.model}) replied: “${test.reply}”` : test.error}
            {test.ok && test.fell_back_from && test.fell_back_from.length > 0 && (
              <div className="mt-1 text-amber-200">Fell back after: {test.fell_back_from.join(" | ")}</div>
            )}
          </div>
        )}
      </section>

      <section className="card space-y-3 text-sm">
        <div className="h2">Transcription</div>
        <select
          className="input"
          value={engine}
          onChange={async (e) => apply(await api.saveSettings({ transcribe_engine: e.target.value }))}
        >
          <option value="auto">Auto (by hardware)</option>
          {engines.map((en) => (
            <option key={en.name} value={en.name} disabled={!en.available}>
              {en.title}{en.available ? "" : ` (${en.detail})`}
            </option>
          ))}
        </select>
      </section>

      <section className="card space-y-2 text-sm text-zinc-500">
        <div className="h2">Per project</div>
        <div>Shape, crop and face tracking, background fill, subtitle cover, resolution, quality, encoder, captions and voice are set
          per project: open a project, then its Look and Settings tabs.</div>
        <div className="h2 pt-2">Coming later</div>
        <div>RVC voice · AI removal of burned-in subtitles · Docker / AWS GPU workers</div>
      </section>
    </div>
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
  provider: ProviderStatus; info?: KeyInfo;
  onChange: (s: SettingsView) => void; onTest: () => void; testing: boolean;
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
      onTest();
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
          <ModelPicker provider={provider} onChange={onChange} />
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
          {info?.set && <button type="button" className="btn-ghost" disabled={testing} onClick={onTest}>Test</button>}
          {info?.saved && <button type="button" className="btn-ghost text-red-300" onClick={remove}>Remove</button>}
        </form>
      </div>
      {error && <div className="mt-1 text-xs text-red-400">{error}</div>}
    </div>
  );
}
