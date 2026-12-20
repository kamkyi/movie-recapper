import { useEffect, useRef, useState } from "react";
import { api, fileUrl, fmtTime, type Config, type Project } from "../api/client";

const RATIOS: [string, string][] = [["9:16", "9:16"], ["1:1", "1:1"], ["4:5", "4:5"], ["16:9", "16:9"]];
const BACKGROUNDS: [string, string][] = [
  ["blur", "Blur"], ["darkblur", "Dark blur"], ["fog", "Fog / frosted"], ["zoom", "Zoom"],
  ["mirror", "Mirror"], ["black", "Black"], ["color", "Color"],
];
const LOGO_POS: [string, string][] = [
  ["top-right", "Top right"], ["top-left", "Top left"], ["bottom-right", "Bottom right"],
  ["bottom-left", "Bottom left"], ["top", "Top centre"], ["bottom", "Bottom centre"],
];
/** CSS clip-paths that match the shapes the renderer cuts (for the little previews). */
const SHAPES: [string, string, string][] = [
  ["original", "Original", "none"],
  ["circle", "Circle", "circle(50%)"],
  ["rounded", "Rounded", "inset(0 round 20%)"],
  ["star", "Star", "polygon(50% 0%,61% 35%,98% 35%,68% 57%,79% 91%,50% 70%,21% 91%,32% 57%,2% 35%,39% 35%)"],
  ["hexagon", "Hexagon", "polygon(50% 0%,93% 25%,93% 75%,50% 100%,7% 75%,7% 25%)"],
  ["heart", "Heart", "path('M20 36 C8 27 0 20 0 11 C0 4 5 0 11 0 C15 0 18 2 20 6 C22 2 25 0 29 0 C35 0 40 4 40 11 C40 20 32 27 20 36 Z')"],
];
const TEXT_POS: [string, string][] = [
  ["bottom", "Bottom"], ["top", "Top"], ["top-right", "Top right"], ["top-left", "Top left"],
  ["bottom-right", "Bottom right"], ["bottom-left", "Bottom left"], ["center", "Centre"],
];
const LOOK_KEYS = [
  "ratio", "fill", "tracking", "subtitle_cover", "band_top", "band_bottom", "blur_top", "blur_bottom",
  "fill_color", "fill_strength", "logo", "logo_pos", "logo_size", "logo_opacity", "logo_shape", "logo_border",
  "logo_border_color", "watermark_text",
  "watermark_pos", "watermark_size", "watermark_opacity", "watermark_color", "watermark_drift",
];

function Chips({ value, options, onChange }: { value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <div className="flex flex-wrap gap-1">
      {options.map(([v, l]) => (
        <button
          key={v}
          onClick={() => onChange(v)}
          className={`rounded-md border px-2.5 py-1 text-xs ${value === v ? "border-indigo-500 bg-indigo-600/30 text-white" : "border-zinc-700 text-zinc-300 hover:bg-zinc-800"}`}
        >
          {l}
        </button>
      ))}
    </div>
  );
}

