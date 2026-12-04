import { useEffect, useState } from "react";
import * as api from "../../api";
import { OrgPicker } from "../../components/Pickers";
import Sheet from "../../components/Sheet";
import { Avatar, Badge, Button, Card, Field, Icon, Input, roleTitle } from "../../components/ui";
import { useProfile } from "../../profile";
import { SetPassword, type Handover } from "../Accounts";
import { deptLabels, type Run, type User } from "./types";

const PAGE = 40;

export default function People({ me, tree, users, run, search, onSearch, onHandover, onNew }:
  { me: api.Me; tree: api.Branch[]; users: User[]; run: Run; search: string; onSearch: (v: string) => void; onHandover: (h: Handover | null) => void; onNew: () => void }) {
  const p = useProfile();
  const [dept, setDept] = useState("");
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => setPage(0), [search, dept]);

  const depts = deptLabels(tree);
  const unit = (id: string | null) => tree.find(b => b.id === id);
  const where = (u: User) => (u.dept_id ? depts.get(u.dept_id) : unit(u.branch_id)?.name) ?? "";
  const title = (u: User) => roleTitle(p, { role: u.role, unit_kind: unit(u.branch_id)?.kind });
  const words = search.toLowerCase().split(/\s+/).filter(Boolean);
  const found = users.filter(u => (!dept || u.dept_id === dept) && words.every(w => `${u.username} ${u.full_name ?? ""} ${u.designation ?? ""} ${where(u)}`.toLowerCase().includes(w)));
  const pages = Math.max(1, Math.ceil(found.length / PAGE));
  const picked = users.find(u => u.id === open);

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="min-w-[12rem] flex-1 sm:max-w-xs"><Input placeholder="Search name, user or place" aria-label="Search people" value={search} onChange={e => onSearch(e.target.value)} /></div>
        <div className="w-full sm:w-72"><OrgPicker tree={tree} what="department" value={dept} onChange={setDept} none={`All ${p.unit_department.toLowerCase()}s`} /></div>
        <span className="text-xs text-slate-500">{found.length} people</span>
        <Button className="ml-auto !py-1.5" onClick={onNew}><Icon name="plus" /> {me.role === "hq" ? "New account" : "Ask for an account"}</Button>
      </div>
      <table><thead><tr><th>Name</th><th>User name</th><th>Role</th><th>Where</th><th>Status</th><th /></tr></thead>
        <tbody>{found.slice(page * PAGE, (page + 1) * PAGE).map(u => (
          <tr key={u.id}>
            <td><div className="flex items-center gap-2.5"><Avatar name={u.username} className="!h-7 !w-7 shrink-0 !text-[11px]" /><div className="min-w-0"><div className="font-medium text-slate-800">{u.full_name ?? "-"}</div>{u.designation && <div className="text-xs text-slate-500">{u.designation}</div>}</div></div></td>
            <td className="font-mono text-xs">{u.username}</td>
            <td>{title(u)}</td>
            <td className="text-xs">{where(u)}</td>
            <td>{!u.is_active ? <Badge tone="amber">inactive</Badge> : u.clearance === "confidential" ? <Badge tone="brand">cleared</Badge> : <span className="text-xs text-slate-500">active</span>}</td>
            <td className="text-right"><Button variant="ghost" className="!py-1 !text-xs" onClick={() => setOpen(u.id)}>Manage</Button></td>
          </tr>))}
          {!found.length && <tr><td colSpan={6} className="text-slate-500">No one matches.</td></tr>}</tbody></table>
      {pages > 1 && <div className="mt-3 flex items-center justify-end gap-2 text-xs text-slate-600">
        <Button variant="ghost" className="!py-1 !text-xs" disabled={page === 0} onClick={() => setPage(page - 1)}>Previous</Button>
        <span>Page {page + 1} of {pages}</span>
        <Button variant="ghost" className="!py-1 !text-xs" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next</Button></div>}

      {picked && (
        <Sheet label={picked.full_name ?? picked.username} onClose={() => setOpen(null)}
          header={<><p className="text-xs text-white/75">{title(picked)}</p><h2 className="mt-1 font-display text-xl">{picked.full_name ?? picked.username}</h2><p className="mt-1 text-sm text-white/85">{where(picked)}</p></>}>
          <EditUser key={picked.id} u={picked} hq={me.role === "hq"} onSave={(body, h) => { setOpen(null); run(async () => { await api.patch(`/org/users/${picked.id}`, body); onHandover(h); }, "Saved."); }} />
          {picked.role === "employee" && (
            <div className="rounded-xl border border-slate-200 bg-surface p-3">
              <p className="text-sm text-slate-700">Reads up to <b>{p[`level_${picked.clearance ?? "internal"}`]}</b> in their {p.unit_department.toLowerCase()}.</p>
              <Button variant="ghost" className="mt-2" onClick={() => run(() => api.patch(`/org/users/${picked.id}/clearance`, { clearance: picked.clearance === "confidential" ? "internal" : "confidential" }), "Clearance updated.")}>
                <Icon name="key" /> {picked.clearance === "confidential" ? "Reset clearance" : `Clear for ${p.level_confidential}`}</Button>
            </div>)}
          {picked.id !== me.id && <Button variant={picked.is_active ? "danger" : "primary"} onClick={() => { if (!picked.is_active || confirm(`Deactivate ${picked.full_name ?? picked.username}? They can no longer sign in.`)) run(() => api.patch(`/org/users/${picked.id}`, { is_active: !picked.is_active }), "User updated."); }}>
            {picked.is_active ? "Deactivate account" : "Activate account"}</Button>}
        </Sheet>)}
    </Card>
  );
}

function EditUser({ u, hq, onSave }: { u: User; hq: boolean; onSave: (b: object, handover: Handover | null) => void }) {
  const [full, setFull] = useState(u.full_name ?? ""); const [title, setTitle] = useState(u.designation ?? "");
  const [name, setName] = useState(u.username); const [pw, setPw] = useState(""); const [requireChange, setRequireChange] = useState(true);
  const save = () => onSave({ full_name: full || null, designation: title || null, ...(hq ? { username: name } : {}), ...(hq && pw ? { new_password: pw, require_change: requireChange } : {}) },
    hq && pw ? { username: name, password: pw } : null);
  return <div className="space-y-3 rounded-xl border border-slate-200 bg-surface p-3">
    <Field label="Full name"><Input value={full} onChange={e => setFull(e.target.value)} /></Field>
    <Field label="Job title"><Input value={title} onChange={e => setTitle(e.target.value)} /></Field>
    {hq && <Field label="Sign-in name"><Input value={name} onChange={e => setName(e.target.value)} /></Field>}
    {hq && <SetPassword label="New password (leave empty to keep)" value={pw} onChange={setPw} requireChange={requireChange} onRequireChange={setRequireChange} />}
    <Button disabled={name.length < 3 || (pw.length > 0 && pw.length < 8)} onClick={save}>Save changes</Button>
  </div>;
}
