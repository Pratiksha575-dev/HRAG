import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import * as api from "../api";
import { useProfile } from "../profile";
import { groupsOf, pathOf } from "./orgshape";
import { Icon, Input, unitKindLabel } from "./ui";

/* Choosing from a long list: a button showing the current choice, opening a window with a search box. Departments and
 * units are chosen in two steps (first the lab or cluster on the left, then what is inside it) or found by typing. */

export interface Option { id: string; label: string; hint?: string; colour?: string }

function Trigger({ chosen, placeholder, disabled, onClick, label }: { chosen?: Option; placeholder: string; disabled?: boolean; onClick: () => void; label: string }) {
  return (
    <button type="button" disabled={disabled} onClick={onClick} aria-haspopup="dialog" aria-label={`${label}: ${chosen?.label ?? placeholder}`}
      className="flex w-full min-w-0 items-center gap-2 rounded-lg border border-slate-200 bg-surface px-3 py-2 text-left text-sm hover:border-brand-400 disabled:cursor-not-allowed disabled:opacity-60">
      {chosen?.colour && <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: chosen.colour }} />}
      <span className="min-w-0 flex-1 break-words">
        {chosen ? <><span className="text-slate-800">{chosen.label}</span>{chosen.hint && <span className="text-xs text-slate-500"> | {chosen.hint}</span>}</>
          : <span className="text-slate-400">{placeholder}</span>}
      </span>
      <Icon name="chevron" className="h-3.5 w-3.5 shrink-0 rotate-90 text-slate-400" />
    </button>
  );
}

function Dialog({ title, find, onFind, onEnter, onClose, children }: { title: string; find: string; onFind: (v: string) => void; onEnter: () => void; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [onClose]);
  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center p-3 pt-[8vh]" role="dialog" aria-modal="true" aria-label={title}>
      <button type="button" aria-label="Close" tabIndex={-1} className="absolute inset-0 bg-black/45" onClick={onClose} />
      <div className="relative flex max-h-[80vh] w-full max-w-2xl animate-fadeUp flex-col overflow-hidden rounded-xl border border-slate-300 bg-surface shadow-xl">
        <div className="border-b border-slate-200 p-3">
          <div className="mb-2 flex items-center justify-between"><h2 className="font-display text-base text-slate-900">{title}</h2>
            <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1 text-slate-500 hover:bg-slate-100"><Icon name="x" /></button></div>
          <Input autoFocus value={find} placeholder="Type to search" aria-label="Search" onChange={e => onFind(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); onEnter(); } }} />
        </div>
        {children}
      </div>
    </div>, document.body);
}

const row = (on: boolean) => `flex w-full items-center gap-2.5 rounded px-3 py-2 text-left text-sm ${on ? "bg-brand-100 font-medium text-slate-900" : "text-slate-700 hover:bg-brand-50"}`;
const Dot = ({ colour }: { colour?: string }) => <span aria-hidden className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: colour ?? "rgb(var(--sl-300))" }} />;
const every = (text: string, query: string) => query.toLowerCase().split(/\s+/).filter(Boolean).every(w => text.toLowerCase().includes(w));

/** A searchable single list (people, projects). */
export function SearchSelect({ options, value, onChange, title, placeholder = "Choose...", disabled }:
  { options: Option[]; value: string; onChange: (id: string) => void; title: string; placeholder?: string; disabled?: boolean }) {
  const [open, setOpen] = useState(false); const [find, setFind] = useState("");
  const shown = options.filter(o => every(`${o.label} ${o.hint ?? ""}`, find));
  const pick = (id: string) => { onChange(id); setOpen(false); setFind(""); };
  return <>
    <Trigger label={title} chosen={options.find(o => o.id === value)} placeholder={placeholder} disabled={disabled} onClick={() => setOpen(true)} />
    {open && <Dialog title={title} find={find} onFind={setFind} onEnter={() => shown[0] && pick(shown[0].id)} onClose={() => { setOpen(false); setFind(""); }}>
      <div className="min-h-0 flex-1 overflow-y-auto p-2">
        {shown.slice(0, 200).map(o => <button type="button" key={o.id} onClick={() => pick(o.id)} className={row(o.id === value)}>
          <span className="min-w-0 flex-1 truncate">{o.label}</span>{o.hint && <span className="shrink-0 truncate text-xs text-slate-500">{o.hint}</span>}</button>)}
        {!shown.length && <p className="p-4 text-center text-sm text-slate-500">Nothing matches.</p>}
        {shown.length > 200 && <p className="p-2 text-center text-xs text-slate-500">Showing 200 of {shown.length}. Keep typing to narrow down.</p>}
      </div>
    </Dialog>}
  </>;
}

/** Choose a department (`what="department"`) or a whole unit (`what="unit"`) from the organisation tree. With
 *  `full` the choice is shown with every unit above it; the tree given must then contain those units. */
