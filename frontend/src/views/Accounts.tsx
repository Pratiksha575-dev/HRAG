import { useEffect, useState } from "react";
import * as api from "../api";
import { OrgPicker } from "../components/Pickers";
import { Button, Captioned, Card, Empty, ErrorBox, Field, Input, Ok, PasswordInput, Select, StatusBadge, errMsg, fmt, newPassword, roleTitle } from "../components/ui";
import { useProfile } from "../profile";

/* Accounts are created by headquarters. Directors and department heads ask for them here. */

export interface Handover { username: string; password: string }
interface Req { id: string; status: string; full_name: string; designation: string | null; username: string | null; role: api.Role; note: string | null; created_at: string; decided_at: string | null; decision_note: string | null; created_username: string | null; requester: string; unit_name: string | null; dept_name: string | null }

export const suggestUsername = (full: string) => full.toLowerCase().replace(/^(dr|mr|mrs|ms|prof)\.?\s+/, "").replace(/[^a-z0-9]+/g, ".").replace(/^\.+|\.+$/g, "");
const validName = (u: string) => /^[A-Za-z0-9_.-]{3,64}$/.test(u);

/** Shown once, right after headquarters sets a password: nobody can read it back later. */
export function Credentials({ data, onClose }: { data: Handover | null; onClose: () => void }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => setCopied(false), [data]);
  if (!data) return null;
  const copy = async () => { try { await navigator.clipboard.writeText(`Sign-in name: ${data.username}\nPassword: ${data.password}`); setCopied(true); } catch { /* copy by hand */ } };
  return <div className="rounded-xl border-2 border-mark bg-surface p-4 text-sm">
    <p className="font-display text-base text-slate-900">Hand these to the person now</p>
    <p className="mt-2">Sign-in name: <b className="font-mono">{data.username}</b></p>
    <p>Password: <b className="font-mono">{data.password}</b></p>
    <p className="mt-1 text-xs text-slate-500">The password is not stored in readable form, so it cannot be shown again. If it is lost, set a new one.</p>
    <div className="mt-3 flex gap-2"><Button onClick={copy}>{copied ? "Copied" : "Copy"}</Button><Button variant="ghost" onClick={onClose}>Done</Button></div>
  </div>;
}

/** Password box for headquarters: type one or generate one, and decide whether it is temporary. */
export function SetPassword({ value, onChange, requireChange, onRequireChange, label = "First password (8+)" }:
  { value: string; onChange: (v: string) => void; requireChange: boolean; onRequireChange: (v: boolean) => void; label?: string }) {
  return <div>
    <Field label={label}><PasswordInput value={value} onChange={e => onChange(e.target.value)} autoComplete="new-password" /></Field>
    <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
      <button type="button" className="font-medium text-brand-600 underline" onClick={() => onChange(newPassword())}>Generate</button>
      <label className="flex items-center gap-1.5 text-slate-600"><input type="checkbox" checked={requireChange} onChange={e => onRequireChange(e.target.checked)} /> must change it at first sign-in</label>
    </div>
  </div>;
}

/** Create an account (headquarters) or ask headquarters for one (directors and department heads). */
export function AccountForm({ me, tree, onDone }: { me: api.Me; tree: api.Branch[]; onDone: (handover: Handover | null) => void }) {
  const p = useProfile();
  const hq = me.role === "hq";
  const roles: api.Role[] = hq ? ["employee", "hod", "director", "hq"] : me.role === "director" ? ["employee", "hod", "director"] : ["employee"];
  const [full, setFull] = useState(""); const [title, setTitle] = useState(""); const [username, setUsername] = useState(""); const [typed, setTyped] = useState(false);
  const [role, setRole] = useState<api.Role>("employee"); const [dept, setDept] = useState(""); const [unit, setUnit] = useState("");
  const [password, setPassword] = useState(""); const [requireChange, setRequireChange] = useState(true); const [note, setNote] = useState("");
  const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState<string | null>(null);
  const units = tree.filter(b => hq || b.id !== me.branch_id);
  const name = typed ? username : suggestUsername(full);
  const label = (r: api.Role) => r === "director" ? "Head of a unit" : p[`role_${r}`];
  const needsDept = role === "employee" || role === "hod";
  const ready = full.trim().length >= 2 && (!needsDept || !!dept) && (role !== "director" || !!unit)
    && (hq ? validName(name) && password.length >= 8 : !name || validName(name));
  const submit = async () => {
    setErr(null); setOk(null);
    const place = needsDept ? { dept_id: dept } : role === "director" ? { branch_id: unit } : {};
    const person = { role, full_name: full.trim(), designation: title.trim() || null, ...place };
    try {
      if (hq) await api.post("/org/users", { ...person, username: name, password, require_change: requireChange });
      else await api.post("/account-requests", { ...person, username: name || null, note: note.trim() || null });
      const handover = hq ? { username: name, password } : null;
      if (!hq) setOk("Request sent to headquarters.");
      setFull(""); setTitle(""); setUsername(""); setTyped(false); setPassword(""); setNote("");
      onDone(handover);
    } catch (e) { setErr(errMsg(e)); }
  };
  return <div className="space-y-3">
    <div className="grid items-start gap-3 md:grid-cols-3">
      <Field label="Full name"><Input value={full} onChange={e => setFull(e.target.value)} /></Field>
      <Field label="Job title (optional)"><Input value={title} onChange={e => setTitle(e.target.value)} /></Field>
      <Field label={hq ? "Sign-in name" : "Preferred sign-in name (optional)"}><Input value={name} onChange={e => { setUsername(e.target.value); setTyped(true); }} /></Field>
      <Field label="Role"><Select className="w-full" value={role} onChange={e => setRole(e.target.value as api.Role)}>{roles.map(r => <option key={r} value={r}>{label(r)}</option>)}</Select></Field>
      {needsDept ? <Captioned label={p.unit_department}><OrgPicker tree={tree} what="department" value={dept} onChange={setDept} /></Captioned>
        : role === "director" ? <Captioned label="Unit"><OrgPicker tree={tree} what="unit" only={new Set(units.map(x => x.id))} value={unit} onChange={setUnit} /></Captioned> : <div />}
      {hq ? <SetPassword value={password} onChange={setPassword} requireChange={requireChange} onRequireChange={setRequireChange} />
        : <Field label="Note to headquarters (optional)"><Input value={note} onChange={e => setNote(e.target.value)} maxLength={500} /></Field>}
    </div>
    <ErrorBox msg={err} /><Ok msg={ok} />
    <Button disabled={!ready} onClick={submit}>{hq ? "Create account" : "Send request"}</Button>
  </div>;
}

