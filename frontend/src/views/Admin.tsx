import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Input, Ok, Select, errMsg, roleTitle, unitKindLabel } from "../components/ui";
import { useProfile, useReloadProfile } from "../profile";

interface User { id: string; username: string; full_name: string | null; designation: string | null; role: api.Role; branch_id: string | null; dept_id: string | null; is_active: boolean; clearance: string | null }
interface Project { id: string; external_id: string | null; name: string; owner_dept_id: string; participant_dept_ids: string[] }
interface Member { user_id: string; role: "pi" | "member"; cleared: boolean; username: string; full_name: string | null; department: string | null }
type Run = (f: () => Promise<unknown>, msg: string) => Promise<void>;

const SHOWN = 60;

export default function Admin({ me }: { me: api.Me }) {
  const p = useProfile();
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [find, setFind] = useState(""); const [findProject, setFindProject] = useState("");
  const [editing, setEditing] = useState<string | null>(null); const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const reload = () => {
    api.get<api.Branch[]>("/org/tree").then(setTree).catch(e => setErr(errMsg(e)));
    api.get<User[]>("/org/users").then(setUsers).catch(e => setErr(errMsg(e)));
    api.get<Project[]>("/projects").then(setProjects).catch(e => setErr(errMsg(e)));
  };
  useEffect(reload, []);
  const run: Run = async (f, msg) => {
    setErr(null); setOk(null);
    try { await f(); setOk(msg); reload(); } catch (e) { setErr(errMsg(e)); }
  };
  const depts = tree.flatMap(b => b.departments.map(d => ({ id: d.id, label: `${b.name} / ${d.name}` })));
  const deptName = (id: string | null) => depts.find(x => x.id === id)?.label ?? "";
  const unitName = (id: string | null) => tree.find(b => b.id === id)?.name ?? "";
  const kindOf = (id: string | null) => tree.find(b => b.id === id)?.kind;
  const matches = (s: string, q: string) => s.toLowerCase().includes(q.trim().toLowerCase());
  const people = users.filter(u => matches(`${u.username} ${u.full_name ?? ""} ${deptName(u.dept_id)} ${unitName(u.branch_id)}`, find));
  const shownProjects = projects.filter(x => matches(`${x.external_id ?? ""} ${x.name} ${deptName(x.owner_dept_id)}`, findProject));
  const canUnits = me.role === "hq" || me.role === "director";

  const roots = tree.filter(b => !b.parent_id || !tree.some(x => x.id === b.parent_id));
  const unit = (b: api.Branch, depth: number): JSX.Element => (
    <div key={b.id} style={{ marginLeft: depth * 16 }} className="border-l border-slate-200 py-1 pl-3">
      <div className="flex flex-wrap items-center gap-2">
        <Rename value={b.name} enabled={canUnits} onSave={name => run(() => api.patch(`/org/branches/${b.id}`, { name }), "Renamed.")} className="font-medium" />
        <span className="text-xs text-slate-500">{unitKindLabel(p, b.kind)}</span>
        {me.role === "hq" && b.departments.length === 0 && !tree.some(c => c.parent_id === b.id) &&
          <Remove what={b.name} onRemove={() => run(() => api.del(`/org/branches/${b.id}`), "Unit deleted.")} />}
      </div>
      <div className="ml-3 flex flex-wrap gap-x-4 text-sm text-slate-600">
        {b.departments.map(d => <span key={d.id} className="inline-flex items-center gap-1.5">
          <Rename value={d.name} enabled={me.role !== "employee"} onSave={name => run(() => api.patch(`/org/departments/${d.id}`, { name }), "Renamed.")} />
          {me.role === "hq" && b.kind === "headquarters" && <button className="text-[11px] text-brand-600 opacity-60 hover:underline hover:opacity-100" title="May this department read the whole organisation's activity log?"
            onClick={() => run(() => api.patch(`/org/departments/${d.id}`, { audit_wide: !d.audit_wide }), "Audit access updated.")}>{d.audit_wide ? "reads activity log (stop)" : "allow activity log"}</button>}
          {canUnits && <Remove what={d.name} onRemove={() => run(() => api.del(`/org/departments/${d.id}`), "Department deleted.")} />}
        </span>)}
      </div>
      {tree.filter(c => c.parent_id === b.id).map(c => unit(c, 1))}
    </div>);

  return (
    <div className="space-y-4">
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Card title="Organisation structure">
        <div className="max-h-96 overflow-auto">{roots.map(b => unit(b, 0))}{tree.length === 0 && <p className="text-sm text-slate-500">Nothing yet. Add the first unit below.</p>}</div>
        {canUnits && <NewUnit me={me} tree={tree} onCreate={b => run(() => api.post("/org/branches", b), "Unit created.")} />}
        {canUnits && tree.length > 0 && <NewDept tree={tree} onCreate={(b, n) => run(() => api.post("/org/departments", { branch_id: b, name: n }), "Department created with its own private store.")} />}
      </Card>
      <Card title={`People (${people.length})`} action={<Input className="max-w-xs" placeholder="Search name, user or department" value={find} onChange={e => setFind(e.target.value)} />}>
        <div className="overflow-x-auto"><table className="w-full text-left text-sm"><thead><tr><th>Name</th><th>User name</th><th>Role</th><th>Where</th><th>Clearance</th><th>Active</th><th /></tr></thead>
          <tbody>{people.slice(0, SHOWN).map(u => editing === u.id
            ? <tr key={u.id}><td colSpan={7}><EditUser u={u} onCancel={() => setEditing(null)} onSave={body => { setEditing(null); run(() => api.patch(`/org/users/${u.id}`, body), "Saved."); }} /></td></tr>
            : <tr key={u.id}><td>{u.full_name ?? "-"}{u.designation && <div className="text-xs text-slate-500">{u.designation}</div>}</td><td>{u.username}</td>
              <td>{roleTitle(p, { role: u.role, unit_kind: kindOf(u.branch_id) })}</td><td>{u.dept_id ? deptName(u.dept_id) : unitName(u.branch_id)}</td>
              <td>{u.role === "employee" ? p[`level_${u.clearance ?? "internal"}`] : "-"}</td><td>{u.is_active ? "yes" : "no"}</td>
              <td className="space-x-2 whitespace-nowrap text-xs">
                <button className="underline" onClick={() => setEditing(u.id)}>Edit</button>
                {u.id !== me.id && <button className="underline" onClick={() => run(() => api.patch(`/org/users/${u.id}`, { is_active: !u.is_active }), "User updated.")}>{u.is_active ? "Deactivate" : "Activate"}</button>}
                {u.role === "employee" && <button className="underline" onClick={() => run(() => api.patch(`/org/users/${u.id}/clearance`, { clearance: u.clearance === "confidential" ? "internal" : "confidential" }), "Clearance updated.")}>
                  {u.clearance === "confidential" ? "Reset clearance" : "Clear for confidential"}</button>}
              </td></tr>)}</tbody></table></div>
        {people.length > SHOWN && <p className="mt-2 text-xs text-slate-500">Showing {SHOWN} of {people.length}. Search to narrow down.</p>}
        <NewUser me={me} tree={tree} onCreate={b => run(() => api.post("/org/users", b), "User created.")} />
      </Card>
      <Card title={`Projects (${shownProjects.length})`} action={<Input className="max-w-xs" placeholder="Search projects" value={findProject} onChange={e => setFindProject(e.target.value)} />}>
        <ul className="mb-3 text-sm">{shownProjects.slice(0, SHOWN).map(x => (
          <li key={x.id} className="border-t border-slate-200/70 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs text-slate-500">{x.external_id}</span>
              <Rename value={x.name} enabled onSave={name => run(() => api.patch(`/projects/${x.id}`, { name }), "Renamed.")} className="font-medium" />
              <span className="text-slate-500">{deptName(x.owner_dept_id)}{x.participant_dept_ids.length ? ` + ${x.participant_dept_ids.length} partner(s)` : ""}</span>
              <button className="ml-auto text-xs font-medium text-brand-600 underline" onClick={() => setOpen(open === x.id ? null : x.id)}>{open === x.id ? "Close" : "Partners and team"}</button>
            </div>
            {open === x.id && <ProjectTeam project={x} depts={depts} users={users} deptName={deptName} run={run} />}
          </li>))}</ul>
        <NewProject depts={depts} onCreate={b => run(() => api.post("/projects", b), "Project created.")} />
      </Card>
      {me.role === "hq" && <NamesAndTitles />}
      {me.role === "hq" && <EmptyData onDone={reload} />}
    </div>
  );
}

