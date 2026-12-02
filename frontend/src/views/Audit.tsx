import { useEffect, useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Input, Select, errMsg, fmt } from "../components/ui";

interface Entry { id: number; at: string; username: string | null; action: string; detail: Record<string, unknown> | null; chunk_ids: string[] | null }
const PAGE = 50;

export default function Audit() {
  const [rows, setRows] = useState<Entry[]>([]);
  const [action, setAction] = useState(""); const [user, setUser] = useState(""); const [offset, setOffset] = useState(0);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    const q = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
    if (action) q.set("action", action);
    if (user.trim()) q.set("username", user.trim());
    api.get<Entry[]>(`/audit?${q}`).then(setRows).catch(e => setErr(errMsg(e)));
  }, [action, user, offset]);

  return (
    <Card title="Audit log (ids and actions only - never document text)">
      <div className="mb-3 flex gap-2">
        <Select value={action} onChange={e => { setAction(e.target.value); setOffset(0); }}>
          <option value="">all actions</option>
          {["login", "login_failed", "password_change", "query", "upload", "document_view", "document_delete", "document_partner_sharing", "project_create", "project_update", "project_partner_add", "project_partner_remove", "project_member_set", "project_member_remove", "grant_create", "grant_revoke", "access_request_create", "access_request_decide", "user_create", "user_update", "user_set_active", "user_set_clearance", "branch_create", "branch_update", "branch_delete", "department_create", "department_update", "department_delete", "profile_update", "empty_data"].map(a => <option key={a}>{a}</option>)}
        </Select>
        <Input className="max-w-xs" placeholder="username" value={user} onChange={e => { setUser(e.target.value); setOffset(0); }} />
      </div>
      <ErrorBox msg={err} />
      <table className="w-full text-left text-xs"><thead className="text-slate-500"><tr><th>When</th><th>User</th><th>Action</th><th>Detail</th></tr></thead>
        <tbody>{rows.map(r => <tr key={r.id} className="border-t align-top"><td className="py-1 whitespace-nowrap">{fmt(r.at)}</td><td>{r.username ?? "-"}</td><td>{r.action}</td>
          <td className="font-mono">{r.detail ? JSON.stringify(r.detail) : ""}{r.chunk_ids?.length ? ` [${r.chunk_ids.length} chunks]` : ""}</td></tr>)}</tbody></table>
      <div className="mt-3 flex gap-2"><Button variant="ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
        <Button variant="ghost" disabled={rows.length < PAGE} onClick={() => setOffset(offset + PAGE)}>Next</Button></div>
    </Card>
  );
}
