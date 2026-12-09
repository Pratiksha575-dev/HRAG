import React from "react";
import type { Passage } from "../api";
import { Icon, LevelBadge } from "./ui";

/* A document as it reads, not as it was cut. The server sends passages of plain text (that is what is searched and what
 * access is decided on); this turns that text back into what it was: headings, paragraphs, lists, real tables, slides with
 * their notes and flow diagrams, sheets, and charts as bars. It only reads the text it is given and builds React elements,
 * so nothing here can show more than the server sent, and nothing is treated as HTML. The pieces the passages repeat so
 * that each makes sense alone (a heading, a table's column names) are shown once where passages follow each other. */

type Series = { name: string; points: { label: string; raw: string; value: number | null }[] };
export type Block =
  | { t: "slide"; n: number; title: string } | { t: "sheet"; name: string }
  | { t: "heading"; text: string } | { t: "caption"; text: string } | { t: "para"; text: string }
  | { t: "list"; items: string[] } | { t: "table"; rows: string[][] } | { t: "plain"; lines: string[] }
  | { t: "notes"; text: string } | { t: "flow"; slide: string; steps: string[][] } | { t: "shape"; text: string }
  | { t: "chart"; notes: string[]; series: Series[] };

const QUOTES = "[\\u201c\\u201d\"]";
const SERIES = new RegExp(`series\\s+${QUOTES}([^\\u201c\\u201d"]+)${QUOTES}:\\s*(.+?)\\.?\\s*$`);
const NUMBER = /^-?[\d.,]+\s*%?$/;
const SPECIAL = /^(Slide \d+:|Sheet: |Speaker notes: |Connections between the shapes|Chart\b|\s*[-•*] )/;

function tableOf(lines: string[]): string[][] | null {
  const rows = lines.map(l => l.split(" | ").map(c => c.trim()));
  const cols = rows[0].length;
  const fits = rows.filter(r => r.length >= 2 && r.length <= cols).length;
  const named = rows[0].every(c => /[A-Za-z]/.test(c));                            // a header names every column
  return cols >= 2 && rows.length >= 2 && named && fits / rows.length >= 0.7 ? rows.map(r => [...r, ...Array(cols - r.length).fill("")]) : null;
}

