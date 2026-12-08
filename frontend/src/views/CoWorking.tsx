import { useEffect, useState } from "react";
import * as api from "../api";
import { pathOf } from "../components/orgshape";
import { managedDepartments, OrgPicker } from "../components/Pickers";
import { Badge, Button, Captioned, Card, Empty, ErrorBox, Field, Icon, Input, LevelBadge, NewTag, Ok, Select, StatusBadge, errMsg, fmt, levelLabel } from "../components/ui";
import { useProfile, type Profile } from "../profile";

/* Co-working between departments on a project. The server decides who may invite, ask, answer and end; these screens
 * only offer what it said the person can do. */

const lower = (p: Profile) => p.unit_department.toLowerCase();
const offer = (p: Profile, level: string | null) => level
  ? `With the project's other documents up to ${levelLabel(p, level)} level.`
  : "Only documents marked “share with project partners”.";

function sentence(x: api.CoworkItem) {
  if (x.kind === "end") return <>Co-working of <b>{x.department}</b> on “{x.project}” was ended</>;
  if (x.kind === "request") return <><b>{x.department}</b> asked to co-work on “{x.project}”, led by {x.owner}</>;
  if (x.status === "accepted" && x.asked_by === x.decided_by_name) return <><b>{x.department}</b> was added to “{x.project}”, led by {x.owner}</>;
  return <><b>{x.owner}</b> invited <b>{x.department}</b> to co-work on “{x.project}”</>;
}

function useRunner(after: () => void) {
  const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>, msg: string) => {
    setErr(null); setOk(null);
    try { await f(); setOk(msg); } catch (e) { setErr(errMsg(e)); }
    after();
  };
  return { err, ok, run, setErr, messages: <><ErrorBox msg={err} /><Ok msg={ok} /></> };
}

/* ------------------------------------------------------------------ waiting for the person's answer */
export function Decisions({ stamp, onChanged }: { stamp: number; onChanged: () => void }) {
  const [items, setItems] = useState<api.CoworkItem[]>([]);
  const load = () => api.get<api.CoworkItem[]>("/cowork/requests").then(x => setItems(x.filter(i => i.can_decide))).catch(e => r.setErr(errMsg(e)));
  const r = useRunner(() => { load(); onChanged(); });
  useEffect(() => { load(); }, [stamp]);
  if (!items.length) return <>{r.messages}</>;
  return <div className="space-y-3">{r.messages}
    <Card title={`Co-working waiting for your answer (${items.length})`}>
      {items.map(x => <Answer key={x.id} item={x} onAnswer={(body, msg) => r.run(() => api.post(`/cowork/requests/${x.id}/decide`, body), msg)} />)}
    </Card></div>;
}

function Answer({ item, onAnswer }: { item: api.CoworkItem; onAnswer: (body: object, msg: string) => void }) {
  const p = useProfile();
  const [note, setNote] = useState(""); const [level, setLevel] = useState("");
  const request = item.kind === "request";
  return (
    <div className="space-y-1.5 border-t border-slate-100 py-3 text-sm first:border-0 first:pt-0">
      <div>{sentence(item)}</div>
      {item.message && <div className="text-slate-600">"{item.message}"</div>}
      <div className="text-xs text-slate-500">{item.asked_by && `Sent by ${item.asked_by}, `}{fmt(item.created_at)}{!request && `. ${offer(p, item.offer_level)}`}</div>
      <div className="grid items-end gap-2 rounded bg-slate-50 p-2 md:grid-cols-3">
        {request && <Field label="What they may read"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value)}>
          <option value="">only documents marked for partners</option>
          <option value="internal">also other project documents up to {levelLabel(p, "internal")}</option>
          <option value="confidential">also other project documents up to {levelLabel(p, "confidential")}</option></Select></Field>}
        <div className={request ? "" : "md:col-span-2"}><Field label="Note (optional)"><Input value={note} maxLength={500} onChange={e => setNote(e.target.value)} /></Field></div>
        <div className="flex gap-2">
          <Button onClick={() => onAnswer({ accept: true, level: request && level ? level : null, note: note || null }, "Accepted. The co-working has started.")}>{request ? "Approve" : "Accept"}</Button>
          <Button variant="danger" onClick={() => onAnswer({ accept: false, note: note || null }, "Declined.")}>Decline</Button>
        </div>
      </div>
    </div>);
}

