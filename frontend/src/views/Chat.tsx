import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import { Button, ErrorBox, LevelBadge, Ok, errMsg, fmt } from "../components/ui";

interface Msg { role: "user" | "assistant"; text: string; reply?: api.ChatReply; status?: string; citations?: api.Citation[]; messageId?: string }
interface Session { id: string; created_at: string; title: string | null }

export default function Chat() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sid, setSid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadSessions = () => api.get<Session[]>("/chat/sessions").then(setSessions).catch(e => setErr(errMsg(e)));
  useEffect(() => { loadSessions(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, busy]);

  const open = async (id: string) => {
    setErr(null); setNote(null); setSid(id);
    try {
      const rows = await api.get<{ id: string; role: "user" | "assistant"; content: string; status?: string; citations: api.Citation[] }[]>(`/chat/sessions/${id}`);
      setMsgs(rows.map(r => ({ role: r.role, text: r.content, status: r.status, citations: r.citations, messageId: r.id })));
    } catch (e) { setErr(errMsg(e)); }
  };
  const fresh = () => { setSid(null); setMsgs([]); setErr(null); setNote(null); };

  const send = async () => {
    const q = text.trim(); if (!q || busy) return;
    setText(""); setErr(null); setNote(null); setBusy(true);
    setMsgs(m => [...m, { role: "user", text: q }]);
    try {
      const r = await api.post<api.ChatReply>("/chat", { message: q, session_id: sid });
      setSid(r.session_id);
      setMsgs(m => [...m, { role: "assistant", text: r.answer, reply: r, status: r.status, citations: r.citations, messageId: r.message_id }]);
      loadSessions();
    } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };

  const requestAccess = async (messageId: string) => {
    setErr(null); setNote(null);
    try {
      const r = await api.post<unknown[]>("/access-requests", { message_id: messageId });
      setNote(`Access request sent (${Array.isArray(r) ? r.length : 1}). Track it under My requests.`);
    } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="flex h-full gap-4">
      <aside className="w-56 shrink-0 space-y-2 overflow-y-auto">
        <Button variant="ghost" className="w-full" onClick={fresh}>+ New chat</Button>
        {sessions.map(s => (
          <button key={s.id} onClick={() => open(s.id)} className={`block w-full rounded px-2 py-1.5 text-left text-xs hover:bg-slate-100 ${s.id === sid ? "bg-slate-200" : ""}`}>
            <div className="truncate font-medium">{s.title ?? "(empty)"}</div><div className="text-slate-500">{fmt(s.created_at)}</div>
          </button>))}
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex-1 space-y-3 overflow-y-auto pr-2">
          {msgs.length === 0 && <p className="mt-10 text-center text-slate-500">Ask a question. Answers use only content you are allowed to see.</p>}
          {msgs.map((m, i) => <Bubble key={i} m={m} onRequest={requestAccess} />)}
          {busy && <p className="text-sm text-slate-500">Thinking...</p>}
          <div ref={end} />
        </div>
        <div className="mt-2 space-y-2">
          <ErrorBox msg={err} /><Ok msg={note} />
          <div className="flex gap-2">
            <textarea value={text} onChange={e => setText(e.target.value)} rows={2} maxLength={2000} placeholder="Ask a question..."
              onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
              className="flex-1 resize-none rounded border border-slate-300 p-2 text-sm" />
            <Button onClick={send} disabled={busy || !text.trim()}>Send</Button>
          </div>
        </div>
      </div>
    </div>
  );
}

function Bubble({ m, onRequest }: { m: Msg; onRequest: (id: string) => void }) {
  if (m.role === "user") return <div className="ml-auto max-w-[75%] rounded-lg bg-indigo-600 px-3 py-2 text-sm text-white">{m.text}</div>;
  const restricted = m.status === "restricted";
  return (
    <div className={`max-w-[85%] rounded-lg border px-3 py-2 text-sm ${restricted ? "border-red-300 bg-red-50" : "border-slate-200 bg-white"}`}>
      {restricted && <div className="mb-1 inline-block rounded bg-red-600 px-2 py-0.5 text-xs font-bold text-white">RESTRICTED</div>}
      <p className="whitespace-pre-wrap">{m.text}</p>
      {restricted && m.messageId && <Button className="mt-2" onClick={() => onRequest(m.messageId!)}>Request access</Button>}
      {!!m.citations?.length && (
        <div className="mt-2 border-t pt-2 text-xs text-slate-600">
          <div className="mb-1 font-semibold">Sources</div>
          <ul className="space-y-0.5">{m.citations.map((c, i) => <li key={i}>[{i + 1}] {c.filename ?? "document"} <LevelBadge level={c.level} /></li>)}</ul>
        </div>)}
    </div>
  );
}
