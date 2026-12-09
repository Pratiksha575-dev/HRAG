import { useState } from "react";
import { Badge, Button, Card, Empty, Icon, Input, LevelBadge, fmt } from "../components/ui";
import { useProfile } from "../profile";
import type { ChatFocus } from "../nav";

/* The documents, filed under their project so the list stays short however many there are: one folded row per
 * project, then one for the papers that belong to none. Each row holds the chosen department's own files and the files
 * other departments shared with the person. What is listed is decided by the server. */

export interface Doc { id: string; project_id: string | null; partner_shared: boolean; view_only: boolean; filename: string; max_level: string; default_level: string; shareable: boolean; created_at: string }
export interface SharedDoc { id: string; project_id: string | null; project: string | null; dept_id: string; department: string; filename: string; level: string; created_at: string }
export interface Project { id: string; name: string; external_id: string | null; owner_dept_id: string; participant_dept_ids: string[] }

export const NO_PROJECT = "none";
const PAGE = 50;

interface Group { key: string; name: string; reference: string | null; own: Doc[]; shared: SharedDoc[] }

export default function Library({ dept, deptName, manager, docs, shared, projects, opened, onToggle, onView, onAsk, onDownload, onDelete, onPartner, onViewOnly }: {
  dept: string; deptName: string; manager: boolean; docs: Doc[]; shared: SharedDoc[]; projects: Project[];
  opened: Set<string>; onToggle: (key: string) => void; onView: (d: { id: string; filename: string }) => void;
  onAsk?: (f: ChatFocus) => void;
  onDownload: (d: Doc) => void; onDelete: (d: Doc) => void; onPartner: (d: Doc) => void; onViewOnly: (d: Doc) => void;
}) {
  const p = useProfile();
  const [find, setFind] = useState("");
  const words = find.toLowerCase().split(/\s+/).filter(Boolean);
  const hit = (text: string) => words.every(w => text.toLowerCase().includes(w));

  const groups = new Map<string, Group>();
  const group = (key: string, fallback: string | null) => {
    let g = groups.get(key);
    if (!g) {
      const known = projects.find(x => x.id === key);
      g = { key, name: key === NO_PROJECT ? "Not part of a project" : known?.name ?? fallback ?? "Another project", reference: known?.external_id ?? null, own: [], shared: [] };
      groups.set(key, g);
    }
    return g;
  };
  for (const d of docs) {
    const g = group(d.project_id ?? NO_PROJECT, null);
    if (hit(`${d.filename} ${g.name} ${g.reference ?? ""}`)) g.own.push(d);
  }
  const others = shared.filter(d => d.dept_id !== dept);
  for (const d of others) {
    const g = group(d.project_id ?? NO_PROJECT, d.project);
    if (hit(`${d.filename} ${g.name} ${g.reference ?? ""} ${d.department}`)) g.shared.push(d);
  }
  const list = [...groups.values()].filter(g => g.own.length || g.shared.length)
    .sort((a, b) => Number(a.key === NO_PROJECT) - Number(b.key === NO_PROJECT) || a.name.localeCompare(b.name));

  return (
    <Card title={`Documents (${docs.length} in this ${p.unit_department.toLowerCase()}${others.length ? `, ${others.length} shared with you` : ""})`}
      action={<Input className="max-w-xs" placeholder="Find a file or project" aria-label="Find a file or project" value={find} onChange={e => setFind(e.target.value)} />}>
      {!list.length && <Empty text={words.length ? "No file or project matches." : "No documents you can see."} />}
      <div className="space-y-2">
        {list.map(g => {
          const show = words.length > 0 || list.length === 1 || opened.has(g.key);
          return (
            <section key={g.key} id={`library-${g.key}`} className="scroll-mt-4 rounded-lg border border-slate-200">
              <button className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2.5 text-left hover:bg-brand-50" aria-expanded={show} onClick={() => onToggle(g.key)}>
                <Icon name="chevron" className={`h-4 w-4 shrink-0 text-slate-400 ${show ? "rotate-90" : ""}`} />
                <Icon name={g.key === NO_PROJECT ? "doc" : "target"} className="h-4 w-4 shrink-0 text-brand-700" />
                <span className="min-w-[12rem] flex-1 text-sm font-medium text-slate-800">{g.name}{g.reference && <span className="ml-2 text-xs font-normal text-slate-500">{g.reference}</span>}</span>
                <span className="flex flex-wrap gap-1.5">
                  {!!g.own.length && <Badge>{g.own.length} in {deptName || `this ${p.unit_department.toLowerCase()}`}</Badge>}
                  {!!g.shared.length && <Badge tone="amber">{g.shared.length} shared with you</Badge>}
                </span>
              </button>
              {show && <div className="space-y-3 border-t border-slate-200 p-3">
                {onAsk && g.key !== NO_PROJECT && <button className="text-xs font-medium text-brand-700 underline" title="Ask the assistant about this project only" onClick={() => onAsk({ kind: "project", id: g.key, name: g.name })}>Ask the assistant about this project</button>}
                {!!g.own.length && <Paged rows={g.own} render={rows => <>
                  <Heading text={`From ${deptName || `this ${p.unit_department.toLowerCase()}`}`} />
                  <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>File</th><th>Highest level</th><th>Default</th><th>Sharing</th><th>Added</th><th>Actions</th></tr></thead>
                    <tbody>{rows.map(d => {
                      const partners = !!projects.find(x => x.id === d.project_id)?.participant_dept_ids.length;
                      return <tr key={d.id} className="border-t border-slate-100"><td className="py-1.5"><FileName name={d.filename} onClick={() => onView(d)} /></td>
                        <td><LevelBadge level={d.max_level} /></td><td><LevelBadge level={d.default_level} /></td>
                        <td className="text-xs">{!d.shareable ? p.flag_restricted : partners ? <button className="underline" onClick={() => onPartner(d)}>{d.partner_shared ? "Shared with partners (stop)" : "Share with partners"}</button> : "-"}
                          {manager && <div><button className="underline" title="Who may download the original file" onClick={() => onViewOnly(d)}>{d.view_only ? "View only (allow downloads)" : "Make view only"}</button></div>}</td>
                        <td className="text-xs">{fmt(d.created_at)}</td>
                        <td className="whitespace-nowrap text-xs">{onAsk && <button className="mr-3 underline" title="Ask the assistant about this file only" onClick={() => onAsk({ kind: "document", id: d.id, name: d.filename })}>Ask</button>}<button className="mr-3 underline" onClick={() => onDownload(d)}>Download</button><button className="text-rose-700 underline" onClick={() => onDelete(d)}>Delete</button></td></tr>;
                    })}</tbody></table></>} />}
                {!!g.shared.length && <Paged rows={g.shared} render={rows => <>
                  <Heading text="Shared with you by others" />
                  <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>File</th><th>From</th><th>Level you can read</th><th>Added</th></tr></thead>
                    <tbody>{rows.map(d => <tr key={d.id} className="border-t border-slate-100"><td className="py-1.5"><FileName name={d.filename} onClick={() => onView(d)} /></td>
                      <td className="text-xs">{d.department}</td><td><LevelBadge level={d.level} /></td><td className="text-xs">{fmt(d.created_at)}{onAsk && <button className="ml-3 underline" title="Ask the assistant about this file only" onClick={() => onAsk({ kind: "document", id: d.id, name: d.filename })}>Ask</button>}</td></tr>)}</tbody></table></>} />}
              </div>}
            </section>);
        })}
      </div>
    </Card>);
}

const Heading = ({ text }: { text: string }) => <h4 className="mb-1 text-xs font-semibold text-slate-500">{text}</h4>;
const FileName = ({ name, onClick }: { name: string; onClick: () => void }) =>
  <button className="inline-flex items-center gap-1.5 break-all text-left font-medium text-brand-700 hover:underline" onClick={onClick}><Icon name="eye" className="h-3.5 w-3.5 shrink-0" />{name}</button>;

/** A long project shows its newest files first, fifty at a time. */
function Paged<T>({ rows, render }: { rows: T[]; render: (shown: T[]) => JSX.Element }) {
  const [limit, setLimit] = useState(PAGE);
  return <div>{render(rows.slice(0, limit))}
    {rows.length > limit && <Button variant="ghost" className="mt-2 !py-1 !text-xs" onClick={() => setLimit(limit + PAGE)}>Show more ({rows.length - limit} left)</Button>}</div>;
}