function chartOf(lines: string[]): Block {
  const notes: string[] = [], series: Series[] = [];
  for (const l of lines) {
    const m = SERIES.exec(l);
    if (!m) { notes.push(l); continue; }
    series.push({ name: m[1], points: m[2].split(/;\s+/).map(p => {
      const eq = p.lastIndexOf(" = ");
      const label = eq < 0 ? p : p.slice(0, eq).trim(), raw = eq < 0 ? "" : p.slice(eq + 3).trim();
      const n = parseFloat(raw.replace(/,/g, ""));
      return { label, raw, value: Number.isFinite(n) ? n : null };
    }) });
    const head = l.slice(0, m.index).replace(/[,\s]+$/, "");
    if (/^Chart\s+[“"]/.test(head)) notes.push(head);                       // the chart's title, when it is named here
  }
  return { t: "chart", notes, series };
}

/** A -> B; B -> C; C -> D is one path, A -> B -> C -> D. */
function chained(steps: string[][]): string[][] {
  const out: string[][] = [];
  for (const s of steps) {
    const last = out[out.length - 1];
    if (last && last[last.length - 1] === s[0]) last.push(...s.slice(1)); else out.push([...s]);
  }
  return out;
}

export function parseBlocks(text: string): Block[] {
  const lines = text.replace(/\r/g, "").split("\n").map(l => l.trimEnd());
  const out: Block[] = [];
  let inSlide = false, i = 0;
  const next = (from: number) => { while (from < lines.length && !lines[from].trim()) from++; return from < lines.length ? lines[from] : null; };
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    let m: RegExpExecArray | null;
    if ((m = /^Slide (\d+): ?(.*)$/.exec(line))) { out.push({ t: "slide", n: +m[1], title: m[2] }); inSlide = true; i++; continue; }
    if ((m = /^Sheet: (.+)$/.exec(line))) { out.push({ t: "sheet", name: m[1] }); inSlide = false; i++; continue; }
    if ((m = /^Speaker notes: (.*)$/.exec(line))) { out.push({ t: "notes", text: m[1] }); i++; continue; }
    if ((m = /^Connections between the shapes on slide (\d+): (.*)$/.exec(line))) {
      const steps = m[2].replace(/\.\s*$/, "").split(/;\s+/).map(s => s.split(" -> ").map(x => x.trim())).filter(s => s.length > 1);
      const nodes = new Set(steps.flat());
      while (out.length && out[out.length - 1].t === "shape" && nodes.has((out[out.length - 1] as { text: string }).text)) out.pop();   // the boxes are drawn by the arrows
      out.push({ t: "flow", slide: m[1], steps: chained(steps) });
      i++; continue;
    }
    if (/^Chart\b/.test(line)) {
      const chart: string[] = [];
      while (i < lines.length && /^Chart\b/.test(lines[i])) chart.push(lines[i++]);
      out.push(chartOf(chart)); continue;
    }
    if (line.includes(" | ")) {
      const rows: string[] = [];
      while (i < lines.length && lines[i].trim() && lines[i].includes(" | ") && !/^Chart\b/.test(lines[i])) rows.push(lines[i++]);
      const table = rows.length >= 2 ? tableOf(rows) : null;
      out.push(table ? { t: "table", rows: table } : { t: "plain", lines: rows }); continue;
    }
    if (/^\s*[-•*] /.test(line)) {
      const items: string[] = [];
      while (i < lines.length && lines[i].trim() && !/^(Slide \d+:|Sheet: |Speaker notes: |Chart\b)/.test(lines[i]) && !lines[i].includes(" | ")) {
        const b = /^\s*[-•*]\s+(.*)$/.exec(lines[i]);
        if (b) items.push(b[1]); else if (items.length) items[items.length - 1] += " " + lines[i].trim(); else break;
        i++;
      }
      if (items.length) { out.push({ t: "list", items }); continue; }
    }
    const para: string[] = [];
    while (i < lines.length && lines[i].trim() && (!para.length || !SPECIAL.test(lines[i])) && !lines[i].includes(" | ")) para.push(lines[i++].trim());
    if (!para.length) { para.push(lines[i++].trim()); }
    const one = para.length === 1 ? para[0] : "";
    if (!para.some(l => /[A-Za-z]{3}/.test(l))) {                                   // only numbers: axis ticks of a graph
      const last = out[out.length - 1];
      if (last && last.t === "plain") last.lines.push(...para); else out.push({ t: "plain", lines: para });
      continue;
    }
    if (one && /^(Figure|Table|Chart|Fig\.)\s*\d+\s*[:.]/i.test(one)) out.push({ t: "caption", text: one });
    else if (one && inSlide && one.length <= 60 && !/[.:;,!?]$/.test(one)) out.push({ t: "shape", text: one });
    else if (one && !inSlide && one.length <= 80 && !/[.:;,!?]$/.test(one) && (/^\d+(\.\d+)*[.)]?\s+\S/.test(one) || next(i) !== null)) out.push({ t: "heading", text: one });
    else out.push({ t: "para", text: para.join(" ") });
  }
  return out;
}

/* ---------------------------------------------------------------- joining passages */

interface Item { block: Block; key: string }
interface Group { key: string; cited: boolean; level?: string; items: Item[]; restricted?: boolean }

