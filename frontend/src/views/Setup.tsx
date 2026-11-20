import { useState } from "react";
import { Button, Card, ErrorBox, Field, Input, errMsg } from "../components/ui";

export default function Setup({ initial, onDone }: { initial: { serverUrl?: string; certFingerprint?: string }; onDone: (url: string) => void }) {
  const [url, setUrl] = useState(initial.serverUrl ?? "http://");
  const [fp, setFp] = useState(initial.certFingerprint ?? "");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const save = async () => {
    setErr(null); setBusy(true);
    try {
      const clean = url.trim().replace(/\/+$/, "");
      if (window.hrag) await window.hrag.setConfig({ serverUrl: clean, certFingerprint: fp });
      const r = await fetch(clean + "/health").catch(() => null);
      if (!r || !r.ok) throw new Error("The server did not answer at that address (/health failed).");
      onDone(clean);
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };

  return (
    <div className="mx-auto mt-24 max-w-md">
      <Card title="Connect to the HRAG server">
        <div className="space-y-3">
          <Field label="Server address (LAN)"><Input value={url} onChange={e => setUrl(e.target.value)} placeholder="https://192.168.1.10:8000" /></Field>
          <Field label="Certificate fingerprint (SHA-256, only for a self-signed HTTPS server)">
            <Input value={fp} onChange={e => setFp(e.target.value)} placeholder="AB:CD:..." />
          </Field>
          <ErrorBox msg={err} />
          <Button onClick={save} disabled={busy}>{busy ? "Checking..." : "Connect"}</Button>
        </div>
      </Card>
    </div>
  );
}
