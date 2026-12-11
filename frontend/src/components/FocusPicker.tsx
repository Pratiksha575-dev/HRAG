import { useEffect, useMemo, useState } from "react";
import { createPortal } from "react-dom";
import * as api from "../api";
import type { ChatFocus } from "../nav";
import { Button, Icon, Input } from "./ui";

/* "Ask about..." in the chat: tick any projects and files (together, if you like) and every question is answered from those
 * alone. The lists are only what the person may already see on the Documents screen; the server checks the choice again
 * with every question, and it can only narrow what they may read. */

interface P { id: string; name: string; external_id?: string | null }
interface D { id: string; filename: string; project_id: string | null; project?: string | null; department?: string }
const every = (text: string, query: string) => query.toLowerCase().split(/\s+/).filter(Boolean).every(w => text.toLowerCase().includes(w));
const same = (a: ChatFocus, b: ChatFocus) => a.kind === b.kind && a.id === b.id;

export default function FocusPicker({ current, onApply, onClose }: { current: ChatFocus[]; onApply: (f: ChatFocus[]) => void; onClose: () => void }) {
  const [tab, setTab] = useState<"project" | "document">("project");
  const [find, setFind] = useState("");
  const [picked, setPicked] = useState<ChatFocus[]>(current);
  const [projects, setProjects] = useState<P[] | null>(null);
  const [docs, setDocs] = useState<D[] | null>(null);
  // project id -> files this person can read; null until known (and if the server is older), then nothing is marked
  const [counts, setCounts] = useState<Record<string, number> | null>(null);

  useEffect(() => {
    api.get<P[]>("/projects").then(setProjects).catch(() => setProjects([]));
    api.get<Record<string, number>>("/documents/project-counts").then(setCounts).catch(() => setCounts(null));
    Promise.all([api.get<D[]>("/documents").catch(() => [] as D[]), api.get<D[]>("/documents/shared").catch(() => [] as D[])])
      .then(([own, shared]) => setDocs([...own, ...shared.filter(s => !own.some(o => o.id === s.id))]));
  }, []);
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", key, true);
    return () => window.removeEventListener("keydown", key, true);
  }, [onClose]);

  const toggle = (f: ChatFocus) => setPicked(l => l.some(x => same(x, f)) ? l.filter(x => !same(x, f)) : [...l, f]);
  const projectName = useMemo(() => new Map((projects ?? []).map(p => [p.id, p.name])), [projects]);
  const rows = useMemo(() => {
    if (tab === "project") return (projects ?? []).filter(p => every(`${p.name} ${p.external_id ?? ""}`, find))
      .map(p => {
        const files = counts ? counts[p.id] ?? 0 : null;
        const note = files === null ? "" : files === 0 ? "No files you can read" : `${files} file${files === 1 ? "" : "s"}`;
        return { id: p.id, label: p.name, hint: [p.external_id, note].filter(Boolean).join(" | "), empty: files === 0,
          focus: { kind: "project", id: p.id, name: p.name } as ChatFocus };
      });
    return (docs ?? []).map(d => ({ d, hint: [d.project ?? (d.project_id ? projectName.get(d.project_id) : null) ?? "", d.department ?? ""].filter(Boolean).join(" | ") }))
      .filter(x => every(`${x.d.filename} ${x.hint}`, find))
      .map(x => ({ id: x.d.id, label: x.d.filename, hint: x.hint, empty: false, focus: { kind: "document", id: x.d.id, name: x.d.filename } as ChatFocus }));
  }, [tab, find, projects, docs, projectName, counts]);
  const loading = tab === "project" ? projects === null : docs === null;
  const count = (k: "project" | "document") => picked.filter(x => x.kind === k).length;

  const tabBtn = (id: "project" | "document", label: string) =>
    <button type="button" onClick={() => setTab(id)} aria-pressed={tab === id}
      className={`rounded-lg px-3 py-1.5 text-sm ${tab === id ? "bg-brand-100 font-medium text-slate-900" : "text-slate-600 hover:bg-brand-50"}`}>{label}{count(id) > 0 && <span className="ml-1.5 rounded-full bg-brand-600 px-1.5 text-[11px] text-white">{count(id)}</span>}</button>;

  return createPortal(
    <div className="fixed inset-0 z-50 flex items-start justify-center p-3 pt-[8vh]" role="dialog" aria-modal="true" aria-label="Ask about">
      <button type="button" aria-label="Close" tabIndex={-1} className="absolute inset-0 bg-black/45" onClick={onClose} />
      <div className="relative flex max-h-[80vh] w-full max-w-2xl animate-fadeUp flex-col overflow-hidden rounded-xl border border-slate-300 bg-surface shadow-xl">
        <div className="border-b border-slate-200 p-3">
          <div className="mb-2 flex items-center justify-between"><h2 className="font-display text-base text-slate-900">Ask about projects and files</h2>
            <button type="button" onClick={onClose} aria-label="Close" className="rounded p-1 text-slate-500 hover:bg-slate-100"><Icon name="x" /></button></div>
          <p className="mb-2 text-xs text-slate-500">Tick as many as you like, projects and files together. Questions are then answered only from those, and only from the parts you may read.</p>
          <div className="mb-2 flex gap-1">{tabBtn("project", "Projects")}{tabBtn("document", "Files")}</div>
          <Input autoFocus value={find} placeholder="Type to search" aria-label="Search" onChange={e => setFind(e.target.value)}
            onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); if (rows[0]) toggle(rows[0].focus); } }} />
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {rows.slice(0, 200).map(o => {
            const on = picked.some(x => same(x, o.focus));
            return (
              <button type="button" key={o.id} role="checkbox" aria-checked={on} onClick={() => toggle(o.focus)}
                className={`flex w-full items-center gap-2.5 rounded px-3 py-2 text-left text-sm ${on ? "bg-brand-100 font-medium text-slate-900" : "text-slate-700 hover:bg-brand-50"}`}>
                <span aria-hidden className={`flex h-4 w-4 shrink-0 items-center justify-center rounded border ${on ? "border-brand-600 bg-brand-600 text-white" : "border-slate-400"}`}>{on && <Icon name="check" className="h-3 w-3" />}</span>
                <Icon name={o.focus.kind === "project" ? "target" : "file"} className="h-3.5 w-3.5 shrink-0 text-brand-700" />
                <span className="min-w-0 flex-1 truncate">{o.label}</span>{o.hint && <span className={`shrink-0 truncate text-xs ${o.empty ? "italic text-amber-700" : "text-slate-500"}`}>{o.hint}</span>}
              </button>);
          })}
          {loading && <p className="p-4 text-center text-sm text-slate-500">Loading...</p>}
          {!loading && !rows.length && <p className="p-4 text-center text-sm text-slate-500">{find ? "Nothing matches." : tab === "project" ? "There are no projects to choose from." : "There are no files to choose from."}</p>}
          {rows.length > 200 && <p className="p-2 text-center text-xs text-slate-500">Showing 200 of {rows.length}. Keep typing to narrow down.</p>}
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 p-3">
          <button type="button" disabled={!picked.length} onClick={() => setPicked([])} className="text-sm text-slate-600 underline disabled:no-underline disabled:opacity-50">Clear the choice</button>
          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-500">{picked.length ? `${count("project")} project${count("project") === 1 ? "" : "s"}, ${count("document")} file${count("document") === 1 ? "" : "s"}` : "Nothing chosen: asks about everything you can access"}</span>
            <Button onClick={() => onApply(picked)}>{picked.length ? "Use this choice" : "Ask about everything"}</Button>
          </div>
        </div>
      </div>
    </div>, document.body);
}
