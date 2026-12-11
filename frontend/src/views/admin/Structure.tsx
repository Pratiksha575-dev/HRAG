import { useEffect, useMemo, useState } from "react";
import * as api from "../../api";
import { childMap, colourOf, below } from "../../components/orgshape";
import { Button, Card, Icon, Input, Select, unitKindLabel } from "../../components/ui";
import { BOT_NAME } from "../../components/Brand";
import { useProfile } from "../../profile";
import type { Run, User } from "./types";

type Adding = { under: string | null; what: "unit" | "department" };

/** The organisation as an editable tree: a colour per top branch, and the actions on each row. What a person may
 *  change here is decided by the server; buttons are only hidden to keep the tree tidy. */
export default function Structure({ me, tree, users, run, onPeople }: { me: api.Me; tree: api.Branch[]; users: User[]; run: Run; onPeople: (search: string) => void }) {
  const p = useProfile();
  const [open, setOpen] = useState<Set<string> | null>(null);
  const [find, setFind] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const [adding, setAdding] = useState<Adding | null>(null);
  const [detailing, setDetailing] = useState<string | null>(null);

  const kids = useMemo(() => childMap(tree), [tree]);
  const colour = useMemo(() => colourOf(tree), [tree]);
  const roots = kids.get("") ?? [];
  const departments = tree.reduce((a, u) => a + u.departments.length, 0);
  const staff = useMemo(() => { const m = new Map<string, number>(); users.forEach(u => { if (u.is_active && u.dept_id) m.set(u.dept_id, (m.get(u.dept_id) ?? 0) + 1); }); return m; }, [users]);

  useEffect(() => { if (!open && tree.length) setOpen(new Set(departments <= 20 ? tree.map(u => u.id) : roots.map(u => u.id))); }, [tree]);
  const isOpen = (id: string) => !!open?.has(id);
  const toggle = (id: string, to?: boolean) => setOpen(o => { const n = new Set(o ?? []); (to ?? !n.has(id)) ? n.add(id) : n.delete(id); return n; });

  const canUnits = me.role === "hq" || me.role === "director";
  const needle = find.trim().toLowerCase();
  const hit = (s: string) => s.toLowerCase().includes(needle);
  const visible = (u: api.Branch): boolean => !needle || hit(u.name) || hit(u.code ?? "") || u.departments.some(d => hit(d.name)) || (kids.get(u.id) ?? []).some(visible);

  const start = (under: string | null, what: Adding["what"]) => { setAdding({ under, what }); if (under) toggle(under, true); };

  const unit = (u: api.Branch): React.ReactNode => {
    if (!visible(u)) return null;
    const c = colour(u.id);
    const shown = !!needle || isOpen(u.id);
    const all = below(u, kids);
    const nDepts = all.reduce((a, x) => a + x.departments.length, 0);
    const nPeople = all.reduce((a, x) => a + x.departments.reduce((b, d) => b + (staff.get(d.id) ?? 0), 0), 0);
    const children = kids.get(u.id) ?? [];
    const depts = u.departments.filter(d => !needle || hit(d.name) || hit(u.name) || hit(u.code ?? ""));
    return (
      <li key={u.id}>
        <div className="group flex flex-wrap items-center gap-x-2 gap-y-1 rounded-xl border border-slate-200 border-l-4 bg-surface py-1.5 pl-1.5 pr-2 hover:border-brand-300" style={{ borderLeftColor: c }}>
          <button onClick={() => toggle(u.id)} aria-expanded={shown} aria-label={shown ? `Collapse ${u.name}` : `Expand ${u.name}`} className="rounded p-1 text-slate-500 hover:bg-slate-100">
            <Icon name="chevron" className={`h-4 w-4 transition-transform ${shown ? "rotate-90" : ""}`} /></button>
          <span className="w-12 shrink-0 truncate rounded px-1 py-0.5 text-center font-mono text-[10px] text-white" style={{ backgroundColor: c }} title={unitKindLabel(p, u.kind)}>{u.code ?? u.name.slice(0, 3).toUpperCase()}</span>
          {renaming === u.id
            ? <InlineName initial={u.name} onCancel={() => setRenaming(null)} onSave={name => { setRenaming(null); if (name !== u.name) run(() => api.patch(`/org/branches/${u.id}`, { name }), "Renamed."); }} />
            : <button onClick={() => toggle(u.id)} className="min-w-0 text-left">
              <span className="font-display text-[15px] text-slate-900">{u.name}</span>
              <span className="ml-2 text-[11px] text-slate-500">{unitKindLabel(p, u.kind)} | {nDepts} {p.unit_department.toLowerCase()}{nDepts === 1 ? "" : "s"} | {nPeople} people</span>
            </button>}
          <span className="ml-auto flex flex-wrap gap-1 md:opacity-60 md:group-focus-within:opacity-100 md:group-hover:opacity-100">
            {canUnits && <Action icon="plus" label={p.unit_department} onClick={() => start(u.id, "department")} />}
            {canUnits && <Action icon="plus" label="Unit" onClick={() => start(u.id, "unit")} />}
            {canUnits && <Action icon="doc" label={u.about ? "Details" : "Add details"} onClick={() => setDetailing(detailing === u.id ? null : u.id)} />}
            {canUnits && <Action icon="edit" label="Rename" iconOnly onClick={() => setRenaming(u.id)} />}
            {me.role === "hq" && !u.departments.length && !children.length &&
              <Action icon="trash" label="Delete" iconOnly danger onClick={() => { if (confirm(`Delete ${u.name}?`)) run(() => api.del(`/org/branches/${u.id}`), "Unit deleted."); }} />}
          </span>
        </div>
        {detailing === u.id && <div className="ml-4 mt-1 sm:ml-5"><Details unit={u} onClose={() => setDetailing(null)} run={run} /></div>}
        {shown && (
          <ul className="ml-4 mt-1 space-y-1 border-l-2 pl-3 sm:ml-5 sm:pl-4" style={{ borderColor: `${c}66` }}>
            {adding?.under === u.id && <li><Add parent={u} me={me} what={adding.what} onClose={() => setAdding(null)} run={run} /></li>}
            {depts.map(d => (
              <li key={d.id} className="group relative flex flex-wrap items-center gap-2 rounded px-2 py-1 hover:bg-brand-50">
                <span aria-hidden className="absolute -left-3 top-1/2 h-px w-3 sm:-left-4 sm:w-4" style={{ backgroundColor: `${c}66` }} />
                <span aria-hidden className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: c }} />
                {renaming === d.id
                  ? <InlineName initial={d.name} onCancel={() => setRenaming(null)} onSave={name => { setRenaming(null); if (name !== d.name) run(() => api.patch(`/org/departments/${d.id}`, { name }), "Renamed."); }} />
                  : <span className="text-sm text-slate-800">{d.name}</span>}
                <button onClick={() => onPeople(d.name)} className="rounded-full bg-slate-100 px-2 text-[11px] text-slate-600 hover:bg-brand-100" title="Show these people">{staff.get(d.id) ?? 0} people</button>
                {me.role === "hq" && u.kind === "headquarters" && (
                  <button title="May this department read the whole organisation's activity log? Click to change."
                    onClick={() => run(() => api.patch(`/org/departments/${d.id}`, { audit_wide: !d.audit_wide }), "Audit access updated.")}
                    className={`inline-flex items-center gap-1 rounded-full border px-2 text-[11px] ${d.audit_wide ? "border-mark bg-brand-50 font-semibold text-slate-800" : "border-dashed border-slate-300 text-slate-500 hover:border-brand-400"}`}>
                    <Icon name="shield" className="h-3 w-3" />{d.audit_wide ? "Reads activity log" : "No activity log"}</button>)}
                <span className="ml-auto flex gap-1 md:opacity-60 md:group-focus-within:opacity-100 md:group-hover:opacity-100">
                  <Action icon="doc" label={d.about ? "Details" : "Add details"} onClick={() => setDetailing(detailing === d.id ? null : d.id)} />
                  <Action icon="edit" label="Rename" iconOnly onClick={() => setRenaming(d.id)} />
                  {canUnits && <Action icon="trash" label="Delete" iconOnly danger onClick={() => { if (confirm(`Delete ${d.name}?`)) run(() => api.del(`/org/departments/${d.id}`), "Department deleted."); }} />}
                </span>
                {detailing === d.id && <div className="w-full"><Details dept={d} onClose={() => setDetailing(null)} run={run} /></div>}
              </li>))}
            {children.map(unit)}
            {!depts.length && !children.length && adding?.under !== u.id && <li className="px-2 py-1 text-xs text-slate-400">Empty. Add a {p.unit_department.toLowerCase()} or a unit.</li>}
          </ul>)}
      </li>);
  };

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="min-w-[12rem] flex-1 sm:max-w-xs"><Input placeholder="Find in the structure" aria-label="Find in the structure" value={find} onChange={e => setFind(e.target.value)} /></div>
        <span className="text-xs text-slate-500">{tree.length} units | {departments} {p.unit_department.toLowerCase()}s</span>
        <span className="ml-auto flex gap-2">
          <Button variant="ghost" className="!py-1.5 !text-xs" onClick={() => setOpen(new Set(tree.map(u => u.id)))}>Expand all</Button>
          <Button variant="ghost" className="!py-1.5 !text-xs" onClick={() => setOpen(new Set(roots.map(u => u.id)))}>Collapse</Button>
          {me.role === "hq" && <Button className="!py-1.5 !text-xs" onClick={() => setAdding({ under: null, what: "unit" })}><Icon name="plus" className="h-3.5 w-3.5" /> Top-level unit</Button>}
        </span>
      </div>
      {adding && adding.under === null && <div className="mb-2"><Add parent={null} me={me} what="unit" onClose={() => setAdding(null)} run={run} /></div>}
      <ul className="space-y-1">{roots.map(unit)}</ul>
      {!tree.length && <p className="text-sm text-slate-500">Nothing yet. Add the first unit above.</p>}
      {needle && !roots.some(visible) && <p className="text-sm text-slate-500">Nothing matches "{find}".</p>}
    </Card>
  );
}

