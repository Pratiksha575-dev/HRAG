import { useEffect, useState } from "react";
import * as api from "../api";
import { Avatar, Button, Card, Empty, ErrorBox, Icon, Input, Select, Skeleton, errMsg } from "../components/ui";
import { useProfile } from "../profile";

interface Entry { id: number; at: string; username: string | null; full_name: string | null; designation?: string | null; place?: string | null; action: string; summary: string; facts: string[]; tone: "info" | "good" | "warn" }
const PAGE = 50;

// kinds of activity, for the filter and the icon beside each entry
const KINDS: { label: string; icon: string; actions: [string, string][] }[] = [
  { label: "Sign-in and passwords", icon: "key", actions: [["login", "Sign-ins"], ["login_failed", "Failed sign-ins"], ["password_change", "Password changes"], ["password_change_failed", "Failed password changes"], ["password_reset", "Password resets"]] },
  { label: "Questions", icon: "chat", actions: [["query", "Questions asked"]] },
  { label: "Documents", icon: "doc", actions: [["upload", "Uploads"], ["document_view", "Documents opened"], ["document_download", "Downloads"], ["document_download_refused", "Refused downloads"], ["document_delete", "Deletions"], ["document_view_only", "View-only changes"], ["document_partner_sharing", "Partner sharing"]] },
  { label: "Sharing and requests", icon: "share", actions: [["grant_create", "Grants made"], ["grant_revoke", "Grants revoked"], ["access_request_create", "Access requests"], ["access_request_decide", "Access decisions"], ["account_request_create", "Account requests"], ["account_request_decide", "Account decisions"]] },
  { label: "People", icon: "user", actions: [["user_create", "Accounts created"], ["user_update", "Accounts edited"], ["user_set_active", "Activation changes"], ["user_set_clearance", "Clearance changes"]] },
  { label: "Projects", icon: "target", actions: [["project_create", "Projects created"], ["project_update", "Projects edited"], ["project_partner_add", "Partners added"], ["project_partner_remove", "Co-working ended"], ["cowork_invite", "Co-working invitations"], ["cowork_request", "Requests to co-work"], ["cowork_decide", "Co-working answers"], ["cowork_withdraw", "Co-working withdrawals"], ["cowork_open", "Opened to co-working"], ["project_member_set", "Team changes"], ["project_member_remove", "Team removals"]] },
  { label: "Organisation", icon: "org", actions: [["branch_create", "Units added"], ["branch_update", "Units edited"], ["branch_delete", "Units deleted"], ["department_create", "Departments added"], ["department_update", "Departments edited"], ["department_delete", "Departments deleted"], ["profile_update", "Names and titles"], ["import_organisation", "Imports"], ["empty_data", "Data emptied"]] },
];
const ICON = new Map(KINDS.flatMap(k => k.actions.map(([a]) => [a, k.icon] as const)));
const TONE = { info: "border-slate-200 text-slate-500", good: "border-emerald-200 bg-emerald-50 text-emerald-700", warn: "border-rose-200 bg-rose-50 text-rose-700" };

export default function Audit({ me }: { me: api.Me }) {
  const p = useProfile();
  const [rows, setRows] = useState<Entry[] | null>(null);
  const [action, setAction] = useState(""); const [user, setUser] = useState(""); const [offset, setOffset] = useState(0);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const q = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (action) q.set("action", action);
    if (user.trim()) q.set("username", user.trim());
    api.get<Entry[]>(`/audit?${q}`).then(r => { setRows(r); setErr(null); }).catch(e => setErr(errMsg(e)));
  }, [action, user, offset]);

  const covers = me.role === "hq" || me.audit_wide ? "everyone in the organisation"
    : me.role === "director" ? `everyone in ${me.unit_name} and the units below it` : `the people of ${me.dept_name}`;
  const days = new Map<string, Entry[]>();
  rows?.forEach(r => { const d = new Date(r.at).toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" }); days.set(d, [...(days.get(d) ?? []), r]); });

  return (
    <Card>
      <p className="mb-3 flex items-start gap-2 text-sm text-slate-600"><span className="mt-0.5 text-brand-600"><Icon name="shield" /></span>
        <span>You are seeing the activity of <b>{covers}</b>. Staff see no log; a head of {p.unit_department.toLowerCase()} sees their own people, a unit head everyone below the unit, {p.unit_headquarters.toLowerCase()} everyone. Questions and document text are never recorded here.</span></p>
      <div className="mb-3 flex flex-wrap gap-2">
        <Select aria-label="Kind of activity" value={action} onChange={e => { setAction(e.target.value); setOffset(0); }}>
          <option value="">All activity</option>
          {KINDS.map(k => <optgroup key={k.label} label={k.label}>{k.actions.map(([a, label]) => <option key={a} value={a}>{label}</option>)}</optgroup>)}
        </Select>
        <div className="w-full max-w-xs"><Input placeholder="Sign-in name (exact)" aria-label="Sign-in name" value={user} onChange={e => { setUser(e.target.value); setOffset(0); }} /></div>
      </div>
      <ErrorBox msg={err} />
      {!rows ? <Skeleton rows={8} /> : !rows.length ? <Empty icon="shield" text="No activity matches." /> :
        [...days].map(([day, list]) => (
          <section key={day} className="mb-3">
            <h3 className="border-b border-slate-200 pb-1 text-xs font-semibold text-slate-500">{day}</h3>
            <ul>{list.map(r => {
              const who = r.full_name ?? r.username ?? (r.action === "login_failed" ? "Unknown person" : "Server");
              return (
                <li key={r.id} className="flex gap-3 border-b border-slate-100 py-2.5 last:border-0">
                  <span className="w-11 shrink-0 pt-1 text-right text-xs tabular-nums text-slate-500">{new Date(r.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false })}</span>
                  <span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded border ${TONE[r.tone]}`}><Icon name={ICON.get(r.action) ?? "file"} /></span>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm text-slate-800">{r.summary}</div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-slate-500">
                      <span className="inline-flex items-center gap-1.5"><Avatar name={r.username ?? "?"} className="!h-4 !w-4 !text-[8px]" /><span><b className="font-medium text-slate-700">{who}</b>{(r.designation || r.place) && <span title={r.place ?? undefined}>{" "}({[r.designation, r.place].filter(Boolean).join(", ")})</span>}</span></span>
                      {r.facts.map(f => <span key={f} className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] text-slate-600">{f}</span>)}
                    </div>
                  </div>
                </li>);
            })}</ul>
          </section>))}
      <div className="mt-3 flex gap-2"><Button variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Newer</Button>
        <Button variant="ghost" disabled={(rows?.length ?? 0) < PAGE} onClick={() => setOffset(offset + PAGE)}>Older</Button></div>
    </Card>
  );
}