/** The server only deletes things that are not in use, and says why otherwise. */
function Remove({ what, onRemove }: { what: string; onRemove: () => void }) {
  return <button className="text-[11px] text-rose-600 opacity-40 hover:underline hover:opacity-100" onClick={() => { if (confirm(`Delete ${what}?`)) onRemove(); }}>delete</button>;
}

/** Click "rename" to edit a name in place. */
function Rename({ value, enabled, onSave, className = "" }: { value: string; enabled?: boolean; onSave: (v: string) => void; className?: string }) {
  const [draft, setDraft] = useState<string | null>(null);
  if (draft === null) return <span className={`group inline-flex items-center gap-1 ${className}`}>{value}
    {enabled && <button className="text-[11px] text-brand-600 opacity-40 hover:underline hover:opacity-100 group-hover:opacity-100" onClick={() => setDraft(value)}>rename</button>}</span>;
  const save = () => { const v = draft.trim(); setDraft(null); if (v.length >= 2 && v !== value) onSave(v); };
  return <span className="inline-flex items-center gap-1"><Input autoFocus className="!w-64 !py-1" value={draft} onChange={e => setDraft(e.target.value)}
    onKeyDown={e => { if (e.key === "Enter") save(); if (e.key === "Escape") setDraft(null); }} />
    <button className="text-xs underline" onClick={save}>save</button><button className="text-xs underline" onClick={() => setDraft(null)}>cancel</button></span>;
}