/** Headquarters decides the open requests; everyone else follows the ones they sent. */
export function AccountRequests({ me, version, onDecided }: { me: api.Me; version: number; onDecided: (handover: Handover | null) => void }) {
  const p = useProfile();
  const hq = me.role === "hq";
  const [rows, setRows] = useState<Req[]>([]); const [open, setOpen] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const load = () => api.get<Req[]>("/account-requests").then(setRows).catch(e => setErr(errMsg(e)));
  useEffect(() => { load(); }, [version]);
  const act = async (id: string, what: "approve" | "reject", body: object, handover: Handover | null) => {
    setErr(null);
    try { await api.post(`/account-requests/${id}/${what}`, body); setOpen(null); await load(); onDecided(handover); } catch (e) { setErr(errMsg(e)); }
  };
  const waiting = rows.filter(r => r.status === "open").length;
  return <Card title={hq ? `Account requests (${waiting} waiting)` : "Your account requests"}>
    <ErrorBox msg={err} />
    {rows.length === 0 && <Empty icon="user" text={hq ? "No one has asked for an account." : "You have not asked for any accounts."} />}
    {rows.slice(0, 50).map(r => <div key={r.id} className="border-b border-slate-200 py-3 text-sm last:border-0">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span><b>{r.full_name}</b>{r.designation && ` (${r.designation})`} - {roleTitle(p, { role: r.role })}, {[r.unit_name, r.dept_name].filter(Boolean).join(" / ")}</span>
        <StatusBadge status={r.status} /></div>
      <div className="text-xs text-slate-500">{hq && `asked by ${r.requester} - `}{fmt(r.created_at)}{r.note && ` - "${r.note}"`}
        {r.created_username && ` - sign-in name: ${r.created_username}`}{r.decision_note && ` - reply: ${r.decision_note}`}</div>
      {hq && r.status === "open" && (open === r.id ? <Decide r={r} onApprove={(b, h) => act(r.id, "approve", b, h)} onReject={note => act(r.id, "reject", { note: note || null }, null)} />
        : <Button variant="ghost" className="mt-2" onClick={() => setOpen(r.id)}>Decide</Button>)}
    </div>)}
  </Card>;
}

function Decide({ r, onApprove, onReject }: { r: Req; onApprove: (b: object, h: Handover) => void; onReject: (note: string) => void }) {
  const [username, setUsername] = useState(r.username ?? suggestUsername(r.full_name));
  const [password, setPassword] = useState(newPassword()); const [requireChange, setRequireChange] = useState(true); const [note, setNote] = useState("");
  return <div className="mt-2 grid items-start gap-3 rounded-xl bg-slate-100 p-3 md:grid-cols-3">
    <Field label="Sign-in name"><Input value={username} onChange={e => setUsername(e.target.value)} /></Field>
    <SetPassword value={password} onChange={setPassword} requireChange={requireChange} onRequireChange={setRequireChange} />
    <Field label="Reply (optional)"><Input value={note} onChange={e => setNote(e.target.value)} maxLength={500} /></Field>
    <div className="flex gap-2 md:col-span-3">
      <Button disabled={!validName(username) || password.length < 8} onClick={() => onApprove({ username, password, require_change: requireChange, note: note || null }, { username, password })}>Create the account</Button>
      <Button variant="danger" onClick={() => onReject(note)}>Reject</Button></div>
  </div>;
}
