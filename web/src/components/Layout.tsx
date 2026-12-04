import { NavLink, Outlet } from "react-router-dom";
import { api } from "../api/endpoints";
import { useAuth } from "../auth";
import { useAsync } from "../hooks";
import { Badge, Button } from "./ui";

const LINKS: { to: string; label: string; section?: string; adminOnly?: boolean }[] = [
  { to: "/", label: "Overview" },
  { to: "/guide", label: "Guide" },
  { to: "/runs", label: "Runs", section: "Benchmark" },
  { to: "/agents", label: "Agent tests" },
  { to: "/cost-curve", label: "Cost curve" },
  { to: "/corpora", label: "Corpora", section: "Data" },
  { to: "/detectors", label: "Detectors", section: "Connections" },
  { to: "/mailboxes", label: "Test mailboxes" },
  { to: "/orgs", label: "Organizations", section: "Access" },
  { to: "/audit", label: "Audit log", adminOnly: true },
];

export function Layout() {
  const { me, isAdmin, signOut } = useAuth();
  const health = useAsync(() => api.health(), [], { pollMs: 30000 });
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden>
            P
          </div>
          <div>
            <div className="brand-name">PhishScale</div>
            <div className="brand-sub">Benchmark console</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {LINKS.filter((l) => isAdmin || !l.adminOnly).map((link) => (
            <div key={link.to} style={{ display: "contents" }}>
              {link.section ? <div className="nav-section">{link.section}</div> : null}
              <NavLink to={link.to} end={link.to === "/"} className={({ isActive }) => (isActive ? "nav-link active" : "nav-link")}>
                {link.label}
              </NavLink>
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="row">
            <Badge tone={health.error ? "danger" : health.data ? "success" : "neutral"} dot>
              {health.error ? "API offline" : health.data ? `API ${health.data.version}` : "API…"}
            </Badge>
            <Badge tone={isAdmin ? "accent" : "neutral"}>{me?.role ?? "—"}</Badge>
          </div>
          {me?.name ? (
            <span className="small truncate" title={me.identity}>
              {me.name}
            </span>
          ) : null}
          <Button size="small" variant="ghost" onClick={signOut}>
            Sign out
          </Button>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
