import { useEffect, useRef, useState } from "react";
import type { Go, Intent } from "../nav";
import * as api from "../api";
import { OrgPicker } from "../components/Pickers";
import SourceViewer from "../components/SourceViewer";
import { Button, Captioned, Card, ErrorBox, Field, Icon, Input, Ok, Select, errMsg, levelLabel } from "../components/ui";
import { useProfile } from "../profile";
import Library, { NO_PROJECT, type Doc, type Project, type SharedDoc } from "./Library";
interface Item { file: File; path: string; name: string; level: "" | api.LevelName; state: "ready" | "skipped" | "uploading" | "done" | "failed"; note?: string }

const TEXT_EXT = /\.(txt|md|csv|log)$/i;
const SUPPORTED = /\.(txt|md|csv|log|pdf|docx|xlsx|xlsm|pptx|pptm)$/i;
const HAS_MARK = /\[\[\s*\/?\s*[a-z_ -]+\s*\]\]/i;
const MARKS = [["PUBLIC", "level_public"], ["CLUSTER", "level_cluster"], ["LAB", "level_lab"], ["INTERNAL", "level_internal"], ["CONFIDENTIAL", "level_confidential"], ["DEPARTMENT-RESTRICTED", "flag_restricted"]] as const;

/** Files picked one by one or as a whole folder. Hidden and system files are left out; two files with the same name in
 *  different sub-folders keep the folder in their name so they can be told apart. */
function toItems(files: File[]): Item[] {
  const real = files.filter(f => !/^(\.|~\$)|^(thumbs\.db|desktop\.ini)$/i.test(f.name));
  const count = new Map<string, number>();
  real.forEach(f => count.set(f.name, (count.get(f.name) ?? 0) + 1));
  return real.map(file => {
    const path = file.webkitRelativePath || file.name;
    const name = count.get(file.name)! > 1 ? path.split("/").slice(1).join(" - ") || file.name : file.name;
    const ok = SUPPORTED.test(file.name);
    return { file, path, name, level: "", state: ok ? "ready" : "skipped", note: ok ? undefined : "file type not supported" };
  });
}

