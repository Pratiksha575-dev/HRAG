import { useEffect, useState } from "react";
import * as api from "../../api";
import { Button, Card, Emblem, ErrorBox, Field, Input, Ok, PasswordInput, Select, errMsg } from "../../components/ui";
import { useProfile, useReloadProfile } from "../../profile";
import ImportOrg from "../ImportOrg";

const PARTS = [["emblem", "Emblem"], ["names", "Names and titles"], ["import", "Import your organisation"], ["empty", "Empty the data"]] as const;

/** Headquarters settings, one at a time. */
export default function Settings({ onDone }: { onDone: () => void }) {
  const [part, setPart] = useState<(typeof PARTS)[number][0]>("emblem");
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[14rem_minmax(0,1fr)]">
      <nav aria-label="Settings" className="flex flex-wrap gap-1 lg:flex-col">
        {PARTS.map(([id, label]) => <button key={id} onClick={() => setPart(id)} aria-current={part === id ? "page" : undefined}
          className={`rounded border-l-[3px] px-3 py-2 text-left text-sm ${part === id ? "border-mark bg-brand-100 font-medium text-slate-900" : "border-transparent text-slate-600 hover:bg-brand-50"}`}>{label}</button>)}
      </nav>
      <div className="min-w-0">
        {part === "emblem" && <EmblemEditor />}
        {part === "names" && <NamesAndTitles />}
        {part === "import" && <ImportOrg onDone={onDone} />}
        {part === "empty" && <EmptyData onDone={onDone} />}
      </div>
    </div>
  );
}

/** Scale any picture down to a small PNG before sending it, so a large logo file is fine to pick.
 *  The file is read as a data: URL because the page's security policy allows no other image source. */
async function shrinkImage(file: File, size = 192): Promise<string> {
  const data = await new Promise<string>((ok, fail) => {
    const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = () => fail(new Error("Could not read that file."));
    r.readAsDataURL(file);
  });
  const img = new Image();
  await new Promise((ok, fail) => { img.onload = ok; img.onerror = () => fail(new Error("That file is not a picture.")); img.src = data; });
  const w = img.width || size, h = img.height || size;
  const scale = Math.min(1, size / Math.max(w, h));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(w * scale)); canvas.height = Math.max(1, Math.round(h * scale));
  canvas.getContext("2d")!.drawImage(img, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/png");
}

/** Headquarters: the organisation's own mark. Without one, its initials are shown. */
function EmblemEditor() {
  const p = useProfile(); const reload = useReloadProfile();
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const act = async (f: () => Promise<unknown>, done: string) => {
    setErr(null); setMsg(null);
    try { await f(); reload(); setMsg(done); } catch (e) { setErr(errMsg(e)); }
  };
  const pick = (file?: File) => { if (file) act(async () => api.put("/org/emblem", { image: await shrinkImage(file) }), "Emblem saved."); };
  return <Card title="Emblem">
    <div className="flex flex-wrap items-center gap-4">
      <div className="on-dark rounded-xl bg-ink-900 p-3"><Emblem className="h-14 w-14 text-xl text-white" /></div>
      <div className="min-w-0 flex-1"><Field label="Upload a picture (otherwise the initials of the short name are shown)">
        <Input type="file" accept="image/png,image/jpeg,image/svg+xml,image/webp" onChange={e => { pick(e.target.files?.[0]); e.target.value = ""; }} /></Field></div>
      {p.org_emblem && <Button variant="ghost" onClick={() => act(() => api.del("/org/emblem"), "Emblem removed.")}>Use initials</Button>}
    </div>
    <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={msg} /></div>
  </Card>;
}

/** Headquarters: every name and title the app shows. */
function NamesAndTitles() {
  const p = useProfile(); const reload = useReloadProfile();
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const label = (k: string) => k.replace(/_/g, " ").replace(/^\w/, c => c.toUpperCase());
  const save = async () => {
    setErr(null); setMsg(null);
    try { await api.patch("/org/profile", draft); setDraft({}); reload(); setMsg("Saved. The new names show immediately."); } catch (e) { setErr(errMsg(e)); }
  };
  return <Card title="Names and titles">
    <p className="mb-3 text-sm text-slate-500">Rename the organisation and the words used for its layers, roles and privacy levels. Leave a field empty to restore the default.</p>
    <div className="grid gap-3 md:grid-cols-3">{Object.keys(p).filter(k => k !== "org_emblem").map(k => <Field key={k} label={label(k)}><Input value={draft[k] ?? p[k]} onChange={e => setDraft({ ...draft, [k]: e.target.value })} maxLength={120} /></Field>)}</div>
    <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={msg} /><Button disabled={Object.keys(draft).length === 0} onClick={save}>Save names</Button></div>
  </Card>;
}

/** Headquarters: replace the demo with your own data. */
function EmptyData({ onDone }: { onDone: () => void }) {
  const p = useProfile();
  const [mode, setMode] = useState<"documents" | "everything">("documents");
  const [confirmText, setConfirm] = useState(""); const [password, setPassword] = useState("");
  const [msg, setMsg] = useState<string | null>(null); const [err, setErr] = useState<string | null>(null);
  const phrase = mode === "documents" ? "EMPTY DOCUMENTS" : "EMPTY EVERYTHING";
  const go = async () => {
    setErr(null); setMsg(null);
    try {
      const r = await api.post<{ removed: Record<string, number> }>("/admin/empty-data", { mode, confirm: confirmText, password });
      setMsg(`Done. Removed ${r.removed.documents ?? 0} documents.`); setConfirm(""); setPassword(""); onDone();
    } catch (e) { setErr(errMsg(e)); }
  };
  return <Card title="Empty the data">
    <p className="mb-3 text-sm text-slate-500">Use this to replace the sample data with your own. The activity log also starts afresh, keeping one line that says who emptied the data. It cannot be undone.</p>
    <div className="grid items-end gap-3 md:grid-cols-4">
      <Field label="What to remove"><Select className="w-full" value={mode} onChange={e => { setMode(e.target.value as typeof mode); setConfirm(""); }}>
        <option value="documents">All documents and chats (keep organisation and people)</option>
        <option value="everything">Everything except {p.role_hq} accounts</option></Select></Field>
      <Field label={`Type ${phrase}`}><Input value={confirmText} onChange={e => setConfirm(e.target.value)} /></Field>
      <Field label="Your password"><PasswordInput value={password} onChange={e => setPassword(e.target.value)} /></Field>
      <Button variant="danger" disabled={confirmText !== phrase || !password} onClick={go}>Empty</Button>
    </div>
    <div className="mt-3 space-y-2"><ErrorBox msg={err} /><Ok msg={msg} /></div>
  </Card>;
}