function Action({ icon, label, onClick, iconOnly, danger }: { icon: string; label: string; onClick: () => void; iconOnly?: boolean; danger?: boolean }) {
  return <button onClick={onClick} title={label} aria-label={label}
    className={`inline-flex items-center gap-1 rounded border border-slate-200 bg-surface px-1.5 py-1 text-[11px] ${danger ? "text-rose-700 hover:border-rose-300 hover:bg-rose-50" : "text-slate-600 hover:border-brand-400 hover:text-brand-700"}`}>
    <Icon name={icon} className="h-3.5 w-3.5" />{!iconOnly && label}</button>;
}

function InlineName({ initial, onSave, onCancel }: { initial: string; onSave: (v: string) => void; onCancel: () => void }) {
  const [v, setV] = useState(initial);
  const save = () => { if (v.trim().length >= 2) onSave(v.trim()); };
  return <span className="flex flex-wrap items-center gap-1">
    <Input autoFocus className="!w-64 !py-1" aria-label="New name" value={v} onChange={e => setV(e.target.value)} onKeyDown={e => { if (e.key === "Enter") save(); if (e.key === "Escape") onCancel(); }} />
    <Action icon="check" label="Save" iconOnly onClick={save} /><Action icon="x" label="Cancel" iconOnly onClick={onCancel} /></span>;
}

