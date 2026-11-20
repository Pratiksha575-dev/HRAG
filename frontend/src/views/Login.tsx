import { useState } from "react";
import * as api from "../api";
import { Button, Card, ErrorBox, Field, Input, errMsg } from "../components/ui";

export default function Login({ onLogin, onChangeServer }: { onLogin: (me: api.Me) => void; onChangeServer: () => void }) {
  const [u, setU] = useState(""); const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = await api.post<{ access_token: string; user: api.Me }>("/auth/login", { username: u, password: p });
      api.setToken(r.access_token); onLogin(r.user);
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  };
  return (
    <div className="mx-auto mt-24 max-w-sm">
      <Card title="Sign in">
        <form onSubmit={submit} className="space-y-3">
          <Field label="Username"><Input value={u} onChange={e => setU(e.target.value)} autoFocus /></Field>
          <Field label="Password"><Input type="password" value={p} onChange={e => setP(e.target.value)} /></Field>
          <ErrorBox msg={err} />
          <div className="flex items-center justify-between">
            <Button disabled={busy || !u || !p}>Sign in</Button>
            <button type="button" className="text-xs text-slate-500 underline" onClick={onChangeServer}>Change server</button>
          </div>
        </form>
      </Card>
    </div>
  );
}
