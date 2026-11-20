import { useState } from "react";
import { Button, ErrorBox, Field, Icon, Input, Spinner, errMsg } from "../components/ui";
import AuthShell from "./AuthShell";

export default function Setup({ initial, onDone }: { initial: { serverUrl?: string; certFingerprint?: string }; onDone: (url: string) => void }) {
  const [url, setUrl] = useState(initial.serverUrl ?? "http://");
  const [fp, setFp] = useState(initial.certFingerprint ?? "");
  const [more, setMore] = useState(!!initial.certFingerprint);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setErr(null); setBusy(true);
    try {
      const clean = url.trim().replace(/\/+$/, "");
      if (window.hrag) await window.hrag.setConfig({ serverUrl: clean, certFingerprint: fp });
      const r = await fetch(clean + "/health").catch(() => null);
      if (!r || !r.ok) throw new Error("The server did not answer at that address. Check the address, that the server PC is on, and that port 8000 is allowed through its firewall.");
      onDone(clean);
    } catch (x) { setErr(errMsg(x)); } finally { setBusy(false); }
  };

  return (
    <AuthShell title="Connect to your server" subtitle="HRAG keeps all data on your organisation's server. Enter its address once; this PC will remember it.">
      <form onSubmit={save} className="space-y-4">
        <Field label="Server address"><Input value={url} onChange={e => setUrl(e.target.value)} placeholder="http://192.168.1.10:8000" autoFocus /></Field>
        <p className="-mt-2 text-xs text-slate-500">Ask your IT admin, or use <code className="rounded bg-slate-100 px-1">http://localhost:8000</code> if the server runs on this PC.</p>
        <button type="button" onClick={() => setMore(!more)} className="text-xs font-medium text-brand-600 hover:underline">{more ? "Hide" : "Show"} secure (HTTPS) options</button>
        {more && <Field label="Certificate fingerprint (SHA-256), only for a self-signed HTTPS server"><Input value={fp} onChange={e => setFp(e.target.value)} placeholder="AB:CD:EF:..." /></Field>}
        <ErrorBox msg={err} />
        <Button className="w-full py-2.5" disabled={busy}>{busy ? <Spinner /> : <Icon name="server" />} Connect</Button>
      </form>
    </AuthShell>
  );
}