/* ------------------------------------------------------------------ the co-working tab */
export default function CoWorking({ me, stamp, since, onChanged }: { me: api.Me; stamp: number; since: string | null; onChanged: () => void }) {
  const p = useProfile();
  const manager = me.role !== "employee";
  const [joint, setJoint] = useState<api.JointProject[] | null>(null);
  const [own, setOwn] = useState<api.OwnProject[]>([]);
  const [open, setOpen] = useState<api.OpenProject[]>([]);
  const [items, setItems] = useState<api.CoworkItem[]>([]);
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [everyone, setEveryone] = useState<api.Branch[]>([]);

  const load = () => {
    const fail = (e: unknown) => r.setErr(errMsg(e));
    api.get<api.JointProject[]>("/joint-projects").then(setJoint).catch(fail);
    if (!manager) return;
    api.get<api.OwnProject[]>("/cowork/projects").then(setOwn).catch(fail);
    api.get<api.OpenProject[]>("/cowork/open").then(setOpen).catch(fail);
    api.get<api.CoworkItem[]>("/cowork/requests").then(setItems).catch(fail);
  };
  const r = useRunner(() => { load(); onChanged(); });
  useEffect(() => { load(); }, [stamp]);
  useEffect(() => {
    if (!manager) return;
    api.get<api.Branch[]>("/org/tree").then(setTree).catch(() => {});
    api.get<api.Branch[]>("/org/directory").then(setEveryone).catch(() => {});
  }, []);
  const mine = managedDepartments(tree, me);
  const units = everyone.length ? everyone : tree;
  const names = new Map(units.flatMap(u => u.departments.map(d => [d.id, `${pathOf(u, units)} / ${d.name}`] as const)));

  return (
    <div className="space-y-4">
      {r.messages}
      <Card title="Joint projects you take part in">
        {joint && !joint.length && <Empty icon="share" text={`No joint projects yet.${manager ? "" : ` Your head of ${lower(p)} can start co-working.`}`} />}
        <div className="grid gap-3 xl:grid-cols-2">{joint?.map(j => <Joint key={j.id} project={j} run={r.run} />)}</div>
      </Card>

      {manager && <Card title={`Projects you lead (${own.length})`}>
        {!own.length && <Empty icon="target" text={`Your ${lower(p)} does not lead a project yet. New projects are added in Administration.`} />}
        {own.map(o => <Lead key={o.id} project={o} everyone={everyone} mine={mine} waiting={items.filter(i => i.project_id === o.id && i.status === "open" && i.kind === "invite")} run={r.run} />)}
      </Card>}

      {manager && <Card title="Projects open to co-working elsewhere">
        {!open.length && <Empty icon="search" text="No other project is open to co-working at the moment." />}
        {open.map(o => <Opening key={o.id} project={o} mine={[...mine].filter(d => d !== o.owner_dept_id)} names={names} run={r.run} />)}
      </Card>}

      {manager && !!items.length && <Card title="Invitations and requests">
        {items.slice(0, 40).map(x => (
          <div key={x.id} className="flex flex-wrap items-start justify-between gap-2 border-t border-slate-100 py-2.5 text-sm first:border-0 first:pt-0">
            <div className="min-w-0 flex-1">
              <div>{sentence(x)}<NewTag at={x.decided_at} since={since} /></div>
              {x.message && <div className="text-slate-600">"{x.message}"</div>}
              <div className="text-xs text-slate-500">{fmt(x.created_at)}{x.status !== "open" && x.decided_by_name && ` | ${x.status} by ${x.decided_by_name}`}{x.decision_note && ` | note: ${x.decision_note}`}{x.can_decide && " | waiting for your answer, see To decide"}</div>
            </div>
            <StatusBadge status={x.status} />
            {x.can_withdraw && !x.can_decide && <button className="text-xs text-rose-700 underline" onClick={() => r.run(() => api.post(`/cowork/requests/${x.id}/withdraw`), "Withdrawn.")}>withdraw</button>}
          </div>))}
      </Card>}
    </div>);
}

