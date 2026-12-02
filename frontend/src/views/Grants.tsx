import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Input, LevelBadge, Ok, Select, StatusBadge, errMsg, fmt, levelLabel, unitKindLabel } from "../components/ui";
import { useProfile } from "../profile";

interface Grant { id: string; grantor: string; grantee: string; grantee_type: string; project: string | null; max_level: string; expires_at: string | null; status: string }
interface Project { id: string; name: string; owner_dept_id: string }

export default function Grants() {
  const p = useProfile();
  const [people, setPeople] = useState<{ id: string; username: string; full_name: string | null }[]>([]);
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [grantor, setGrantor] = useState(""); const [gtype, setGtype] = useState<"dept" | "branch" | "user">("dept");
  const [grantee, setGrantee] = useState(""); const [project, setProject] = useState("");
  const [level, setLevel] = useState<(typeof api.LEVELS)[number]>("internal"); const [expires, setExpires] = useState("");
  const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState<string | null>(null);

  const reload = () => api.get<Grant[]>("/grants").then(setGrants).catch(e => setErr(errMsg(e)));
  useEffect(() => {
    api.get<api.Branch[]>("/org/tree").then(setTree).catch(e => setErr(errMsg(e)));
    api.get<Project[]>("/projects").then(setProjects).catch(() => {});
    api.get<{ id: string; username: string; full_name: string | null }[]>("/org/users").then(setPeople).catch(() => {});
    reload();
  }, []);

  const depts = tree.flatMap(b => b.departments.map(d => ({ id: d.id, label: `${b.name} / ${d.name}` })));
  const g = grantor || depts[0]?.id || "";
  const target = gtype === "dept" ? depts.filter(d => d.id !== g) :gtype === "branch" ? tree.map(b => ({ id: b.id, label: `${b.name} (${unitKindLabel(p, b.kind)})` }))
    : people.map(u => ({ id: u.id, label: `${u.full_name ?? u.username} (${u.username})` }));
  const t = grantee || target[0]?.id || "";

  const create = async () => {
    setErr(null); setOk(null);
    try {
      await api.post("/grants", { grantor_dept_id: g, grantee_type: gtype, grantee_id: t, project_id: project || null, max_level: level, expires_at: expires ? new Date(expires).toISOString() : null });
      setOk("Grant created. It only ever exposes shareable content."); reload();
    } catch (e) { setErr(errMsg(e)); }
  };
  const revoke = async (id: string) => {
    if (!confirm("Revoke this grant? Access ends immediately.")) return;
    try { await api.post(`/grants/${id}/revoke`); reload(); } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="space-y-4">
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Card title="Share content (create a grant)">
        <div className="grid gap-3 md:grid-cols-3">
          <Field label={`Owning ${p.unit_department.toLowerCase()} (grantor)`}><Select className="w-full" value={g} onChange={e => setGrantor(e.target.value)}>{depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>
          <Field label="Share with"><Select className="w-full" value={gtype} onChange={e => { setGtype(e.target.value as "dept" | "branch" | "user"); setGrantee(""); }}><option value="dept">a {p.unit_department.toLowerCase()}</option><option value="branch">a whole {p.unit_laboratory.toLowerCase()} or {p.unit_cluster.toLowerCase()}</option><option value="user">one person</option></Select></Field>
          <Field label="Grantee"><Select className="w-full" value={t} onChange={e => setGrantee(e.target.value)}>{target.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>
          <Field label="Limit to project (optional)"><Select className="w-full" value={project} onChange={e => setProject(e.target.value)}><option value="">all shareable content</option>
            {projects.filter(x => x.owner_dept_id === g).map(x => <option key={x.id} value={x.id}>{x.name}</option>)}</Select></Field>
          <Field label="Maximum level"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value as typeof level)}>{api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></Field>
          <Field label="Expires (optional)"><Input type="datetime-local" value={expires} onChange={e => setExpires(e.target.value)} /></Field>
        </div>
        <Button className="mt-3" disabled={!g || !t} onClick={create}>Create grant</Button>
      </Card>
      <Card title="Grants">
        <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>From</th><th>To</th><th>Project</th><th>Level</th><th>Expires</th><th>Status</th><th /></tr></thead>
          <tbody>{grants.map(x => <tr key={x.id} className="border-t"><td className="py-1">{x.grantor}</td><td>{x.grantee} <span className="text-xs text-slate-500">({x.grantee_type === "branch" ? "unit" : x.grantee_type === "user" ? "person" : p.unit_department.toLowerCase()})</span></td><td>{x.project ?? "all"}</td>
            <td><LevelBadge level={x.max_level} /></td><td>{fmt(x.expires_at) || "never"}</td><td><StatusBadge status={x.status} /></td>
            <td>{x.status === "active" && <button className="text-xs text-red-600 underline" onClick={() => revoke(x.id)}>Revoke</button>}</td></tr>)}
            {grants.length === 0 && <tr><td colSpan={7} className="py-2 text-slate-500">No grants.</td></tr>}</tbody></table>
      </Card>
    </div>
  );
}
