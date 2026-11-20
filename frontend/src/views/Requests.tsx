import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Input, Ok, Select, errMsg, fmt } from "../components/ui";

interface Req { id: string; status: string; question: string; created_at: string; decided_at: string | null; decision_note: string | null; target: string; requester?: string; requester_branch?: string; requester_dept?: string }

export default function Requests({ box }: { box: "mine" | "inbox" }) {
  const [rows, setRows] = useState<Req[]>([]);
  const [err, setErr] = useState<string | null>(null); const [ok, setOk] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const reload = () => api.get<Req[]>(`/access-requests?box=${box}`).then(setRows).catch(e => setErr(errMsg(e)));
  useEffect(() => { reload(); }, [box]);

  const decide = async (id: string, body: object, msg: string) => {
    setErr(null); setOk(null);
    try { await api.post(`/access-requests/${id}/decide`, body); setOk(msg); setOpen(null); reload(); } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="space-y-3">
      <ErrorBox msg={err} /><Ok msg={ok} />
      <Card title={box === "mine" ? "My access requests" : "Access requests to decide"}>
        {rows.length === 0 && <p className="text-sm text-slate-500">Nothing here.</p>}
        {rows.map(r => (
          <div key={r.id} className="border-t py-2 text-sm">
            <div className="flex justify-between"><span><b>{r.target}</b>{r.requester && <> - from {r.requester} ({r.requester_branch} / {r.requester_dept})</>}</span>
              <span className={r.status === "approved" ? "text-green-700" : r.status === "denied" ? "text-red-700" : "text-amber-700"}>{r.status}</span></div>
            <div className="text-slate-600">"{r.question}"</div>
            <div className="text-xs text-slate-500">{fmt(r.created_at)}{r.decided_at && ` - decided ${fmt(r.decided_at)}`}{r.decision_note && ` - note: ${r.decision_note}`}</div>
            {box === "inbox" && r.status === "open" && (open === r.id ? <Decide onApprove={b => decide(r.id, { approve: true, ...b }, "Approved.")} onDeny={n => decide(r.id, { approve: false, note: n || null }, "Denied.")} />
              : <Button variant="ghost" className="mt-1" onClick={() => setOpen(r.id)}>Decide...</Button>)}
          </div>))}
      </Card>
    </div>
  );
}

function Decide({ onApprove, onDeny }: { onApprove: (b: object) => void; onDeny: (note: string) => void }) {
  const [level, setLevel] = useState<(typeof api.LEVELS)[number]>("internal"); const [exp, setExp] = useState(""); const [note, setNote] = useState("");
  return <div className="mt-2 grid grid-cols-4 items-end gap-2 rounded bg-slate-50 p-2">
    <Field label="Max level"><Select className="w-full" value={level} onChange={e => setLevel(e.target.value as typeof level)}>{api.LEVELS.map(l => <option key={l}>{l}</option>)}</Select></Field>
    <Field label="Expires (optional)"><Input type="datetime-local" value={exp} onChange={e => setExp(e.target.value)} /></Field>
    <Field label="Note (optional)"><Input value={note} onChange={e => setNote(e.target.value)} maxLength={500} /></Field>
    <div className="flex gap-2"><Button onClick={() => onApprove({ max_level: level, expires_at: exp ? new Date(exp).toISOString() : null, note: note || null })}>Approve</Button>
      <Button variant="danger" onClick={() => onDeny(note)}>Deny</Button></div></div>;
}
