import { useEffect, useState } from "react";
import * as api from "../api";
import { BOT_NAME } from "../components/Brand";
import { Bars, Columns } from "../components/Charts";
import { Empty, ErrorBox, Icon, Skeleton, errMsg, fmt, levelLabel, personTitle } from "../components/ui";
import type { Go, Tab } from "../nav";
import { useProfile, type Profile } from "../profile";

function about(p: Profile, role: api.Role): { scope: string; can: string[] } {
  const dept = p.unit_department.toLowerCase();
  const wider = `${p.level_public}, ${p.level_cluster} and ${p.level_lab} content meant for you, and anything shared with you`;
  if (role === "employee") return {
    scope: `Your ${dept}'s content up to ${p.level_internal} level (and ${p.level_confidential} for projects you lead or are cleared for), plus ${wider}.`,
    can: ["Ask questions in Chat and get cited answers", `Upload documents to your ${dept}`, "Request access when an answer is restricted", "Change your own password"] };
  if (role === "hod") return {
    scope: `Everything in your ${dept}, plus ${wider}.`,
    can: ["Approve or deny access requests", "Share content with other departments, units or people, and revoke it", "Manage your people, projects, partners and teams", "Ask headquarters for new accounts"] };
  if (role === "director") return {
    scope: `Everything in every ${dept} under your unit, plus ${wider}.`,
    can: ["Everything a head can do, for every department below you", "Add and rename units and departments", "View the activity log of your unit", "Ask headquarters for new accounts"] };
  return { scope: "Everything in the organisation.",
    can: ["Create accounts and decide account requests", "Manage the whole structure, people and projects", "Rename the organisation, its titles and emblem", "View the full activity log"] };
}

const OUTCOME: Record<string, string> = { answered: "Answered", restricted: "Restricted", no_match: "Nothing found", general: "General knowledge", guard_blocked: "Withheld by check", listing: "Listed shared files" };
const SCOPE: Record<string, string> = { own: "your questions", department: "your department", unit: "your unit", organisation: "the organisation" };
const day = (iso: string) => new Date(iso + "T00:00:00").toLocaleDateString([], { day: "numeric", month: "short" });

