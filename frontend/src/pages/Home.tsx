import { Link } from "react-router-dom";

const apps = [
  { path: "/projects", name: "Movie Recapper", description: "Plan, narrate and render movie recaps.", icon: "recap" },
  { path: "/subtitles", name: "Subtitle Editor", description: "Edit, retime and download SRT subtitles.", icon: "subtitles" },
  { path: "/lip-sync", name: "Lip Sync Studio", description: "Turn a portrait and dialogue into a video.", icon: "portrait" },
] as const;

export default function Home() {
  return (
    <main className="workspace-home">
      <header className="workspace-heading">
        <h1>Media workspace</h1>
      </header>
      <nav aria-label="Apps" className="workspace-apps">
        {apps.map((app) => (
          <Link key={app.path} to={app.path} className="workspace-app">
            <span aria-hidden="true" className={`app-icon app-icon--${app.icon}`}>
              {app.icon === "recap" && <span className="app-play" />}
              {app.icon === "subtitles" && <span className="app-captions">CC</span>}
              {app.icon === "portrait" && <span className="app-portrait" />}
            </span>
            <span className="workspace-app-name">{app.name}</span>
            <span className="workspace-app-description">{app.description}</span>
          </Link>
        ))}
      </nav>
      <nav aria-label="Utilities" className="workspace-dock">
        <Link to="/settings"><span aria-hidden="true">⚙</span>Settings</Link>
        <Link to="/system"><span aria-hidden="true">◫</span>System</Link>
      </nav>
    </main>
  );
}
