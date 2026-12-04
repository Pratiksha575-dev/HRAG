import { useEffect, useState } from "react";
import * as api from "../../api";
import { OrgPicker, SearchSelect, managedDepartments } from "../../components/Pickers";
import { colourOf } from "../../components/orgshape";
import Sheet from "../../components/Sheet";
import { Badge, Button, Captioned, Card, Empty, Field, Icon, Input, Select } from "../../components/ui";
import { useProfile } from "../../profile";
import { deptLabels, type Member, type Project, type Run, type User } from "./types";

const SHOWN = 60;

export default function Projects({ me, tree, everyone, users, projects, run }:
  { me: api.Me; tree: api.Branch[]; everyone: api.Branch[]; users: User[]; projects: Project[]; run: Run }) {
  const p = useProfile();
  const [find, setFind] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const names = deptLabels(everyone.length ? everyone : tree);
  const colour = colourOf(everyone.length ? everyone : tree);
  const unitOf = (dept: string) => (everyone.length ? everyone : tree).find(u => u.departments.some(d => d.id === dept));
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const found = projects.filter(x => words.every(w => `${x.external_id ?? ""} ${x.name} ${names.get(x.owner_dept_id) ?? ""}`.toLowerCase().includes(w)));
  const picked = projects.find(x => x.id === open);

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="min-w-[12rem] flex-1 sm:max-w-xs"><Input placeholder="Search projects" aria-label="Search projects" value={find} onChange={e => setFind(e.target.value)} /></div>
        <span className="text-xs text-slate-500">{found.length} projects</span>
        <Button className="ml-auto !py-1.5" onClick={() => setAdding(!adding)}><Icon name="plus" /> New project</Button>
      </div>
      {adding && <NewProject me={me} tree={tree} onClose={() => setAdding(false)} onCreate={b => { setAdding(false); run(() => api.post("/projects", b), "Project created."); }} />}
      {!found.length && <Empty icon="target" text="No projects to show." />}
      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3 3xl:grid-cols-4">{found.slice(0, SHOWN).map(x => {
        const u = unitOf(x.owner_dept_id);
        return (
          <button key={x.id} onClick={() => setOpen(x.id)} className="flex flex-col rounded-xl border border-slate-200 border-t-4 bg-surface p-3 text-left hover:border-brand-400" style={{ borderTopColor: u ? colour(u.id) : undefined }}>
            <span className="flex flex-wrap items-center gap-1.5">{x.external_id && <Badge>{x.external_id}</Badge>}
              {!!x.participant_dept_ids.length && <Badge tone="amber">{x.participant_dept_ids.length} partner{x.participant_dept_ids.length === 1 ? "" : "s"}</Badge>}</span>
            <span className="mt-1.5 text-sm font-medium text-slate-800">{x.name}</span>
            <span className="mt-1 text-xs text-slate-500">{names.get(x.owner_dept_id) ?? ""}</span>
          </button>);
      })}</div>
      {found.length > SHOWN && <p className="mt-2 text-xs text-slate-500">Showing {SHOWN} of {found.length}. Search to narrow down.</p>}

      {picked && (
        <Sheet label={picked.name} onClose={() => setOpen(null)} colour={unitOf(picked.owner_dept_id) ? colour(unitOf(picked.owner_dept_id)!.id) : undefined}
          header={<><p className="text-xs text-white/75">{picked.external_id ?? "Project"}</p><h2 className="mt-1 font-display text-xl">{picked.name}</h2><p className="mt-1 text-sm text-white/85">Led by {names.get(picked.owner_dept_id) ?? `another ${p.unit_department.toLowerCase()}`}</p></>}>
          <RenameProject key={picked.id + picked.name} name={picked.name} onSave={name => run(() => api.patch(`/projects/${picked.id}`, { name }), "Renamed.")} />
          <ProjectTeam key={picked.id} project={picked} everyone={everyone} mine={managedDepartments(tree, me)} users={users} names={names} run={run} />
        </Sheet>)}
    </Card>
  );
}

function RenameProject({ name, onSave }: { name: string; onSave: (v: string) => void }) {
  const [v, setV] = useState(name);
  return <div className="flex items-end gap-2"><div className="min-w-0 flex-1"><Field label="Project name"><Input value={v} onChange={e => setV(e.target.value)} /></Field></div>
    <Button variant="ghost" disabled={v.trim().length < 2 || v.trim() === name} onClick={() => onSave(v.trim())}>Rename</Button></div>;
}

