import { useEffect, useState } from "react";
import * as api from "../api";
import { Card, ErrorBox, Icon, Ok, errMsg } from "../components/ui";
import type { Intent } from "../nav";
import { useProfile } from "../profile";
import { AccountForm, AccountRequests, Credentials, type Handover } from "./Accounts";
import People from "./admin/People";
import Projects from "./admin/Projects";
import Settings from "./admin/Settings";
import Structure from "./admin/Structure";
import type { Project, Run, User } from "./admin/types";

type Section = "structure" | "people" | "accounts" | "projects" | "settings";

/** Administration, one section at a time. Every change is checked by the server. */
export default function Admin({ me, intent, refreshNews }: { me: api.Me; intent: Intent | null; refreshNews?: () => void }) {
  const p = useProfile();
  const [section, setSection] = useState<Section>(intent?.find ? "people" : (intent?.section as Section) ?? "structure");
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [everyone, setEveryone] = useState<api.Branch[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [search, setSearch] = useState(intent?.find ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [handover, setHandover] = useState<Handover | null>(null);
  const [requestsVersion, setRequestsVersion] = useState(0);
  const [waiting, setWaiting] = useState(0);

  const reload = () => {
    const fail = (e: unknown) => setErr(errMsg(e));
    api.get<api.Branch[]>("/org/tree").then(setTree).catch(fail);
    api.get<api.Branch[]>("/org/directory").then(setEveryone).catch(fail);
    api.get<User[]>("/org/users").then(setUsers).catch(fail);
    api.get<Project[]>("/projects").then(setProjects).catch(fail);
    api.get<{ status: string }[]>("/account-requests").then(r => setWaiting(r.filter(x => x.status === "open").length)).catch(() => {});
    refreshNews?.();
  };
  useEffect(reload, []);
  useEffect(() => {
    if (!intent) return;
    if (intent.find) { setSearch(intent.find); setSection("people"); } else if (intent.section) setSection(intent.section as Section);
  }, [intent?.n]);

  const run: Run = async (f, msg) => {
    setErr(null); setOk(null);
    try { await f(); setOk(msg); reload(); } catch (e) { setErr(errMsg(e)); }
  };
  const go = (s: Section) => { setSection(s); setErr(null); setOk(null); };
  const tabs: { id: Section; label: string; icon: string; count?: number }[] = [
    { id: "structure", label: "Structure", icon: "org", count: tree.reduce((a, u) => a + u.departments.length, 0) },
    { id: "people", label: "People", icon: "user", count: users.length },
    { id: "accounts", label: "Accounts", icon: "key", count: waiting || undefined },
    { id: "projects", label: "Projects", icon: "target", count: projects.length },
    ...(me.role === "hq" ? [{ id: "settings" as Section, label: "Settings", icon: "server" }] : []),
  ];

  return (
    <div className="space-y-4">
      <div role="tablist" aria-label="Administration sections" className="flex gap-1 overflow-x-auto border-b border-slate-200">
        {tabs.map(t => (
          <button key={t.id} role="tab" aria-selected={section === t.id} onClick={() => go(t.id)}
            className={`-mb-px inline-flex shrink-0 items-center gap-2 border-b-[3px] px-3.5 py-2.5 text-sm ${section === t.id ? "border-mark font-semibold text-slate-900" : "border-transparent text-slate-600 hover:text-slate-900"}`}>
            <Icon name={t.icon} />{t.label}
            {t.count !== undefined && <span className={`rounded-full px-1.5 text-[11px] ${t.id === "accounts" ? "bg-rose-700 text-white" : "bg-slate-100 text-slate-600"}`}>{t.count}</span>}
          </button>))}
      </div>
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Credentials data={handover} onClose={() => setHandover(null)} />

      {section === "structure" && <Structure me={me} tree={tree} users={users} run={run} onPeople={name => { setSearch(name); go("people"); }} />}
      {section === "people" && <People me={me} tree={tree} users={users} run={run} search={search} onSearch={setSearch} onHandover={setHandover} onNew={() => go("accounts")} />}
      {section === "accounts" && <>
        <Card title={me.role === "hq" ? "New account" : "Ask for a new account"}>
          {me.role !== "hq" && <p className="mb-3 text-sm text-slate-500">Accounts are created by {p.unit_headquarters.toLowerCase()}. Send the details and follow the request below.</p>}
          <AccountForm me={me} tree={tree} onDone={h => { setHandover(h); setRequestsVersion(v => v + 1); reload(); }} />
        </Card>
        <AccountRequests me={me} version={requestsVersion} onDecided={h => { setHandover(h); reload(); }} />
      </>}
      {section === "projects" && <Projects me={me} tree={tree} everyone={everyone} users={users} projects={projects} run={run} />}
      {section === "settings" && me.role === "hq" && <Settings onDone={reload} />}
    </div>
  );
}
