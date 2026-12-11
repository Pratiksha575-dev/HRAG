import { useEffect, useRef, useState } from "react";
import * as api from "../api";
import type { Intent } from "../nav";
import { addSource, keyOf, type Source } from "./analyse/shared";
import ResultChart from "../components/ResultChart";
import { Button, Card, ErrorBox, Field, Select, Tabs, errMsg } from "../components/ui";
import CleanPanel from "./analyse/CleanPanel";
import ComparePanel from "./analyse/ComparePanel";
import Report from "./analyse/Report";
import SearchPanel from "./analyse/SearchPanel";

/* A file from this PC, analysed by the server and not stored. The file stays in this screen's memory and is sent again
 * when a choice changes. Every figure is computed by code on the server. */

const TYPES = ["Integer", "Decimal", "Date", "DateTime", "Text"];
const ROLES = ["Measure", "Category", "Date", "ID", "Text", "Ignore"];

export interface Column {
  name: string; type: string; role: string; missing: number; distinct: number; example: string;
  placeholders: number; untidy: number; errors: number; common: string; common_share: number; quality: number;
  stats: { sum: number; mean: number; median: number; min: number; max: number; std: number; q1: number; q3: number; outliers: number } | null;
}
export interface Analysis {
  filename: string; sheets: string[]; sheet: string; rows: number; truncated: boolean; columns: Column[]; preview: string[][];
  insights: string[]; stands_out: string | null; charts: api.ChartSpec[]; measures: string[]; categories: string[];
  correlation: { names: string[]; values: (number | null)[][] } | null;
  quality: { completeness: number; validity: number; uniqueness: number; consistency: number; overall: number };
}
interface Choices { sheet: string; columns: Record<string, { type?: string; role?: string }>; measure: string; group: string }
const NONE: Choices = { sheet: "", columns: {}, measure: "", group: "" };

const show = (v: number) => v.toLocaleString("en-IN", { maximumFractionDigits: 2 });
const cell = "border-b border-slate-200 px-2 py-1 text-left";

