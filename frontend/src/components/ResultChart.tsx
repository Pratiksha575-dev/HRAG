import { useEffect, useRef, useState } from "react";
import type { ChartSpec } from "../api";

/* A chart of figures the server read out of the person's own files. Drawn as one self-contained SVG (title, legend and
 * all, with plain colour values) so that "Save picture" gives exactly what is on screen. Colours are assigned in a
 * fixed order, checked for colour-blind separation on both backgrounds; every chart also has a table view. The server
 * says which kind to start with; the reader can switch to any other kind that suits the same figures. */

const LIGHT = { series: ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"], ink: "#191919", quiet: "#666666", grid: "#e4e4e4", surface: "#ffffff" };
const DARK = { series: ["#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef", "#eb6263"], ink: "#efefef", quiet: "#a8a8a8", grid: "#3a4247", surface: "#1f2629" };
const W = 640;

function useDark() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  useEffect(() => {
    const seen = new MutationObserver(() => setDark(document.documentElement.classList.contains("dark")));
    seen.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    return () => seen.disconnect();
  }, []);
  return dark;
}

const show = (v: number | null) => (v === null ? "-" : v.toLocaleString("en-IN", { maximumFractionDigits: 3 }));
const clip = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1) + "…" : s);

function niceStep(span: number) {
  const raw = span / 4 || 1, mag = 10 ** Math.floor(Math.log10(raw));
  return ([1, 2, 2.5, 5, 10].find(m => m * mag >= raw) ?? 10) * mag;
}

type Kind = "bar" | "hbar" | "line" | "area" | "pie" | "donut";
const KINDS: Record<Kind, string> = { bar: "Column", hbar: "Horizontal bar", line: "Line", area: "Area", pie: "Pie", donut: "Doughnut" };

/* Which kinds these figures can honestly be drawn as. A pie or doughnut shows parts of one whole: one set of figures,
 * none negative, not too many slices, and not averages or percentages (unless the server drew a pie from them). A line
 * or area needs at least two points to join. */
function kindsFor(chart: ChartSpec, colours: number): Kind[] {
  const values = chart.series[0]?.values ?? [];
  const whole = chart.type === "pie" || (chart.unit !== "%" && !/^average/i.test(chart.title));
  const pie = whole && chart.series.length === 1 && chart.labels.length <= colours && chart.labels.length > 1
    && values.every(v => v !== null && v >= 0) && values.some(v => (v ?? 0) > 0);
  return (Object.keys(KINDS) as Kind[]).filter(k => k === chart.type
    || (k === "pie" || k === "donut" ? pie : k === "line" || k === "area" ? chart.labels.length > 1 : true));
}