export default function Upload({ me, intent, go }: { me: api.Me; intent?: Intent | null; go?: Go }) {
  const p = useProfile();
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [deptId, setDeptId] = useState("");
  const arrived = useRef(0);
  const [projectId, setProjectId] = useState("");
  const [level, setLevel] = useState<api.LevelName>("internal");
  const [shareable, setShareable] = useState(true);
  const [partnerShared, setPartnerShared] = useState(false);
  const [viewOnly, setViewOnly] = useState(false);
  const [skipSame, setSkipSame] = useState(true);
  const [items, setItems] = useState<Item[]>([]);
  const [content, setContent] = useState<string | null>(null);   // editable text when ONE file is chosen (any type)
  const [reading, setReading] = useState(false);
  const [docs, setDocs] = useState<Doc[]>([]);
  const [shared, setShared] = useState<SharedDoc[]>([]);
  const [opened, setOpened] = useState<Set<string>>(new Set());     // project rows unfolded in the list
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const stop = useRef(false);
  const ta = useRef<HTMLTextAreaElement>(null);
  const [viewing, setViewing] = useState<{ id: string; filename: string } | null>(null);

  useEffect(() => {
    api.get<api.Branch[]>("/org/tree").then(t => {
      setTree(t);
      const all = t.flatMap(b => b.departments);
      const first = all.find(d => d.id === intent?.dept) ?? all.find(d => d.id === me.dept_id) ?? all[0];
      if (first) setDeptId(first.id);
    }).catch(e => setErr(errMsg(e)));
    api.get<Project[]>("/projects").then(setProjects).catch(() => {});
  }, []);
  const loadDocs = () => {
    api.get<SharedDoc[]>("/documents/shared").then(setShared).catch(e => setErr(errMsg(e)));
    if (deptId) api.get<Doc[]>(`/documents?dept_id=${deptId}`).then(setDocs).catch(e => setErr(errMsg(e)));
  };
  useEffect(() => { loadDocs(); }, [deptId]);

  // arrived from the explorer or search: show that department's files with the project unfolded
  useEffect(() => {
    if (!intent || arrived.current === intent.n || (!intent.dept && !intent.project)) return;
    arrived.current = intent.n;
    if (intent.dept && tree.some(b => b.departments.some(d => d.id === intent.dept))) setDeptId(intent.dept);
    if (intent.project) {
      setOpened(o => new Set(o).add(intent.project!));
      setTimeout(() => document.getElementById(`library-${intent.project}`)?.scrollIntoView({ behavior: "smooth", block: "start" }), 400);
    }
  }, [intent, tree]);

  const choose = async (files: File[]) => {
    const next = toItems(files);
    setItems(next); setContent(null); setOk(null); setErr(next.length || !files.length ? null : "No files found there.");
    // A text box counts every line end as one character. Windows files have two, so without this the markers
    // would land before the selected text and its last words would be stored under the wrong label.
    if (next.length === 1 && next[0].state === "ready") {
      const only = next[0].file;
      if (TEXT_EXT.test(only.name)) { setContent((await only.text()).replace(/\r\n?/g, "\n")); return; }
      // Every other type: the server reads the text the way it will index it, so it can be labelled the same way.
      setReading(true);
      try {
        const fd = new FormData(); fd.append("file", only);
        const r = await api.upload<{ text: string }>("/documents/extract", fd);
        setContent(r.text.replace(/\r\n?/g, "\n"));
      } catch (e) { setErr(`Paragraph labelling is not available for this file: ${errMsg(e)}`); }
      finally { setReading(false); }
    }
  };
  const picked = (e: React.ChangeEvent<HTMLInputElement>) => { const files = Array.from(e.target.files ?? []); e.target.value = ""; choose(files); };

  const wrapSelection = (tag: string) => {
    const el = ta.current; if (!el || content === null) return;
    const { selectionStart: s, selectionEnd: e } = el;
    if (s === e) { setErr("Select the paragraph(s) to label first."); return; }
    setErr(null);
    setContent(content.slice(0, s) + `[[${tag}]]` + content.slice(s, e) + `[[/${tag}]]` + content.slice(e));
  };

  const projs = projects.filter(x => x.owner_dept_id === deptId || x.participant_dept_ids.includes(deptId));
  const hasPartners = (id: string | null) => !!projects.find(x => x.id === id)?.participant_dept_ids.length;
  const canShare = hasPartners(projectId);
  const waiting = items.filter(i => i.state === "ready" || i.state === "failed");
  const done = items.filter(i => i.state === "done").length;
  const update = (index: number, change: Partial<Item>) => setItems(all => all.map((x, i) => i === index ? { ...x, ...change } : x));

  const submit = async () => {
    setErr(null); setOk(null); setBusy(true); stop.current = false;
    const have = new Set(docs.map(d => d.filename));
    let added = 0, failed = 0, skipped = 0;
    for (let i = 0; i < items.length && !stop.current; i++) {
      const it = items[i];
      if (it.state !== "ready" && it.state !== "failed") continue;
      if (skipSame && have.has(it.name)) { update(i, { state: "skipped", note: "already in this department" }); skipped++; continue; }
      update(i, { state: "uploading", note: undefined });
      try {
        const fd = new FormData();
        const asText = content !== null && TEXT_EXT.test(it.name);
        fd.append("file", asText ? new File([content!], it.name, { type: "text/plain" }) : new File([it.file], it.name, { type: it.file.type }));
        if (content !== null && !asText && HAS_MARK.test(content)) fd.append("labelled_text", content);
        fd.append("dept_id", deptId);
        if (projectId) fd.append("project_id", projectId);
        fd.append("default_level", it.level || level);
        fd.append("shareable", String(shareable));
        fd.append("partner_shared", String(partnerShared && canShare && shareable));
        fd.append("view_only", String(viewOnly));
        const r = await api.upload<{ chunk_count: number }>("/documents", fd);
        update(i, { state: "done", note: `${r.chunk_count} passages` }); have.add(it.name); added++;
      } catch (e) { update(i, { state: "failed", note: errMsg(e) }); failed++; }
    }
    setBusy(false); setContent(null);
    if (added) setOpened(o => new Set(o).add(projectId || NO_PROJECT));
    setOk(`${added} uploaded${skipped ? `, ${skipped} already there` : ""}${failed ? `, ${failed} failed` : ""}${stop.current ? " (stopped)" : ""}.`);
    loadDocs();
  };

  const act = async (f: () => Promise<unknown>) => { setErr(null); try { await f(); loadDocs(); } catch (e) { setErr(errMsg(e)); } };
  const remove = (id: string) => { if (confirm("Delete this document? This cannot be undone.")) act(() => api.del(`/documents/${id}`)); };
  const manager = me.role !== "employee";
  const deptName = tree.flatMap(b => b.departments).find(d => d.id === deptId)?.name ?? "";
  const toggle = (key: string) => setOpened(o => { const n = new Set(o); if (!n.delete(key)) n.add(key); return n; });

  return (
    <div className="space-y-4">
      <Card title="Upload documents">
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          <Captioned label={p.unit_department}><OrgPicker tree={tree} what="department" value={deptId} disabled={busy} onChange={v => { setDeptId(v); setProjectId(""); }} /></Captioned>
          <Field label="Project (optional)"><Select className="w-full" value={projectId} disabled={busy} onChange={e => setProjectId(e.target.value)}>
            <option value="">- none -</option>{projs.map(x => <option key={x.id} value={x.id}>{x.external_id ? `${x.external_id} - ` : ""}{x.name}</option>)}</Select></Field>
          <Field label="Privacy level for these files"><Select className="w-full" value={level} disabled={busy} onChange={e => setLevel(e.target.value as api.LevelName)}>
            {api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></Field>
          <div className="space-y-1.5 text-sm md:mt-5">
            <label className="flex items-center gap-2"><input type="checkbox" checked={!shareable} onChange={e => setShareable(!e.target.checked)} />
              {p.flag_restricted} <span className="text-xs text-slate-500">(never leaves the {p.unit_department.toLowerCase()})</span></label>
            <label className={`flex items-center gap-2 ${canShare && shareable ? "" : "opacity-50"}`}><input type="checkbox" disabled={!canShare || !shareable} checked={partnerShared && canShare && shareable} onChange={e => setPartnerShared(e.target.checked)} />
              {p.flag_partner_shared} <span className="text-xs text-slate-500">(needs a project with partners)</span></label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={viewOnly} onChange={e => setViewOnly(e.target.checked)} />
              View only <span className="text-xs text-slate-500">(only the {p.unit_department.toLowerCase()}'s management may download)</span></label>
          </div>
          <Field label="Files (PDF, Word, Excel, PowerPoint, txt, md, csv, log). Select one or many."><Input type="file" multiple disabled={busy} accept=".txt,.md,.csv,.log,.pdf,.docx,.xlsx,.xlsm,.pptx,.pptm" onChange={picked} /></Field>
          <label className="block text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">Or a whole folder</span>
            <input type="file" disabled={busy} onChange={picked} ref={el => { el?.setAttribute("webkitdirectory", ""); }}
              className="w-full rounded border border-slate-200 bg-surface px-3 py-2 text-sm" /></label>
        </div>

        {items.length > 0 && (
          <div className="mt-3">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-sm">
              <span><b>{items.length}</b> file{items.length === 1 ? "" : "s"} chosen{done ? `, ${done} uploaded` : ""}</span>
              <label className="flex items-center gap-2 text-xs"><input type="checkbox" checked={skipSame} onChange={e => setSkipSame(e.target.checked)} /> skip names already in this {p.unit_department.toLowerCase()}</label>
            </div>
            {busy && <div className="mb-2 h-2 rounded bg-slate-200"><div className="h-2 rounded bg-brand-500 transition-all" style={{ width: `${(100 * done) / Math.max(1, items.length)}%` }} /></div>}
            <div className="max-h-72 overflow-y-auto">
              <table><thead><tr><th>File</th><th>Level</th><th>Status</th><th>List</th></tr></thead>
                <tbody>{items.map((it, i) => <tr key={it.path}>
                  <td className="break-all">{it.path}</td>
                  <td><Select aria-label={`Level for ${it.name}`} value={it.level} disabled={busy || it.state === "done" || it.state === "skipped"} onChange={e => update(i, { level: e.target.value as Item["level"] })}>
                    <option value="">as above</option>{api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></td>
                  <td className={`text-xs ${it.state === "failed" ? "text-rose-700" : it.state === "done" ? "text-emerald-700" : "text-slate-500"}`}>{it.state}{it.note ? `: ${it.note}` : ""}</td>
                  <td>{!busy && it.state !== "done" && <button className="text-xs underline" onClick={() => setItems(all => all.filter((_, k) => k !== i))}>remove</button>}</td>
                </tr>)}</tbody></table>
            </div>
          </div>)}

        {reading && <p className="mt-3 text-xs text-slate-500">Reading the file for paragraph labelling...</p>}
        {content !== null && (
          <div className="mt-3">
            <p className="mb-1 text-xs text-slate-500">Paragraph labelling (optional, any file type): select text, then click a label. It inserts [[LABEL]] ... [[/LABEL]] markers around the selection (markers are removed when indexed). Only labels can be added: the words of the file stay as they are.</p>
            <div className="mb-1 flex flex-wrap gap-2">{MARKS.map(([tag, key]) => <Button key={tag} variant="ghost" onClick={() => wrapSelection(tag)}>Mark {p[key]}</Button>)}</div>
            <textarea ref={ta} value={content} onChange={e => setContent(e.target.value)} rows={12} className="w-full rounded border border-slate-300 bg-surface p-2 font-mono text-xs" />
          </div>)}

        <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={ok} />
          <div className="flex flex-wrap gap-2">
            <Button onClick={submit} disabled={!waiting.length || !deptId || busy}><Icon name="upload" />{busy ? "Uploading..." : waiting.length > 1 ? `Upload ${waiting.length} files` : "Upload"}</Button>
            {busy && <Button variant="ghost" onClick={() => { stop.current = true; }}>Stop after this file</Button>}
            {!busy && items.length > 0 && <Button variant="ghost" onClick={() => { setItems([]); setContent(null); setOk(null); }}>Clear list</Button>}
          </div>
        </div>
      </Card>

      <Library dept={deptId} deptName={deptName} manager={manager} docs={docs} shared={shared} projects={projects} opened={opened} onToggle={toggle} onView={setViewing} onAsk={go ? f => go("chat", { focus: f }) : undefined}
        onDownload={d => act(() => api.download(d.id, d.filename))} onDelete={d => remove(d.id)}
        onPartner={d => act(() => api.patch(`/documents/${d.id}/sharing`, { partner_shared: !d.partner_shared }))}
        onViewOnly={d => act(() => api.patch(`/documents/${d.id}/view-only`, { view_only: !d.view_only }))} />
      {viewing && <SourceViewer docId={viewing.id} filename={viewing.filename} onClose={() => setViewing(null)} />}
    </div>
  );
}