export default function Home({ me, go }: { me: api.Me; go: Go }) {
  const p = useProfile();
  const mine = about(p, me.role);
  const [data, setData] = useState<api.Dashboard | null>(null);
  const [starters, setStarters] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.get<api.Dashboard>("/dashboard").then(setData).catch(e => setErr(errMsg(e)));
    api.get<{ suggestions: string[] }>("/chat/suggestions").then(r => setStarters(r.suggestions)).catch(() => {});
  }, []);

  const manager = me.role !== "employee";
  const readable = data?.documents_by_level.reduce((a, x) => a + x.count, 0);
  const tiles: { label: string; value?: number; icon: string; tab: Tab; section?: string }[] = [
    { label: manager ? "Documents you manage" : "Documents in your department", value: readable, icon: "doc", tab: "upload" },
    ...(data?.totals ? [{ label: `${p.unit_department}s`, value: data.totals.departments, icon: "org", tab: "explore" as Tab },
      { label: "People", value: data.totals.people, icon: "user", tab: "admin" as Tab, section: "people" },
      { label: "Projects", value: data.totals.projects, icon: "target", tab: "explore" as Tab }]
      : [{ label: "Your open requests", value: data?.pending.my_requests, icon: "send", tab: "access" as Tab, section: "mine" }]),
  ];
  const todo: { text: string; tab: Tab; section?: string }[] = [];
  const n = (x: number, one: string, many: string) => `${x} ${x === 1 ? one : many}`;
  if (data) {
    if (data.pending.access_requests) todo.push({ text: `${n(data.pending.access_requests, "access request", "access requests")} waiting for a decision`, tab: "access", section: "decide" });
    if (data.pending.cowork) todo.push({ text: `${n(data.pending.cowork, "co-working invitation or request", "co-working invitations or requests")} waiting for your answer`, tab: "access", section: "decide" });
    if (data.pending.account_requests) todo.push({ text: me.role === "hq" ? `${n(data.pending.account_requests, "account request", "account requests")} waiting for you` : `${n(data.pending.account_requests, "account request", "account requests")} of yours not yet decided`, tab: "admin", section: "accounts" });
    if (data.pending.my_requests) todo.push({ text: `${n(data.pending.my_requests, "access request", "access requests")} of yours still open`, tab: "access", section: "mine" });
  }

  // On a laptop screen or larger the dashboard fills the window exactly; each box scrolls by itself if it must.
  return (
    <div className="flex flex-col gap-3 fit:h-full">
      <div className="on-dark shrink-0 rounded-xl border-b-2 border-mark bg-ink-900 px-4 py-3 text-white sm:px-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:gap-6">
          <div className="min-w-0 lg:max-w-[45%]">
            <h1 className="truncate font-display text-xl sm:text-2xl" title={me.full_name || me.username}>Welcome, {me.full_name || me.username}</h1>
            <p className="truncate text-xs text-slate-300">{[personTitle(p, me), me.unit_name, me.dept_name].filter(Boolean).join("  |  ")}</p>
          </div>
          <form onSubmit={e => { e.preventDefault(); if (question.trim()) go("chat", { ask: question.trim() }); }} className="flex min-w-0 flex-1 gap-2">
            <input value={question} onChange={e => setQuestion(e.target.value)} placeholder={`Ask ${BOT_NAME} a question`} aria-label="Ask a question" maxLength={2000}
              className="min-w-0 flex-1 rounded border-0 bg-white px-3 py-2 text-sm text-[#1c2433] placeholder:text-[#6b7280]" />
            <button className="inline-flex items-center gap-2 rounded border border-mark px-3 py-2 text-sm font-medium text-white hover:bg-ink-800"><Icon name="send" /><span className="hidden sm:inline">Ask</span></button>
          </form>
        </div>
        {!!starters.length && <div className="mt-2.5 flex flex-wrap gap-2 fit:max-h-[26px] fit:overflow-hidden">{starters.map(s => <button key={s} onClick={() => go("chat", { ask: s })} className="rounded-full border border-ink-700 px-3 py-1 text-left text-xs text-slate-200 hover:bg-ink-800">{s}</button>)}</div>}
      </div>
      <ErrorBox msg={err} />

      <div className={`grid shrink-0 grid-cols-2 gap-3 ${tiles.length > 2 ? "lg:grid-cols-4" : ""}`}>
        {tiles.map(t => (
          <button key={t.label} onClick={() => go(t.tab, t.section ? { section: t.section } : undefined)} className="flex items-center justify-between gap-3 rounded-xl border border-slate-200 bg-surface px-4 py-2.5 text-left transition-colors hover:border-brand-400">
            <span className="min-w-0">
              {data ? <span className="block text-2xl leading-tight text-slate-900">{t.value ?? 0}</span> : <Skeleton rows={1} className="my-1.5 w-10" />}
              <span className="block truncate text-xs text-slate-500">{t.label}</span>
            </span>
            <Icon name={t.icon} className="h-5 w-5 shrink-0 text-slate-400" />
          </button>))}
      </div>

      <div className="grid gap-3 lg:grid-cols-2 fit:min-h-0 fit:flex-1 fit:grid-cols-3 fit:grid-rows-2">
        <Panel title="Needs attention">
          {!data ? <Skeleton /> : !todo.length ? <Empty icon="check" text="Nothing is waiting for you." /> :
            <ul className="space-y-2">{todo.map(t => <li key={t.text}><button onClick={() => go(t.tab, t.section ? { section: t.section } : undefined)} className="flex w-full items-center justify-between gap-3 rounded border border-slate-200 px-3 py-2 text-left text-[13px] text-slate-700 hover:border-brand-400 hover:bg-brand-50">{t.text}<Icon name="chevron" /></button></li>)}</ul>}
        </Panel>
        <Panel title={`Questions, last 14 days${data ? ` (${SCOPE[data.scope]})` : ""}`}>
          {!data ? <Skeleton rows={5} /> : <Columns unit="questions" data={data.activity.map(a => ({ label: day(a.day), value: a.questions }))} />}
        </Panel>
        <Panel title="How questions ended (30 days)">
          {!data ? <Skeleton rows={4} /> : !data.outcomes.length ? <Empty icon="chat" text="No questions yet." /> :
            <Bars rows={data.outcomes.map(o => ({ label: OUTCOME[o.status] ?? o.status, value: o.count }))} />}
        </Panel>
        <Panel title={manager ? "Documents you manage, by highest level" : "Department documents, by highest level"}>
          {!data ? <Skeleton rows={4} /> : !data.documents_by_level.length ? <Empty icon="doc" text="No documents yet. Upload one under Documents." /> :
            <Bars rows={api.LEVELS.filter(l => data.documents_by_level.some(x => x.level === l)).map(l => ({ label: levelLabel(p, l), value: data.documents_by_level.find(x => x.level === l)!.count }))} />}
        </Panel>
        <Panel title="Your recent conversations">
          {!data ? <Skeleton rows={4} /> : !data.recent.length ? <Empty icon="chat" text="Ask your first question above." /> :
            <ul>{data.recent.map(r => <li key={r.session_id} className="border-b border-slate-200 last:border-0"><button onClick={() => go("chat", { session: r.session_id })} className="flex w-full items-baseline justify-between gap-3 py-1.5 text-left text-[13px] text-slate-700 hover:text-brand-700"><span className="min-w-0 truncate">{r.title ?? "(empty)"}</span><span className="shrink-0 text-[11px] text-slate-500">{fmt(r.at)}</span></button></li>)}</ul>}
        </Panel>
        <Panel title="What you can see and do">
          <p className="text-[13px] leading-snug text-slate-600">{mine.scope}</p>
          <ul className="mt-2 space-y-1">{mine.can.map(c => <li key={c} className="flex items-start gap-2 text-[13px] leading-snug text-slate-600"><span className="mt-0.5 text-brand-600"><Icon name="check" className="h-3.5 w-3.5" /></span>{c}</li>)}</ul>
        </Panel>
      </div>
    </div>
  );
}

const Panel = ({ title, children }: { title: string; children: React.ReactNode }) => (
  <section className="flex min-h-0 flex-col rounded-xl border border-slate-200 bg-surface px-4 pb-3 pt-3">
    <h2 className="mb-2 truncate border-b border-slate-200 pb-2 font-display text-[15px] text-slate-900" title={title}>{title}</h2>
    <div className="min-h-0 flex-1 overflow-y-auto">{children}</div>
  </section>
);
