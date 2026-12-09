import { useEffect, useState } from "react";
import * as api from "../api";
import { Avatar, Button, ErrorBox, Field, Icon, Input, roleTitle, errMsg } from "../components/ui";
import { useProfile } from "../profile";

const SUGGESTED = ["Scientist B", "Scientist C", "Scientist D", "Scientist E", "Scientist F", "Scientist G", "Scientist H", "Technical Officer", "Technical Officer A", "Technical Officer B", "Technical Officer C", "Section Officer", "Project Associate", "Research Fellow", "Administrative Officer"];

/** Who the signed-in person is, as other people see them. They correct their own name and job title here; where they work,
 *  their role and what they may read are decided by the organisation, so those are shown but not editable. */
export default function MyProfile({ me, onSaved, onClose, onPassword }: { me: api.Me; onSaved: (me: api.Me) => void; onClose: () => void; onPassword: () => void }) {
  const p = useProfile();
  const [name, setName] = useState(me.full_name ?? "");
  const [title, setTitle] = useState(me.designation ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); }; window.addEventListener("keydown", k); return () => window.removeEventListener("keydown", k); }, []);
  const changed = name.trim() !== (me.full_name ?? "") || title.trim() !== (me.designation ?? "");
  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try { const u = await api.patch<api.Me>("/auth/me", { full_name: name, designation: title }); onSaved(u); onClose(); }
    catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  };
  const fact = (label: string, value?: string | null) => value ? <div><dt className="text-[11px] font-semibold text-slate-500">{label}</dt><dd className="text-sm text-slate-800">{value}</dd></div> : null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-black/45 p-4" onMouseDown={e => { if (e.target === e.currentTarget) onClose(); }}>
      <form onSubmit={save} role="dialog" aria-label="Your profile" className="w-full max-w-md rounded-xl border border-slate-200 bg-slate-50 p-5">
        <div className="mb-4 flex items-center gap-3">
          <Avatar name={me.username} className="!h-12 !w-12" />
          <div className="min-w-0"><h2 className="truncate font-display text-lg text-slate-900">{me.full_name || me.username}</h2>
            <p className="truncate text-sm text-slate-500">{me.designation?.trim() || roleTitle(p, me)}</p></div>
        </div>
        <div className="space-y-3">
          <Field label="Full name"><Input value={name} maxLength={120} onChange={e => setName(e.target.value)} autoFocus /></Field>
          <Field label="Designation (shown under your name)">
            <Input value={title} maxLength={120} list="designations" placeholder="For example Scientist C" onChange={e => setTitle(e.target.value)} />
            <datalist id="designations">{SUGGESTED.map(s => <option key={s} value={s} />)}</datalist>
          </Field>
          <dl className="grid grid-cols-2 gap-3 rounded border border-slate-200 bg-surface p-3">
            {fact("Sign-in name", me.username)}{fact("Role", roleTitle(p, me))}
            {fact("Works in", me.place ?? [me.unit_name, me.dept_name].filter(Boolean).join(" / "))}
          </dl>
          <p className="text-xs text-slate-500">Your sign-in name, role and place are set by the organisation's administrators. Your designation is only a label: it does not change what you may read.</p>
          <ErrorBox msg={err} />
        </div>
        <div className="mt-4 flex flex-wrap gap-2">
          <Button disabled={busy || !changed}><Icon name="check" /> Save</Button>
          <Button type="button" variant="ghost" onClick={onPassword}><Icon name="key" /> Change password</Button>
          <Button type="button" variant="ghost" className="ml-auto" onClick={onClose}>Close</Button>
        </div>
      </form>
    </div>
  );
}
