import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import SourceViewer from "../components/SourceViewer";
import { Button, Card, ErrorBox, Field, Icon, Input, LevelBadge, Ok, Select, errMsg, fmt, levelLabel } from "../components/ui";
import { useProfile } from "../profile";

interface Project { id: string; name: string; external_id: string | null; owner_dept_id: string; participant_dept_ids: string[] }
interface Doc { id: string; project_id: string | null; partner_shared: boolean; filename: string; max_level: string; default_level: string; shareable: boolean; created_at: string; chunk_count?: number }

const TEXT_EXT = /\.(txt|md|csv|log)$/i;
const MARKS = [["PUBLIC", "level_public"], ["CLUSTER", "level_cluster"], ["LAB", "level_lab"], ["INTERNAL", "level_internal"], ["CONFIDENTIAL", "level_confidential"], ["DEPARTMENT-RESTRICTED", "flag_restricted"]] as const;

export default function Upload() {
  const p = useProfile();
  const [partnerShared, setPartnerShared] = useState(false);
  const [tree, setTree] = useState<api.Branch[]>([]);
  const [projects, setProjects] = useState<Project[]>([]);
  const [deptId, setDeptId] = useState("");
  const [projectId, setProjectId] = useState("");
  const [level, setLevel] = useState<(typeof api.LEVELS)[number]>("internal");
  const [shareable, setShareable] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [content, setContent] = useState<string | null>(null);   // editable text for plain-text files
  const [docs, setDocs] = useState<Doc[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const ta = useRef<HTMLTextAreaElement>(null);
  const [viewing, setViewing] = useState<{ id: string; filename: string } | null>(null);

  useEffect(() => {
    api.get<api.Branch[]>("/org/tree").then(t => {
      setTree(t);
      const first = t.flatMap(b => b.departments)[0];
      if (first) setDeptId(first.id);
    }).catch(e => setErr(errMsg(e)));
    api.get<Project[]>("/projects").then(setProjects).catch(() => {});
  }, []);
  const loadDocs = () => deptId && api.get<Doc[]>(`/documents?dept_id=${deptId}`).then(setDocs).catch(e => setErr(errMsg(e)));
  useEffect(() => { loadDocs(); }, [deptId]);

  const pick = async (f: File | null) => {
    setFile(f); setContent(null); setOk(null);
    if (f && TEXT_EXT.test(f.name)) setContent(await f.text());
  };

  const wrapSelection = (tag: string) => {
    const el = ta.current; if (!el || content === null) return;
    const { selectionStart: s, selectionEnd: e } = el;
    if (s === e) { setErr("Select the paragraph(s) to label first."); return; }
    setErr(null);
    setContent(content.slice(0, s) + `[[${tag}]]` + content.slice(s, e) + `[[/${tag}]]` + content.slice(e));
  };

  const submit = async () => {
    if (!file || !deptId) return;
    setErr(null); setOk(null); setBusy(true);
    try {
      const fd = new FormData();
      fd.append("file", content !== null ? new File([content], file.name, { type: "text/plain" }) : file);
      fd.append("dept_id", deptId);
      if (projectId) fd.append("project_id", projectId);
      fd.append("default_level", level);
      fd.append("shareable", String(shareable));
      fd.append("partner_shared", String(partnerShared && canShare && shareable));
      const r = await api.upload<{ chunk_count: number; max_level: string }>("/documents", fd);
      setOk(`Indexed ${r.chunk_count} chunks (highest level: ${r.max_level}).`);
      setFile(null); setContent(null); loadDocs();
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };

  const remove = async (id: string) => {
    if (!confirm("Delete this document and all its chunks? This cannot be undone.")) return;
    try { await api.del(`/documents/${id}`); loadDocs(); } catch (e) { setErr(errMsg(e)); }
  };

  const depts = tree.flatMap(b => b.departments.map(d => ({ ...d, label: `${b.name} / ${d.name}` })));
  const projs = projects.filter(x => x.owner_dept_id === deptId || x.participant_dept_ids.includes(deptId));
  const hasPartners = (id: string | null) => !!projects.find(x => x.id === id)?.participant_dept_ids.length;
  const canShare = hasPartners(projectId);
  const toggleShare = async (d: Doc) => {
    setErr(null);
    try { await api.patch(`/documents/${d.id}/sharing`, { partner_shared: !d.partner_shared }); loadDocs(); } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="space-y-4">
      <Card title="Upload a document">
        <div className="grid grid-cols-2 gap-3">
          <Field label="Department"><Select className="w-full" value={deptId} onChange={e => { setDeptId(e.target.value); setProjectId(""); }}>
            {depts.map(d => <option key={d.id} value={d.id}>{d.label}</option>)}</Select></Field>
          <Field label="Project (optional)"><Select className="w-full" value={projectId} onChange={e => setProjectId(e.target.value)}>
            <option value="">- none -</option>{projs.map(x => <option key={x.id} value={x.id}>{x.external_id ? `${x.external_id} - ` : ""}{x.name}</option>)}</Select></Field>
          <Field label="Default level for the whole file"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value as typeof level)}>
            {api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></Field>
          <div className="mt-6 space-y-1.5 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={!shareable} onChange={e => setShareable(!e.target.checked)} />
              {p.flag_restricted} <span className="text-xs text-slate-500">(never leaves the department)</span></label>
            <label className={`flex items-center gap-2 ${canShare && shareable ? "" : "opacity-50"}`}><input type="checkbox" disabled={!canShare || !shareable} checked={partnerShared && canShare && shareable} onChange={e => setPartnerShared(e.target.checked)} />
              {p.flag_partner_shared} <span className="text-xs text-slate-500">(needs a project with partners)</span></label>
          </div>
          <div className="col-span-2"><Field label="File (txt, md, csv, log, pdf, docx)"><Input type="file" accept=".txt,.md,.csv,.log,.pdf,.docx" onChange={e => pick(e.target.files?.[0] ?? null)} /></Field></div>
        </div>
        {content !== null && (
          <div className="mt-3">
            <p className="mb-1 text-xs text-slate-500">Paragraph labelling: select text, then click a label. It inserts [[LABEL]] ... [[/LABEL]] markers around the selection (markers are removed when indexed).</p>
            <div className="mb-1 flex flex-wrap gap-2">{MARKS.map(([tag, key]) => <Button key={tag} variant="ghost" onClick={() => wrapSelection(tag)}>Mark {p[key]}</Button>)}</div>
            <textarea ref={ta} value={content} onChange={e => setContent(e.target.value)} rows={14} className="w-full rounded border border-slate-300 p-2 font-mono text-xs" />
          </div>)}
        {file && content === null && <p className="mt-2 text-xs text-slate-500">PDF/DOCX: the default level applies to the whole file. For paragraph labels, upload a text version.</p>}
        <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={ok} />
          <Button onClick={submit} disabled={!file || !deptId || busy}>{busy ? "Indexing (can take a while)..." : "Upload"}</Button></div>
      </Card>
      <Card title="Documents in this department">
        <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>File</th><th>Highest level</th><th>Default</th><th>Sharing</th><th>Added</th><th /></tr></thead>
          <tbody>{docs.map(d => <tr key={d.id} className="border-t"><td className="py-1"><button className="inline-flex items-center gap-1.5 font-medium text-brand-700 hover:underline" onClick={() => setViewing({ id: d.id, filename: d.filename })}><Icon name="eye" className="h-3.5 w-3.5" />{d.filename}</button></td><td><LevelBadge level={d.max_level} /></td><td><LevelBadge level={d.default_level} /></td>
            <td className="text-xs">{!d.shareable ? p.flag_restricted : hasPartners(d.project_id) ? <button className="underline" onClick={() => toggleShare(d)}>{d.partner_shared ? "Shared with partners (stop)" : "Share with partners"}</button> : "-"}</td><td>{fmt(d.created_at)}</td><td><button className="text-xs text-red-600 underline" onClick={() => remove(d.id)}>Delete</button></td></tr>)}
            {docs.length === 0 && <tr><td colSpan={6} className="py-2 text-slate-500">No documents you can see.</td></tr>}</tbody></table>
      </Card>
      {viewing && <SourceViewer docId={viewing.id} filename={viewing.filename} onClose={() => setViewing(null)} />}
    </div>
  );
}
