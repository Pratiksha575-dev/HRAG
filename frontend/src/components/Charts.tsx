import { useState } from "react";

/* Small single-series charts in plain HTML: one hue (the theme's accent), thin marks with rounded data ends, values in
 * normal text colour, a tooltip on hover or focus, and a table view. */

export function Columns({ data, unit }: { data: { label: string; value: number }[]; unit: string }) {
  const [at, setAt] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const max = Math.max(1, ...data.map(d => d.value));
  const total = data.reduce((a, d) => a + d.value, 0);
  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between gap-2 text-xs text-slate-500">
        <span><b className="text-base text-slate-900">{total}</b> {unit}</span>
        <button className="underline hover:text-slate-800" onClick={() => setTable(!table)}>{table ? "Show chart" : "Show table"}</button>
      </div>
      {table ? (
        <div className="max-h-40 overflow-y-auto text-xs">{data.map(d => <div key={d.label} className="flex justify-between border-b border-slate-200 py-1"><span>{d.label}</span><span className="tabular-nums">{d.value}</span></div>)}</div>
      ) : (
        <>
          <div className="relative flex h-20 items-end gap-[2px] border-b border-slate-300 tall:h-32" onMouseLeave={() => setAt(null)}>
            <span className="pointer-events-none absolute left-0 top-0 text-[10px] tabular-nums text-slate-400">{max}</span>
            {data.map((d, i) => (
              <button key={d.label} onMouseEnter={() => setAt(i)} onFocus={() => setAt(i)} onBlur={() => setAt(null)} aria-label={`${d.label}: ${d.value}`}
                className="flex h-full min-w-0 flex-1 items-end justify-center">
                <span className={`w-full max-w-[22px] rounded-t ${at === i ? "bg-brand-400" : "bg-brand-500"}`} style={{ height: d.value ? `${Math.max(3, (d.value / max) * 88)}%` : 0 }} />
              </button>))}
            {at !== null && <div role="tooltip" className="pointer-events-none absolute -top-2 z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded border border-slate-200 bg-surface px-2 py-1 text-xs text-slate-800 shadow"
              style={{ left: `${Math.min(90, Math.max(10, ((at + 0.5) / data.length) * 100))}%` }}><b>{data[at].value}</b> on {data[at].label}</div>}
          </div>
          <div className="mt-1 flex justify-between text-[10px] text-slate-500"><span>{data[0]?.label}</span><span>{data[data.length - 1]?.label}</span></div>
        </>)}
    </div>
  );
}

export function Bars({ rows }: { rows: { label: string; value: number }[] }) {
  const max = Math.max(1, ...rows.map(r => r.value));
  const total = rows.reduce((a, r) => a + r.value, 0) || 1;
  return (
    <div className="space-y-2">{rows.map(r => (
      <div key={r.label} className="grid grid-cols-[8.5rem_minmax(0,1fr)_2.5rem] items-center gap-2 text-xs" title={`${r.label}: ${r.value} (${Math.round((r.value / total) * 100)}%)`}>
        <span className="truncate text-slate-600">{r.label}</span>
        <span className="h-2.5"><span className="block h-full rounded-r bg-brand-500" style={{ width: `${Math.max(2, (r.value / max) * 100)}%` }} /></span>
        <span className="text-right tabular-nums text-slate-800">{r.value}</span>
      </div>))}
    </div>
  );
}
