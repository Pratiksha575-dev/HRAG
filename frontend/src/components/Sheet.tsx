import { useEffect } from "react";
import { createPortal } from "react-dom";
import { Icon } from "./ui";

/** A panel that slides in from the right, over the page. Closes with the cross, the shade or Escape. */
export default function Sheet({ label, colour, header, onClose, children }: { label: string; colour?: string; header: React.ReactNode; onClose: () => void; children: React.ReactNode }) {
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  return createPortal(                       // at the page root, so the spacing of the screen that opened it cannot shift it
    <div className="fixed inset-0 z-30 flex justify-end" role="dialog" aria-modal="true" aria-label={label}>
      <button aria-label="Close" tabIndex={-1} className="flex-1 bg-black/40" onClick={onClose} />
      <aside className="flex w-[30rem] max-w-[94vw] animate-slideIn flex-col border-l border-slate-300 bg-slate-50 shadow-xl">
        <div className="relative px-5 py-4 text-white" style={{ background: colour ?? "rgb(var(--ink-900))" }}>
          <button autoFocus onClick={onClose} aria-label="Close panel" className="absolute right-3 top-3 rounded p-1.5 text-white/80 hover:bg-white/15 hover:text-white"><Icon name="x" /></button>
          <div className="pr-9">{header}</div>
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-5">{children}</div>
      </aside>
    </div>, document.body);
}