function Slider({ label, value, min, max, step, onChange, fmt }: {
  label: string; value: number; min: number; max: number; step: number; onChange: (v: number) => void; fmt?: (v: number) => string;
}) {
  return (
    <label className="flex items-center gap-2 text-xs text-zinc-400">
      <span className="w-24 shrink-0">{label}</span>
      <input type="range" min={min} max={max} step={step} value={value} onChange={(e) => onChange(Number(e.target.value))} className="flex-1" />
      <span className="w-10 text-right text-zinc-300">{fmt ? fmt(value) : value}</span>
    </label>
  );
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

export default function LookPanel({ p, onSaved }: { p: Project; onSaved?: () => void }) {
  const slug = p.slug;
  const duration = p.meta.duration ?? 60;
  const [saved, setSaved] = useState<Config | null>(null);
  const [draft, setDraft] = useState<Config>({});
  const [t, setT] = useState(Math.round(duration * 0.3));
  const [img, setImg] = useState<string | null>(null);
  const [rendering, setRendering] = useState(false);
  const [clip, setClip] = useState<string | null>(null);
  const [clipBusy, setClipBusy] = useState(false);
  const [error, setError] = useState("");
  const [msg, setMsg] = useState("");
  const [logoBust, setLogoBust] = useState(Date.now());
  const [hasLogo, setHasLogo] = useState(false);
  const [animated, setAnimated] = useState(false);
  const [asDefault, setAsDefault] = useState(false);
  const abort = useRef<AbortController | null>(null);

  useEffect(() => {
    api.config(slug).then((c) => setSaved(c.effective));
    api.logoInfo(slug).then((i) => {
      setHasLogo(i.has_logo);
      setAnimated(i.animated);
    });
  }, [slug]);

  const o: Config = { ...(saved ?? {}), ...draft };
  const v = (k: string) => o[k];
  const set = (k: string, val: string | number | boolean) => setDraft((d) => ({ ...d, [k]: val }));
  const lookOptions = Object.fromEntries(LOOK_KEYS.filter((k) => k in o).map((k) => [k, o[k]]));
  const key = JSON.stringify(lookOptions) + t + logoBust;

  // Live preview: re-render one frame 300 ms after the last change.
  useEffect(() => {
    if (!saved) return;
    const timer = setTimeout(async () => {
      abort.current?.abort();
      const ctl = new AbortController();
      abort.current = ctl;
      setRendering(true);
      setError("");
      try {
        const url = await api.lookPreview(slug, t, lookOptions, ctl.signal);
        setImg((old) => {
          if (old) URL.revokeObjectURL(old);
          return url;
        });
      } catch (e) {
        if (!(e instanceof DOMException && e.name === "AbortError")) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (abort.current === ctl) setRendering(false);
      }
    }, 300);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, saved]);

  if (!saved) return <div className="text-sm text-zinc-500">Loading…</div>;

  const fit = v("fill") !== "crop";
  const dirty = Object.keys(draft).length > 0;
  const save = async () => {
    const c = await api.saveConfig(slug, draft);
    setSaved(c.effective);
    setDraft({});
    setMsg("Saved. The next Recap now uses this look.");
    onSaved?.();
  };
  const renderClip = async () => {
    setClipBusy(true);
    setError("");
    try {
      const r = await api.lookClip(slug, t, lookOptions);
      setClip(fileUrl(slug, r.clip, Date.now()));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setClipBusy(false);
    }
  };
  const upload = async (f: File | null) => {
    if (!f) return;
    try {
      const info = await api.uploadLogo(slug, f, asDefault);
      setHasLogo(info.has_logo);
      setAnimated(info.animated);
      set("logo", true);
      setLogoBust(Date.now());
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  };
  const band = v("subtitle_cover") === "crop_band" ? ["band_top", "band_bottom"] : ["blur_top", "blur_bottom"];

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
      <div className="space-y-5 text-sm">
        <section>
          <div className="h2">Shape</div>
          <Chips value={String(v("ratio"))} options={RATIOS} onChange={(x) => set("ratio", x)} />
        </section>

        <section>
          <div className="h2">Framing</div>
          <Chips
            value={fit ? "fit" : `crop-${v("tracking")}`}
            options={[["crop-face", "Fill: crop, follow faces"], ["crop-center", "Fill: crop, centre"], ["fit", "Fit the whole picture"]]}
            onChange={(x) => {
              if (x === "fit") set("fill", saved.fill !== "crop" ? String(saved.fill) : "blur");
              else setDraft((d) => ({ ...d, fill: "crop", tracking: x === "crop-face" ? "face" : "center" }));
            }}
          />
        </section>

        {fit && (
          <section className="space-y-2">
            <div className="h2">Background</div>
            <Chips value={String(v("fill"))} options={BACKGROUNDS} onChange={(x) => set("fill", x)} />
            {["blur", "darkblur", "fog", "zoom"].includes(String(v("fill"))) && (
              <Slider label={v("fill") === "zoom" ? "Darken" : v("fill") === "fog" ? "Fog density" : "Blur"} value={Number(v("fill_strength"))}
                min={0} max={1} step={0.05} onChange={(x) => set("fill_strength", x)} fmt={pct} />
            )}
            {v("fill") === "color" && (
              <label className="flex items-center gap-2 text-xs text-zinc-400">
                Colour <input type="color" value={String(v("fill_color"))} onChange={(e) => set("fill_color", e.target.value)} />
              </label>
            )}
          </section>
        )}

        <section className="space-y-2">
          <div className="h2">Burned-in subtitles in the movie</div>
          <Chips
            value={String(v("subtitle_cover"))}
            options={[["off", "Leave them"], ["blur_band", "Blur a band"], ["crop_band", "Keep only a band (mirror the rest)"]]}
            onChange={(x) => set("subtitle_cover", x)}
          />
          {v("subtitle_cover") !== "off" && (
            <div className="flex gap-3">
              <div className="relative w-56 shrink-0 overflow-hidden rounded">
                <img src={`/api/projects/${slug}/look/source-frame?t=${t}`} alt="" className="w-full" />
                <div className="absolute inset-x-0 border-y-2 border-indigo-400 bg-indigo-400/20"
                  style={{ top: pct(Number(v(band[0]))), height: pct(Math.max(0, Number(v(band[1])) - Number(v(band[0])))) }} />
              </div>
              <div className="flex-1 space-y-2">
                <p className="text-xs text-zinc-500">
                  {v("subtitle_cover") === "crop_band" ? "The blue band is kept; the rest is cut off (hides subtitles at the bottom and logos at the top)." : "The blue band is blurred: put it over the subtitles."}
                </p>
                <Slider label="Band top" value={Number(v(band[0]))} min={0} max={1} step={0.005} onChange={(x) => set(band[0], Math.min(x, Number(v(band[1])) - 0.05))} fmt={pct} />
                <Slider label="Band bottom" value={Number(v(band[1]))} min={0} max={1} step={0.005} onChange={(x) => set(band[1], Math.max(x, Number(v(band[0])) + 0.05))} fmt={pct} />
              </div>
            </div>
          )}
        </section>

        <section className="space-y-2">
          <div className="h2">Logo</div>
          <div className="flex flex-wrap items-center gap-3">
            {hasLogo && <img src={`/api/projects/${slug}/logo?v=${logoBust}`} alt="logo" className="h-10 rounded bg-[repeating-conic-gradient(#333_0_25%,#222_0_50%)] bg-[length:12px_12px] p-1" />}
            <label className="btn-ghost cursor-pointer">
              {hasLogo ? "Replace logo" : "Upload logo (PNG, JPG or animated GIF)"}
              <input type="file" accept="image/png,image/jpeg,image/webp,image/gif" className="hidden" onChange={(e) => upload(e.target.files?.[0] ?? null)} />
            </label>
            <label className="flex items-center gap-1.5 text-xs text-zinc-400">
              <input type="checkbox" checked={asDefault} onChange={(e) => setAsDefault(e.target.checked)} /> also use for new projects
            </label>
            {hasLogo && (
              <label className="flex items-center gap-1.5 text-xs text-zinc-300">
                <input type="checkbox" checked={Boolean(v("logo"))} onChange={(e) => set("logo", e.target.checked)} /> show logo
              </label>
            )}
            {hasLogo && animated && <span className="rounded bg-indigo-900/60 px-1.5 py-0.5 text-[11px] text-indigo-200">animated GIF · loops in the video</span>}
          </div>
          {hasLogo && Boolean(v("logo")) && (
            <>
              <div className="flex flex-wrap gap-1.5">
                {SHAPES.map(([key, label, clip]) => (
                  <button
                    key={key}
                    onClick={() => set("logo_shape", key)}
                    title={label}
                    className={`flex flex-col items-center gap-1 rounded-md border px-2 py-1.5 text-[11px] ${v("logo_shape") === key ? "border-indigo-500 bg-indigo-600/30 text-white" : "border-zinc-700 text-zinc-400 hover:bg-zinc-800"}`}
                  >
                    <img
                      src={`/api/projects/${slug}/logo?v=${logoBust}`}
                      alt=""
                      className="h-10 w-10 object-cover"
                      style={key === "original" ? { objectFit: "contain" } : { clipPath: clip }}
                    />
                    {label}
                  </button>
                ))}
              </div>
              {v("logo_shape") !== "original" && (
                <div className="flex items-center gap-3">
                  <div className="flex-1">
                    <Slider label="Border" value={Number(v("logo_border"))} min={0} max={0.15} step={0.005} onChange={(x) => set("logo_border", x)}
                      fmt={(x) => (x === 0 ? "none" : pct(x))} />
                  </div>
                  {Number(v("logo_border")) > 0 && (
                    <input type="color" title="Border colour" value={String(v("logo_border_color"))} onChange={(e) => set("logo_border_color", e.target.value)} />
                  )}
                </div>
              )}
              <Chips value={String(v("logo_pos"))} options={LOGO_POS} onChange={(x) => set("logo_pos", x)} />
              <Slider label="Size" value={Number(v("logo_size"))} min={0.05} max={0.5} step={0.01} onChange={(x) => set("logo_size", x)} fmt={pct} />
              <Slider label="Opacity" value={Number(v("logo_opacity"))} min={0.1} max={1} step={0.05} onChange={(x) => set("logo_opacity", x)} fmt={pct} />
            </>
          )}
        </section>

        <section className="space-y-2">
          <div className="h2">Copyright text</div>
          <input className="input w-full" placeholder="e.g. © MyChannel · do not reupload (Burmese works too)"
            value={String(v("watermark_text") ?? "")} onChange={(e) => set("watermark_text", e.target.value)} />
          {String(v("watermark_text") ?? "").trim() && (
            <>
              <Chips value={String(v("watermark_pos"))} options={TEXT_POS} onChange={(x) => set("watermark_pos", x)} />
              <Slider label="Size" value={Number(v("watermark_size"))} min={0.012} max={0.06} step={0.002} onChange={(x) => set("watermark_size", x)} fmt={(x) => `${Math.round(x * 1000) / 10}%`} />
              <Slider label="Opacity" value={Number(v("watermark_opacity"))} min={0.1} max={1} step={0.05} onChange={(x) => set("watermark_opacity", x)} fmt={pct} />
              <div className="flex items-center gap-4 text-xs text-zinc-400">
                <label className="flex items-center gap-2">Colour <input type="color" value={String(v("watermark_color"))} onChange={(e) => set("watermark_color", e.target.value)} /></label>
                <label className="flex items-center gap-2">
                  <input type="checkbox" checked={Boolean(v("watermark_drift"))} onChange={(e) => set("watermark_drift", e.target.checked)} />
                  Drift slowly around the frame (harder to crop out)
                </label>
              </div>
            </>
          )}
        </section>

        <div className="flex items-center gap-3 border-t border-zinc-800 pt-4">
          <button className="btn" disabled={!dirty} onClick={save}>Save look</button>
          <button className="btn-ghost" disabled={!dirty} onClick={() => setDraft({})}>Undo changes</button>
          {dirty && <span className="text-xs text-amber-300">Unsaved changes</span>}
          {msg && !dirty && <span className="text-xs text-zinc-400">{msg}</span>}
        </div>
      </div>

      <aside className="space-y-2 lg:sticky lg:top-4 lg:self-start">
        <div className="h2 flex items-center justify-between">
          Preview {rendering && <span className="text-[11px] normal-case text-indigo-300">rendering…</span>}
        </div>
        <div className="flex min-h-64 items-center justify-center overflow-hidden rounded bg-black">
          {img ? <img src={img} alt="preview" className={`max-h-[34rem] ${rendering ? "opacity-70" : ""}`} /> : <span className="text-xs text-zinc-500">…</span>}
        </div>
        <Slider label={`At ${fmtTime(t)}`} value={t} min={0} max={Math.max(1, Math.floor(duration - 1))} step={1} onChange={setT} />
        <div className="flex items-center gap-2">
          <button className="btn-ghost" disabled={clipBusy} onClick={renderClip}>{clipBusy ? "Rendering 5 s…" : "▶ 5 s clip"}</button>
          <span className="text-[11px] text-zinc-500">for face tracking and drifting text</span>
        </div>
        {clip && <video key={clip} src={clip} controls autoPlay className="max-h-96 rounded bg-black" />}
        {error && <div className="text-xs text-red-400">{error}</div>}
        <p className="text-[11px] text-zinc-500">The preview uses the same code as the final render, at low resolution.</p>
      </aside>
    </div>
  );
}
