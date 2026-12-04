import { useCallback, useEffect, useRef, useState } from "react";
import Sheet from "./Sheet";
import { Empty, Icon, Input } from "./ui";

export interface Branch { id: string; code: string; name: string; note: string; colour: string }

/** The top branches as one row of equal tiles. However many there are, the row stays one tile high: it moves with the
 *  arrows, the arrow keys or a swipe, and when they do not all fit a searchable list of them can be opened. */
export default function BranchStrip({ label, allTitle, items, value, onChange }: {
  label: string; allTitle: string; items: Branch[]; value: string | undefined; onChange: (id: string) => void;
}) {
  const row = useRef<HTMLDivElement>(null);
  const [edge, setEdge] = useState({ over: false, start: true, end: true });
  const [listing, setListing] = useState(false);
  const [find, setFind] = useState("");

  const measure = useCallback(() => {
    const el = row.current;
    if (!el) return;
    const next = { over: el.scrollWidth > el.clientWidth + 1, start: el.scrollLeft <= 1, end: el.scrollLeft + el.clientWidth >= el.scrollWidth - 1 };
    setEdge(was => was.over === next.over && was.start === next.start && was.end === next.end ? was : next);
  }, []);

  useEffect(() => {
    if (!row.current) return;
    const watch = new ResizeObserver(measure);
    watch.observe(row.current);
    measure();
    return () => watch.disconnect();
  }, [measure, items.length]);

  // the chosen tile is always in sight; only the row moves, never the page
  useEffect(() => {
    const el = row.current, tile = el?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (!el || !tile) return;
    if (tile.offsetLeft < el.scrollLeft) el.scrollTo({ left: tile.offsetLeft });
    else if (tile.offsetLeft + tile.offsetWidth > el.scrollLeft + el.clientWidth) el.scrollTo({ left: tile.offsetLeft + tile.offsetWidth - el.clientWidth });
    measure();
  }, [value, items.length, edge.over, measure]);

  const page = (way: 1 | -1) => row.current?.scrollBy({ left: way * row.current.clientWidth * 0.8, behavior: "smooth" });

  const keys = (e: React.KeyboardEvent) => {
    const i = items.findIndex(b => b.id === value);
    const to = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : null;
    if (to === null || !items[to]) return;
    e.preventDefault();
    onChange(items[to].id);
    row.current?.querySelectorAll<HTMLElement>('[role="tab"]')[to]?.focus({ preventScroll: true });
  };

  const arrow = (way: 1 | -1) => (
    <button onClick={() => page(way)} disabled={way < 0 ? edge.start : edge.end} aria-label={way < 0 ? "Scroll back" : "Scroll forward"}
      className="hidden w-8 shrink-0 items-center justify-center rounded border border-slate-200 bg-surface text-slate-600 hover:border-brand-400 hover:bg-brand-50 disabled:cursor-default disabled:opacity-35 sm:flex">
      <Icon name="chevron" className={`h-4 w-4 ${way < 0 ? "rotate-180" : ""}`} />
    </button>);

  const needle = find.trim().toLowerCase();
  const found = items.filter(b => !needle || b.name.toLowerCase().includes(needle) || b.code.toLowerCase().includes(needle));
  const close = () => { setListing(false); setFind(""); };

  return (
    <div className="flex items-stretch gap-2">
      {edge.over && arrow(-1)}
      <div ref={row} role="tablist" aria-label={label} onScroll={measure} onKeyDown={keys}
        className="no-scrollbar relative flex min-w-0 flex-1 snap-x snap-proximity gap-2 overflow-x-auto">
        {items.map(b => {
          const on = b.id === value;
          return (
            <button key={b.id} role="tab" aria-selected={on} tabIndex={on ? 0 : -1} onClick={() => onChange(b.id)} title={b.name}
              className={`flex min-h-[5.5rem] max-w-[11rem] flex-[1_0_7.5rem] snap-start flex-col justify-between rounded-xl border-b-4 p-2.5 text-left text-white transition-opacity ${on ? "border-mark" : "border-transparent opacity-70 hover:opacity-100"}`} style={{ backgroundColor: b.colour }}>
              <span className="font-brandmark text-base leading-tight">{b.code}</span>
              <span className="line-clamp-2 text-[11px] leading-snug text-white/90">{b.name}</span>
              <span className="truncate text-[10px] text-white/70">{b.note}</span>
            </button>);
        })}
      </div>
      {edge.over && arrow(1)}
      {edge.over && (
        <button onClick={() => setListing(true)} title={allTitle} aria-haspopup="dialog"
          className="flex w-14 shrink-0 flex-col items-center justify-center rounded border border-slate-200 bg-surface text-xs text-slate-700 hover:border-brand-400 hover:bg-brand-50">
          <span>All</span><span className="text-base leading-tight text-slate-900">{items.length}</span>
        </button>)}

      {listing && (
        <Sheet label={allTitle} onClose={close} header={<h2 className="font-display text-xl">{allTitle}</h2>}>
          <Input placeholder="Search by name or code" aria-label={`Search ${allTitle.toLowerCase()}`} value={find} onChange={e => setFind(e.target.value)} />
          {!found.length && <Empty icon="search" text={`Nothing matches "${find}".`} />}
          <ul className="space-y-1.5">{found.map(b => (
            <li key={b.id}>
              <button onClick={() => { onChange(b.id); close(); }} aria-current={b.id === value}
                className={`flex w-full items-center gap-3 rounded border bg-surface p-2.5 text-left hover:border-brand-400 hover:bg-brand-50 ${b.id === value ? "border-mark" : "border-slate-200"}`}>
                <span className="flex h-9 w-12 shrink-0 items-center justify-center rounded font-brandmark text-xs text-white" style={{ backgroundColor: b.colour }}>{b.code}</span>
                <span className="min-w-0"><span className="block truncate text-sm text-slate-800">{b.name}</span><span className="block text-[11px] text-slate-500">{b.note}</span></span>
              </button>
            </li>))}</ul>
        </Sheet>)}
    </div>
  );
}
