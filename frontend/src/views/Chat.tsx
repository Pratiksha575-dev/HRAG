import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import { BOT_NAME, BotMark, friendlyName } from "../components/Brand";
import Formatted from "../components/Formatted";
import SourceViewer from "../components/SourceViewer";
import ResultChart from "../components/ResultChart";
import { useProfile } from "../profile";
import FocusPicker from "../components/FocusPicker";
import type { ChatFocus, Go, Intent } from "../nav";
import { Avatar, Button, ErrorBox, Icon, LevelBadge, Ok, errMsg, fmt } from "../components/ui";

interface Msg {
  role: "user" | "assistant"; text: string; status?: string; citations?: api.Citation[]; messageId?: string;
  restricted?: string[]; streaming?: boolean; stage?: string; totalMs?: number; suggestions?: string[]; clarify?: boolean;
  charts?: api.ChartSpec[]; note?: string; part?: string;
}
interface Session { id: string; created_at: string; title: string | null }
interface ViewerTarget { docId: string; chunkId?: number; filename?: string }

const STAGES: Record<string, string> = {
  searching: "Searching the documents you can access...",
  reading: "Reading the whole document...",
  writing: "Writing the answer...",
  verifying: "Checking the answer against your sources...",
};

export default function Chat({ me, intent, consumed, go }: { me: api.Me; intent: Intent | null; consumed: () => void; go?: Go }) {
  const [history, setHistory] = useState(false);          // the conversation list on narrow windows
  const handled = useRef(0);
  const [sessions, setSessions] = useState<Session[]>([]);
  const [sid, setSid] = useState<string | null>(null);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [viewer, setViewer] = useState<ViewerTarget | null>(null);
  const [renaming, setRenaming] = useState<{ id: string; title: string } | null>(null);   // a conversation in History
  const [removing, setRemoving] = useState<string | null>(null);                          // ...or one about to go
  const end = useRef<HTMLDivElement>(null);
  // Which conversation is on screen. An answer that is still being written belongs to the one it was asked in: when
  // the person looks at another conversation, its words must not be drawn there (they used to appear in every chat).
  const view = useRef(0);
  const sidNow = useRef<string | null>(null);
  sidNow.current = sid;
  const [starters, setStarters] = useState<string[]>([]);
  const [focus, setFocus] = useState<ChatFocus[]>([]);      // ask about these projects and files only (any mix)
  const [picking, setPicking] = useState(false);
  useEffect(() => { api.get<{ suggestions: string[] }>("/chat/suggestions").then(r => setStarters(r.suggestions)).catch(() => {}); }, []);

  const loadSessions = () => api.get<Session[]>("/chat/sessions").then(setSessions).catch(e => setErr(errMsg(e)));
  useEffect(() => { loadSessions(); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const open = async (id: string) => {
    view.current++; setErr(null); setNote(null); setSid(id); setHistory(false); setFocus([]);
    try {
      const mine = view.current;
      const rows = await api.get<{ id: string; role: "user" | "assistant"; content: string; status?: string; citations: api.Citation[]; restricted_depts?: string[]; charts?: api.ChartSpec[]; note?: string }[]>(`/chat/sessions/${id}`);
      if (view.current !== mine) return;                      // another conversation was opened meanwhile
      setMsgs(rows.map(r => ({ role: r.role, text: r.content, status: r.status, citations: r.citations, messageId: r.id, restricted: r.restricted_depts, charts: r.charts, note: r.note })));
    } catch (e) { setErr(errMsg(e)); }
  };
  const fresh = () => { view.current++; setSid(null); setMsgs([]); setErr(null); setNote(null); setHistory(false); setFocus([]); };

  const patchLast = (f: (m: Msg) => Msg) => setMsgs(ms => ms.length ? [...ms.slice(0, -1), f(ms[ms.length - 1])] : ms);

  const send = async (override?: string) => {
    const q = (override ?? text).trim(); if (!q || busy) return;
    setText(""); setErr(null); setNote(null); setBusy(true);
    setMsgs(m => [...m, { role: "user", text: q }, { role: "assistant", text: "", streaming: true, stage: "searching" }]);
    const mine = view.current;
    const here = () => view.current === mine;                  // is the conversation I was asked in still on screen?
    const draw = (f: (m: Msg) => Msg) => { if (here()) patchLast(f); };
    let failed = false;
    try {
      await api.streamChat({ message: q, session_id: sid, ...(focus.length ? { focus: focus.map(f => ({ kind: f.kind, id: f.id })) } : {}) }, ev => {
        if (ev.type === "stage") draw(m => ({ ...m, stage: ev.stage, part: ev.total ? `part ${ev.done} of ${ev.total}` : undefined }));
        else if (ev.type === "sources") draw(m => ({ ...m, citations: ev.citations }));
        else if (ev.type === "token") draw(m => ({ ...m, text: m.text + ev.text, stage: "writing" }));
        else if (ev.type === "final") {
          if (here()) {
            setSid(ev.session_id);
            // the verified answer replaces the draft that was streamed
            patchLast(() => ({ role: "assistant", text: ev.answer, status: ev.status, citations: ev.citations, messageId: ev.message_id, restricted: ev.restricted?.dept_names, totalMs: ev.timings_ms?.total, suggestions: ev.suggestions, clarify: ev.clarify, charts: ev.charts, note: ev.note }));
          } else if (sidNow.current === ev.session_id) open(ev.session_id);   // came back to it: show the saved reply
          else setNote("Your answer is ready in the conversation you asked it in (see History).");
        } else if (ev.type === "error") { failed = true; if (here()) setErr(ev.message); }
      });
      loadSessions();
    } catch (e) { failed = true; if (here()) setErr(errMsg(e)); }
    finally {
      setBusy(false);
      if (failed && here()) { setMsgs(ms => ms.filter(m => !m.streaming)); setText(t => t || q); }   // nothing typed is lost
    }
  };

  // a question and its reply are one pair on the server; either message's id names it
  const pairId = (i: number) => msgs[i]?.messageId ?? (msgs[i + 1]?.role === "assistant" ? msgs[i + 1].messageId : undefined);
  const removePair = async (i: number) => {
    const id = pairId(i); if (!sid || !id || busy) return;
    setErr(null); setNote(null);
    try {
      const r = await api.del<{ session_deleted: boolean }>(`/chat/sessions/${sid}/messages/${id}`);
      if (r.session_deleted) fresh();
      else setMsgs(ms => ms.filter((m, k) => k !== i && !(k === i + 1 && m.role === "assistant")));
      loadSessions();
    } catch (e) { setErr(errMsg(e)); }
  };
  // editing a question replaces it and everything after it, then asks again in the same conversation
  const editPair = async (i: number, q: string) => {
    const id = pairId(i); if (!sid || !id || busy || !q.trim()) return;
    setErr(null); setNote(null);
    try {
      await api.del(`/chat/sessions/${sid}/messages/${id}?and_later=true`);
      setMsgs(ms => ms.slice(0, i));
      await send(q);
    } catch (e) { setErr(errMsg(e)); }
  };
  const saveTitle = async () => {
    if (!renaming) return;
    const { id, title } = renaming; setRenaming(null);
    try { await api.patch(`/chat/sessions/${id}`, { title }); loadSessions(); } catch (e) { setErr(errMsg(e)); }
  };
  const removeChat = async (id: string) => {
    setRemoving(null);
    try { await api.del(`/chat/sessions/${id}`); if (id === sid) fresh(); loadSessions(); } catch (e) { setErr(errMsg(e)); }
  };

  // arrived here to ask something or to reopen a conversation (from the home page or search)
  useEffect(() => {
    if (!intent || handled.current === intent.n) return;
    handled.current = intent.n;
    if (intent.session) open(intent.session);
    else if (intent.focus) { fresh(); setFocus([intent.focus]); }
    else if (intent.ask) send(intent.ask);
    consumed();
  }, [intent]);

  const conversations = (<>
    <Button className="mb-3 w-full" onClick={fresh}><Icon name="plus" /> New chat</Button>
    <div className="mb-1.5 px-1 text-[11px] font-semibold text-slate-500">History</div>
    <div className="-mx-1 min-h-0 flex-1 space-y-0.5 overflow-y-auto px-1">
      {sessions.map(s => (
        <div key={s.id} className={`group relative border-l-[3px] transition-colors ${s.id === sid ? "border-mark bg-brand-100" : "border-transparent hover:bg-brand-50"}`}>
          {renaming?.id === s.id ? (
            <form className="px-2 py-1.5" onSubmit={e => { e.preventDefault(); saveTitle(); }}>
              <input autoFocus value={renaming.title} maxLength={120} aria-label="Conversation name" onChange={e => setRenaming({ id: s.id, title: e.target.value })}
                onKeyDown={e => { if (e.key === "Escape") setRenaming(null); }} className="w-full rounded border border-slate-300 bg-surface px-2 py-1 text-[13px]" />
              <div className="mt-1 flex gap-3 text-[11px]"><button type="submit" className="font-semibold text-brand-700">Save</button><button type="button" className="text-slate-500" onClick={() => setRenaming(null)}>Cancel</button></div>
            </form>
          ) : (<>
            <button onClick={() => { setRemoving(null); open(s.id); }} className="block w-full px-3 py-2 pr-14 text-left">
              <div className="truncate text-[13px] font-medium text-slate-700">{s.title ?? "(empty)"}</div>
              <div className="text-[11px] text-slate-500">{fmt(s.created_at)}</div>
            </button>
            {removing === s.id ? (
              <div className="flex items-center gap-3 px-3 pb-2 text-[11px]"><span className="text-slate-600">Delete this chat?</span>
                <button className="font-semibold text-rose-700" onClick={() => removeChat(s.id)}>Delete</button><button className="text-slate-500" onClick={() => setRemoving(null)}>Keep</button></div>
            ) : !busy && (
              <div className="absolute right-1.5 top-2 flex gap-0.5 lg:opacity-0 lg:focus-within:opacity-100 lg:group-hover:opacity-100">
                <button title="Rename" aria-label="Rename conversation" className="rounded p-1 text-slate-500 hover:bg-brand-100 hover:text-brand-700" onClick={() => { setRemoving(null); setRenaming({ id: s.id, title: s.title ?? "" }); }}><Icon name="edit" className="h-3.5 w-3.5" /></button>
                <button title="Delete" aria-label="Delete conversation" className="rounded p-1 text-slate-500 hover:bg-brand-100 hover:text-rose-700" onClick={() => { setRenaming(null); setRemoving(s.id); }}><Icon name="trash" className="h-3.5 w-3.5" /></button>
              </div>)}
          </>)}
        </div>))}
      {sessions.length === 0 && <p className="px-2 text-xs text-slate-500">No conversations yet.</p>}
    </div>
  </>);

  const requestAccess = async (messageId: string) => {
    setErr(null); setNote(null);
    try {
      const r = await api.post<unknown[]>("/access-requests", { message_id: messageId });
      setNote(`Access request sent (${Array.isArray(r) ? r.length : 1}). Follow it under Requests & grants.`);
    } catch (e) { setErr(errMsg(e)); }
  };

  return (
    <div className="flex min-h-0 flex-1 gap-5">
      <aside className="hidden w-60 shrink-0 flex-col lg:flex 3xl:w-72">{conversations}</aside>
      {history && (
        <div className="fixed inset-0 z-30 flex lg:hidden">
          <aside className="flex w-72 max-w-[85vw] flex-col border-r border-slate-300 bg-slate-50 p-4">{conversations}</aside>
          <button aria-label="Close history" className="flex-1 bg-black/45" onClick={() => setHistory(false)} />
        </div>)}

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden rounded-xl border border-slate-200 bg-surface">
        <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-3 py-2 lg:hidden">
          <Button variant="ghost" className="!py-1" onClick={() => setHistory(true)}><Icon name="clock" /> History</Button>
          <Button variant="ghost" className="!py-1" onClick={fresh}><Icon name="plus" /> New chat</Button>
        </div>
        <div className="flex-1 overflow-y-auto px-3 py-4 sm:px-6 sm:py-5">
          {msgs.length === 0 ? (
            <div className="mx-auto flex h-full max-w-2xl animate-fadeUp flex-col items-center justify-center text-center">
              <BotMark className="h-16 w-16" />
              <div className="mt-3 font-brandmark text-3xl tracking-[0.2em] text-brand-700">{BOT_NAME}</div>
              <div className="text-xs text-slate-500">An open sky of knowledge</div>
              <h2 className="mt-5 font-display text-xl text-slate-900">How can I help, {friendlyName(me.full_name, me.username)}?</h2>
              <p className="mt-1 text-sm text-slate-500">{focus.length ? <>Ask anything about <b className="font-semibold text-slate-700">{focus.length === 1 ? focus[0].name : `the ${focus.length} you chose`}</b>. I answer from {focus.length === 1 ? "it" : "them"} alone, and only from the parts you may read.</>
                : "I answer from the documents your role may see, and I show my sources."}</p>
              <div className="mt-6 grid w-full gap-2.5 sm:grid-cols-2">
                {(focus.length ? [] : starters).map(s => (
                  <button key={s} onClick={() => send(s)} className="flex items-start gap-3 rounded-xl border border-slate-200 bg-surface px-4 py-3 text-left text-[13px] text-slate-600 transition-colors hover:border-brand-400 hover:bg-brand-50">
                    <span className="mt-0.5 shrink-0 text-brand-600"><Icon name="chat" className="h-4 w-4" /></span>{s}
                  </button>))}
              </div>
            </div>
          ) : (
            <div className="mx-auto max-w-4xl space-y-5 2xl:max-w-5xl 3xl:max-w-6xl">
              {msgs.map((m, i) => <Bubble key={m.messageId ?? `new-${i}`} m={m} me={me}
                onEdit={!busy && m.role === "user" && sid && pairId(i) ? q => editPair(i, q) : undefined}
                onDelete={!busy && m.role === "user" && sid && pairId(i) ? () => removePair(i) : undefined} onRequest={requestAccess} onAsk={i === msgs.length - 1 && !busy ? send : undefined} onOpen={c => c.document_id && setViewer({ docId: c.document_id, chunkId: c.chunk_id ?? undefined, filename: c.filename })} />)}
              <div ref={end} />
            </div>)}
        </div>
        <div className="border-t border-slate-200 bg-slate-50 p-2 sm:p-4">
          <div className="mx-auto max-w-4xl space-y-2 2xl:max-w-5xl 3xl:max-w-6xl">
            <ErrorBox msg={err} /><Ok msg={note} />
            {note && go && /Requests & grants/.test(note) && <button className="text-xs font-semibold text-brand-700 underline" onClick={() => go("access")}>Open Requests & grants</button>}
            <div className="flex flex-wrap items-center gap-2 text-xs">
              {!!focus.length && <span className="text-slate-500">Asking about:</span>}
              {focus.map(f => <span key={`${f.kind}:${f.id}`} className="inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full border border-brand-400 bg-brand-50 px-2.5 py-1 text-slate-800">
                <Icon name={f.kind === "project" ? "target" : "file"} className="h-3.5 w-3.5 shrink-0 text-brand-700" />
                <span className="truncate" title={f.kind === "project" ? "Project" : "File"}>{f.name}</span>
                <button type="button" aria-label={`Stop asking about ${f.name}`} title="Remove" onClick={() => setFocus(l => l.filter(x => !(x.kind === f.kind && x.id === f.id)))} className="shrink-0 rounded text-slate-500 hover:text-slate-900"><Icon name="x" className="h-3 w-3" /></button></span>)}
              <button type="button" onClick={() => setPicking(true)} className="font-medium text-brand-700 underline">{focus.length ? "Change" : "Ask about projects or files..."}</button>
            </div>
            <div className="flex items-end gap-2 rounded-xl border border-slate-300 bg-surface p-2 focus-within:border-brand-400 focus-within:ring-1 focus-within:ring-brand-400">
              <textarea value={text} onChange={e => setText(e.target.value)} rows={1} maxLength={2000} placeholder={focus.length === 1 ? `Ask about ${focus[0].name}...` : focus.length ? `Ask about the ${focus.length} you chose...` : `Ask ${BOT_NAME}...`} aria-label={`Ask ${BOT_NAME} a question`}
                onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(); } }}
                className="max-h-32 flex-1 resize-none border-0 bg-transparent px-2 py-1.5 text-sm !ring-0 focus:!ring-0" />
              <Button onClick={() => send()} disabled={busy || !text.trim()} aria-label="Send"><Icon name="send" /></Button>
            </div>
            <p className="hidden text-center text-[11px] text-slate-500 sm:block">Enter to send, Shift+Enter for a new line. Click a source to open it.</p>
          </div>
        </div>
      </div>
      {picking && <FocusPicker current={focus} onApply={f => { setFocus(f); setPicking(false); }} onClose={() => setPicking(false)} />}
      {viewer && <SourceViewer docId={viewer.docId} chunkId={viewer.chunkId} filename={viewer.filename} onClose={() => setViewer(null)} />}
    </div>
  );
}

