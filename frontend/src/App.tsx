import { useEffect, useState } from "react";
import * as api from "./api";
import { Button } from "./components/ui";
import Admin from "./views/Admin";
import Audit from "./views/Audit";
import Chat from "./views/Chat";
import Grants from "./views/Grants";
import Login from "./views/Login";
import Requests from "./views/Requests";
import Setup from "./views/Setup";
import Upload from "./views/Upload";

type Tab = "chat" | "upload" | "mine" | "inbox" | "grants" | "admin" | "audit";

// Navigation is a convenience only: the server decides what every role may do.
const TABS: { id: Tab; label: string; roles?: api.Role[] }[] = [
  { id: "chat", label: "Chat" },
  { id: "upload", label: "Documents" },
  { id: "mine", label: "My requests" },
  { id: "inbox", label: "Requests inbox", roles: ["hod", "director", "hq"] },
  { id: "grants", label: "Grants", roles: ["hod", "director", "hq"] },
  { id: "admin", label: "Admin", roles: ["hod", "director", "hq"] },
  { id: "audit", label: "Audit", roles: ["hod", "director", "hq"] },
];

export default function App() {
  const [cfg, setCfg] = useState<{ serverUrl?: string; certFingerprint?: string } | null>(null);
  const [server, setServer] = useState<string | null>(null);
  const [changing, setChanging] = useState(false);
  const [me, setMe] = useState<api.Me | null>(null);
  const [tab, setTab] = useState<Tab>("chat");

  const logout = () => { api.setToken(null); setMe(null); setTab("chat"); };
  useEffect(() => { api.setUnauthorizedHandler(logout); }, []);
  useEffect(() => {
    (async () => {
      const c = (await window.hrag?.getConfig()) ?? { serverUrl: localStorage.getItem("hrag.dev.server") ?? undefined };
      setCfg(c);
      if (c.serverUrl) { api.setBase(c.serverUrl); setServer(c.serverUrl); }
    })();
  }, []);

  if (cfg === null) return null;
  if (!server || changing) {
    return <Setup initial={cfg} onDone={u => { api.setBase(u); setServer(u); setCfg({ ...cfg, serverUrl: u }); setChanging(false); logout(); }} />;
  }
  if (!me) return <Login onLogin={setMe} onChangeServer={() => setChanging(true)} />;

  const tabs = TABS.filter(t => !t.roles || t.roles.includes(me.role));
  return (
    <div className="flex h-screen flex-col">
      <header className="flex items-center gap-2 border-b bg-white px-4 py-2">
        <span className="mr-4 font-bold text-indigo-700">HRAG</span>
        <nav className="flex flex-1 gap-1">{tabs.map(t => (
          <button key={t.id} onClick={() => setTab(t.id)} className={`rounded px-3 py-1 text-sm ${tab === t.id ? "bg-indigo-100 font-medium text-indigo-800" : "hover:bg-slate-100"}`}>{t.label}</button>))}</nav>
        <span className="text-xs text-slate-500">{me.username} ({me.role})</span>
        <Button variant="ghost" onClick={logout}>Sign out</Button>
      </header>
      <main className="min-h-0 flex-1 overflow-y-auto p-4">
        {tab === "chat" && <div className="h-full"><Chat /></div>}
        {tab === "upload" && <Upload />}
        {tab === "mine" && <Requests box="mine" />}
        {tab === "inbox" && <Requests box="inbox" />}
        {tab === "grants" && <Grants />}
        {tab === "admin" && <Admin me={me} />}
        {tab === "audit" && <Audit />}
      </main>
    </div>
  );
}
