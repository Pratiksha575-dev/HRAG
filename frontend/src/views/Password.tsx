import { useState } from "react";
import * as api from "../api";
import { Button, ErrorBox, Field, Icon, PasswordInput, Spinner, errMsg } from "../components/ui";

/** The signed-in person replaces their password after proving the current one. */
export default function ChangePassword({ temporary, onDone, onCancel }: { temporary?: boolean; onDone: (me: api.Me) => void; onCancel: () => void }) {
  const [current, setCurrent] = useState(""); const [next, setNext] = useState(""); const [again, setAgain] = useState("");
  const [err, setErr] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const problem = next && next.length < 8 ? "The new password needs at least 8 characters."
    : next && next === current ? "Choose a password different from the current one."
    : again && again !== next ? "The two new passwords are not the same." : null;
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const r = await api.post<{ access_token: string; user: api.Me }>("/auth/change-password", { old_password: current, new_password: next });
      api.setToken(r.access_token); onDone(r.user);
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  };
  return (
    <form onSubmit={submit} className="space-y-4">
      <Field label={temporary ? "Temporary password you were given" : "Current password"}><PasswordInput value={current} onChange={e => setCurrent(e.target.value)} autoComplete="current-password" autoFocus /></Field>
      <Field label="New password (8 or more characters)"><PasswordInput value={next} onChange={e => setNext(e.target.value)} autoComplete="new-password" /></Field>
      <Field label="New password again"><PasswordInput value={again} onChange={e => setAgain(e.target.value)} autoComplete="new-password" /></Field>
      <ErrorBox msg={problem ?? err} />
      <div className="flex gap-2">
        <Button disabled={busy || !current || next.length < 8 || next !== again || next === current}>{busy ? <Spinner /> : <Icon name="key" />} Save new password</Button>
        <Button type="button" variant="ghost" onClick={onCancel}>{temporary ? "Sign out" : "Cancel"}</Button>
      </div>
    </form>
  );
}
