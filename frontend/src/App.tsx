import { useEffect, useRef, useState } from "react";
import * as api from "./api";
import { ProductMark } from "./components/Brand";
import SourceViewer from "./components/SourceViewer";
import ZoomControl from "./components/ZoomControl";
import Palette from "./components/Palette";
import { Avatar, Icon, PageHeader, personTitle } from "./components/ui";
import type { Go, Intent, Tab } from "./nav";
import { APP_NAME, PLACEHOLDER, ProfileProvider, type Profile } from "./profile";
import { toggleTheme, useDark } from "./theme";
import Access from "./views/Access";
import Admin from "./views/Admin";
import Analyse from "./views/Analyse";
import Audit from "./views/Audit";
import AuthShell from "./views/AuthShell";
import Chat from "./views/Chat";
import Explorer from "./views/Explorer";
import Home from "./views/Home";
import Login from "./views/Login";
import ChangePassword from "./views/Password";
import MyProfile from "./views/MyProfile";
import Setup from "./views/Setup";
import Upload from "./views/Upload";

interface TabDef { id: Tab; label: string; icon: string; title: string; subtitle: string; roles?: api.Role[]; group: "Workspace" | "Manage" }

// Navigation is a convenience only: the server decides what every role may do.
const MGR: api.Role[] = ["hod", "director", "hq"];
const TABS: TabDef[] = [
  { id: "home", label: "Home", icon: "home", title: "Home", subtitle: "Your access and what is happening.", group: "Workspace" },
  { id: "chat", label: "Chat", icon: "chat", title: "Chat", subtitle: "Ask questions. Answers come only from content you may see.", group: "Workspace" },
  { id: "explore", label: "Explorer", icon: "target", title: "Organisation explorer", subtitle: "Browse your part of the organisation, its people and projects.", group: "Workspace" },
  { id: "upload", label: "Documents", icon: "doc", title: "Documents", subtitle: "Upload files and choose who can read each part.", group: "Workspace" },
  { id: "analyse", label: "Analyse", icon: "chart", title: "Analyse", subtitle: "Figures and charts from a CSV or Excel file on this PC. The file is not stored.", group: "Workspace" },
  { id: "access", label: "Requests & grants", icon: "share", title: "Requests and grants", subtitle: "Ask for access, decide requests, co-work on projects and see what is shared.", group: "Workspace" },
  { id: "admin", label: "Administration", icon: "org", title: "Administration", subtitle: "Structure, people, accounts, clearance and projects.", roles: MGR, group: "Manage" },
  { id: "audit", label: "Audit log", icon: "shield", title: "Audit log", subtitle: "Who did what, and when.", roles: MGR, group: "Manage" },
];

/** On narrow screens the tables turn into stacked cards (index.css); each cell needs to know its column's name. */
function useTableLabels(root: React.RefObject<HTMLElement>, key: unknown) {
  useEffect(() => {
    const el = root.current; if (!el) return;
    const label = () => el.querySelectorAll("table").forEach(t => {
      const heads = [...t.querySelectorAll("thead th")].map(h => h.textContent?.trim() ?? "");
      t.querySelectorAll("tbody tr").forEach(r => [...r.children].forEach((td, i) => {
        const name = td.hasAttribute("colspan") ? "" : heads[i] ?? "";
        if (td.getAttribute("data-label") !== name) td.setAttribute("data-label", name);
      }));
    });
    label();
    const watch = new MutationObserver(label);
    watch.observe(el, { childList: true, subtree: true });
    return () => watch.disconnect();
  }, [root, key]);
}

const Count = ({ n, className = "" }: { n: number; className?: string }) =>
  <span aria-hidden className={`flex h-4 min-w-[1rem] items-center justify-center rounded-full bg-rose-700 px-1 text-[10px] font-semibold leading-none text-white ${className}`}>{n > 99 ? "99+" : n}</span>;

