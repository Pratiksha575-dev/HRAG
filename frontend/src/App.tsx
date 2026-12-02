import { useEffect, useState } from "react";
import * as api from "./api";
import { Avatar, Icon, PageHeader, roleTitle } from "./components/ui";
import { PLACEHOLDER, ProfileProvider, type Profile } from "./profile";
import Admin from "./views/Admin";
import Audit from "./views/Audit";
import Chat from "./views/Chat";
import Grants from "./views/Grants";
import Home from "./views/Home";
import Login from "./views/Login";
import Requests from "./views/Requests";
import Setup from "./views/Setup";
import Upload from "./views/Upload";

type Tab = "home" | "chat" | "upload" | "mine" | "inbox" | "grants" | "admin" | "audit";
interface TabDef { id: Tab; label: string; icon: string; title: string; subtitle: string; roles?: api.Role[]; group: "Workspace" | "Manage" }

// Navigation is a convenience only: the server decides what every role may do.
const MGR: api.Role[] = ["hod", "director", "hq"];
const TABS: TabDef[] = [
  { id: "home", label: "Home", icon: "home", title: "Home", subtitle: "Your access and what you can do here.", group: "Workspace" },
  { id: "chat", label: "Chat", icon: "chat", title: "Chat", subtitle: "Ask questions. Answers come only from content you may see.", group: "Workspace" },
  { id: "upload", label: "Documents", icon: "doc", title: "Documents", subtitle: "Upload files and choose who can read each part.", group: "Workspace" },
  { id: "mine", label: "My requests", icon: "send", title: "My access requests", subtitle: "Requests you made for restricted content.", group: "Workspace" },
  { id: "inbox", label: "Requests inbox", icon: "inbox", title: "Requests to decide", subtitle: "People asking for access to your content.", roles: MGR, group: "Manage" },
  { id: "grants", label: "Sharing", icon: "share", title: "Sharing (grants)", subtitle: "Share content with other departments, units or people. Revoke any time.", roles: MGR, group: "Manage" },
  { id: "admin", label: "Organisation", icon: "org", title: "Organisation", subtitle: "Structure, people, clearance and projects.", roles: MGR, group: "Manage" },
  { id: "audit", label: "Audit log", icon: "shield", title: "Audit log", subtitle: "Who did what, and when.", roles: MGR, group: "Manage" },
];

export default function App() {
  const [cfg, setCfg] = useState<{ serverUrl?: string; certFingerprint?: string } | null>(null);
  const [server, setServer] = useState<string | null>(null);
  const [changing, setChanging] = useState(false);
  const [me, setMe] = useState<api.Me | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [dark, setDark] = useState<boolean>(() => { try { return localStorage.getItem("hrag.theme") === "dark"; } catch { return false; } });
  useEffect(() => {
    document.documentElement.classList.toggle("dark", dark);
    try { localStorage.setItem("hrag.theme", dark ? "dark" : "light"); } catch { /* ignore */ }
  }, [dark]);

  const [profile, setProfile] = useState<Profile>(PLACEHOLDER);
  const loadProfile = () => { api.get<Profile>("/org/profile").then(x => setProfile({ ...PLACEHOLDER, ...x })).catch(() => {}); };
  useEffect(() => { if (server) loadProfile(); }, [server]);
  useEffect(() => { document.title = profile.org_name ? `${profile.org_short_name} - ${profile.org_name}` : profile.org_short_name; }, [profile]);

  const logout = () => { api.setToken(null); setMe(null); setTab("home"); };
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
  const wrap = (x: JSX.Element) => <ProfileProvider profile={profile} reload={loadProfile}>{x}</ProfileProvider>;
  if (!me) return wrap(<Login server={server} onLogin={setMe} onChangeServer={() => setChanging(true)} />);

  const tabs = TABS.filter(t => !t.roles || t.roles.includes(me.role) || (t.id === "audit" && me.audit_wide));
  const cur = tabs.find(t => t.id === tab) ?? tabs[0];
  const groups = ["Workspace", "Manage"] as const;

  return wrap(
    <div className="flex h-screen">
      <aside className="on-dark flex w-60 shrink-0 flex-col bg-gradient-to-b from-ink-900 to-ink-800 text-slate-300">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-500 text-white shadow-lift"><Icon name="spark" className="h-5 w-5" /></div>
          <div className="min-w-0"><div className="truncate text-lg font-semibold tracking-tight text-white">{profile.org_short_name}</div>
            <div className="truncate text-[11px] text-slate-400" title={profile.org_name}>{profile.org_name}</div></div>
        </div>
        <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
          {groups.map(g => {
            const items = tabs.filter(t => t.group === g);
            if (!items.length) return null;
            return (
              <div key={g}>
                <div className="mb-1.5 px-3 text-[10px] font-semibold uppercase tracking-widest text-slate-500">{g}</div>
                {items.map(t => (
                  <button key={t.id} onClick={() => setTab(t.id)}
                    className={`group mb-0.5 flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm transition-all ${cur.id === t.id ? "bg-white/10 font-medium text-white shadow-inner ring-1 ring-white/10" : "hover:bg-white/5 hover:text-white"}`}>
                    <Icon name={t.icon} className={`h-[18px] w-[18px] ${cur.id === t.id ? "text-brand-300" : "text-slate-400 group-hover:text-slate-200"}`} />{t.label}
                  </button>))}
              </div>);
          })}
        </nav>
        <div className="border-t border-white/10 p-3">
          <div className="flex items-center gap-3 rounded-lg p-2">
            <Avatar name={me.username} />
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-white">{me.full_name || me.username}</div>
              <div className="truncate text-xs text-slate-400" title={me.dept_name ?? me.unit_name ?? ""}>{roleTitle(profile, me)}</div>
            </div>
            <button onClick={() => setDark(!dark)} title={dark ? "Switch to light theme" : "Switch to dark theme"} className="rounded-lg p-2 text-slate-400 transition hover:bg-white/10 hover:text-white"><Icon name={dark ? "sun" : "moon"} /></button>
            <button onClick={logout} title="Sign out" className="rounded-lg p-2 text-slate-400 transition hover:bg-white/10 hover:text-white"><Icon name="logout" /></button>
          </div>
        </div>
      </aside>
      <main className="min-w-0 flex-1 overflow-y-auto">
        <div className={`mx-auto h-full max-w-6xl px-8 py-7 ${cur.id === "chat" ? "flex flex-col" : ""}`}>
          {cur.id !== "home" && cur.id !== "chat" && <PageHeader title={cur.title} subtitle={cur.subtitle} />}
          {cur.id === "home" && <Home me={me} go={t => setTab(t as Tab)} />}
          {cur.id === "chat" && <Chat me={me} />}
          {cur.id === "upload" && <Upload />}
          {cur.id === "mine" && <Requests box="mine" />}
          {cur.id === "inbox" && <Requests box="inbox" />}
          {cur.id === "grants" && <Grants />}
          {cur.id === "admin" && <Admin me={me} />}
          {cur.id === "audit" && <Audit />}
        </div>
      </main>
    </div>
  );
}
