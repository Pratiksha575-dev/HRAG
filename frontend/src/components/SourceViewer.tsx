import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import { Badge, Icon, LevelBadge, Spinner, errMsg, fmt } from "./ui";

/** Slide-over that opens a cited source (or any document) with the caller's CURRENT permissions.
 *  Passages the server withheld arrive as bare `restricted` markers and are drawn as blurred, locked blocks. */
export default function SourceViewer({ docId, chunkId, filename, onClose }: { docId: string; chunkId?: number; filename?: string; onClose: () => void }) {
  const [data, setData] = useState<api.DocView | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const cited = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setData(null); setErr(null);
    api.viewDocument(docId, chunkId).then(setData).catch(e => setErr(
      e instanceof api.ApiError && e.status === 404 ? "You don't have access to this document, or it no longer exists." : errMsg(e)));
  }, [docId, chunkId]);
  useEffect(() => { cited.current?.scrollIntoView({ block: "center", behavior: "smooth" }); }, [data]);
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div className="absolute inset-0 bg-ink-900/50 backdrop-blur-sm" onClick={onClose} />
      <aside className="relative flex h-full w-full max-w-2xl animate-slideIn flex-col border-l border-slate-200 bg-slate-50 shadow-2xl">
        <header className="flex items-start gap-3 border-b border-slate-200 bg-surface/90 px-6 py-4">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-violet-500 text-white"><Icon name="doc" className="h-5 w-5" /></div>
          <div className="min-w-0 flex-1">
            <h2 className="truncate text-base font-semibold text-slate-900">{data?.document.filename ?? filename ?? "Document"}</h2>
            {data && <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-xs text-slate-500">
              <span>{data.document.department}</span>{data.document.project && <span>- {data.document.project}</span>}
              {data.document.doc_type && <Badge>{data.document.doc_type}</Badge>}<span>{fmt(data.document.created_at)}</span></p>}
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-200/60"><Icon name="x" className="h-5 w-5" /></button>
        </header>

        <div className="flex-1 space-y-3 overflow-y-auto px-6 py-5">
          {!data && !err && <div className="flex items-center gap-2 text-sm text-slate-500"><Spinner /> Opening document...</div>}
          {err && <div className="rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm text-rose-700"><Icon name="lock" className="mb-1 h-5 w-5" /><p>{err}</p></div>}
          {data?.has_restricted && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-700">
              <Icon name="lock" className="mt-0.5 h-4 w-4 shrink-0" />Parts of this document are restricted for your role. They are blurred below and their content is never sent to your computer.
            </div>)}
          {data?.passages.map((p, i) => p.restricted ? (
            <div key={i} className="relative overflow-hidden rounded-xl border border-dashed border-rose-300 bg-rose-50/60 p-4">
              <div aria-hidden className="redacted space-y-2">
                <div className="h-3 w-full rounded bg-rose-300/60" /><div className="h-3 w-11/12 rounded bg-rose-300/60" /><div className="h-3 w-3/4 rounded bg-rose-300/60" />
              </div>
              <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm font-medium text-rose-700"><Icon name="lock" /> Restricted passage</div>
            </div>
          ) : (
            <div key={p.id ?? i} ref={p.cited ? cited : undefined}
              className={`rounded-xl border p-4 text-sm leading-relaxed transition ${p.cited ? "border-brand-400 bg-brand-50 shadow-lift ring-2 ring-brand-300" : "border-slate-200 bg-surface/80"}`}>
              <div className="mb-1.5 flex items-center gap-2">
                {p.cited && <span className="inline-flex items-center gap-1 rounded-full bg-brand-600 px-2 py-0.5 text-[11px] font-semibold text-white"><Icon name="spark" className="h-3 w-3" /> Cited in the answer</span>}
                <LevelBadge level={p.level} />
              </div>
              <p className="whitespace-pre-wrap text-slate-700">{p.text}</p>
            </div>))}
        </div>
      </aside>
    </div>
  );
}
