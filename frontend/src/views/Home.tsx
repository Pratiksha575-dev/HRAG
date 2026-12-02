import { useEffect, useState } from "react";
import * as api from "../api";
import { Badge, Card, Icon, roleTitle } from "../components/ui";
import { useProfile, type Profile } from "../profile";

type Go = (tab: string) => void;

function about(p: Profile, role: api.Role): { scope: string; can: string[] } {
  const dept = p.unit_department.toLowerCase();
  const wider = `${p.level_public}, ${p.level_cluster} and ${p.level_lab} content meant for you, and anything shared with you`;
  if (role === "employee") return {
    scope: `Your ${dept}'s content up to ${p.level_internal} level (and ${p.level_confidential} for projects you lead or are cleared for), plus ${wider}.`,
    can: ["Ask questions in Chat and get cited answers", `Upload documents to your ${dept}`, "Request access when an answer is restricted", "Track your access requests"] };
  if (role === "hod") return {
    scope: `Everything in your ${dept}, plus ${wider}.`,
    can: ["Approve or deny access requests", "Share content with other departments, units or people, and revoke it any time", "Manage people, projects, partners and project teams", "View the activity log of your people"] };
  if (role === "director") return {
    scope: `Everything in every ${dept} under your unit, plus ${wider}.`,
    can: ["Everything a head can do, for every department below you", "Add and rename units and departments, appoint heads", "View the activity log of your unit"] };
  return { scope: "Everything in the organisation.",
    can: ["Manage the whole structure, people and projects", "Rename the organisation and its titles", "View the full activity log", "Empty the sample data and load your own"] };
}

export default function Home({ me, go }: { me: api.Me; go: Go }) {
  const manager = me.role !== "employee";
  const [stats, setStats] = useState<{ pending?: number; mine?: number; grants?: number; docs?: number }>({});
  useEffect(() => {
    const n = (p: string, k: "pending" | "mine" | "grants" | "docs", f: (x: any[]) => number = x => x.length) =>
      api.get<any[]>(p).then(r => setStats(s => ({ ...s, [k]: f(r) }))).catch(() => {});
    n("/access-requests?box=mine&status=open", "mine");
    n("/documents", "docs");
    if (manager) {
      n("/access-requests?box=inbox&status=open", "pending");
      n("/grants?active_only=true", "grants");
    }
  }, [manager]);

  const p = useProfile();
  const mine = about(p, me.role);
  const tiles: { label: string; value?: number; icon: string; tab: string; show: boolean; grad: string; glow: string }[] = [
    { label: "Documents you can see", value: stats.docs, icon: "doc", tab: "upload", show: true, grad: "from-indigo-500 to-violet-500", glow: "from-indigo-500/15" },
    { label: "Your open requests", value: stats.mine, icon: "send", tab: "mine", show: true, grad: "from-sky-500 to-cyan-400", glow: "from-sky-500/15" },
    { label: "Requests awaiting your decision", value: stats.pending, icon: "inbox", tab: "inbox", show: manager, grad: "from-amber-500 to-orange-400", glow: "from-amber-500/15" },
    { label: "Active grants", value: stats.grants, icon: "share", tab: "grants", show: manager, grad: "from-emerald-500 to-teal-400", glow: "from-emerald-500/15" },
  ];

  return (
    <div className="space-y-5">
      <div className="on-dark relative overflow-hidden rounded-2xl bg-gradient-to-br from-ink-900 via-ink-800 to-brand-700 p-7 text-white shadow-soft">
        <div className="pointer-events-none absolute -right-10 -top-16 h-64 w-64 rounded-full bg-brand-400/25 blur-3xl" />
        <div className="relative">
          <Badge tone="brand">{roleTitle(p, me)}</Badge>
          {(me.dept_name || me.unit_name) && <span className="ml-2 text-xs text-slate-300">{[me.unit_name, me.dept_name].filter(Boolean).join(" / ")}</span>}
          <h1 className="mt-3 text-3xl font-semibold tracking-tight">Hello, {me.full_name || me.username}</h1>
          <p className="mt-2 max-w-2xl text-sm text-slate-300">Ask questions about your organisation's documents. You only ever get answers from content you're allowed to see.</p>
          <button onClick={() => go("chat")} className="mt-5 inline-flex items-center gap-2 rounded-lg bg-white px-4 py-2 text-sm font-medium text-[#4338ca] shadow-sm transition hover:shadow-lift">
            <Icon name="chat" /> Start a conversation
          </button>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-4 xl:grid-cols-4">
        {tiles.filter(t => t.show).map(t => (
          <button key={t.label} onClick={() => go(t.tab)} className={`animate-fadeUp rounded-2xl border border-slate-200/80 bg-gradient-to-br ${t.glow} to-surface/80 p-4 text-left shadow-soft backdrop-blur transition hover:-translate-y-0.5 hover:shadow-lift`}>
            <div className={`flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br ${t.grad} text-white shadow-sm`}><Icon name={t.icon} /></div>
            <div className="mt-3 text-3xl font-semibold text-slate-900">{t.value ?? "-"}</div>
            <div className="text-xs text-slate-500">{t.label}</div>
          </button>))}
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="What you can see"><p className="text-sm leading-relaxed text-slate-600">{mine.scope}</p></Card>
        <Card title="What you can do">
          <ul className="space-y-2">{mine.can.map(c => (
            <li key={c} className="flex items-start gap-2 text-sm text-slate-600"><span className="mt-0.5 text-emerald-500"><Icon name="check" /></span>{c}</li>))}</ul>
        </Card>
      </div>
    </div>
  );
}
