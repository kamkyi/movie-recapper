import { useState } from "react";
import { Link } from "react-router-dom";
import { usePreferences } from "../preferences";

const apps = [
  { path: "/projects", name: "Movie Recapper", description: "Plan, narrate and render movie recaps.", icon: "recap" },
  { path: "/story-maker", name: "StoryMaker", description: "Write, record and shape YouTube stories.", icon: "story" },
  { path: "/subtitles", name: "Subtitle Editor", description: "Edit, retime and download SRT subtitles.", icon: "subtitles" },
  { path: "/lip-sync", name: "Lip Sync Studio", description: "Turn a portrait and dialogue into a video.", icon: "portrait" },
] as const;

export default function Home() {
  const { t, locale, setLocale, theme, setTheme } = usePreferences();
  const wallpapers = [
    "radial-gradient(ellipse at 100% 100%, #084d56 0%, transparent 59%), radial-gradient(ellipse at 78% 10%, #30275a 0%, transparent 61%), linear-gradient(135deg, #151a33, #101327 62%, #102c39)",
    "radial-gradient(circle at 20% 10%, #684b3b 0%, transparent 35%), radial-gradient(circle at 90% 90%, #283f62 0%, transparent 45%), linear-gradient(135deg, #1e1721, #111827)",
    "radial-gradient(circle at 15% 85%, #365a53 0%, transparent 38%), radial-gradient(circle at 90% 10%, #5b355d 0%, transparent 42%), linear-gradient(135deg, #111827, #17212b)",
  ];
  const [wallpaper, setWallpaper] = useState(() => Number(localStorage.getItem("movie-recapper.home-wallpaper") || 0));
  const [customWallpaper, setCustomWallpaper] = useState(() => localStorage.getItem("movie-recapper.home-wallpaper-custom") || "");
  const chooseWallpaper = (index: number) => { setWallpaper(index); localStorage.setItem("movie-recapper.home-wallpaper", String(index)); };
  const uploadWallpaper = (file: File | undefined) => { if (!file || !file.type.startsWith("image/")) return; const reader = new FileReader(); reader.onload = () => { const value = String(reader.result || ""); setCustomWallpaper(value); localStorage.setItem("movie-recapper.home-wallpaper-custom", value); setWallpaper(-1); }; reader.readAsDataURL(file); };
  const background = customWallpaper && wallpaper === -1 ? `linear-gradient(#0b102080, #0b1020b8), url(${customWallpaper}) center/cover` : wallpapers[wallpaper] ?? wallpapers[0];
  return (
    <main className="workspace-home" style={{ background }}>
      <header className="workspace-heading">
        <div><p className="workspace-kicker">{t("localCreator")}</p><h1>{t("mediaWorkspace")}</h1><p className="workspace-subtitle">{t("workspaceSubtitle")}</p></div>
        <div className="workspace-status"><span className="workspace-status-dot" /> {t("ready")}</div>
      </header>
      <nav aria-label="Apps" className="workspace-apps">
        {apps.map((app) => (
          <Link key={app.path} to={app.path} className="workspace-app">
            <span aria-hidden="true" className={`app-icon app-icon--${app.icon}`}><AppIcon kind={app.icon} /></span>
            <span className="workspace-app-name">{app.name === "Movie Recapper" ? t("movieRecapper") : app.name === "Subtitle Editor" ? t("subtitles") : app.name === "Lip Sync Studio" ? t("lipSync") : t("storyMaker")}</span>
            <span className="workspace-app-description">{app.description}</span>
          </Link>
        ))}
      </nav>
      <nav aria-label="Utilities" className="workspace-dock">
        <div className="flex items-center gap-1 border-r border-white/15 pr-2" aria-label="Wallpaper choices">
          {wallpapers.map((_, index) => <button key={index} aria-label={`Wallpaper ${index + 1}`} aria-pressed={wallpaper === index} className={`h-5 w-5 rounded-full border ${wallpaper === index ? "border-white" : "border-white/30"}`} style={{ background: wallpapers[index] }} onClick={() => chooseWallpaper(index)} />)}
          <button aria-label="Use custom wallpaper" aria-pressed={wallpaper === -1} className={`h-5 w-5 rounded-full border bg-cover bg-center ${wallpaper === -1 ? "border-white" : "border-white/30"}`} style={{ backgroundImage: customWallpaper ? `url(${customWallpaper})` : undefined }} onClick={() => customWallpaper && setWallpaper(-1)}>＋</button>
          <label className="cursor-pointer rounded-lg px-2 py-1 text-xs text-zinc-300 hover:bg-white/15"><span>{t("wallpaper")}</span><input className="sr-only" type="file" accept="image/*" onChange={(event) => uploadWallpaper(event.target.files?.[0])} /></label>
        </div>
        <select className="rounded-lg border border-white/15 bg-black/20 px-2 py-1 text-xs text-zinc-200" aria-label={t("language")} value={locale} onChange={(e) => setLocale(e.target.value as typeof locale)}>
          <option value="en">EN</option><option value="my">မြန်မာ</option><option value="th">ไทย</option><option value="zh">中文</option>
        </select>
        <button className="rounded-lg px-2 py-1 text-xs text-zinc-200 hover:bg-white/15" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>{theme === "dark" ? "☼" : "☾"}</button>
        <Link to="/settings"><span aria-hidden="true">⚙</span>{t("settings")}</Link>
        <Link to="/system"><span aria-hidden="true">◫</span>{t("system")}</Link>
      </nav>
    </main>
  );
}

function AppIcon({ kind }: { kind: string }) {
  const common = { width: 38, height: 38, viewBox: "0 0 38 38", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const };
  if (kind === "recap") return <svg {...common}><rect x="5" y="8" width="28" height="22" rx="5" /><path d="m16 14 9 5-9 5v-10Z" fill="currentColor" stroke="none" /><path d="M9 5h20" opacity=".55" /></svg>;
  if (kind === "story") return <svg {...common}><path d="m19 4 3.2 9.8L32 17l-9.8 3.2L19 30l-3.2-9.8L6 17l9.8-3.2L19 4Z" /><path d="m29 26 .9 2.7L33 30l-3.1 1.3L29 34l-1.3-2.7L25 30l2.7-1.3L29 26Z" /></svg>;
  if (kind === "subtitles") return <svg {...common}><rect x="4" y="8" width="30" height="22" rx="5" /><path d="M9 16h8M21 16h8M9 23h12M25 23h4" /></svg>;
  return <svg {...common}><circle cx="19" cy="14" r="6" /><path d="M8 33c.7-6.3 4.5-9.5 11-9.5S29.3 26.7 30 33" /><path d="M29 9h5M31.5 6.5v5" /></svg>;
}