/** What a unit or department says about itself: shown in Explorer, and VYOMA can answer from it. */
function Details({ unit, dept, onClose, run }: { unit?: api.Branch; dept?: api.Dept; onClose: () => void; run: Run }) {
  const target = (unit ?? dept)!;
  const [about, setAbout] = useState(target.about ?? "");
  const [code, setCode] = useState(unit?.code ?? "");
  const [town, setTown] = useState(unit?.town ?? "");
  const save = () => {
    // only what was changed is sent, so the activity log says what was really edited
    const changes: Record<string, string> = {};
    if (about.trim() !== (target.about ?? "")) changes.about = about.trim();
    if (unit && code.trim() !== (unit.code ?? "")) changes.code = code.trim();
    if (unit && town.trim() !== (unit.town ?? "")) changes.town = town.trim();
    onClose();
    if (Object.keys(changes).length) run(() => api.patch(`/org/${unit ? "branches" : "departments"}/${target.id}`, changes), "Details saved.");
  };
  return (
    <div className="space-y-2 rounded-xl border border-dashed border-brand-300 bg-brand-50 p-3" onKeyDown={e => { if (e.key === "Escape") onClose(); }}>
      <p className="text-xs font-semibold text-slate-700">Details of {target.name}</p>
      <label className="block"><span className="mb-1 block text-xs text-slate-600">Description: what it does, subjects, facilities, anything people should know</span>
        <textarea autoFocus rows={4} maxLength={1500} value={about} onChange={e => setAbout(e.target.value)}
          className="w-full rounded-lg border border-slate-200 bg-surface px-3 py-2 text-sm" /></label>
      {unit && <div className="flex flex-wrap gap-2">
        <label className="block"><span className="mb-1 block text-xs text-slate-600">Short form</span>
          <Input className="!w-40 !py-1" maxLength={32} value={code} onChange={e => setCode(e.target.value)} /></label>
        <label className="block"><span className="mb-1 block text-xs text-slate-600">Location (only used when someone asks {BOT_NAME} where it is)</span>
          <Input className="!w-64 !py-1" maxLength={80} value={town} onChange={e => setTown(e.target.value)} /></label>
      </div>}
      <p className="text-[11px] text-slate-500">{unit
        ? `Anyone who signs in can be told this by ${BOT_NAME}. Do not write anything restricted.`
        : `Shown to people who can see this department. Do not write anything restricted.`}</p>
      <div className="flex gap-2">
        <Button className="!py-1" onClick={save}>Save details</Button>
        <Button variant="ghost" className="!py-1" onClick={onClose}>Cancel</Button>
        <span className="ml-auto self-center text-[11px] text-slate-400">{about.length}/1500</span>
      </div>
    </div>);
}

