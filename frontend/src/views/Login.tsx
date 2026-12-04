import { useState } from "react";
import * as api from "../api";
import { Button, ErrorBox, Field, Icon, Input, PasswordInput, Spinner, errMsg } from "../components/ui";
import { useProfile } from "../profile";
import AuthShell from "./AuthShell";

export default function Login({ server, onLogin, onChangeServer }: { server: string; onLogin: (me: api.Me) => void; onChangeServer: () => void }) {
  const [u, setU] = useState(""); const [p, setP] = useState("");
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const org = useProfile();
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = await api.post<{ access_token: string; user: api.Me }>("/auth/login", { username: u.trim(), password: p });
      api.setToken(r.access_token); onLogin(r.user);
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Welcome back" subtitle="Sign in with the account your administrator gave you.">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Username"><Input value={u} onChange={e => setU(e.target.value)} autoFocus autoComplete="username" placeholder="Your user name" /></Field>
        <Field label="Password"><PasswordInput value={p} onChange={e => setP(e.target.value)} autoComplete="current-password" placeholder="Your password" /></Field>
        <ErrorBox msg={err} />
        <Button className="w-full py-2.5" disabled={busy || !u || !p}>{busy ? <Spinner /> : <Icon name="key" />} Sign in</Button>
        <p className="text-center text-xs text-slate-500">Forgotten your password? Ask {org.unit_headquarters.toLowerCase()} to set a new one.</p>
      </form>
      <div className="mt-6 flex items-center justify-between rounded-lg border border-slate-200 bg-surface px-3 py-2 text-xs text-slate-500">
        <span className="flex items-center gap-1.5 truncate"><Icon name="server" className="h-3.5 w-3.5 shrink-0" /><span className="truncate">{server}</span></span>
        <button type="button" className="ml-2 shrink-0 font-medium text-brand-600 hover:underline" onClick={onChangeServer}>Change</button>
      </div>
    </AuthShell>
  );
}
