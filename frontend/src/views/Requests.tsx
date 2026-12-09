import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, Empty, ErrorBox, Field, Input, NewTag, Ok, Select, StatusBadge, errMsg, fmt, levelLabel } from "../components/ui";
import { useProfile } from "../profile";

interface Req { id: string; status: string; question: string | null; project: string | null; created_at: string; decided_at: string | null; decision_note: string | null; target: string; requester?: string; requester_title?: string | null; requester_branch?: string; requester_dept?: string }

/** Access requests: the person's own ("mine"), or those waiting for their decision ("inbox"). `stamp` changes when
 *  there is something new to fetch; `since` is when the list was last looked at. */
export default function Requests({ box, stamp = 0, since, onChanged }: { box: "mine" | "inbox"; stamp?: number; since?: string | null; onChanged?: () => void }) {
  const [rows, setRows] = useState<Req[]>([]);
  const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const reload = () => api.get<Req[]>(`/access-requests?box=${box}`).then(setRows).catch(e => setErr(errMsg(e)));
  useEffect(() => { reload(); }, [box, stamp]);

  const decide = async (id: string, body: object, msg: string) => {
    setErr(null); setOk(null);
    try { await api.post(`/access-requests/${id}/decide`, body); setOk(msg); setOpen(null); reload(); onChanged?.(); } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="space-y-3">
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Card title={box === "mine" ? "My access requests" : "Access requests to decide"}>
        {rows.length === 0 && <Empty icon="inbox" text="Nothing here yet." />}
        {(box === "inbox" ? [...rows].sort((a, b) => Number(b.status === "open") - Number(a.status === "open")) : rows).map(r => (
          <div key={r.id} className="space-y-1 border-t border-slate-100 py-3 text-sm first:border-0">
            <div className="flex justify-between gap-2"><span className="min-w-0"><b>{r.target}</b>{r.requester && <> - from {r.requester} ({[r.requester_title, [r.requester_branch, r.requester_dept].filter(Boolean).join(" / ")].filter(Boolean).join(", ")})</>}
              {box === "mine" && <NewTag at={r.decided_at} since={since} />}</span>
              <StatusBadge status={r.status} /></div>
            {r.project && <div className="text-xs font-medium text-brand-700">For the project “{r.project}” only</div>}
            {r.question && <div className="text-slate-600">"{r.question}"</div>}
            <div className="text-xs text-slate-500">{fmt(r.created_at)}{r.decided_at && ` - decided ${fmt(r.decided_at)}`}{r.decision_note && ` - note: ${r.decision_note}`}</div>
            {box === "inbox" && r.status === "open" && (open === r.id ? <Decide onApprove={b => decide(r.id, { approve: true, ...b }, "Approved.")} onDeny={n => decide(r.id, { approve: false, note: n || null }, "Denied.")} />
              : <Button variant="ghost" className="mt-1" onClick={() => setOpen(r.id)}>Decide...</Button>)}
          </div>))}
      </Card>
    </div>
  );
}

function Decide({ onApprove, onDeny }: { onApprove: (b: object) => void; onDeny: (note: string) => void }) {
  const p = useProfile();
  const [to, setTo] = useState<"department" | "person">("person");
  const [level, setLevel] = useState<(typeof api.LEVELS)[number]>("internal"); const [exp, setExp] = useState(""); const [note, setNote] = useState("");
  return <div className="mt-2 grid items-end gap-2 md:grid-cols-5 rounded bg-slate-50 p-2">
    <Field label="Max level"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value as typeof level)}>{api.LEVELS.map(l => <option key={l} value={l}>{levelLabel(p, l)}</option>)}</Select></Field>
    <Field label="Expires (optional)"><Input type="datetime-local" value={exp} onChange={e => setExp(e.target.value)} /></Field>
    <Field label="Give access to"><Select className="w-full" value={to} onChange={e => setTo(e.target.value as "department" | "person")}><option value="person">this person only</option><option value="department">their whole department</option></Select></Field>
    <Field label="Note (optional)"><Input value={note} onChange={e => setNote(e.target.value)} maxLength={500} /></Field>
    <div className="flex gap-2"><Button onClick={() => onApprove({ grant_to: to, max_level: level, expires_at: exp ? new Date(exp).toISOString() : null, note: note || null })}>Approve</Button>
      <Button variant="danger" onClick={() => onDeny(note)}>Deny</Button></div></div>;
}