/** The passages in order, each as the blocks it holds, without what a passage repeats from the one before it. */
export function groups(passages: Passage[]): Group[] {
  const out: Group[] = [];
  let lastHead = "", lastTable: Block | null = null;
  passages.forEach((p, pi) => {
    if (p.restricted) { out.push({ key: `r${pi}`, cited: false, items: [], restricted: true }); lastHead = ""; lastTable = null; return; }
    const items: Item[] = [];
    parseBlocks(p.text ?? "").forEach((b, bi) => {
      const head = b.t === "slide" ? `s${b.n}` : b.t === "sheet" ? `x${b.name}` : b.t === "heading" ? `h${b.text}` : b.t === "caption" ? `c${b.text}` : "";
      if (head && bi === 0 && head === lastHead) return;                            // repeated at the start of a continuation
      if (head) lastHead = head;
      if (b.t === "table" && bi === 0 && lastTable && lastTable.t === "table" && lastTable.rows[0].join("|") === b.rows[0].join("|")) {
        lastTable.rows.push(...b.rows.slice(1));                                    // the same table carried on: one table
        return;
      }
      if (b.t === "table") lastTable = b; else if (b.t !== "caption") lastTable = null;
      items.push({ block: b, key: `${pi}-${bi}` });
    });
    if (items.length) out.push({ key: `p${p.id ?? pi}`, cited: !!p.cited, level: p.level, items });
  });
  return out;
}

/* ---------------------------------------------------------------- drawing */

const Table = ({ rows }: { rows: string[][] }) => (
  <div className="my-3 overflow-x-auto rounded border border-slate-200">
    <table className="doc-table w-full min-w-max text-left text-[13px]">
      <thead className="bg-slate-100 text-slate-700"><tr>{rows[0].map((c, i) => <th key={i} className="whitespace-nowrap px-3 py-1.5 font-semibold">{c}</th>)}</tr></thead>
      <tbody>{rows.slice(1).map((r, ri) => <tr key={ri} className="border-t border-slate-100 odd:bg-surface even:bg-slate-50/60">
        {r.map((c, ci) => <td key={ci} className={`px-3 py-1.5 text-slate-700 ${NUMBER.test(c) ? "text-right tabular-nums" : ""}`}>{c}</td>)}</tr>)}</tbody>
    </table>
  </div>
);

const Chart = ({ notes, series }: { notes: string[]; series: Series[] }) => (
  <figure className="my-3 rounded border border-slate-200 bg-slate-50/60 p-3">
    <figcaption className="mb-2 flex items-start gap-2 text-xs text-slate-500">
      <Icon name="target" className="mt-0.5 h-3.5 w-3.5 shrink-0 text-brand-700" /><span>{notes.length ? notes.join(" ") : "Chart"}</span></figcaption>
    {series.map((s, si) => {
      const top = Math.max(0, ...s.points.map(p => p.value ?? 0));
      return (
        <div key={si} className="mt-2">
          <p className="mb-1 text-xs font-semibold text-slate-700">{s.name}</p>
          <ul className="space-y-1">
            {s.points.map((p, pi) => (
              <li key={pi} className="grid grid-cols-[minmax(6rem,12rem)_1fr_auto] items-center gap-2 text-[13px] text-slate-700">
                <span className="truncate" title={p.label}>{p.label}</span>
                <span className="h-3 rounded-sm bg-slate-200/70">{p.value !== null && top > 0 && <span className="block h-3 rounded-sm bg-brand-600" style={{ width: `${Math.max(2, (Math.max(p.value, 0) / top) * 100)}%` }} />}</span>
                <span className="tabular-nums text-slate-900">{p.raw}</span>
              </li>))}
          </ul>
        </div>);
    })}
  </figure>
);

