import { useEffect, useState } from "react";
import { Activity, BarChart3, GitBranch, MessageSquare, Moon, Network, Sun } from "lucide-react";
import { Segmented, Sidebar, ToastProvider } from "./components/ui";
import { getTenant, setTenant as saveTenant, TENANT_LABELS } from "./api";
import Chat from "./tabs/Chat";
import GraphTab from "./tabs/Graph";
import Pipeline from "./tabs/Pipeline";
import Ops from "./tabs/Ops";
import Telemetry from "./tabs/Telemetry";

type Tab = "chat" | "graph" | "pipeline" | "telemetry" | "ops";
const ORDER: Tab[] = ["chat", "graph", "pipeline", "telemetry", "ops"];
const safe = <T,>(f: () => T, d: T) => { try { return f(); } catch { return d; } };

export default function App() {
  const [tab, setTab] = useState<Tab>(() => (new URLSearchParams(location.search).get("tab") as Tab) || "chat");
  const [tenant, setTenant] = useState(getTenant());
  const [collapsed, setCollapsed] = useState(() => safe(() => localStorage.getItem("sidebar") === "0", false));
  const [theme, setTheme] = useState<"light" | "dark" | null>(() => safe(() => localStorage.getItem("theme") as any, null));

  useEffect(() => { safe(() => localStorage.setItem("sidebar", collapsed ? "0" : "1"), undefined); }, [collapsed]);
  useEffect(() => {
    const r = document.documentElement;
    if (theme) { r.dataset.theme = theme; safe(() => localStorage.setItem("theme", theme), undefined); } else delete r.dataset.theme;
  }, [theme]);
  // Desktop shortcuts: Ctrl/Cmd+1..5 switch section, Ctrl/Cmd+B toggles the sidebar.
  useEffect(() => {
    const h = (e: KeyboardEvent) => {
      if (!(e.metaKey || e.ctrlKey) || e.altKey) return;
      const n = +e.key;
      if (n >= 1 && n <= ORDER.length) { e.preventDefault(); setTab(ORDER[n - 1]); }
      else if (e.key.toLowerCase() === "b") { e.preventDefault(); setCollapsed((c) => !c); }
    };
    window.addEventListener("keydown", h); return () => window.removeEventListener("keydown", h);
  }, []);

  const switchTenant = (t: string) => { saveTenant(t); setTenant(t); };
  const dark = theme ? theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches;
  // Chat stays mounted (hidden) so history survives switching; the others mount on demand.
  const pane = (id: Tab, node: React.ReactNode) => <div className="screen" style={{ display: tab === id ? "flex" : "none" }} role="tabpanel">{node}</div>;

  return (
    <ToastProvider>
      <div className="shell">
        <Sidebar value={tab} onChange={setTab} collapsed={collapsed} onToggle={() => setCollapsed(!collapsed)}
          top={collapsed ? null : (
            <div className="tenant">
              <div className="eyebrow">Hospital</div>
              <Segmented full label="Hospital" value={tenant} onChange={switchTenant} options={Object.entries(TENANT_LABELS).map(([id, label]) => ({ id, label }))} />
            </div>)}
          tabs={[
            { id: "chat", label: "Ask", icon: <MessageSquare size={18} /> }, { id: "graph", label: "Graph", icon: <Network size={18} /> },
            { id: "pipeline", label: "Pipeline", icon: <GitBranch size={18} /> }, { id: "telemetry", label: "Telemetry", icon: <BarChart3 size={18} /> }, { id: "ops", label: "Ops", icon: <Activity size={18} /> },
          ]}
          bottom={<button className="side-btn" onClick={() => setTheme(dark ? "light" : "dark")} aria-label="Toggle theme" title="Toggle theme">
            {dark ? <Sun size={16} /> : <Moon size={16} />}{!collapsed && <span>{dark ? "Light mode" : "Dark mode"}</span>}</button>} />
        <main className="stage">
          {pane("chat", <Chat tenant={tenant} />)}
          {tab === "graph" && pane("graph", <GraphTab tenant={tenant} />)}
          {tab === "pipeline" && pane("pipeline", <Pipeline />)}
          {tab === "telemetry" && pane("telemetry", <Telemetry tenant={tenant} />)}
          {tab === "ops" && pane("ops", <Ops tenant={tenant} />)}
        </main>
      </div>
    </ToastProvider>
  );
}
