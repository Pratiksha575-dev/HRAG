import { useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Icon, Input, Ok, PasswordInput, Select, errMsg, newPassword } from "../components/ui";
import { useReloadProfile } from "../profile";

interface Account { username: string; password: string; full_name: string; role: string; place: string }
interface Planned { file: string; dept_id: string; project_id: string | null; default_level: string; shareable: boolean; partner_shared: boolean; view_only: boolean; doc_type: string | null }
interface Result { ok: boolean; problems: string[]; counts?: Record<string, number>; accounts?: Account[]; documents?: Planned[] }

const STRUCTURE = /^(org\.json|(units|departments|people|projects|teams|grants|names|documents)\.csv)$/i;
const PHRASE = "REPLACE ORGANISATION";

/** The chosen folder split into the spreadsheets at its top and everything else, by path inside the folder. */
function split(files: File[]) {
  const inside = (f: File) => f.webkitRelativePath ? f.webkitRelativePath.split("/").slice(1).join("/") : f.name;
  const structure: File[] = [], documents = new Map<string, File>();
  for (const f of files) {
    const path = inside(f);
    if (!path.includes("/") && STRUCTURE.test(f.name)) structure.push(f); else documents.set(path, f);
  }
  return { structure, documents };
}

/** A cell that a spreadsheet will not mistake for a formula. */
const cell = (v: string) => `"${(/^[=+\-@]/.test(v) ? "'" + v : v).replace(/"/g, '""')}"`;

