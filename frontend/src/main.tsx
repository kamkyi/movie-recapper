import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, NavLink, Route, Routes } from "react-router-dom";
import "./index.css";
import Project from "./pages/Project";
import Projects from "./pages/Projects";
import Settings from "./pages/Settings";
import System from "./pages/System";

function Nav() {
  const link = ({ isActive }: { isActive: boolean }) =>
    `block rounded-md px-3 py-2 text-sm ${isActive ? "bg-zinc-800 text-white" : "text-zinc-400 hover:bg-zinc-900 hover:text-zinc-200"}`;
  return (
    <nav className="w-52 shrink-0 border-r border-zinc-800 p-4">
      <div className="mb-6 px-3">
        <div className="text-lg font-semibold">Movie Recapper</div>
        <div className="text-xs text-zinc-500">local dashboard</div>
      </div>
      <div className="space-y-1">
        <NavLink to="/" end className={link}>Projects</NavLink>
        <NavLink to="/system" className={link}>System</NavLink>
        <NavLink to="/settings" className={link}>Settings</NavLink>
      </div>
    </nav>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <div className="flex min-h-screen">
        <Nav />
        <main className="min-w-0 flex-1 p-6">
          <Routes>
            <Route path="/" element={<Projects />} />
            <Route path="/p/:slug" element={<Project />} />
            <Route path="/system" element={<System />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </main>
      </div>
    </BrowserRouter>
  </StrictMode>,
);