export default function ResultChart({ chart }: { chart: ChartSpec }) {
  const c = useDark() ? DARK : LIGHT;
  const svg = useRef<SVGSVGElement>(null);
  const [table, setTable] = useState(false);
  const [tip, setTip] = useState<{ x: number; y: number; text: string } | null>(null);
  const kinds = kindsFor(chart, c.series.length);
  const [picked, setKind] = useState<Kind>(chart.type);
  const kind = kinds.includes(picked) ? picked : "bar";

  const pie = (kind === "pie" || kind === "donut") && chart.labels.length <= c.series.length;
  const sideways = kind === "hbar";
  const series = chart.series.slice(0, c.series.length);
  const labels = chart.labels;
  const total = pie ? series[0].values.reduce<number>((a, v) => a + (v ?? 0), 0) || 1 : 0;

  // legend: one row per few names, wrapping
  const names = pie ? labels.map((l, i) => `${l}: ${show(series[0].values[i])} (${Math.round(((series[0].values[i] ?? 0) / total) * 1000) / 10}%)`)
    : series.length > 1 ? series.map(s => s.name) : [];
  const legend: { text: string; colour: string; x: number; y: number }[] = [];
  let lx = 16, ly = 40;
  names.forEach((n, i) => {
    const width = 26 + clip(n, 48).length * 6.4;
    if (lx + width > W - 8 && lx > 16) { lx = 16; ly += 18; }
    legend.push({ text: clip(n, 48), colour: c.series[i], x: lx, y: ly });
    lx += width;
  });
  const top = (names.length ? ly + 22 : 44);

  // bar / line geometry
  const all = series.flatMap(s => s.values).filter((v): v is number => v !== null);
  const low = Math.min(0, ...all), high = Math.max(0, ...all);
  const step = niceStep(high - low);
  const min = Math.floor(low / step) * step, max = Math.max(step, Math.ceil(high / step) * step);
  const left = 58, right = W - 16, plotH = 220, bottom = top + plotH;
  const y = (v: number) => bottom - ((v - min) / (max - min)) * plotH;
  const band = (right - left) / Math.max(1, labels.length);
  const slant = labels.some(l => l.length * 6 > band);
  // horizontal bars: the names run down the left, so the picture grows with them
  const barH = series.length > 3 ? 10 : 16;
  const rowH = series.length * barH + 12;
  const nameW = Math.min(190, Math.max(...labels.map(l => l.length * 6.2), 30) + 14);
  const downTo = top + rowH * labels.length;
  const along = (v: number) => nameW + ((v - min) / (max - min)) * (right - 40 - nameW);
  const height = pie ? Math.max(top + 230, 280) : sideways ? downTo + 40 : bottom + (slant ? 38 + Math.min(24, Math.max(...labels.map(l => l.length))) * 2.9 : 46);
  const ticks: number[] = [];
  for (let v = min; v <= max + step / 2; v += step) ticks.push(Math.round(v * 1000) / 1000);
  const few = labels.length * series.length <= 14;
  const barW = Math.min(46, (band * 0.72) / series.length);
  const x = (i: number) => left + band * i + band / 2;

  const hover = (px: number, py: number, text: string) => ({ onMouseEnter: () => setTip({ x: px, y: py, text }), onMouseLeave: () => setTip(null) });

  const save = () => {
    if (!svg.current) return;
    const source = new XMLSerializer().serializeToString(svg.current);
    const img = new Image();
    img.onload = () => {
      const canvas = document.createElement("canvas");
      canvas.width = W * 2; canvas.height = height * 2;
      const g = canvas.getContext("2d"); if (!g) return;
      g.fillStyle = c.surface; g.fillRect(0, 0, canvas.width, canvas.height);
      g.drawImage(img, 0, 0, canvas.width, canvas.height);
      const a = document.createElement("a");
      a.href = canvas.toDataURL("image/png");
      a.download = chart.title.replace(/[^\w ()%-]+/g, "").slice(0, 60) + ".png";
      a.click();
    };
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(source);
  };

  return (
    <figure className="rounded-xl border border-slate-200 bg-surface p-3">
      <div className="mb-1 flex flex-wrap items-center justify-end gap-3 text-[11px] text-slate-500">
        {!table && kinds.length > 1 && (
          <label className="mr-auto flex items-center gap-1.5 whitespace-nowrap">
            Chart type
            <select className="rounded border border-slate-300 bg-surface px-1.5 py-0.5 text-[11px] text-slate-800" value={kind}
              onChange={e => { setKind(e.target.value as Kind); setTip(null); }}>
              {kinds.map(k => <option key={k} value={k}>{KINDS[k]}</option>)}
            </select>
          </label>)}
        <button className="underline hover:text-slate-800" onClick={() => { setTable(!table); setTip(null); }}>{table ? "Show chart" : "Show table"}</button>
        {!table && <button className="underline hover:text-slate-800" onClick={save}>Save picture</button>}
      </div>
      {table ? (
        <div className="max-h-80 overflow-auto text-xs">
          <div className="mb-1 font-semibold text-slate-800">{chart.title}</div>
          <table className="doc-table w-full border-collapse">
            <thead><tr className="border-b border-slate-300 text-left"><th className="py-1 pr-3">{chart.x}</th>{series.map(s => <th key={s.name} className="py-1 pr-3 text-right">{s.name}</th>)}</tr></thead>
            <tbody>{labels.map((l, i) => <tr key={l} className="border-b border-slate-200"><td className="py-1 pr-3">{l}</td>{series.map(s => <td key={s.name} className="py-1 pr-3 text-right tabular-nums">{show(s.values[i])}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : (
        <div className="relative">
          <svg ref={svg} xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${W} ${height}`} width="100%" role="img" aria-label={chart.title} fontFamily="Segoe UI, Arial, sans-serif">
            <text x={16} y={20} fontSize="14" fontWeight="600" fill={c.ink}>{clip(chart.title, 80)}</text>
            {legend.map(l => <g key={l.text}><rect x={l.x} y={l.y - 9} width="10" height="10" rx="2" fill={l.colour} /><text x={l.x + 15} y={l.y} fontSize="12" fill={c.quiet}>{l.text}</text></g>)}
            {pie ? (() => {
              const cx = W / 2, cy = top + 110, r = 104;
              let from = -Math.PI / 2;
              return series[0].values.map((v, i) => {
                const part = (v ?? 0) / total, to = from + part * 2 * Math.PI;
                const p = (a: number, d = r) => `${cx + d * Math.cos(a)} ${cy + d * Math.sin(a)}`;
                const path = part >= 0.999 ? `M ${cx - r} ${cy} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0`
                  : `M ${cx} ${cy} L ${p(from)} A ${r} ${r} 0 ${part > 0.5 ? 1 : 0} 1 ${p(to)} Z`;
                const mid = (from + to) / 2;
                from = to;
                return <path key={labels[i]} d={path} fill={c.series[i]} stroke={c.surface} strokeWidth="2" {...hover(cx + (r * 0.75) * Math.cos(mid), cy + (r * 0.75) * Math.sin(mid), `${labels[i]}: ${show(v)} (${Math.round(part * 1000) / 10}%)`)} />;
              }).concat(kind === "donut" ? [<circle key="hole" cx={cx} cy={cy} r={r * 0.55} fill={c.surface} />] : []);
            })() : sideways ? (<>
              {ticks.map(t => <g key={t}><line x1={along(t)} x2={along(t)} y1={top} y2={downTo} stroke={t === 0 ? c.quiet : c.grid} strokeWidth="1" /><text x={along(t)} y={downTo + 16} fontSize="11" textAnchor="middle" fill={c.quiet}>{show(t)}</text></g>)}
              {labels.map((l, i) => <text key={l} x={nameW - 8} y={top + rowH * i + rowH / 2 + 4} fontSize="11" fill={c.quiet} textAnchor="end">{clip(l, 28)}</text>)}
              <text x={(nameW + right - 40) / 2} y={height - 6} fontSize="11" fill={c.quiet} textAnchor="middle">{chart.unit ? `${chart.unit}, by ${chart.x}` : `by ${chart.x}`}</text>
              {series.map((s, k) => s.values.map((v, i) => {
                if (v === null) return null;
                const by = top + rowH * i + 6 + barH * k + 1, h = barH - 2;
                const x0 = along(0), x1 = along(v), w = Math.max(1, Math.abs(x1 - x0)), r = Math.min(4, h / 2, w);
                const d = v >= 0 ? `M ${x0} ${by} h ${w - r} q ${r} 0 ${r} ${r} v ${h - 2 * r} q 0 ${r} ${-r} ${r} h ${-(w - r)} Z`
                  : `M ${x0} ${by} h ${-(w - r)} q ${-r} 0 ${-r} ${r} v ${h - 2 * r} q 0 ${r} ${r} ${r} h ${w - r} Z`;
                return <g key={`${s.name}-${i}`}>
                  <path d={d} fill={c.series[k]} {...hover(Math.max(x0, x1), by, `${series.length > 1 ? s.name + ", " : ""}${labels[i]}: ${show(v)}`)} />
                  {few && <text x={v >= 0 ? x1 + 4 : x1 - 4} y={by + h / 2 + 4} fontSize="11" textAnchor={v >= 0 ? "start" : "end"} fill={c.ink}>{show(v)}</text>}
                </g>;
              }))}
            </>) : (<>
              {ticks.map(t => <g key={t}><line x1={left} x2={right} y1={y(t)} y2={y(t)} stroke={t === 0 ? c.quiet : c.grid} strokeWidth="1" /><text x={left - 6} y={y(t) + 4} fontSize="11" textAnchor="end" fill={c.quiet}>{show(t)}</text></g>)}
              {chart.unit && <text x={14} y={top + plotH / 2} fontSize="11" fill={c.quiet} textAnchor="middle" transform={`rotate(-90 14 ${top + plotH / 2})`}>{chart.unit}</text>}
              {labels.map((l, i) => <text key={l} x={x(i)} y={bottom + 16} fontSize="11" fill={c.quiet} textAnchor={slant ? "end" : "middle"} transform={slant ? `rotate(-28 ${x(i)} ${bottom + 16})` : undefined}>{clip(l, 24)}</text>)}
              <text x={(left + right) / 2} y={height - 8} fontSize="11" fill={c.quiet} textAnchor="middle">{chart.x}</text>
              {kind === "line" || kind === "area" ? series.map((s, k) => {
                const points = s.values.map((v, i) => (v === null ? null : [x(i), y(v), v] as const)).filter(Boolean) as (readonly [number, number, number])[];
                return <g key={s.name}>
                  {kind === "area" && points.length > 1 && <polygon fill={c.series[k]} fillOpacity="0.18" points={[`${points[0][0]},${y(0)}`, ...points.map(p => `${p[0]},${p[1]}`), `${points[points.length - 1][0]},${y(0)}`].join(" ")} />}
                  <polyline fill="none" stroke={c.series[k]} strokeWidth="2" strokeLinejoin="round" points={points.map(p => `${p[0]},${p[1]}`).join(" ")} />
                  {points.map(p => <g key={p[0]}>
                    <circle cx={p[0]} cy={p[1]} r="4" fill={c.series[k]} stroke={c.surface} strokeWidth="2" />
                    <circle cx={p[0]} cy={p[1]} r="11" fill="transparent" {...hover(p[0], p[1], `${s.name}, ${labels[s.values.indexOf(p[2])]}: ${show(p[2])}`)} />
                    {few && series.length === 1 && <text x={p[0]} y={p[1] - 9} fontSize="11" textAnchor="middle" fill={c.ink}>{show(p[2])}</text>}
                  </g>)}
                </g>;
              }) : series.map((s, k) => s.values.map((v, i) => {
                if (v === null) return null;
                const bx = x(i) - (barW * series.length) / 2 + barW * k + 1, w = Math.max(2, barW - 2);
                const y0 = y(0), y1 = y(v), h = Math.max(1, Math.abs(y0 - y1)), r = Math.min(4, w / 2, h);
                const d = v >= 0 ? `M ${bx} ${y0} v ${-(h - r)} q 0 ${-r} ${r} ${-r} h ${w - 2 * r} q ${r} 0 ${r} ${r} v ${h - r} Z`
                  : `M ${bx} ${y0} v ${h - r} q 0 ${r} ${r} ${r} h ${w - 2 * r} q ${r} 0 ${r} ${-r} v ${-(h - r)} Z`;
                return <g key={`${s.name}-${i}`}>
                  <path d={d} fill={c.series[k]} {...hover(bx + w / 2, Math.min(y0, y1), `${series.length > 1 ? s.name + ", " : ""}${labels[i]}: ${show(v)}`)} />
                  {few && <text x={bx + w / 2} y={v >= 0 ? y1 - 4 : y1 + 12} fontSize="11" textAnchor="middle" fill={c.ink}>{show(v)}</text>}
                </g>;
              }))}
            </>)}
          </svg>
          {tip && <div role="tooltip" className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full whitespace-nowrap rounded border border-slate-200 bg-surface px-2 py-1 text-xs text-slate-800 shadow"
            style={{ left: `${Math.min(85, Math.max(15, (tip.x / W) * 100))}%`, top: `${(tip.y / height) * 100}%` }}>{tip.text}</div>}
        </div>)}
      <figcaption className="mt-1 text-[11px] text-slate-500">From {chart.filename}{chart.source > 0 ? ` [${chart.source}]` : ""}</figcaption>
    </figure>
  );
}
