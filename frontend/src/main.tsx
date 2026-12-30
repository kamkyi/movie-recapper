import { StrictMode, useCallback, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, NavLink, Outlet, Route, Routes, useMatch, useNavigate } from "react-router-dom";
import "./index.css";
import { api, type Project as ProjectSummary } from "./api/client";
import { useEvents } from "./api/events";
import { PreferencesProvider, usePreferences, type Locale } from "./preferences";
import Home from "./pages/Home";
import LipSync from "./pages/LipSync";
import Project from "./pages/Project";
import Projects from "./pages/Projects";
import Settings from "./pages/Settings";
import Subtitles from "./pages/Subtitles";
import System from "./pages/System";
import StoryMaker from "./pages/StoryMaker";

function WorkspaceLayout() {
  const project = useMatch("/p/:slug");
  const { t, locale, setLocale, theme, setTheme } = usePreferences();
  const link = ({ isActive }: { isActive: boolean }) =>
    `shrink-0 rounded-md px-3 py-2 text-sm ${isActive ? "bg-zinc-800 text-white" : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"}`;
  return (
    <div className="min-h-screen">
      <header className="border-b border-zinc-800 bg-zinc-950">
        <nav aria-label="Workspace" className="mx-auto flex max-w-[100rem] items-center gap-1 overflow-x-auto px-3 py-2 sm:px-6">
          <Link to="/" className="mr-2 shrink-0 rounded-md px-3 py-2 text-sm font-semibold hover:bg-zinc-900">← {t("home")}</Link>
          <NavLink to="/projects" className={(state) => link({ isActive: state.isActive || !!project })}
            aria-current={project ? "location" : undefined}>{t("movieRecapper")}</NavLink>
          <NavLink to="/story-maker" className={link}>{t("storyMaker")}</NavLink>
          <NavLink to="/subtitles" className={link}>{t("subtitles")}</NavLink>
          <NavLink to="/lip-sync" className={link}>{t("lipSync")}</NavLink>
          <NavLink to="/settings" className={link}>{t("settings")}</NavLink>
          <NavLink to="/system" className={link}>{t("system")}</NavLink>
          <div className="ml-auto flex shrink-0 items-center gap-1 border-l border-zinc-800 pl-2">
            <select className="input py-1 text-xs" aria-label={t("language")} value={locale} onChange={(e) => setLocale(e.target.value as Locale)}>
              <option value="en">EN</option><option value="my">မြန်မာ</option><option value="th">ไทย</option><option value="zh">中文</option>
            </select>
            <button className="btn-ghost px-2 py-1 text-xs" aria-label="Toggle theme" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? "☼" : "☾"}</button>
          </div>
        </nav>
      </header>
      <BackgroundJobs />
      <main className="mx-auto max-w-[100rem] p-4 sm:p-6 lg:p-8"><Outlet /></main>
    </div>
  );
}

/**
 * Jobs keep running when a page is unmounted. Keep their status visible in the
 * shell so switching tools never feels like the work was discarded.
 */
function BackgroundJobs() {
  const nav = useNavigate();
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const load = useCallback(() => {
    api.projects().then(setProjects).catch(() => { /* the page itself reports API errors */ });
  }, []);

  useEffect(() => {
    load();
    const timer = window.setInterval(load, 5000);
    return () => window.clearInterval(timer);
  }, [load]);

  useEvents((event) => {
    if (event.type === "job") load();
  });

  const active = projects.filter((p) => p.job && ["queued", "running", "paused"].includes(p.job.status));
  if (!active.length) return null;

  return (
    <div className="border-b border-indigo-900/60 bg-indigo-950/30 px-3 py-2 text-sm text-indigo-100">
      <div className="mx-auto flex max-w-[100rem] flex-wrap items-center gap-2 sm:px-3">
        <span className="font-medium">◉ Background work</span>
        <span className="text-xs text-indigo-200/70">Saved step-by-step. You can switch tools safely.</span>
        <div className="flex flex-wrap gap-2 sm:ml-auto">
          {active.map((p) => (
            <button key={p.slug} className="rounded-md border border-indigo-800 bg-indigo-950/70 px-2.5 py-1 text-xs hover:border-indigo-500"
              onClick={() => nav(`/p/${p.slug}?tab=run`)} title="Open the saved progress timeline">
              {p.name} · {p.job?.status === "paused" ? "Paused" : p.job?.status === "queued" ? "Queued" : "Working"}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PreferencesProvider>
      <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route element={<WorkspaceLayout />}>
          <Route path="/projects" element={<Projects />} />
          <Route path="/story-maker" element={<StoryMaker />} />
          <Route path="/p/:slug" element={<Project />} />
          <Route path="/subtitles" element={<Subtitles />} />
          <Route path="/lip-sync" element={<LipSync />} />
          <Route path="/system" element={<System />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={
            <div className="space-y-3">
              <h1 className="text-xl font-semibold">Page not found</h1>
              <Link to="/" className="btn-ghost inline-block">Go home</Link>
            </div>
          } />
        </Route>
      </Routes>
      </BrowserRouter>
    </PreferencesProvider>
  </StrictMode>,
);
