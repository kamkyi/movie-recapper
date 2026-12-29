import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, NavLink, Outlet, Route, Routes, useMatch } from "react-router-dom";
import "./index.css";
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
  const link = ({ isActive }: { isActive: boolean }) =>
    `shrink-0 rounded-md px-3 py-2 text-sm ${isActive ? "bg-zinc-800 text-white" : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"}`;
  return (
    <div className="min-h-screen">
      <header className="border-b border-zinc-800 bg-zinc-950">
        <nav aria-label="Workspace" className="mx-auto flex max-w-[100rem] items-center gap-1 overflow-x-auto px-3 py-2 sm:px-6">
          <Link to="/" className="mr-2 shrink-0 rounded-md px-3 py-2 text-sm font-semibold hover:bg-zinc-900">← Home</Link>
          <NavLink to="/projects" className={(state) => link({ isActive: state.isActive || !!project })}
            aria-current={project ? "location" : undefined}>Movie Recapper</NavLink>
          <NavLink to="/story-maker" className={link}>StoryMaker</NavLink>
          <NavLink to="/subtitles" className={link}>Subtitle Editor</NavLink>
          <NavLink to="/lip-sync" className={link}>Lip Sync Studio</NavLink>
          <NavLink to="/settings" className={link}>Settings</NavLink>
          <NavLink to="/system" className={link}>System</NavLink>
        </nav>
      </header>
      <main className="mx-auto max-w-[100rem] p-4 sm:p-6 lg:p-8"><Outlet /></main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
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
  </StrictMode>,
);