/** Headquarters: replace the whole organisation (and its documents) with the caller's own, from a folder. */
export default function ImportOrg({ onDone }: { onDone: () => void }) {
  const reloadProfile = useReloadProfile();
  const [chosen, setChosen] = useState<ReturnType<typeof split> | null>(null);
  const [checked, setChecked] = useState<Result | null>(null);
  const [result, setResult] = useState<Result | null>(null);
  const [orgName, setOrgName] = useState(""); const [shortName, setShortName] = useState("");
  const [mode, setMode] = useState<"unique" | "shared">("unique"); const [shared, setShared] = useState("");
  const [requireChange, setRequireChange] = useState(true); const [keepHq, setKeepHq] = useState(false);
  const [confirmText, setConfirm] = useState(""); const [password, setPassword] = useState("");
  const [busy, setBusy] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const [progress, setProgress] = useState<{ done: number; total: number; failed: string[] } | null>(null);
  const [saved, setSaved] = useState(false);

  const send = async (apply: boolean) => {
    const fd = new FormData();
    chosen!.structure.forEach(f => fd.append("files", f, f.name));
    fd.append("document_paths", JSON.stringify([...chosen!.documents.keys()]));
    fd.append("mode", apply ? "apply" : "check");
    if (apply) {
      const extra = { confirm: confirmText, password, password_mode: mode, first_password: shared, require_change: String(requireChange), keep_other_hq: String(keepHq) };
      Object.entries(extra).forEach(([k, v]) => fd.append(k, v));
    }
    fd.append("org_name", orgName); fd.append("org_short_name", shortName);
    return api.upload<Result>("/admin/import-organisation", fd);
  };
  const pick = (e: React.ChangeEvent<HTMLInputElement>) => {
    const files = Array.from(e.target.files ?? []); e.target.value = "";
    setChosen(files.length ? split(files) : null); setChecked(null); setResult(null); setProgress(null); setErr(null);
  };
  const check = async () => {
    setErr(null); setBusy("Checking...");
    try { setChecked(await send(false)); } catch (e) { setErr(errMsg(e)); } finally { setBusy(null); }
  };

  const uploadDocuments = async (plan: Planned[]) => {
    const failed: string[] = [];
    for (let i = 0; i < plan.length; i++) {
      const d = plan[i]; const file = chosen!.documents.get(d.file);
      setProgress({ done: i, total: plan.length, failed: [...failed] });
      try {
        if (!file) throw new Error("file missing from the folder");
        const fd = new FormData();
        fd.append("file", file, d.file.split("/").pop()!);
        fd.append("dept_id", d.dept_id); if (d.project_id) fd.append("project_id", d.project_id); if (d.doc_type) fd.append("doc_type", d.doc_type);
        fd.append("default_level", d.default_level); fd.append("shareable", String(d.shareable));
        fd.append("partner_shared", String(d.partner_shared)); fd.append("view_only", String(d.view_only));
        await api.upload("/documents", fd);
      } catch (e) { failed.push(`${d.file}: ${errMsg(e)}`); }
    }
    setProgress({ done: plan.length, total: plan.length, failed });
  };

  const apply = async () => {
    setErr(null); setBusy("Replacing the organisation. With many accounts this takes a minute or two...");
    try {
      const r = await send(true);
      if (!r.ok) { setChecked(r); return; }
      setResult(r); setSaved(false); setConfirm(""); setPassword("");
      reloadProfile();
      if (r.documents?.length) { setBusy("Adding documents..."); await uploadDocuments(r.documents); }
      onDone();
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(null); }
  };

  const saveAccounts = () => {
    const rows = [["sign-in name", "temporary password", "name", "role", "department or unit"], ...result!.accounts!.map(a => [a.username, a.password, a.full_name, a.role, a.place])];
    const url = URL.createObjectURL(new Blob(["﻿" + rows.map(r => r.map(cell).join(",")).join("\r\n")], { type: "text/csv" }));
    const a = document.createElement("a"); a.href = url; a.download = "new_accounts.csv"; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30_000); setSaved(true);
  };

  const ready = confirmText === PHRASE && !!password && (mode === "unique" || shared.length >= 8);
  return (
    <Card title="Import your organisation">
      <p className="mb-3 text-sm text-slate-500">Replace everything here with your own organisation from a folder of spreadsheets (units, departments, people, projects) and, if you like, your documents.</p>
      <div className="flex flex-wrap items-end gap-3">
        <Button variant="ghost" onClick={() => api.downloadFile("/admin/import-templates", "organisation_import.zip").catch(e => setErr(errMsg(e)))}><Icon name="download" /> Get the example folder</Button>
        <label className="block text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">Your folder</span>
          <input type="file" disabled={!!busy} onChange={pick} ref={el => { el?.setAttribute("webkitdirectory", ""); }} className="rounded border border-slate-200 bg-surface px-3 py-1.5 text-sm" /></label>
        <label className="block text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">or only the spreadsheets</span>
          <input type="file" multiple accept=".csv,.json" disabled={!!busy} onChange={pick} className="rounded border border-slate-200 bg-surface px-3 py-1.5 text-sm" /></label>
        <Button disabled={!chosen?.structure.length || !!busy} onClick={check}>Check</Button>
      </div>
      {chosen && <p className="mt-2 text-xs text-slate-500">Spreadsheets found: {chosen.structure.map(f => f.name).join(", ") || "none at the top of the folder"}. Other files: {chosen.documents.size}.</p>}

      {checked && !checked.ok && <div className="mt-3 rounded border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700">
        <b>Please correct these first (nothing was changed):</b>
        <ul className="mt-1 max-h-48 list-disc overflow-y-auto pl-5">{checked.problems.map(x => <li key={x}>{x}</li>)}</ul></div>}

      {checked?.ok && !result && (
        <div className="mt-4 space-y-3 border-t border-slate-200 pt-3">
          <Ok msg={`The folder is fine: ${checked.counts!.units} units, ${checked.counts!.departments} departments, ${checked.counts!.people} people, ${checked.counts!.projects} projects, ${checked.counts!.documents} documents.`} />
          <p className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-700">Importing deletes the current organisation, its accounts, documents, conversations and the audit log. Your own account stays. It cannot be undone.</p>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
            <Field label="Organisation name (optional)"><Input value={orgName} onChange={e => setOrgName(e.target.value)} maxLength={120} /></Field>
            <Field label="Short name (optional)"><Input value={shortName} onChange={e => setShortName(e.target.value)} maxLength={120} /></Field>
            <Field label="First passwords"><Select className="w-full" value={mode} onChange={e => setMode(e.target.value as "unique" | "shared")}><option value="unique">a different one for each person</option><option value="shared">the same one for everyone</option></Select></Field>
            {mode === "shared" && <div><Field label="Shared first password (8+)"><PasswordInput value={shared} onChange={e => setShared(e.target.value)} autoComplete="new-password" /></Field>
              <button type="button" className="mt-1 text-xs text-brand-600 underline" onClick={() => setShared(newPassword())}>Generate</button></div>}
            <div className="space-y-1.5 text-sm md:mt-5">
              <label className="flex items-center gap-2"><input type="checkbox" checked={requireChange} onChange={e => setRequireChange(e.target.checked)} /> everyone must choose their own password at first sign-in</label>
              <label className="flex items-center gap-2"><input type="checkbox" checked={keepHq} onChange={e => setKeepHq(e.target.checked)} /> keep the other existing headquarters accounts</label>
            </div>
          </div>
          <div className="grid grid-cols-1 items-end gap-3 md:grid-cols-3">
            <Field label={`Type ${PHRASE}`}><Input value={confirmText} onChange={e => setConfirm(e.target.value)} /></Field>
            <Field label="Your password"><PasswordInput value={password} onChange={e => setPassword(e.target.value)} /></Field>
            <Button variant="danger" disabled={!ready || !!busy} onClick={apply}>Replace and import</Button>
          </div>
        </div>)}

      {busy && <p className="mt-3 text-sm text-slate-600">{busy}</p>}
      {result && (
        <div className="mt-4 space-y-3 border-t border-slate-200 pt-3 text-sm">
          <Ok msg={`Your organisation is in place: ${result.accounts!.length} accounts created.`} />
          <div className="rounded-xl border-2 border-mark p-3">
            <p className="font-display text-base text-slate-900">Save the account sheet now</p>
            <p className="mt-1 text-xs text-slate-500">It holds the sign-in names and first passwords. It cannot be produced again after you leave this screen. Hand each person only their own line and keep the file safe.</p>
            <Button className="mt-2" onClick={saveAccounts}><Icon name="download" /> {saved ? "Download again" : "Download account sheet"}</Button>
          </div>
          {progress && <div>
            <p>Documents: {progress.done} of {progress.total}{progress.failed.length ? `, ${progress.failed.length} failed` : ""}.</p>
            <div className="mt-1 h-2 rounded bg-slate-200"><div className="h-2 rounded bg-brand-500" style={{ width: `${(100 * progress.done) / Math.max(1, progress.total)}%` }} /></div>
            {!!progress.failed.length && <ul className="mt-2 max-h-32 list-disc overflow-y-auto pl-5 text-xs text-rose-700">{progress.failed.map(x => <li key={x}>{x}</li>)}</ul>}
          </div>}
        </div>)}
      <div className="mt-3"><ErrorBox msg={err} /></div>
    </Card>
  );
}