type Run = (f: () => Promise<unknown>, msg: string) => Promise<void>;
const PART = { owner: "your project", partner: "you are a partner", member: "you are on the team" };

/** One joint project: who takes part, what the person can read of each share, and what can be done about it. */
function Joint({ project, run }: { project: api.JointProject; run: Run }) {
  const p = useProfile();
  const [asking, setAsking] = useState<string | null>(null); const [reason, setReason] = useState("");
  const [giving, setGiving] = useState(false);
  const [from, setFrom] = useState(""); const [to, setTo] = useState(""); const [level, setLevel] = useState<api.LevelName>("internal");
  const owner = project.departments.find(d => d.owner);
  const managesOwner = !!owner && project.share_from.includes(owner.id);
  const giver = from || project.share_from[0] || "";
  const receivers = project.departments.filter(d => d.id !== giver);
  const receiver = receivers.some(d => d.id === to) ? to : receivers[0]?.id ?? "";

  const ask = (dept: string) => { run(() => api.post("/access-requests/project", { project_id: project.id, dept_id: dept, reason: reason || null }), "Request sent. Follow it under My requests."); setAsking(null); setReason(""); };
  const end = (d: api.JointDept) => {
    if (!confirm(`End the co-working of ${d.name} on “${project.name}”? All access that came with it stops immediately.`)) return;
    run(() => api.del(`/projects/${project.id}/partners/${d.id}`), "Co-working ended.");
  };

  return (
    <section className="rounded-lg border border-slate-200 p-3">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2"><h3 className="min-w-0 font-medium text-slate-900">{project.name}</h3><Badge tone="brand">{PART[project.your_part]}</Badge></div>
      <ul className="space-y-2">{project.departments.map(d => (
        <li key={d.id} className="border-t border-slate-100 pt-2 text-sm">
          <div className="flex flex-wrap items-baseline justify-between gap-x-2"><span className="min-w-0">{d.name}{d.owner && <span className="text-xs text-slate-500"> (leads)</span>}</span>
            <span className="flex gap-3 text-xs">
              {!d.yours && (d.requested ? <span className="text-amber-700">access requested</span>
                : <button className="text-brand-700 underline" onClick={() => { setAsking(d.id); setReason(""); }}>request access</button>)}
              {!d.owner && (managesOwner || project.share_from.includes(d.id)) && <button className="text-rose-700 underline" onClick={() => end(d)}>{d.yours && !managesOwner ? "leave project" : "end co-working"}</button>}
            </span></div>
          <div className="text-xs text-slate-500">{d.yours ? `Your ${lower(p)}`
            : d.granted_level || d.partner_documents
              ? <>You can read{d.partner_documents && " documents shared with partners"}{d.partner_documents && d.granted_level && " and"}{d.granted_level && <> documents given to you <LevelBadge level={d.granted_level} /></>}</>
              : "Nothing shared with you yet"}</div>
          {asking === d.id && <div className="mt-1.5 flex gap-2"><Input autoFocus placeholder="Why do you need it? (optional)" aria-label="Reason" value={reason} maxLength={500} onChange={e => setReason(e.target.value)} onKeyDown={e => e.key === "Enter" && ask(d.id)} />
            <Button className="!py-1" onClick={() => ask(d.id)}>Send</Button><Button variant="ghost" className="!py-1" onClick={() => setAsking(null)}>Cancel</Button></div>}
        </li>))}</ul>

      {!!project.share_from.length && <div className="mt-2 border-t border-slate-100 pt-2">
        {project.shared.map(s => <div key={s.grant_id} className="flex flex-wrap items-center justify-between gap-2 py-1 text-xs text-slate-600">
          <span className="min-w-0">{s.from} gave {s.to} <LevelBadge level={s.level} />{s.expires_at && ` until ${fmt(s.expires_at)}`}</span>
          <button className="text-rose-700 underline" onClick={() => confirm("Revoke this access? It ends immediately.") && run(() => api.post(`/grants/${s.grant_id}/revoke`), "Access revoked.")}>revoke</button></div>)}
        {!giving ? <Button variant="ghost" className="mt-1 !py-1 !text-xs" onClick={() => setGiving(true)}>Give access to this project's documents</Button>
          : <div className="mt-1.5 grid items-end gap-2 rounded bg-slate-50 p-2 sm:grid-cols-2">
            {project.share_from.length > 1 && <Field label="From"><Select className="w-full" value={giver} onChange={e => setFrom(e.target.value)}>{project.departments.filter(d => project.share_from.includes(d.id)).map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>}
            <Field label="To"><Select className="w-full" value={receiver} onChange={e => setTo(e.target.value)}>{receivers.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}</Select></Field>
            <Field label="Up to level"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value as api.LevelName)}>{api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></Field>
            <div className="flex gap-2"><Button className="!py-1.5" disabled={!receiver} onClick={() => { run(() => api.post("/grants", { grantor_dept_id: giver, grantee_type: "dept", grantee_id: receiver, project_id: project.id, max_level: level }), "Access given."); setGiving(false); }}>Give access</Button>
              <Button variant="ghost" className="!py-1.5" onClick={() => setGiving(false)}>Cancel</Button></div>
          </div>}
      </div>}
    </section>);
}