function EditUser({ u, onSave, onCancel }: { u: User; onSave: (b: object) => void; onCancel: () => void }) {
  const [full, setFull] = useState(u.full_name ?? ""); const [title, setTitle] = useState(u.designation ?? "");
  const [name, setName] = useState(u.username); const [pw, setPw] = useState("");
  return <div className="grid gap-2 rounded-lg bg-brand-50/50 p-3 md:grid-cols-5 md:items-end">
    <Field label="Full name"><Input value={full} onChange={e => setFull(e.target.value)} /></Field>
    <Field label="Job title"><Input value={title} onChange={e => setTitle(e.target.value)} /></Field>
    <Field label="User name"><Input value={name} onChange={e => setName(e.target.value)} /></Field>
    <Field label="New password (optional)"><Input type="password" value={pw} onChange={e => setPw(e.target.value)} /></Field>
    <div className="flex gap-2"><Button disabled={name.length < 3 || (pw.length > 0 && pw.length < 8)}
      onClick={() => onSave({ full_name: full || null, designation: title || null, username: name, ...(pw ? { new_password: pw } : {}) })}>Save</Button>
      <Button variant="ghost" onClick={onCancel}>Cancel</Button></div></div>;
}

function ProjectTeam({ project, depts, users, deptName, run }: { project: Project; depts: { id: string; label: string }[]; users: User[]; deptName: (id: string | null) => string; run: Run }) {
  const p = useProfile();
  const [members, setMembers] = useState<Member[]>([]);
  const [partner, setPartner] = useState(""); const [person, setPerson] = useState(""); const [role, setRole] = useState<"pi" | "member">("member");
  const load = () => api.get<Member[]>(`/projects/${project.id}/members`).then(setMembers).catch(() => setMembers([]));
  useEffect(() => { load(); }, [project.id]);
  const parts = [project.owner_dept_id, ...project.participant_dept_ids];
  const candidates = users.filter(u => u.dept_id && parts.includes(u.dept_id) && !members.some(m => m.user_id === u.id));
  const after = async (f: () => Promise<unknown>, msg: string) => { await run(f, msg); await load(); };
  return <div className="mt-2 space-y-3 rounded-lg bg-brand-50/50 p-3">
    <div><div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-500">Partner departments</div>
      <div className="flex flex-wrap gap-2">{project.participant_dept_ids.map(id => <span key={id} className="rounded-md bg-surface px-2 py-1 text-xs ring-1 ring-slate-200">{deptName(id) || "other department"}
        <button className="ml-2 text-rose-600" title="Remove partner" onClick={() => after(() => api.del(`/projects/${project.id}/partners/${id}`), "Partner removed; its access has ended.")}>remove</button></span>)}
        {project.participant_dept_ids.length === 0 && <span className="text-xs text-slate-500">none</span>}</div>
      <div className="mt-2 flex gap-2"><Select value={partner} onChange={e => setPartner(e.target.value)}><option value="">add a partner department...</option>
        {depts.filter(d => !parts.includes(d.id)).map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select>
        <Button variant="ghost" disabled={!partner} onClick={() => { after(() => api.post(`/projects/${project.id}/partners`, { dept_id: partner }), "Partner added."); setPartner(""); }}>Add partner</Button></div></div>
    <div><div className="mb-1 text-xs font-semibold uppercase tracking-wider text-slate-500">Project team</div>
      {members.map(m => <div key={m.user_id} className="flex flex-wrap items-center gap-2 py-0.5 text-sm">
        <b>{m.full_name ?? m.username}</b><span className="text-xs text-slate-500">{m.role === "pi" ? p.role_pi : "member"}{m.cleared ? ", cleared for " + p.level_confidential : ""} - {m.department}</span>
        <button className="text-xs text-rose-600 underline" onClick={() => after(() => api.del(`/projects/${project.id}/members/${m.user_id}`), "Removed from the team.")}>remove</button></div>)}
      {members.length === 0 && <span className="text-xs text-slate-500">no one yet</span>}
      <div className="mt-2 flex flex-wrap gap-2"><Select value={person} onChange={e => setPerson(e.target.value)}><option value="">add a person...</option>
        {candidates.map(u => <option key={u.id} value={u.id}>{u.full_name ?? u.username} ({deptName(u.dept_id)})</option>)}</Select>
        <Select value={role} onChange={e => setRole(e.target.value as "pi" | "member")}><option value="member">member</option><option value="pi">{p.role_pi}</option></Select>
        <Button variant="ghost" disabled={!person} onClick={() => { after(() => api.post(`/projects/${project.id}/members`, { user_id: person, role }), "Team updated."); setPerson(""); }}>Add to team</Button></div></div>
  </div>;
}

function NewUnit({ me, tree, onCreate }: { me: api.Me; tree: api.Branch[]; onCreate: (b: object) => void }) {
  const p = useProfile();
  const [name, setName] = useState(""); const [kind, setKind] = useState<api.UnitKind>("laboratory"); const [parent, setParent] = useState("");
  const kinds: api.UnitKind[] = me.role === "hq" ? ["headquarters", "cluster", "laboratory"] : ["laboratory", "cluster"];
  const parentId = kind === "headquarters" ? null : parent || (me.role === "hq" ? null : me.branch_id);
  return <div className="mt-3 flex flex-wrap items-end gap-2 border-t border-slate-200/70 pt-3">
    <Field label="New unit"><Input value={name} onChange={e => setName(e.target.value)} /></Field>
    <Field label="Type"><Select value={kind} onChange={e => setKind(e.target.value as api.UnitKind)}>{kinds.map(k => <option key={k} value={k}>{unitKindLabel(p, k)}</option>)}</Select></Field>
    {kind !== "headquarters" && <Field label="Under"><Select value={parent} onChange={e => setParent(e.target.value)}><option value="">{me.role === "hq" ? "- top level -" : me.unit_name}</option>
      {tree.map(b => <option key={b.id} value={b.id}>{b.name}</option>)}</Select></Field>}
    <Button disabled={name.trim().length < 2} onClick={() => { onCreate({ name: name.trim(), kind, parent_id: parentId }); setName(""); }}>Add unit</Button></div>;
}
function NewDept({ tree, onCreate }: { tree: api.Branch[]; onCreate: (b: string, n: string) => void }) {
  const p = useProfile();
  const [b, setB] = useState(""); const [n, setN] = useState("");
  const bid = b || tree[0]?.id || "";
  return <div className="mt-3 flex flex-wrap items-end gap-2"><Field label="Under"><Select value={bid} onChange={e => setB(e.target.value)}>{tree.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
    <Field label={`New ${p.unit_department}`}><Input value={n} onChange={e => setN(e.target.value)} /></Field>
    <Button disabled={n.trim().length < 2 || !bid} onClick={() => { onCreate(bid, n.trim()); setN(""); }}>Add {p.unit_department}</Button></div>;
}
function NewUser({ me, tree, onCreate }: { me: api.Me; tree: api.Branch[]; onCreate: (b: object) => void }) {
  const p = useProfile();
  const roles: api.Role[] = me.role === "hq" ? ["employee", "hod", "director", "hq"] : me.role === "director" ? ["employee", "hod", "director"] : ["employee"];
  const [username, setU] = useState(""); const [full, setFull] = useState(""); const [password, setP] = useState(""); const [role, setR] = useState<api.Role>("employee");
  const [dept, setD] = useState(""); const [branch, setB] = useState("");
  const depts = tree.flatMap(b => b.departments.map(d => ({ id: d.id, label: `${b.name} / ${d.name}` })));
  const units = tree.filter(b => me.role === "hq" || b.id !== me.branch_id);
  const body = () => ({ username, password, role, full_name: full || null, ...(role === "employee" || role === "hod" ? { dept_id: dept || depts[0]?.id } : {}), ...(role === "director" ? { branch_id: branch || units[0]?.id } : {}) });
  const label = (r: api.Role) => r === "director" ? "Head of a unit" : p[`role_${r}`];
  return <div className="mt-4 grid items-end gap-2 border-t border-slate-200/70 pt-3 md:grid-cols-6">
    <Field label="Full name"><Input value={full} onChange={e => setFull(e.target.value)} /></Field>
    <Field label="User name"><Input value={username} onChange={e => setU(e.target.value)} /></Field>
    <Field label="Password (8+)"><Input type="password" value={password} onChange={e => setP(e.target.value)} /></Field>
    <Field label="Role"><Select className="w-full" value={role} onChange={e => setR(e.target.value as api.Role)}>{roles.map(r => <option key={r} value={r}>{label(r)}</option>)}</Select></Field>
    {role === "director" ? <Field label="Unit"><Select className="w-full" value={branch} onChange={e => setB(e.target.value)}>{units.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
      : role === "hq" ? <div /> : <Field label={p.unit_department}><Select className="w-full" value={dept} onChange={e => setD(e.target.value)}>{depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>}
    <Button disabled={username.length < 3 || password.length < 8} onClick={() => { onCreate(body()); setU(""); setP(""); setFull(""); }}>Add user</Button></div>;
}
function NewProject({ depts, onCreate }: { depts: { id: string; label: string }[]; onCreate: (b: object) => void }) {
  const [name, setName] = useState(""); const [ext, setExt] = useState(""); const [owner, setOwner] = useState("");
  return <div className="grid items-end gap-2 border-t border-slate-200/70 pt-3 md:grid-cols-4">
    <Field label="Project name"><Input value={name} onChange={e => setName(e.target.value)} /></Field>
    <Field label="Reference (optional)"><Input value={ext} onChange={e => setExt(e.target.value)} /></Field>
    <Field label="Owner"><Select className="w-full" value={owner} onChange={e => setOwner(e.target.value)}>{depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>
    <Button disabled={name.trim().length < 2 || !(owner || depts[0])} onClick={() => { onCreate({ name: name.trim(), external_id: ext || null, owner_dept_id: owner || depts[0].id }); setName(""); setExt(""); }}>Add project</Button></div>;
}

/** Headquarters: every name and title the app shows. */
function NamesAndTitles() {
  const p = useProfile(); const reload = useReloadProfile();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const label = (k: string) => k.replace(/_/g, " ").replace(/^\w/, c => c.toUpperCase());
  const save = async () => {
    setErr(null); setMsg(null);
    try { await api.patch("/org/profile", draft); setDraft({}); reload(); setMsg("Saved. The new names show immediately."); } catch (e) { setErr(errMsg(e)); }
  };
  return <Card title="Names and titles">
    <p className="mb-3 text-sm text-slate-500">Rename the organisation and the words used for its layers, roles and privacy levels. Leave a field empty to restore the default.</p>
    <div className="grid gap-3 md:grid-cols-3">{Object.keys(p).map(k => <Field key={k} label={label(k)}><Input value={draft[k] ?? p[k]} onChange={e => setDraft({ ...draft, [k]: e.target.value })} maxLength={120} /></Field>)}</div>
    <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={msg} /><Button disabled={Object.keys(draft).length === 0} onClick={save}>Save names</Button></div>
  </Card>;
}

/** Headquarters: replace the demo with your own data. */
function EmptyData({ onDone }: { onDone: () => void }) {
  const p = useProfile();
  const [mode, setMode] = useState<"documents" | "everything">("documents");
  const [confirmText, setConfirm] = useState(""); const [password, setPassword] = useState("");
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const phrase = mode === "documents" ? "EMPTY DOCUMENTS" : "EMPTY EVERYTHING";
  const go = async () => {
    setErr(null); setMsg(null);
    try {
      const r = await api.post<{ removed: Record<string, number> }>("/admin/empty-data", { mode, confirm: confirmText, password });
      setMsg(`Done. Removed ${r.removed.documents ?? 0} documents.`); setConfirm(""); setPassword(""); onDone();
    } catch (e) { setErr(errMsg(e)); }
  };
  return <Card title="Empty the data">
    <p className="mb-3 text-sm text-slate-500">Use this to replace the sample data with your own. It cannot be undone.</p>
    <div className="grid items-end gap-3 md:grid-cols-4">
      <Field label="What to remove"><Select className="w-full" value={mode} onChange={e => { setMode(e.target.value as typeof mode); setConfirm(""); }}>
        <option value="documents">All documents and chats (keep organisation and people)</option>
        <option value="everything">Everything except {p.role_hq} accounts</option></Select></Field>
      <Field label={`Type ${phrase}`}><Input value={confirmText} onChange={e => setConfirm(e.target.value)} /></Field>
      <Field label="Your password"><Input type="password" value={password} onChange={e => setPassword(e.target.value)} /></Field>
      <Button variant="danger" disabled={confirmText !== phrase || !password} onClick={go}>Empty</Button>
    </div>
    <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={msg} /></div>
  </Card>;
}