export function OrgPicker({ tree, what, value, onChange, only, exclude, none, placeholder, disabled, full }:
  { tree: api.Branch[]; what: "department" | "unit"; value: string; onChange: (id: string) => void; only?: Set<string>; exclude?: string[];
    none?: string; placeholder?: string; disabled?: boolean; full?: boolean }) {
  const p = useProfile();
  const [open, setOpen] = useState(false); const [find, setFind] = useState(""); const [left, setLeft] = useState("");
  const allowed = (id: string) => (!only || only.has(id)) && !exclude?.includes(id);
  const groups = useMemo(() => groupsOf(tree), [tree]);
  const groupName = (g: (typeof groups)[number]) => g.own && what === "department" ? `${unitKindLabel(p, g.head.kind)} ${p.unit_department.toLowerCase()}s` : g.head.name;

  // left column: for departments, every unit that has some; for units, the top branches
  const columns = what === "department"
    ? groups.map(g => ({ g, entries: g.units.filter(u => u.departments.some(d => allowed(d.id))).map(u => ({ id: u.id, label: g.own ? groupName(g) : u.name })) })).filter(c => c.entries.length)
    : groups.filter(g => g.units.some(u => allowed(u.id))).map(g => ({ g, entries: [{ id: g.id, label: groupName(g) }] }));
  const items = (unitOrGroup: string): Option[] => what === "department"
    ? groups.flatMap(g => g.units.filter(u => u.id === unitOrGroup).flatMap(u => u.departments.filter(d => allowed(d.id)).map(d => ({ id: d.id, label: d.name, hint: full ? pathOf(u, tree) : u.name, colour: g.colour }))))
    : (groups.find(g => g.id === unitOrGroup)?.units ?? []).filter(u => allowed(u.id)).map(u => ({ id: u.id, label: u.name, hint: full && pathOf(u, tree) !== u.name ? pathOf(u, tree) : unitKindLabel(p, u.kind), colour: groups.find(g => g.id === unitOrGroup)!.colour }));
  const all = columns.flatMap(c => c.entries.flatMap(e => items(e.id)));
  const chosen = value === "" && none ? { id: "", label: none } : all.find(o => o.id === value);

  const holding = what === "department" ? tree.find(u => u.departments.some(d => d.id === value))?.id : groups.find(g => g.units.some(u => u.id === value))?.id;
  const flat = columns.flatMap(c => c.entries);
  const at = flat.some(e => e.id === left) ? left : flat.some(e => e.id === holding) ? holding! : flat[0]?.id ?? "";
  const found = find.trim() ? all.filter(o => every(`${o.label} ${o.hint ?? ""}`, find)) : null;
  const close = () => { setOpen(false); setFind(""); setLeft(""); };
  const pick = (id: string) => { onChange(id); close(); };
  const title = what === "department" ? `Choose a ${p.unit_department.toLowerCase()}` : "Choose a unit";

  const list = (options: Option[], showHint: boolean) => options.map(o => (
    <button type="button" key={o.id} onClick={() => pick(o.id)} className={row(o.id === value)}>
      <Dot colour={o.colour} /><span className="min-w-0 flex-1">{o.label}</span>
      {showHint && o.hint && <span className="max-w-[55%] shrink-0 text-right text-xs text-slate-500">{o.hint}</span>}
      {o.id === value && <Icon name="check" className="h-4 w-4 shrink-0 text-brand-700" />}
    </button>));

  return <>
    <Trigger label={title} chosen={chosen} placeholder={placeholder ?? title} disabled={disabled} onClick={() => setOpen(true)} />
    {open && <Dialog title={title} find={find} onFind={setFind} onEnter={() => found?.[0] && pick(found[0].id)} onClose={close}>
      {none && !found && <div className="border-b border-slate-200 p-2"><button type="button" onClick={() => pick("")} className={row(value === "")}>{none}</button></div>}
      {found ? (
        <div className="min-h-0 flex-1 overflow-y-auto p-2">{list(found, true)}{!found.length && <p className="p-4 text-center text-sm text-slate-500">Nothing matches.</p>}</div>
      ) : (
        <div className="grid min-h-0 flex-1 grid-rows-[minmax(0,2fr)_minmax(0,3fr)] sm:h-[26rem] sm:grid-cols-[minmax(0,2fr)_minmax(0,3fr)] sm:grid-rows-1">
          <div className="min-h-0 overflow-y-auto border-b border-slate-200 bg-slate-50 p-2 sm:border-b-0 sm:border-r">
            {columns.map(({ g, entries }) => what === "unit" || g.own ? (
              entries.map(e => <button type="button" key={e.id} onClick={() => setLeft(e.id)} className={row(at === e.id)}><Dot colour={g.colour} /><span className="min-w-0 flex-1">{e.label}</span><Icon name="chevron" className="h-3.5 w-3.5 text-slate-400" /></button>)
            ) : (
              <div key={g.id} className="mb-1">
                <div className="flex items-center gap-2.5 px-3 pb-1 pt-2 text-[11px] font-semibold text-slate-500"><Dot colour={g.colour} />{groupName(g)}</div>
                {entries.map(e => <button type="button" key={e.id} onClick={() => setLeft(e.id)} className={`${row(at === e.id)} !pl-8`}><span className="min-w-0 flex-1">{e.label}</span><Icon name="chevron" className="h-3.5 w-3.5 text-slate-400" /></button>)}
              </div>))}
          </div>
          <div className="min-h-0 overflow-y-auto p-2">{list(items(at), what === "unit")}</div>
        </div>
      )}
    </Dialog>}
  </>;
}

/** The departments a person manages (headquarters: all). The server decides; this only keeps the lists short. */
export function managedDepartments(tree: api.Branch[], me: api.Me): Set<string> {
  if (me.role === "hq") return new Set(tree.flatMap(u => u.departments.map(d => d.id)));
  if (me.role === "hod") return new Set(me.dept_id ? [me.dept_id] : []);
  const inside = new Set<string>(me.branch_id ? [me.branch_id] : []);
  for (let grew = true; grew;) { grew = false; tree.forEach(u => { if (u.parent_id && inside.has(u.parent_id) && !inside.has(u.id)) { inside.add(u.id); grew = true; } }); }
  return new Set(tree.filter(u => inside.has(u.id)).flatMap(u => u.departments.map(d => d.id)));
}
