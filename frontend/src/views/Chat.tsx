import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import SourceViewer from "../components/SourceViewer";
import { Avatar, Button, ErrorBox, Icon, LevelBadge, Ok, errMsg, fmt } from "../components/ui";

interface Msg {
  role: "user" | "assistant"; text: string; status?: string; citations?: api.Citation[]; messageId?: string;
  restricted?: string[]; streaming?: boolean; stage?: string; totalMs?: number;
}
interface Session { id: string; created_at: string; title: string | null }
interface ViewerTarget { docId: string; chunkId?: number; filename?: string }

const SUGGESTIONS: [string, string][] = [
  ["target", "What are the main objectives of the project and how will it be implemented?"],
  ["shield", "What risks were identified and what mitigation measures are planned?"],
  ["doc", "Summarise the financing and procurement approach."],
  ["user", "How many beneficiaries does the programme reach?"],
];
const STAGES: Record<string, string> = {
  searching: "Searching the documents you can access...",
  writing: "Writing the answer...",
  verifying: "Checking the answer against your sources...",
};

export default function Chat({ me }: { me: api.Me }) {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sid, setSid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [viewer, setViewer] = useState<ViewerTarget | null>(null);
  const end = useRef<HTMLDivElement>(null);

  const loadSessions = () => api.get<Session[]>("/chat/sessions").then(setSessions).catch(e => setErr(errMsg(e)));
  useEffect(() => { loadSessions(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const open = async (id: string) => {
    setErr(null); setNote(null); setSid(id);
    try {
      const rows = await api.get<{ id: string; role: "user" | "assistant"; content: string; status?: string; citations: api.Citation[]; restricted_depts?: string[] }[]>(`/chat/sessions/${id}`);
      setMsgs(rows.map(r => ({ role: r.role, text: r.content, status: r.status, citations: r.citations, messageId: r.id, restricted: r.restricted_depts })));
    } catch (e) { setErr(errMsg(e)); }
  };
  const fresh = () => { setSid(null); setMsgs([]); setErr(null); setNote(null); };

  const patchLast = (f: (m: Msg) => Msg) => setMsgs(ms => ms.length ? [...ms.slice(0, -1), f(ms[ms.length - 1])] : ms);

  const send = async (override?: string) => {
    const q = (override ?? text).trim(); if (!q || busy) return;
    setText(""); setErr(null); setNote(null); setBusy(true);
    setMsgs(m => [...m, { role: "user", text: q }, { role: "assistant", text: "", streaming: true, stage: "searching" }]);
    let failed = false;
    try {
      await api.streamChat({ message: q, session_id: sid }, ev => {
        if (ev.type === "stage") patchLast(m => ({ ...m, stage: ev.stage }));
        else if (ev.type === "sources") patchLast(m => ({ ...m, citations: ev.citations }));
        else if (ev.type === "token") patchLast(m => ({ ...m, text: m.text + ev.text, stage: "writing" }));
        else if (ev.type === "final") {
          setSid(ev.session_id);
          // the verified answer replaces the draft that was streamed
          patchLast(() => ({ role: "assistant", text: ev.answer, status: ev.status, citations: ev.citations, messageId: ev.message_id, restricted: ev.restricted?.dept_names, totalMs: ev.timings_ms?.total }));
        } else if (ev.type === "error") { failed = true; setErr(ev.message); }
      });
      loadSessions();
    } catch (e) { failed = true; setErr(errMsg(e)); }
    finally {
      setBusy(false);
      if (failed) setMsgs(ms => ms.filter(m => !m.streaming));
    }
  };

  const requestAccess = async (messageId: string) => {
    setErr(null); setNote(null);
    try {
      const r = await api.post<unknown[]>("/access-requests", { message_id: messageId });
      setNote(`Access request sent (${Array.isArray(r) ? r.length : 1}). Follow it under My requests.`);
    } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="flex min-h-0 flex-1 gap-5">
      <aside className="hidden w-60 shrink-0 flex-col lg:flex">
        <Button className="mb-3 w-full" onClick={fresh}><Icon name="plus" /> New chat</Button>
        <div className="mb-1.5 px-1 text-[10px] font-semibold uppercase tracking-widest text-slate-500">History</div>
        <div className="-mx-1 flex-1 space-y-0.5 overflow-y-auto px-1">
          {sessions.map(s => (
            <button key={s.id} onClick={() => open(s.id)} className={`block w-full rounded-lg px-3 py-2 text-left transition ${s.id === sid ? "bg-brand-100 ring-1 ring-brand-200" : "hover:bg-brand-50"}`}>
              <div className="truncate text-[13px] font-medium text-slate-700">{s.title ?? "(empty)"}</div>
              <div className="text-[11px] text-slate-500">{fmt(s.created_at)}</div>
            </button>))}
          {sessions.length === 0 && <p className="px-2 text-xs text-slate-500">No conversations yet.</p>}
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-2xl border border-slate-200/80 bg-surface/70 shadow-soft backdrop-blur">
        <div className="flex-1 overflow-y-auto px-6 py-5">
          {msgs.length === 0 ? (
            <div className="mx-auto flex h-full max-w-2xl animate-fadeUp flex-col items-center justify-center text-center">
              <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-gradient-to-br from-brand-500 via-violet-500 to-fuchsia-500 text-white shadow-lift"><Icon name="spark" className="h-8 w-8" /></div>
              <h2 className="mt-5 text-2xl font-semibold tracking-tight text-slate-900">How can I help, {me.full_name?.split(" ")[0] || me.username}?</h2>
              <p className="mt-2 text-sm text-slate-500">I answer only from documents your role may see, and I always show my sources.</p>
              <div className="mt-6 grid w-full gap-2.5 sm:grid-cols-2">
                {SUGGESTIONS.map(([icon, s], i) => (
                  <button key={s} onClick={() => send(s)} className="group flex items-start gap-3 rounded-xl border border-slate-200 bg-surface/80 px-4 py-3 text-left text-[13px] text-slate-600 transition hover:-translate-y-0.5 hover:border-brand-300 hover:shadow-lift">
                    <span className={`mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg text-white ${["bg-indigo-500", "bg-emerald-500", "bg-amber-500", "bg-rose-500"][i]}`}><Icon name={icon} className="h-4 w-4" /></span>{s}
                  </button>))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-3xl space-y-5">
              {msgs.map((m, i) => <Bubble key={i} m={m} me={me} onRequest={requestAccess} onOpen={c => c.document_id && setViewer({ docId: c.document_id, chunkId: c.chunk_id, filename: c.filename })} />)}
              <div ref={end} />
            </div>)}
        </div>
        <div className="border-t border-slate-200/70 bg-surface/60 p-4">
          <div className="mx-auto max-w-3xl space-y-2">
            <ErrorBox msg={err} /><Ok msg={note} />
            <div className="flex items-end gap-2 rounded-2xl border border-slate-200 bg-surface p-2 shadow-sm transition focus-within:border-brand-400 focus-within:ring-2 focus-within:ring-brand-200">
              <textarea value={text} onChange={e => setText(e.target.value)} rows={1} maxLength={2000} placeholder="Ask a question about your documents..."
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                className="max-h-32 flex-1 resize-none border-0 bg-transparent px-2 py-1.5 text-sm !ring-0 focus:!ring-0" />
              <Button onClick={() => send()} disabled={busy || !text.trim()} className="!rounded-xl"><Icon name="send" /></Button>
            </div>
            <p className="text-center text-[11px] text-slate-500">Enter to send, Shift+Enter for a new line. Click a source to open it.</p>
          </div>
        </div>
      </div>
      {viewer && <SourceViewer docId={viewer.docId} chunkId={viewer.chunkId} filename={viewer.filename} onClose={() => setViewer(null)} />}
    </div>
  );
}

function Bubble({ m, me, onRequest, onOpen }: { m: Msg; me: api.Me; onRequest: (id: string) => void; onOpen: (c: api.Citation) => void }) {
  if (m.role === "user") {
    return (
      <div className="flex animate-fadeUp items-start justify-end gap-3">
        <div className="max-w-[80%] whitespace-pre-wrap rounded-2xl rounded-tr-md bg-gradient-to-br from-brand-500 to-violet-600 px-4 py-2.5 text-sm text-white shadow-sm">{m.text}</div>
        <Avatar name={me.username} className="!h-8 !w-8 !text-xs" />
      </div>);
  }
  const restricted = m.status === "restricted";
  return (
    <div className="flex animate-fadeUp items-start gap-3">
      <div className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-white ${restricted ? "bg-gradient-to-br from-rose-500 to-orange-500" : "bg-gradient-to-br from-brand-500 via-violet-500 to-fuchsia-500"}`}><Icon name={restricted ? "lock" : "spark"} /></div>
      <div className="min-w-0 max-w-[85%]">
        {restricted ? (
          <div className="rounded-2xl rounded-tl-md border border-rose-200 bg-gradient-to-br from-rose-50 to-orange-50 p-4">
            <div className="mb-2 inline-flex items-center gap-1.5 rounded-full bg-rose-600 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-white"><Icon name="lock" className="h-3 w-3" /> RESTRICTED</div>
            <p className="text-sm leading-relaxed text-slate-700">{m.text}</p>
            {!!m.restricted?.length && <div className="mt-2 flex flex-wrap gap-1.5">{m.restricted.map(d => <span key={d} className="rounded-md bg-surface px-2 py-0.5 text-xs text-slate-600 ring-1 ring-rose-200">{d}</span>)}</div>}
            {m.messageId && <Button className="mt-3" onClick={() => onRequest(m.messageId!)}><Icon name="send" /> Request access</Button>}
          </div>
        ) : (
          <div className="rounded-2xl rounded-tl-md border border-brand-100 bg-gradient-to-br from-brand-50 to-violet-50 px-4 py-3 text-sm leading-relaxed text-slate-800">
            {m.streaming && !m.text ? (
              <div className="flex items-center gap-2 text-slate-500">
                <span className="flex gap-1">{[0, 1, 2].map(i => <span key={i} style={{ animationDelay: `${i * 0.2}s` }} className="h-2 w-2 animate-blink rounded-full bg-brand-400" />)}</span>
                <span className="text-[13px]">{STAGES[m.stage ?? "searching"]}</span>
              </div>
            ) : <p className="whitespace-pre-wrap">{m.text}{m.streaming && <span className="ml-0.5 inline-block h-4 w-[2px] animate-blink bg-brand-500 align-middle" />}</p>}
            {m.streaming && m.text && m.stage === "verifying" && <p className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-500"><Icon name="shield" className="h-3 w-3" /> {STAGES.verifying}</p>}
            {m.status === "no_match" && <p className="mt-1 text-xs text-slate-500">Tip: try rephrasing, or naming the project or topic.</p>}
          </div>)}
        {!restricted && !!m.restricted?.length && m.messageId && (
          <div className="mt-2.5 rounded-xl border border-rose-200 bg-gradient-to-br from-rose-50 to-orange-50 p-3">
            <div className="mb-1 inline-flex items-center gap-1.5 rounded-full bg-rose-600 px-2.5 py-0.5 text-[11px] font-bold tracking-wide text-white"><Icon name="lock" className="h-3 w-3" /> MORE INFORMATION IS RESTRICTED</div>
            <p className="text-[13px] text-slate-700">There is information relevant to your question that you do not have access to. I can't share it, but you can ask the owners for access.</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {m.restricted.map(d => <span key={d} className="rounded-md bg-surface px-2 py-0.5 text-xs text-slate-600 ring-1 ring-rose-200">{d}</span>)}
              <Button className="ml-auto !py-1" onClick={() => onRequest(m.messageId!)}><Icon name="send" /> Request access</Button>
            </div>
          </div>)}
        {!!m.citations?.length && (
          <div className="mt-2.5">
            <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">Sources - click to open</div>
            <div className="flex flex-wrap gap-2">
              {m.citations.map((c, i) => (
                <button key={i} onClick={() => onOpen(c)} title={c.snippet ? c.snippet : "Open source"}
                  className="group inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-surface/90 px-2.5 py-1 text-xs text-slate-600 shadow-sm transition hover:-translate-y-0.5 hover:border-brand-400 hover:text-brand-700 hover:shadow-lift">
                  <span className="flex h-4 w-4 items-center justify-center rounded bg-brand-100 text-[10px] font-semibold text-brand-700">{c.n ?? i + 1}</span>
                  <Icon name="file" className="h-3 w-3 text-slate-400" /><span className="max-w-[200px] truncate">{c.filename ?? "document"}</span> <LevelBadge level={c.level} />
                  <Icon name="ext" className="h-3 w-3 text-slate-400 opacity-0 transition group-hover:opacity-100" />
                </button>))}
            </div>
          </div>)}
        {m.totalMs != null && !m.streaming && <p className="mt-1.5 text-[11px] text-slate-400">Answered in {(m.totalMs / 1000).toFixed(1)} s</p>}
      </div>
    </div>
  );
}