function ProjectTeam({ project, everyone, mine, users, names, run }: { project: Project; everyone: api.Branch[]; mine: Set<string>; users: User[]; names: Map<string, string>; run: Run }) {
  const p = useProfile();
  const [members, setMembers] = useState<Member[]>([]);
  const [partner, setPartner] = useState(""); const [person, setPerson] = useState(""); const [role, setRole] = useState<"pi" | "member">("member");
  const [invited, setInvited] = useState<api.CoworkItem[]>([]);
  const load = () => {
    api.get<api.CoworkItem[]>("/cowork/requests").then(x => setInvited(x.filter(i => i.project_id === project.id && i.status === "open"))).catch(() => setInvited([]));
    return api.get<Member[]>(`/projects/${project.id}/members`).then(setMembers).catch(() => setMembers([]));
  };
  useEffect(() => { load(); }, [project.id]);
  const parts = [project.owner_dept_id, ...project.participant_dept_ids];
  const candidates = users.filter(u => u.is_active && u.dept_id && parts.includes(u.dept_id) && !members.some(m => m.user_id === u.id))
    .map(u => ({ id: u.id, label: u.full_name ?? u.username, hint: names.get(u.dept_id!) }));
  const after = async (f: () => Promise<unknown>, msg: string) => { await run(f, msg); await load(); };
  const head = "mb-2 border-b border-slate-200 pb-1.5 font-display text-base text-slate-900";
  return <>
    <section>
      <h3 className={head}>Partner {p.unit_department.toLowerCase()}s</h3>
      <ul className="space-y-1">{project.participant_dept_ids.map(id => <li key={id} className="flex items-center justify-between gap-2 rounded border border-slate-200 bg-surface px-3 py-1.5 text-sm">
        <span className="min-w-0">{names.get(id) ?? "another department"}</span><button className="text-xs text-rose-700 underline" onClick={() => confirm("End this co-working? All access that came with it stops immediately.") && after(() => api.del(`/projects/${project.id}/partners/${id}`), "Co-working ended; its access has stopped.")}>end co-working</button></li>)}
        {invited.map(i => <li key={i.id} className="flex items-center justify-between gap-2 rounded border border-dashed border-slate-300 px-3 py-1.5 text-sm">
          <span className="min-w-0">{i.department}<span className="block text-xs text-slate-500">{i.kind === "invite" ? "Invited, not yet accepted" : "Asked to join, see Requests & grants"}</span></span>
          {i.kind === "invite" && i.can_withdraw && <button className="text-xs text-rose-700 underline" onClick={() => after(() => api.post(`/cowork/requests/${i.id}/withdraw`), "Invitation withdrawn.")}>withdraw</button>}</li>)}
        {!project.participant_dept_ids.length && !invited.length && <li className="text-xs text-slate-500">None yet.</li>}</ul>
      <div className="mt-2 flex gap-2"><div className="min-w-0 flex-1"><OrgPicker tree={everyone} what="department" exclude={[...parts, ...invited.map(i => i.dept_id)]} value={partner} onChange={setPartner} placeholder="Add a partner..." /></div>
        <Button variant="ghost" disabled={!partner} onClick={() => { after(() => api.post(`/projects/${project.id}/partners`, { dept_id: partner }), !partner || mine.has(partner) ? "Partner added." : "Invitation sent. They become a partner once they accept."); setPartner(""); }}>{!partner || mine.has(partner) ? "Add" : "Invite"}</Button></div>
    </section>
    <section>
      <h3 className={head}>Project team</h3>
      <ul className="space-y-1">{members.map(m => <li key={m.user_id} className="flex items-center justify-between gap-2 rounded border border-slate-200 bg-surface px-3 py-1.5 text-sm">
        <span className="min-w-0"><b className="font-medium">{m.full_name ?? m.username}</b><span className="block text-xs text-slate-500">{m.role === "pi" ? p.role_pi : "Member"}{m.cleared ? `, cleared for ${p.level_confidential}` : ""} | {m.department}</span></span>
        <button className="text-xs text-rose-700 underline" onClick={() => after(() => api.del(`/projects/${project.id}/members/${m.user_id}`), "Removed from the team.")}>remove</button></li>)}
        {!members.length && <li className="text-xs text-slate-500">No one yet.</li>}</ul>
      <div className="mt-2 space-y-2"><SearchSelect title="Add a person to the team" placeholder="Add a person..." options={candidates} value={person} onChange={setPerson} />
        <div className="flex gap-2"><Select aria-label="Role in the project" value={role} onChange={e => setRole(e.target.value as "pi" | "member")}><option value="member">member</option><option value="pi">{p.role_pi}</option></Select>
          <Button variant="ghost" disabled={!person} onClick={() => { after(() => api.post(`/projects/${project.id}/members`, { user_id: person, role }), "Team updated."); setPerson(""); }}>Add to team</Button></div></div>
    </section>
  </>;
}

function NewProject({ me, tree, onCreate, onClose }: { me: api.Me; tree: api.Branch[]; onCreate: (b: object) => void; onClose: () => void }) {
  const mine = managedDepartments(tree, me);
  const [name, setName] = useState(""); const [ext, setExt] = useState(""); const [owner, setOwner] = useState(me.dept_id ?? "");
  return <div className="mb-3 grid items-end gap-3 rounded-xl border border-dashed border-brand-300 bg-brand-50 p-3 md:grid-cols-3">
    <Field label="Project name"><Input autoFocus value={name} onChange={e => setName(e.target.value)} /></Field>
    <Field label="Reference (optional)"><Input value={ext} onChange={e => setExt(e.target.value)} /></Field>
    <Captioned label="Led by"><OrgPicker tree={tree} what="department" only={mine} value={owner} onChange={setOwner} /></Captioned>
    <div className="flex gap-2 md:col-span-3"><Button disabled={name.trim().length < 2 || !owner} onClick={() => onCreate({ name: name.trim(), external_id: ext || null, owner_dept_id: owner })}>Add project</Button>
      <Button variant="ghost" onClick={onClose}>Cancel</Button></div></div>;
}
