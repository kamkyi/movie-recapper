import { useState } from "react";
import { Link } from "react-router-dom";

const apps = [
  { path: "/projects", name: "Movie Recapper", description: "Plan, narrate and render movie recaps.", icon: "recap" },
  { path: "/story-maker", name: "StoryMaker", description: "Write, record and shape YouTube stories.", icon: "story" },
  { path: "/subtitles", name: "Subtitle Editor", description: "Edit, retime and download SRT subtitles.", icon: "subtitles" },
  { path: "/lip-sync", name: "Lip Sync Studio", description: "Turn a portrait and dialogue into a video.", icon: "portrait" },
] as const;

export default function Home() {
  const wallpapers = [
    "radial-gradient(ellipse at 100% 100%, #084d56 0%, transparent 59%), radial-gradient(ellipse at 78% 10%, #30275a 0%, transparent 61%), linear-gradient(135deg, #151a33, #101327 62%, #102c39)",
    "radial-gradient(circle at 20% 10%, #684b3b 0%, transparent 35%), radial-gradient(circle at 90% 90%, #283f62 0%, transparent 45%), linear-gradient(135deg, #1e1721, #111827)",
    "radial-gradient(circle at 15% 85%, #365a53 0%, transparent 38%), radial-gradient(circle at 90% 10%, #5b355d 0%, transparent 42%), linear-gradient(135deg, #111827, #17212b)",
  ];
  const [wallpaper, setWallpaper] = useState(() => Number(localStorage.getItem("movie-recapper.home-wallpaper") || 0));
  const chooseWallpaper = (index: number) => { setWallpaper(index); localStorage.setItem("movie-recapper.home-wallpaper", String(index)); };
  return (
    <main className="workspace-home" style={{ background: wallpapers[wallpaper] ?? wallpapers[0] }}>
      <header className="workspace-heading">
        <h1>Media workspace</h1>
      </header>
      <nav aria-label="Apps" className="workspace-apps">
        {apps.map((app) => (
          <Link key={app.path} to={app.path} className="workspace-app">
            <span aria-hidden="true" className={`app-icon app-icon--${app.icon}`}>
              {app.icon === "recap" && <span className="app-play" />}
              {app.icon === "story" && <span className="app-story">✦</span>}
              {app.icon === "subtitles" && <span className="app-captions">CC</span>}
              {app.icon === "portrait" && <span className="app-portrait" />}
            </span>
            <span className="workspace-app-name">{app.name}</span>
            <span className="workspace-app-description">{app.description}</span>
          </Link>
        ))}
      </nav>
      <nav aria-label="Utilities" className="workspace-dock">
        <div className="flex items-center gap-1 border-r border-white/15 pr-2" aria-label="Wallpaper choices">
          {wallpapers.map((_, index) => <button key={index} aria-label={`Wallpaper ${index + 1}`} aria-pressed={wallpaper === index} className={`h-5 w-5 rounded-full border ${wallpaper === index ? "border-white" : "border-white/30"}`} style={{ background: wallpapers[index] }} onClick={() => chooseWallpaper(index)} />)}
        </div>
        <Link to="/settings"><span aria-hidden="true">⚙</span>Settings</Link>
        <Link to="/system"><span aria-hidden="true">◫</span>System</Link>
      </nav>
    </main>
  );
}