/** A project the person's department leads: invite a department, or open it to requests from others. */
function Lead({ project, everyone, mine, waiting, run }: { project: api.OwnProject; everyone: api.Branch[]; mine: Set<string>; waiting: api.CoworkItem[]; run: Run }) {
  const p = useProfile();
  const [show, setShow] = useState(false);
  const [dept, setDept] = useState(""); const [level, setLevel] = useState(""); const [message, setMessage] = useState("");
  const [open, setOpen] = useState(project.open); const [summary, setSummary] = useState(project.summary ?? "");
  useEffect(() => { setOpen(project.open); setSummary(project.summary ?? ""); }, [project.open, project.summary]);
  const direct = mine.has(dept);
  const taken = [project.owner_dept_id, ...project.partners.map(x => x.id), ...waiting.map(x => x.dept_id)];
  const changed = open !== project.open || summary.trim() !== (project.summary ?? "");
  const invite = () => {
    run(() => api.post("/cowork/invite", { project_id: project.id, dept_id: dept, offer_level: level || null, message: message || null }),
      direct ? "Partner added." : "Invitation sent. They become partners once they accept.");
    setDept(""); setMessage(""); setLevel("");
  };

  return (
    <div className="border-t border-slate-100 py-2.5 first:border-0 first:pt-0">
      <button className="flex w-full flex-wrap items-center justify-between gap-2 text-left" aria-expanded={show} onClick={() => setShow(!show)}>
        <span className="min-w-0"><span className="block text-sm font-medium text-slate-800">{project.name}</span>
          <span className="block text-xs text-slate-500">{project.partners.length ? `Partners: ${project.partners.map(x => x.name).join(", ")}` : "No partners"}{!!waiting.length && ` | invited, waiting: ${waiting.map(x => x.department).join(", ")}`}</span></span>
        <span className="flex items-center gap-2">{project.open && <Badge tone="green">open to co-working</Badge>}<Icon name="chevron" className={`h-4 w-4 text-slate-400 ${show ? "rotate-90" : ""}`} /></span>
      </button>
      {show && <div className="mt-2 grid gap-3 lg:grid-cols-2">
        <div className="space-y-2 rounded bg-slate-50 p-3">
          <h4 className="text-sm font-medium text-slate-800">Invite a {lower(p)}</h4>
          <Captioned label="Which one"><OrgPicker tree={everyone} what="department" full exclude={taken} value={dept} onChange={setDept} /></Captioned>
          <Field label="What they may read"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value)}>
            <option value="">only documents marked for partners</option>
            <option value="internal">also other project documents up to {levelLabel(p, "internal")}</option>
            <option value="confidential">also other project documents up to {levelLabel(p, "confidential")}</option></Select></Field>
          <Field label="Message (optional)"><Input value={message} maxLength={500} onChange={e => setMessage(e.target.value)} /></Field>
          <Button disabled={!dept} onClick={invite}>{direct ? "Add as partner" : "Send invitation"}</Button>
        </div>
        <div className="space-y-2 rounded bg-slate-50 p-3">
          <h4 className="text-sm font-medium text-slate-800">Let others ask to join</h4>
          <label className="flex items-start gap-2 text-sm text-slate-700"><input type="checkbox" className="mt-1" checked={open} onChange={e => setOpen(e.target.checked)} /><span>Open to co-working</span></label>
          <p className="text-xs text-slate-500">Heads of other {lower(p)}s then see the project name, your {lower(p)} and this summary. Nothing else, and no documents.</p>
          <Field label="Summary others will see"><textarea className="w-full rounded-lg border border-slate-200 bg-surface px-3 py-2 text-sm" rows={3} maxLength={500} value={summary} onChange={e => setSummary(e.target.value)} /></Field>
          <Button variant="ghost" disabled={!changed || (open && !summary.trim())} onClick={() => run(() => api.put(`/cowork/projects/${project.id}`, { open, summary: summary.trim() || null }), open ? "Saved. The project is open to co-working." : "Saved.")}>Save</Button>
        </div>
      </div>}
    </div>);
}