export default function App() {
  const [cfg, setCfg] = useState<{ serverUrl?: string; certFingerprint?: string } | null>(null);
  const [server, setServer] = useState<string | null>(null);
  const [changing, setChanging] = useState(false);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [me, setMe] = useState<api.Me | null>(null);
  const [tab, setTab] = useState<Tab>("home");
  const [intent, setIntent] = useState<Intent | null>(null);
  const [drawer, setDrawer] = useState(false);
  const [search, setSearch] = useState(false);
  const [doc, setDoc] = useState<{ id: string; filename: string } | null>(null);
  const [news, setNews] = useState<api.News>(api.NO_NEWS);
  const main = useRef<HTMLElement>(null);
  const dark = useDark();
  useTableLabels(main, `${me?.id}-${tab}`);

  const [profile, setProfile] = useState<Profile>(PLACEHOLDER);
  const loadProfile = () => { api.get<Profile>("/org/profile").then(x => setProfile({ ...PLACEHOLDER, ...x })).catch(() => {}); };
  useEffect(() => { if (server) loadProfile(); }, [server, me?.id]);      // again after sign-in: the server may have been starting
  useEffect(() => { document.title = APP_NAME; }, []);

  // the bell: ask the server every so often what is new (counts only), and again when the window is returned to
  const signedIn = me && !me.must_change_password ? me.id : null;
  const refreshNews = () => { api.get<api.News>("/notifications").then(setNews).catch(() => {}); };
  useEffect(() => { setNews(api.NO_NEWS); }, [signedIn]);
  useEffect(() => {
    if (!signedIn) return;
    refreshNews();
    const timer = window.setInterval(refreshNews, 20_000);
    window.addEventListener("focus", refreshNews);
    return () => { window.clearInterval(timer); window.removeEventListener("focus", refreshNews); };
  }, [signedIn, tab]);

  const logout = () => { api.setToken(null); setMe(null); setTab("home"); setIntent(null); setDoc(null); setSearch(false); setDrawer(false); setPasswordOpen(false); setProfileOpen(false); setNotice(null); };
  useEffect(() => { api.setUnauthorizedHandler(logout); }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setSearch(s => !s); }
      if (e.key === "Escape") { setSearch(false); setDrawer(false); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    (async () => {
      const c = (await window.hrag?.getConfig()) ?? { serverUrl: localStorage.getItem("hrag.dev.server") ?? undefined };
      setCfg(c);
      if (c.serverUrl) { api.setBase(c.serverUrl); setServer(c.serverUrl); }
    })();
  }, []);

  const go: Go = (t, extra) => {
    setDrawer(false); setSearch(false);
    if (extra?.viewDoc) { setDoc(extra.viewDoc); return; }
    setIntent(extra ? { ...extra, n: Date.now() } : null);
    setTab(t);
    main.current?.scrollTo({ top: 0 });
  };

  // the viewer of a stored file (opened from several screens) asks for it to be analysed
  useEffect(() => {
    const open = (e: Event) => { setDoc(null); go("analyse", { analyse: (e as CustomEvent<{ id: string; filename: string }>).detail }); };
    window.addEventListener("hrag:analyse", open);
    return () => window.removeEventListener("hrag:analyse", open);
  }, []);

  if (cfg === null) return null;
  if (!server || changing) {
    return <Setup initial={cfg} onDone={u => { api.setBase(u); setServer(u); setCfg({ ...cfg, serverUrl: u }); setChanging(false); logout(); }} />;
  }
  const wrap = (x: JSX.Element) => <ProfileProvider profile={profile} reload={loadProfile}>{x}</ProfileProvider>;
  if (!me) return wrap(<Login server={server} onLogin={setMe} onChangeServer={() => setChanging(true)} />);
  if (me.must_change_password) {
    return wrap(
      <AuthShell title="Choose your own password" subtitle="The password you were given is temporary. Replace it to continue.">
        <ChangePassword temporary onDone={setMe} onCancel={logout} />
      </AuthShell>);
  }

  const tabs = TABS.filter(t => !t.roles || t.roles.includes(me.role) || (t.id === "audit" && me.audit_wide));
  const cur = tabs.find(t => t.id === tab) ?? tabs[0];

  // `wide`: show the words; otherwise the icon rail used on medium-sized windows
  const menu = (wide: boolean) => {
    const words = wide ? "" : "hidden xl:block";
    const side = "rounded p-1.5 text-slate-400 hover:bg-ink-800 hover:text-white";
    return (
      <>
        <div className={`flex items-center gap-3 border-b border-ink-700 py-4 ${wide ? "px-4" : "justify-center px-2 xl:justify-start xl:px-4"}`}>
          <ProductMark className="h-10 w-10 text-white" />
          <div className={`min-w-0 ${words}`}><div className="font-brandmark text-xl tracking-wide text-white">{APP_NAME}</div>
            {profile.org_short_name !== APP_NAME && <div className="truncate text-[11px] text-slate-400" title={profile.org_name}>{profile.org_short_name}</div>}</div>
        </div>
        <button onClick={() => { setDrawer(false); setSearch(true); }} title="Search (Ctrl+K)" aria-label="Search"
          className={`mx-3 mt-3 flex items-center gap-2 rounded border border-ink-700 px-2.5 py-2 text-xs text-slate-300 hover:bg-ink-800 ${wide ? "" : "justify-center xl:justify-start"}`}>
          <Icon name="search" /><span className={words}>Search</span><span className={`ml-auto font-mono text-[10px] text-slate-500 ${words}`}>Ctrl K</span></button>
        <nav className="flex-1 space-y-4 overflow-y-auto py-3">
          {(["Workspace", "Manage"] as const).map(g => {
            const items = tabs.filter(t => t.group === g);
            if (!items.length) return null;
            return (
              <div key={g}>
                <div className={`mb-1.5 px-4 text-[11px] font-semibold text-slate-500 ${words}`}>{g}</div>
                {!wide && <div className="mx-3 mb-2 border-t border-ink-700 xl:hidden" />}
                {items.map(t => {
                  const count = t.id === "access" ? news.total : t.id === "admin" ? news.accounts : 0;
                  const name = count ? `${t.label}, ${count} new` : t.label;
                  return (
                    <button key={t.id} onClick={() => go(t.id)} title={name} aria-label={name} aria-current={cur.id === t.id ? "page" : undefined}
                      className={`group flex w-full items-center gap-3 border-l-[3px] py-2 text-sm transition-colors ${wide ? "px-4" : "justify-center px-0 xl:justify-start xl:px-4"} ${cur.id === t.id ? "border-mark bg-ink-800 text-white" : "border-transparent hover:bg-ink-800 hover:text-white"}`}>
                      <span className="relative shrink-0"><Icon name={t.icon} className={`h-[18px] w-[18px] ${cur.id === t.id ? "text-mark" : "text-slate-400 group-hover:text-slate-200"}`} />
                        {!!count && !wide && <Count n={count} className="absolute -right-2.5 -top-2 xl:hidden" />}</span>
                      <span className={words}>{t.label}</span>
                      {!!count && <span className={`ml-auto items-center gap-1 ${wide ? "flex" : "hidden xl:flex"}`}><Icon name="bell" className="h-4 w-4 text-mark" /><Count n={count} /></span>}
                    </button>);
                })}
              </div>);
          })}
        </nav>
        <div className="border-t border-ink-700 p-3">
          <button onClick={() => { setDrawer(false); setNotice(null); setProfileOpen(true); }} title="Your profile" aria-label="Open your profile"
            className={`flex w-full items-center gap-2 rounded text-left hover:bg-ink-800 ${wide ? "p-1" : "justify-center p-1 xl:justify-start"}`}>
            <Avatar name={me.username} className="!border-ink-700 !bg-ink-800 !text-white" />
            <div className={`min-w-0 flex-1 ${words}`}>
              <div className="truncate text-[13px] font-medium text-white" title={me.full_name || me.username}>{me.full_name || me.username}</div>
              <div className="truncate text-xs text-slate-400" title={me.place ?? me.dept_name ?? me.unit_name ?? ""}>{personTitle(profile, me)}</div>
            </div>
          </button>
          <div className={`mt-1 flex gap-1 ${wide ? "justify-end" : "flex-col items-center xl:flex-row xl:justify-end"}`}>
            <ZoomControl className={wide ? "mr-auto flex items-center" : "flex flex-col items-center xl:mr-auto xl:flex-row"} />
            <button onClick={toggleTheme} title={dark ? "Switch to light theme" : "Switch to dark theme"} aria-label="Switch theme" className={side}><Icon name={dark ? "sun" : "moon"} /></button>
            <button onClick={() => { setDrawer(false); setNotice(null); setPasswordOpen(true); }} title="Change password" aria-label="Change password" className={side}><Icon name="key" /></button>
            <button onClick={logout} title="Sign out" aria-label="Sign out" className={side}><Icon name="logout" /></button>
          </div>
        </div>
      </>);
  };

  return wrap(
    <div className="flex h-screen flex-col md:flex-row">
      <header className="on-dark flex shrink-0 items-center gap-3 border-b-2 border-mark bg-ink-900 px-3 py-2 text-white md:hidden">
        <button onClick={() => setDrawer(true)} aria-label="Open menu" className="rounded p-2 hover:bg-ink-800"><Icon name="menu" className="h-5 w-5" /></button>
        <ProductMark className="h-8 w-8 text-white" />
        <div className="min-w-0 flex-1"><div className="truncate text-sm font-semibold">{cur.title}</div><div className="truncate text-[11px] text-slate-400">{APP_NAME}</div></div>
        <button onClick={() => go(news.total || !news.accounts ? "access" : "admin")} aria-label={news.total + news.accounts ? `${news.total ? "Requests and grants" : "Administration"}, ${news.total + news.accounts} new` : "Requests and grants"} className="relative rounded p-2 hover:bg-ink-800">
          <Icon name="bell" className="h-5 w-5" />{!!(news.total + news.accounts) && <Count n={news.total + news.accounts} className="absolute right-0 top-0" />}</button>
        <button onClick={() => setSearch(true)} aria-label="Search" className="rounded p-2 hover:bg-ink-800"><Icon name="search" className="h-5 w-5" /></button>
      </header>
      <aside className="on-dark hidden w-16 shrink-0 flex-col border-r border-ink-700 bg-ink-900 text-slate-300 md:flex xl:w-60">{menu(false)}</aside>
      {drawer && (
        <div className="fixed inset-0 z-40 flex md:hidden">
          <aside className="on-dark flex w-72 max-w-[85vw] animate-fadeUp flex-col bg-ink-900 text-slate-300">{menu(true)}</aside>
          <button aria-label="Close menu" className="flex-1 bg-black/45" onClick={() => setDrawer(false)} />
        </div>)}
      <main ref={main} className="min-h-0 min-w-0 flex-1 overflow-y-auto">
        <div className={`mx-auto h-full px-3 py-4 sm:px-5 ${cur.id === "chat" ? "flex flex-col lg:px-4" : "max-w-6xl lg:px-8 lg:py-7 2xl:max-w-[1500px] 3xl:max-w-[1900px]"} ${cur.id === "home" ? "lg:!py-4" : ""}`}>
          {notice && <p className="mb-3 rounded border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">{notice}</p>}
          {cur.id !== "home" && cur.id !== "chat" && <div className="hidden md:block"><PageHeader title={cur.title} subtitle={cur.subtitle} /></div>}
          {cur.id === "home" && <Home me={me} go={go} />}
          {cur.id === "chat" && <Chat me={me} intent={intent} consumed={() => setIntent(null)} go={go} />}
          {cur.id === "explore" && <Explorer me={me} go={go} intent={intent} />}
          {cur.id === "upload" && <Upload me={me} intent={intent} go={go} />}
          {cur.id === "analyse" && <Analyse intent={intent} />}
          {cur.id === "access" && <Access me={me} news={news} refresh={refreshNews} intent={intent} />}
          {cur.id === "admin" && <Admin me={me} intent={intent} refreshNews={refreshNews} />}
          {cur.id === "audit" && <Audit me={me} />}
        </div>
      </main>
      {search && <Palette me={me} pages={tabs} go={go} onClose={() => setSearch(false)} />}
      {doc && <SourceViewer docId={doc.id} filename={doc.filename} onClose={() => setDoc(null)} />}
      {profileOpen && <MyProfile me={me} onSaved={u => { setMe(u); setNotice("Your profile has been saved."); }} onClose={() => setProfileOpen(false)}
        onPassword={() => { setProfileOpen(false); setPasswordOpen(true); }} />}
      {passwordOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/45 p-4">
          <div className="w-full max-w-sm rounded-xl border border-slate-200 bg-slate-50 p-5">
            <h2 className="mb-4 font-display text-lg text-slate-900">Change your password</h2>
            <ChangePassword onDone={u => { setMe(u); setPasswordOpen(false); setNotice("Your password has been changed."); }} onCancel={() => setPasswordOpen(false)} />
          </div>
        </div>)}
    </div>
  );
}
