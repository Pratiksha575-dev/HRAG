import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api";
import { Icon, Spinner } from "./ui";
import type { Go, Tab } from "../nav";

interface Item { group: string; label: string; hint?: string; icon: string; run: () => void }
const PER_GROUP = 6;

/** Ctrl+K: jump to a screen, unit, department, project, person or document, or ask the question that was typed. Every
 *  list is fetched with the signed-in person's own permissions, so it only offers what they may already open. */
export default function Palette({ me, pages, go, onClose }: { me: api.Me; pages: { id: Tab; label: string; icon: string }[]; go: Go; onClose: () => void }) {
  const [q, setQ] = useState("");
  const [at, setAt] = useState(0);
  const [data, setData] = useState<{ units: api.ExploreUnit[]; people: { id: string; username: string; full_name: string | null }[]; docs: { id: string; filename: string }[] } | null>(null);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    Promise.all([
      api.get<api.ExploreUnit[]>("/org/explore").catch(() => []),
      me.role === "employee" ? Promise.resolve([]) : api.get<{ id: string; username: string; full_name: string | null }[]>("/org/users").catch(() => []),
      api.get<{ id: string; filename: string }[]>("/documents").catch(() => []),
    ]).then(([units, people, docs]) => setData({ units, people, docs }));
  }, []);

  const items = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    const hit = (s: string) => words.every(w => s.toLowerCase().includes(w));
    const out: Item[] = [];
    const add = (group: string, all: Item[]) => out.push(...all.filter(i => hit(`${i.label} ${i.hint ?? ""}`)).slice(0, PER_GROUP).map(i => ({ ...i, group })));
    add("Screens", pages.map(t => ({ group: "", label: t.label, icon: t.icon, run: () => go(t.id) })));
    if (words.length && data) {
      add("Units and departments", data.units.flatMap(u => [
        { group: "", label: u.name, hint: u.code ?? "", icon: "org", run: () => go("explore", { unit: u.id }) },
        ...u.departments.map(d => ({ group: "", label: d.name, hint: u.name, icon: "org", run: () => go("explore", { dept: d.id }) }))]));
      const projects = new Map(data.units.flatMap(u => u.departments.flatMap(d => d.projects.filter(j => j.owner).map(j => [j.id, { j, d }] as const))));
      add("Projects", [...projects.values()].map(({ j, d }) => ({ group: "", label: j.name, hint: `${j.reference ?? ""} ${d.name}`, icon: "target", run: () => go("explore", { dept: d.id }) })));
      add("People", data.people.map(u => ({ group: "", label: u.full_name ?? u.username, hint: u.username, icon: "user", run: () => go("admin", { find: u.username }) })));
      add("Documents", data.docs.map(d => ({ group: "", label: d.filename, icon: "doc", run: () => go("upload", { viewDoc: d }) })));
    }
    if (q.trim().length > 2) out.push({ group: "Ask", label: `Ask: ${q.trim()}`, icon: "chat", run: () => go("chat", { ask: q.trim() }) });
    return out;
  }, [q, data]);

  useEffect(() => setAt(0), [q]);
  useEffect(() => { list.current?.querySelector("[data-on=true]")?.scrollIntoView({ block: "nearest" }); }, [at]);
  const key = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setAt(i => Math.min(items.length - 1, i + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setAt(i => Math.max(0, i - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); items[at]?.run(); }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/45 p-3 pt-[8vh]" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-label="Search" className="flex max-h-[80vh] w-full max-w-xl flex-col overflow-hidden rounded-xl border border-slate-300 bg-surface">
        <div className="flex items-center gap-2 border-b-2 border-mark px-3 py-2.5 text-slate-500">
          <Icon name="search" />
          <input autoFocus value={q} onChange={e => setQ(e.target.value)} onKeyDown={key} placeholder="Search screens, departments, projects, people, documents..." aria-label="Search"
            className="min-w-0 flex-1 border-0 bg-transparent text-sm text-slate-900 !ring-0 placeholder:text-slate-400" />
          {!data && <Spinner />}
          <button onClick={onClose} aria-label="Close" className="rounded p-1 hover:text-slate-800"><Icon name="x" /></button>
        </div>
        <div ref={list} className="overflow-y-auto py-1">
          {items.map((it, i) => (
            <div key={`${it.group}-${it.label}-${i}`}>
              {it.group !== items[i - 1]?.group && <div className="px-3 pb-1 pt-2 text-[11px] font-semibold text-slate-500">{it.group}</div>}
              <button data-on={i === at} onMouseMove={() => setAt(i)} onClick={it.run} className={`flex w-full items-center gap-2.5 px-3 py-1.5 text-left text-sm ${i === at ? "bg-brand-100 text-slate-900" : "text-slate-700"}`}>
                <Icon name={it.icon} className="h-4 w-4 shrink-0 text-slate-500" /><span className="min-w-0 truncate">{it.label}</span>
                {it.hint && <span className="ml-auto min-w-0 max-w-[45%] truncate text-[11px] text-slate-500">{it.hint}</span>}
              </button>
            </div>))}
          {!items.length && <p className="px-3 py-4 text-sm text-slate-500">Nothing found.</p>}
        </div>
      </div>
    </div>
  );
}
