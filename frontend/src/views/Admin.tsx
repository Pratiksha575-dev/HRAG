import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Input, Ok, Select, errMsg } from "../components/ui";

interface User { id: string; username: string; full_name: string | null; role: api.Role; branch_id: string | null; dept_id: string | null; is_active: boolean; clearance: string | null }
interface Project { id: string; external_id: string | null; name: string; owner_dept_id: string; participant_dept_ids: string[] }

export default function Admin({ me }: { me: api.Me }) {
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const reload = () => {
    api.get<api.Branch[]>("/org/tree").then(setTree).catch(e => setErr(errMsg(e)));
    api.get<User[]>("/org/users").then(setUsers).catch(e => setErr(errMsg(e)));
    api.get<Project[]>("/projects").then(setProjects).catch(e => setErr(errMsg(e)));
  };
  useEffect(reload, []);
  const run = async (f: () => Promise<unknown>, msg: string) => {
    setErr(null); setOk(null);
    try { await f(); setOk(msg); reload(); } catch (e) { setErr(errMsg(e)); }
  };
  const deptName = (id: string | null) => tree.flatMap(b => b.departments.map(d => ({ id: d.id, n: `${b.name} / ${d.name}` }))).find(x => x.id === id)?.n ?? "";
  const depts = tree.flatMap(b => b.departments.map(d => ({ id: d.id, label: `${b.name} / ${d.name}` })));

  return (
    <div className="space-y-4">
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Card title="Organisation">
        {tree.map(b => <div key={b.id} className="mb-2"><div className="font-medium">{b.name}</div>
          <div className="ml-4 text-sm text-slate-600">{b.departments.map(d => d.name).join(", ") || "(no departments)"}</div></div>)}
        {me.role === "hq" && <NewBranch onCreate={n => run(() => api.post("/org/branches", { name: n }), "Branch created.")} />}
        {(me.role === "hq" || me.role === "director") && <NewDept tree={tree} onCreate={(b, n) => run(() => api.post("/org/departments", { branch_id: b, name: n }), "Department created (its isolated store was provisioned).")} />}
      </Card>
      <Card title="Users">
        <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>User</th><th>Role</th><th>Department</th><th>Clearance</th><th>Active</th><th /></tr></thead>
          <tbody>{users.map(u => (
            <tr key={u.id} className="border-t"><td className="py-1">{u.username}</td><td>{u.role}</td><td>{deptName(u.dept_id)}</td>
              <td>{u.role === "employee" ? (u.clearance ?? "internal") : "-"}</td><td>{u.is_active ? "yes" : "no"}</td>
              <td className="space-x-2 text-xs">
                {u.id !== me.id && <button className="underline" onClick={() => run(() => api.patch(`/org/users/${u.id}`, { is_active: !u.is_active }), "User updated.")}>{u.is_active ? "Deactivate" : "Activate"}</button>}
                {u.role === "employee" && <button className="underline" onClick={() => run(() => api.patch(`/org/users/${u.id}/clearance`, { clearance: u.clearance === "confidential" ? "internal" : "confidential" }), "Clearance updated.")}>
                  {u.clearance === "confidential" ? "Reset to internal" : "Raise to confidential"}</button>}
              </td></tr>))}</tbody></table>
        <NewUser me={me} tree={tree} onCreate={b => run(() => api.post("/org/users", b), "User created.")} />
      </Card>
      <Card title="Projects">
        <ul className="mb-3 text-sm">{projects.map(p => <li key={p.id} className="border-t py-1">{p.external_id ? `${p.external_id} - ` : ""}{p.name}
          <span className="text-slate-500"> ({deptName(p.owner_dept_id)}{p.participant_dept_ids.length ? `; +${p.participant_dept_ids.length} participant dept(s)` : ""})</span></li>)}</ul>
        <NewProject depts={depts} onCreate={b => run(() => api.post("/projects", b), "Project created.")} />
      </Card>
    </div>
  );
}

function NewBranch({ onCreate }: { onCreate: (n: string) => void }) {
  const [n, setN] = useState("");
  return <div className="mt-3 flex items-end gap-2"><Field label="New branch"><Input value={n} onChange={e => setN(e.target.value)} /></Field>
    <Button disabled={n.trim().length < 2} onClick={() => { onCreate(n.trim()); setN(""); }}>Add branch</Button></div>;
}
function NewDept({ tree, onCreate }: { tree: api.Branch[]; onCreate: (b: string, n: string) => void }) {
  const [b, setB] = useState(""); const [n, setN] = useState("");
  const bid = b || tree[0]?.id || "";
  return <div className="mt-3 flex items-end gap-2"><Field label="Branch"><Select value={bid} onChange={e => setB(e.target.value)}>{tree.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
    <Field label="New department"><Input value={n} onChange={e => setN(e.target.value)} /></Field>
    <Button disabled={n.trim().length < 2 || !bid} onClick={() => { onCreate(bid, n.trim()); setN(""); }}>Add department</Button></div>;
}
function NewUser({ me, tree, onCreate }: { me: api.Me; tree: api.Branch[]; onCreate: (b: object) => void }) {
  const roles: api.Role[] = me.role === "hq" ? ["employee", "hod", "director", "hq"] : me.role === "director" ? ["employee", "hod"] : ["employee"];
  const [username, setU] = useState(""); const [password, setP] = useState(""); const [role, setR] = useState<api.Role>("employee");
  const [dept, setD] = useState(""); const [branch, setB] = useState("");
  const depts = tree.flatMap(b => b.departments.map(d => ({ id: d.id, label: `${b.name} / ${d.name}` })));
  const body = () => ({ username, password, role, ...(role === "employee" || role === "hod" ? { dept_id: dept || depts[0]?.id } : {}), ...(role === "director" ? { branch_id: branch || tree[0]?.id } : {}) });
  return <div className="mt-4 grid grid-cols-5 items-end gap-2 border-t pt-3">
    <Field label="Username"><Input value={username} onChange={e => setU(e.target.value)} /></Field>
    <Field label="Password (8+)"><Input type="password" value={password} onChange={e => setP(e.target.value)} /></Field>
    <Field label="Role"><Select className="w-full" value={role} onChange={e => setR(e.target.value as api.Role)}>{roles.map(r => <option key={r}>{r}</option>)}</Select></Field>
    {role === "director" ? <Field label="Branch"><Select className="w-full" value={branch} onChange={e => setB(e.target.value)}>{tree.map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
      : role === "hq" ? <div /> : <Field label="Department"><Select className="w-full" value={dept} onChange={e => setD(e.target.value)}>{depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>}
    <Button disabled={username.length < 3 || password.length < 8} onClick={() => { onCreate(body()); setU(""); setP(""); }}>Add user</Button></div>;
}
function NewProject({ depts, onCreate }: { depts: { id: string; label: string }[]; onCreate: (b: object) => void }) {
  const [name, setName] = useState(""); const [ext, setExt] = useState(""); const [owner, setOwner] = useState("");
  return <div className="grid grid-cols-4 items-end gap-2 border-t pt-3">
    <Field label="Project name"><Input value={name} onChange={e => setName(e.target.value)} /></Field>
    <Field label="External id (optional)"><Input value={ext} onChange={e => setExt(e.target.value)} /></Field>
    <Field label="Owner department"><Select className="w-full" value={owner} onChange={e => setOwner(e.target.value)}>{depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>
    <Button disabled={name.trim().length < 2 || !(owner || depts[0])} onClick={() => { onCreate({ name: name.trim(), external_id: ext || null, owner_dept_id: owner || depts[0].id }); setName(""); setExt(""); }}>Add project</Button></div>;
}