/** Another department's project that is open to co-working. */
function Opening({ project, mine, names, run }: { project: api.OpenProject; mine: string[]; names: Map<string, string>; run: Run }) {
  const p = useProfile();
  const [show, setShow] = useState(false); const [dept, setDept] = useState(""); const [message, setMessage] = useState("");
  const free = mine.filter(d => !project.waiting.includes(d));
  const chosen = dept || (free.length === 1 ? free[0] : "");
  const allowed = new Set(free);
  const [tree, setTree] = useState<api.Branch[]>([]);
  useEffect(() => { if (show && free.length > 1 && !tree.length) api.get<api.Branch[]>("/org/directory").then(setTree).catch(() => {}); }, [show]);

  return (
    <div className="border-t border-slate-100 py-2.5 text-sm first:border-0 first:pt-0">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1"><div className="font-medium text-slate-800">{project.name}</div><div className="text-xs text-slate-500">Led by {project.owner}</div>
          {project.summary && <div className="mt-0.5 text-slate-600">{project.summary}</div>}
          {!!project.waiting.length && <div className="mt-0.5 text-xs text-amber-700">Request sent for {project.waiting.map(d => names.get(d) ?? `your ${lower(p)}`).join(", ")}</div>}</div>
        {!!free.length && !show && <Button variant="ghost" className="!py-1" onClick={() => setShow(true)}>Ask to co-work</Button>}
      </div>
      {show && !!free.length && <div className="mt-2 grid items-end gap-2 rounded bg-slate-50 p-2 md:grid-cols-[1fr_2fr_auto]">
        {free.length > 1 ? <Captioned label={`For which ${lower(p)}`}><OrgPicker tree={tree} what="department" full only={allowed} value={dept} onChange={setDept} /></Captioned>
          : <div className="self-center text-xs text-slate-600">For {names.get(free[0]) ?? `your ${lower(p)}`}</div>}
        <Field label="Why do you want to co-work?"><Input autoFocus value={message} maxLength={500} onChange={e => setMessage(e.target.value)} /></Field>
        <div className="flex gap-2"><Button disabled={!chosen || message.trim().length < 3} onClick={() => { run(() => api.post("/cowork/request", { project_id: project.id, dept_id: chosen, message: message.trim() }), "Request sent. The leading head decides."); setShow(false); setMessage(""); }}>Send request</Button>
          <Button variant="ghost" onClick={() => setShow(false)}>Cancel</Button></div>
      </div>}
    </div>);
}