function Add({ parent, me, what, onClose, run }: { parent: api.Branch | null; me: api.Me; what: Adding["what"]; onClose: () => void; run: Run }) {
  const p = useProfile();
  const kinds: api.UnitKind[] = !parent ? ["headquarters", "cluster", "laboratory"] : me.role === "hq" ? ["cluster", "laboratory"] : ["laboratory", "cluster"];
  const [name, setName] = useState("");
  const [kind, setKind] = useState<api.UnitKind>(!parent ? "headquarters" : parent.kind === "headquarters" && me.role === "hq" ? "cluster" : "laboratory");
  const save = () => {
    const n = name.trim(); if (n.length < 2) return;
    onClose();
    if (what === "department") run(() => api.post("/org/departments", { branch_id: parent!.id, name: n }), "Department created with its own private store.");
    else run(() => api.post("/org/branches", { name: n, kind, parent_id: parent?.id ?? null }), "Unit created.");
  };
  return (
    <div className="flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-brand-300 bg-brand-50 p-2">
      <span className="text-xs font-semibold text-slate-600">New {what === "department" ? p.unit_department.toLowerCase() : "unit"}{parent ? ` in ${parent.name}` : ""}</span>
      <Input autoFocus className="!w-64 !py-1" placeholder="Name" aria-label="Name" value={name} onChange={e => setName(e.target.value)} onKeyDown={e => { if (e.key === "Enter") save(); if (e.key === "Escape") onClose(); }} />
      {what === "unit" && <Select aria-label="Type of unit" value={kind} onChange={e => setKind(e.target.value as api.UnitKind)}>{kinds.map(k => <option key={k} value={k}>{unitKindLabel(p, k)}</option>)}</Select>}
      <Button className="!py-1" disabled={name.trim().length < 2} onClick={save}>Add</Button>
      <Button variant="ghost" className="!py-1" onClick={onClose}>Cancel</Button>
    </div>);
}