function Piece({ b }: { b: Block }) {
  switch (b.t) {
    case "slide": return <div className="mb-2 mt-6 flex items-baseline gap-2 border-t-2 border-slate-300 pt-2 first:mt-0 first:border-0 first:pt-0">
      <span className="shrink-0 rounded bg-slate-200 px-1.5 py-0.5 font-mono text-[11px] font-semibold text-slate-700">Slide {b.n}</span>
      <h3 className="font-display text-base text-slate-900">{b.title}</h3></div>;
    case "sheet": return <div className="mb-2 mt-5 first:mt-0"><span className="inline-flex items-center gap-1.5 rounded-t border border-b-0 border-slate-300 bg-slate-100 px-3 py-1 text-xs font-semibold text-slate-700"><Icon name="doc" className="h-3 w-3" />{b.name}</span><div className="h-px bg-slate-300" /></div>;
    case "heading": return <h3 className="mb-1 mt-4 font-display text-[15px] text-slate-900 first:mt-0">{b.text}</h3>;
    case "caption": return <p className="my-2 text-xs italic text-slate-500">{b.text}</p>;
    case "para": return <p className="my-2 text-sm leading-relaxed text-slate-700">{b.text}</p>;
    case "list": return <ul className="my-2 list-disc space-y-1 pl-5 text-sm leading-relaxed text-slate-700 marker:text-mark">{b.items.map((x, i) => <li key={i}>{x}</li>)}</ul>;
    case "table": return <Table rows={b.rows} />;
    case "chart": return <Chart notes={b.notes} series={b.series} />;
    case "notes": return <p className="my-2 rounded border-l-2 border-mark bg-slate-50 px-3 py-1.5 text-xs text-slate-600"><b className="font-semibold text-slate-700">Speaker notes </b>{b.text}</p>;
    case "flow": return <div className="my-3 flex flex-wrap items-center gap-1.5 text-xs" aria-label={`How the shapes on slide ${b.slide} connect`}>
      {b.steps.map((s, i) => <span key={i} className="inline-flex flex-wrap items-center gap-1.5">{s.map((x, k) => <React.Fragment key={k}>{k > 0 && <span aria-hidden className="text-slate-400">&rarr;</span>}<span className="rounded border border-slate-300 bg-surface px-2 py-0.5 text-slate-700">{x}</span></React.Fragment>)}</span>)}</div>;
    case "shape": return <span className="mb-1.5 mr-1.5 inline-block rounded border border-slate-300 bg-surface px-2.5 py-1 text-[13px] text-slate-700">{b.text}</span>;
    default: return <div className="my-2 space-y-0.5 border-l-2 border-slate-200 pl-3 text-xs text-slate-500">{b.lines.map((l, i) => <p key={i}>{l}</p>)}</div>;
  }
}

/** The whole document as one page. A cited passage is marked at its left edge; a withheld one is a blurred block. */
export default function DocumentText({ passages, cited }: { passages: Passage[]; cited: React.RefObject<HTMLDivElement> }) {
  const parts = groups(passages);
  let level: string | undefined;
  return (
    <article className="rounded-lg border border-slate-200 bg-surface px-6 py-5 shadow-sm">
      {parts.map(g => {
        if (g.restricted) return (
          <div key={g.key} className="relative my-3 overflow-hidden rounded border border-dashed border-rose-300 bg-rose-50/60 p-4">
            <div aria-hidden className="redacted space-y-2"><div className="h-3 w-full rounded bg-rose-300/60" /><div className="h-3 w-11/12 rounded bg-rose-300/60" /><div className="h-3 w-3/4 rounded bg-rose-300/60" /></div>
            <div className="absolute inset-0 flex items-center justify-center gap-2 text-sm font-medium text-rose-700"><Icon name="lock" /> Restricted passage</div>
          </div>);
        const shows = g.level !== level; level = g.level;
        return (
          <section key={g.key} ref={g.cited ? cited : undefined} className={g.cited ? "-mx-3 my-2 rounded border-l-4 border-brand-600 bg-brand-50 px-3 py-1" : ""}>
            {(g.cited || shows) && <div className="flex items-center justify-end gap-2 pt-1">
              {g.cited && <span className="inline-flex items-center gap-1 rounded bg-brand-600 px-2 py-0.5 text-[11px] font-semibold text-onbrand"><Icon name="check" className="h-3 w-3" /> Cited in the answer</span>}
              {shows && <LevelBadge level={g.level} />}</div>}
            {g.items.map(it => <Piece key={it.key} b={it.block} />)}
          </section>);
      })}
    </article>
  );
}