function Question({ m, me, onEdit, onDelete }: { m: Msg; me: api.Me; onEdit?: (q: string) => void; onDelete?: () => void }) {
  const [draft, setDraft] = useState<string | null>(null);
  const [asking, setAsking] = useState(false);            // "delete?" before deleting
  const act = "flex items-center gap-1 rounded px-1.5 py-0.5 hover:bg-brand-50 hover:text-brand-700";
  return (
    <div className="group flex animate-fadeUp items-start justify-end gap-3">
      {draft !== null ? (
        <form className="w-[80%]" onSubmit={e => { e.preventDefault(); setDraft(null); onEdit?.(draft); }}>
          <textarea autoFocus value={draft} maxLength={2000} rows={3} aria-label="Edit your question" onChange={e => setDraft(e.target.value)}
            onKeyDown={e => { if (e.key === "Escape") setDraft(null); if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
            className="w-full rounded-xl border border-brand-300 bg-surface px-4 py-2.5 text-sm text-slate-900" />
          <div className="mt-1 flex flex-wrap items-center justify-end gap-2">
            <span className="mr-auto text-[11px] text-slate-500">This question and everything after it will be replaced.</span>
            <Button type="button" variant="ghost" className="!py-1" onClick={() => setDraft(null)}>Cancel</Button>
            <Button type="submit" className="!py-1" disabled={!draft.trim()}>Ask again</Button>
          </div>
        </form>
      ) : (
        <div className="flex max-w-[80%] flex-col items-end">
          <div className="whitespace-pre-wrap rounded-xl border border-brand-200 bg-brand-100 px-4 py-2.5 text-sm text-slate-900">{m.text}</div>
          {asking ? (
            <div className="mt-1 flex items-center gap-3 text-[11px]"><span className="text-slate-600">Delete this question and its reply?</span>
              <button className="font-semibold text-rose-700" onClick={() => { setAsking(false); onDelete?.(); }}>Delete</button><button className="text-slate-500" onClick={() => setAsking(false)}>Keep</button></div>
          ) : (onEdit || onDelete) && (
            <div className="mt-0.5 flex gap-1 text-[11px] text-slate-500 lg:opacity-0 lg:focus-within:opacity-100 lg:group-hover:opacity-100">
              {onEdit && <button className={act} onClick={() => setDraft(m.text)}><Icon name="edit" className="h-3 w-3" /> Edit</button>}
              {onDelete && <button className={act} onClick={() => setAsking(true)}><Icon name="trash" className="h-3 w-3" /> Delete</button>}
            </div>)}
        </div>)}
      <Avatar name={me.username} className="!h-8 !w-8 !text-xs" />
    </div>);
}

function Bubble({ m, me, onRequest, onOpen, onAsk, onEdit, onDelete }: { m: Msg; me: api.Me; onRequest: (id: string) => void; onOpen: (c: api.Citation) => void; onAsk?: (q: string) => void; onEdit?: (q: string) => void; onDelete?: () => void }) {
  const p = useProfile();
  if (m.role === "user") return <Question m={m} me={me} onEdit={onEdit} onDelete={onDelete} />;
  const restricted = m.status === "restricted";
  return (
    <div className="flex animate-fadeUp items-start gap-3">
      {restricted ? <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded border border-rose-300 text-rose-700"><Icon name="lock" /></div> : <BotMark />}
      <div className="min-w-0 max-w-[85%]">
        <div className="mb-1 font-brandmark text-[11px] font-semibold tracking-[0.15em] text-brand-700">{BOT_NAME}</div>
        {restricted ? (
          <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-rose-700"><Icon name="lock" className="h-3.5 w-3.5" /> Restricted</div>
            <p className="text-sm leading-relaxed text-slate-700">{m.text}</p>
            {!!m.restricted?.length && <div className="mt-2 flex flex-wrap gap-1.5">{m.restricted.map(d => <span key={d} className="rounded-md bg-surface px-2 py-0.5 text-xs text-slate-600 ring-1 ring-rose-200">{d}</span>)}</div>}
            {m.messageId && <Button className="mt-3" onClick={() => onRequest(m.messageId!)}><Icon name="send" /> Request access</Button>}
          </div>
        ) : (
          <div className="rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 text-sm leading-relaxed text-slate-800">
            {m.streaming && !m.text ? (
              <div className="flex items-center gap-2 text-slate-500">
                <span className="flex gap-1">{[0, 1, 2].map(i => <span key={i} style={{ animationDelay: `${i * 0.2}s` }} className="h-2 w-2 animate-blink rounded-full bg-brand-400" />)}</span>
                <span className="text-[13px]">{STAGES[m.stage ?? "searching"]}{m.part ? ` (${m.part})` : ""}</span>
              </div>
            ) : m.streaming ? <p className="whitespace-pre-wrap">{m.text}<span className="ml-0.5 inline-block h-4 w-[2px] animate-blink bg-brand-500 align-middle" /></p>
              : <Formatted text={m.text} citations={m.citations} onOpen={onOpen} />}
            {!m.streaming && !!m.note && <p className="mt-2 border-t border-slate-200 pt-2 text-[11px] text-slate-500">{m.note}</p>}
            {m.status === "general" && <p className="mt-2 border-t border-slate-200 pt-2 text-[11px] font-semibold text-amber-700">General knowledge, not from {p.org_short_name} documents. Check it before relying on it.</p>}
            {m.streaming && m.text && m.stage === "verifying" && <p className="mt-2 flex items-center gap-1.5 text-[11px] text-slate-500"><Icon name="shield" className="h-3 w-3" /> {STAGES.verifying}</p>}
          </div>)}
        {!!m.charts?.length && <div className="mt-2.5 w-[min(42rem,100%)] space-y-2.5">{m.charts.map((ch, i) => <ResultChart key={i} chart={ch} />)}</div>}
        {!restricted && !!m.restricted?.length && m.messageId && (
          <div className="mt-2.5 rounded-xl border border-rose-200 bg-rose-50 p-3">
            <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-rose-700"><Icon name="lock" className="h-3.5 w-3.5" /> More information is restricted</div>
            <p className="text-[13px] text-slate-700">Some further information relevant to your question is outside your current access. I'm not able to share it, but you are welcome to request access from its owners.</p>
            <div className="mt-2 flex flex-wrap items-center gap-1.5">
              {m.restricted.map(d => <span key={d} className="rounded-md bg-surface px-2 py-0.5 text-xs text-slate-600 ring-1 ring-rose-200">{d}</span>)}
              <Button className="ml-auto !py-1" onClick={() => onRequest(m.messageId!)}><Icon name="send" /> Request access</Button>
            </div>
          </div>)}
        {!!m.citations?.length && (
          <div className="mt-2.5">
            <div className="mb-1.5 text-[11px] font-semibold text-slate-500">Sources (click to open)</div>
            <div className="flex flex-wrap gap-2">
              {m.citations.map((c, i) => (
                <button key={i} onClick={() => onOpen(c)} title={c.snippet ? c.snippet : "Open source"}
                  className="group inline-flex max-w-full items-center gap-1.5 rounded border border-slate-200 bg-surface px-2.5 py-1 text-xs text-slate-600 transition-colors hover:border-brand-400 hover:text-brand-700">
                  <span className="font-mono text-[11px] text-brand-700">[{c.n ?? i + 1}]</span>
                  <Icon name="file" className="h-3 w-3 shrink-0 text-slate-400" /><span className="min-w-0 max-w-[200px] truncate">{c.filename ?? "document"}</span> <LevelBadge level={c.level} />
                  <Icon name="ext" className="hidden h-3 w-3 shrink-0 text-slate-400 opacity-0 transition group-hover:opacity-100 sm:block" />
                </button>))}
            </div>
          </div>)}
        {onAsk && !m.streaming && !!m.suggestions?.length && (
          <div className="mt-2.5">
            <div className="mb-1.5 text-[11px] font-semibold text-slate-500">{m.clarify ? "This touches more than one project. Which one do you mean?" : "You could also ask"}</div>
            <div className="flex flex-wrap gap-2">{m.suggestions.map(s => (
              <button key={s} onClick={() => onAsk(s)} className="rounded-full border border-slate-300 bg-surface px-3 py-1 text-left text-xs text-slate-700 hover:border-brand-400 hover:bg-brand-50">{s}</button>))}</div>
          </div>)}
        {m.totalMs != null && !m.streaming && m.status !== "smalltalk" && <p className="mt-1.5 text-[11px] text-slate-400">Answered in {(m.totalMs / 1000).toFixed(1)} s</p>}
      </div>
    </div>
  );
}