export default function Analyse({ intent }: { intent?: Intent | null }) {
  const [file, setFile] = useState<Source | null>(null);
  const [choices, setChoices] = useState<Choices>(NONE);
  const [data, setData] = useState<Analysis | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<"overview" | "clean" | "compare" | "search">("overview");
  const [report, setReport] = useState(false);
  const latest = useRef(0);

  const run = async (f: Source, next: Choices) => {
    const mine = ++latest.current;
    setChoices(next); setBusy(true); setErr(null);
    const form = new FormData();
    addSource(form, f);
    if (next.sheet) form.append("sheet", next.sheet);
    if (next.measure) form.append("measure", next.measure);
    if (next.group) form.append("group", next.group);
    form.append("columns", JSON.stringify(next.columns));
    try {
      const found = await api.upload<Analysis>("/analytics/analyse", form);
      if (mine === latest.current) setData(found);
    } catch (e) {
      if (mine === latest.current) { setErr(errMsg(e)); setData(null); }
    } finally {
      if (mine === latest.current) setBusy(false);
    }
  };
  const pick = (f: Source | undefined) => { if (f) { setFile(f); setData(null); run(f, NONE); } };
  // arrived from a stored file's "Analyse" button
  useEffect(() => { if (intent?.analyse) pick({ id: intent.analyse.id, name: intent.analyse.filename }); }, [intent?.n]);
  const change = (patch: Partial<Choices>) => file && run(file, { ...choices, ...patch });
  const setColumn = (name: string, key: "type" | "role", value: string) =>
    change({ columns: { ...choices.columns, [name]: { ...choices.columns[name], [key]: value } } });

  return (
    <div className="space-y-4">
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <Field label="CSV or Excel file from this PC (not stored). For a file in HRAG, open it and press Analyse.">
            <input type="file" accept=".csv,.tsv,.txt,.xlsx,.xlsm" className="text-sm" onChange={e => { pick(e.target.files?.[0]); e.target.value = ""; }} />
          </Field>
          {data && data.sheets.length > 1 && <Field label="Sheet">
            <Select value={data.sheet} onChange={e => file && run(file, { ...NONE, sheet: e.target.value })}>{data.sheets.map(s => <option key={s}>{s}</option>)}</Select></Field>}
          {file && <span className="pb-2 text-sm text-slate-500">{file.name}{busy ? " : analysing..." : ""}</span>}
        </div>
        <div className="mt-3"><ErrorBox msg={err} /></div>
      </Card>

      {data && <Tabs label="What to do with the file" value={tab} onChange={setTab} tabs={[
        { id: "overview", label: "Overview", icon: "chart" }, { id: "clean", label: "Check and clean", icon: "check" }, { id: "compare", label: "Compare", icon: "doc" }, { id: "search", label: "Search", icon: "search" }]} />}
      {data && tab === "overview" && <div className="flex justify-end"><Button variant="ghost" onClick={() => setReport(true)}>Printable report</Button></div>}
      {data && report && <Report data={data} onClose={() => setReport(false)} />}
      {data && file && tab === "search" && <SearchPanel key={`${keyOf(file)} ${data.sheet}`} file={file} data={data} columns={choices.columns} />}
      {data && file && tab === "clean" && <CleanPanel key={`${keyOf(file)} ${data.sheet}`} file={file} data={data} columns={choices.columns} />}
      {data && file && tab === "compare" && <ComparePanel key={`${keyOf(file)} ${data.sheet}`} file={file} data={data} />}
      {data && tab === "overview" && (<>
        {data.truncated && <p className="rounded border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-700">Only the first {show(data.rows)} rows were read.</p>}
        <Card title="Insights">
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">{data.insights.map(x => <li key={x}>{x}</li>)}</ul>
          {data.stands_out && <div className="mt-3 whitespace-pre-wrap text-sm text-slate-700">{data.stands_out.replace(/\*\*/g, "")}</div>}
        </Card>

        <Card title="Charts" action={(data.measures.length > 1 || data.categories.length > 1) && (
          <div className="flex flex-wrap gap-2 text-xs">
            {data.measures.length > 1 && <label className="flex items-center gap-1.5">Figure
              <Select value={data.measures[0]} onChange={e => change({ measure: e.target.value })}>{data.measures.map(m => <option key={m}>{m}</option>)}</Select></label>}
            {data.categories.length > 1 && <label className="flex items-center gap-1.5">Grouped by
              <Select value={data.categories[0]} onChange={e => change({ group: e.target.value })}>{data.categories.map(m => <option key={m}>{m}</option>)}</Select></label>}
          </div>)}>
          {data.charts.length
            ? <div className="grid gap-3 lg:grid-cols-2">{data.charts.map(c => <ResultChart key={`${data.filename} ${c.title}`} chart={c} />)}</div>
            : <p className="text-sm text-slate-500">No chart: mark at least one column as Measure, Category or Date.</p>}
        </Card>

        {data.correlation && <Card title="Correlation between figures">
          <div className="overflow-auto"><table className="doc-table border-collapse text-xs">
            <thead><tr><th className={cell} />{data.correlation.names.map(n => <th key={n} className={cell}>{n}</th>)}</tr></thead>
            <tbody>{data.correlation.values.map((row, i) => <tr key={data.correlation!.names[i]}><th className={cell}>{data.correlation!.names[i]}</th>
              {row.map((v, k) => <td key={k} className={`${cell} text-right tabular-nums ${v !== null && Math.abs(v) >= 0.7 ? "font-semibold text-slate-900" : "text-slate-500"}`}>{v ?? "-"}</td>)}</tr>)}</tbody>
          </table></div>
        </Card>}

        <Card title="Columns">
          <div className="overflow-auto"><table className="doc-table w-full border-collapse text-xs">
            <thead><tr>{["Column", "Type", "Role", "Empty", "Different", "Example", "Total", "Average", "Median", "Lowest", "Q1", "Q3", "Highest", "Std dev", "Unusual", "Type errors", "NA, ?, -", "Untidy text", "Most common", "Quality"].map(h => <th key={h} className={cell}>{h}</th>)}</tr></thead>
            <tbody>{data.columns.map(c => <tr key={c.name}>
              <td className={`${cell} font-medium text-slate-900`}>{c.name}</td>
              <td className={cell}><Select aria-label={`Type of ${c.name}`} className="!px-1 !py-0.5 !text-xs" value={c.type} onChange={e => setColumn(c.name, "type", e.target.value)}>{TYPES.map(t => <option key={t}>{t}</option>)}</Select></td>
              <td className={cell}><Select aria-label={`Role of ${c.name}`} className="!px-1 !py-0.5 !text-xs" value={c.role} onChange={e => setColumn(c.name, "role", e.target.value)}>{ROLES.map(t => <option key={t}>{t}</option>)}</Select></td>
              <td className={cell}>{show(c.missing)}</td><td className={cell}>{show(c.distinct)}</td><td className={cell}>{c.example}</td>
              {(["sum", "mean", "median", "min", "q1", "q3", "max", "std", "outliers"] as const).map(k => <td key={k} className={`${cell} text-right tabular-nums`}>{c.stats && c.role !== "ID" ? show(c.stats[k]) : ""}</td>)}
            
              <td className={cell}>{show(c.errors)}</td><td className={cell}>{show(c.placeholders)}</td><td className={cell}>{show(c.untidy)}</td>
              <td className={cell}>{c.common && `${c.common} (${Math.round(c.common_share * 100)}%)`}</td><td className={`${cell} text-right`}>{Math.round(c.quality * 100)}%</td>
            </tr>)}</tbody>
          </table></div>
        </Card>

        <Card title={`Preview (first ${data.preview.length} rows)`}>
          <div className="max-h-96 overflow-auto"><table className="doc-table w-full border-collapse text-xs">
            <thead><tr>{data.columns.map(c => <th key={c.name} className={cell}>{c.name}</th>)}</tr></thead>
            <tbody>{data.preview.map((r, i) => <tr key={i}>{r.map((v, k) => <td key={k} className={cell}>{v}</td>)}</tr>)}</tbody>
          </table></div>
        </Card>
      </>)}
    </div>
  );
}
