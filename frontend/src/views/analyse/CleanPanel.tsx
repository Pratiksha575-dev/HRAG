import { useEffect, useState } from "react";
import * as api from "../../api";
import { Button, Card, ErrorBox, Input, Select, errMsg } from "../../components/ui";
import type { Analysis } from "../Analyse";
import { addSource, type Source, cell, show, small } from "./shared";

/* Quality score, cleaning rules per column, before and after, the change log, and the cleaned copy as a download.
 * The file on the PC is never changed. */

interface Rule { column: string; trim: boolean; case: string; missing: string; fill: string; errors: string; min: number | null; max: number | null; range: string; outliers: string }
interface Quality { completeness: number; validity: number; uniqueness: number; consistency: number; overall: number; missing: number; type_errors: number; duplicates: number; rows: number }
interface Cleaned { rules: Rule[]; before: Quality; after: Quality; summary: { column: string; action: string; count: number }[]; log: string[][]; preview: string[][]; columns: { name: string; type: string }[] }

const CHOICES: Record<"case" | "missing" | "errors" | "range" | "outliers", [string, string][]> = {
  case: [["none", "As it is"], ["upper", "UPPER"], ["lower", "lower"], ["title", "Title"]],
  missing: [["keep", "Leave empty"], ["median", "Median"], ["mean", "Average"], ["mode", "Most common"], ["value", "This value"], ["remove", "Remove row"]],
  errors: [["blank", "Make empty"], ["keep", "Keep"], ["remove", "Remove row"]],
  range: [["keep", "Keep"], ["blank", "Make empty"], ["cap", "Set to limit"], ["remove", "Remove row"]],
  outliers: [["keep", "Keep"], ["cap", "Set to limit"], ["remove", "Remove row"]],
};
const OPTIONS = [["duplicates", "Remove repeated rows"], ["empty_rows", "Remove empty rows"], ["placeholders", "Make NA, null, ? empty"], ["standardise", "Write numbers and dates one way"]] as const;

export default function CleanPanel({ file, data, columns }: { file: Source; data: Analysis; columns: object }) {
  const [rules, setRules] = useState<Record<string, Partial<Rule>>>({});
  const [options, setOptions] = useState<Record<string, boolean>>({ duplicates: true, empty_rows: true, placeholders: true, standardise: true });
  const [out, setOut] = useState<Cleaned | null>(null);
  const [pending, setPending] = useState(false);       // rules edited since the last run
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const form = () => {
    const f = new FormData();
    addSource(f, file);
    if (data.sheet) f.append("sheet", data.sheet);
    f.append("columns", JSON.stringify(columns));
    f.append("rules", JSON.stringify(rules));
    f.append("options", JSON.stringify(options));
    return f;
  };
  const run = async () => {
    setBusy(true); setErr(null);
    try { setOut(await api.upload<Cleaned>("/analytics/clean", form())); setPending(false); }
    catch (e) { setErr(errMsg(e)); }
    finally { setBusy(false); }
  };
  useEffect(() => { run(); }, []);
  const save = async (kind: "csv" | "xlsx") => {
    const f = form(); f.append("form", kind);
    setErr(null);
    try { await api.downloadFile("/analytics/clean/download", `${file.name.replace(/\.[^.]*$/, "")} - cleaned.${kind}`, f); }
    catch (e) { setErr(errMsg(e)); }
  };
  const set = (column: string, patch: Partial<Rule>) => { setRules(r => ({ ...r, [column]: { ...r[column], ...patch } })); setPending(true); };

  if (!out) return <Card>{busy ? <p className="text-sm text-slate-500">Checking...</p> : <ErrorBox msg={err} />}</Card>;
  const pct = (x: number) => `${(x * 100).toFixed(1)}%`;

  return (<>
    <ErrorBox msg={err} />
    <Card title="Quality score">
      <div className="overflow-auto"><table className="doc-table w-full border-collapse text-sm">
        <thead><tr>{["Measure", "Before", "After cleaning"].map(h => <th key={h} className={cell}>{h}</th>)}</tr></thead>
        <tbody>
          {([["overall", "Overall"], ["completeness", "Completeness (filled cells)"], ["validity", "Validity (match the column type)"], ["uniqueness", "Uniqueness (no repeated rows)"], ["consistency", "Consistency (tidy text)"]] as const).map(([k, label]) =>
            <tr key={k} className={k === "overall" ? "font-semibold" : ""}><td className={cell}>{label}</td><td className={cell}>{pct(out.before[k])}</td><td className={cell}>{pct(out.after[k])}</td></tr>)}
          {([["rows", "Rows"], ["missing", "Empty cells"], ["type_errors", "Type errors"], ["duplicates", "Repeated rows"]] as const).map(([k, label]) =>
            <tr key={k}><td className={cell}>{label}</td><td className={cell}>{show(out.before[k])}</td><td className={cell}>{show(out.after[k])}</td></tr>)}
        </tbody>
      </table></div>
    </Card>

    <Card title="Cleaning rules" action={<Button onClick={run} disabled={busy || !pending}>{busy ? "Applying..." : "Apply rules"}</Button>}>
      <div className="mb-3 flex flex-wrap gap-4 text-sm">{OPTIONS.map(([k, label]) =>
        <label key={k} className="flex items-center gap-1.5"><input type="checkbox" checked={options[k]} onChange={e => { setOptions({ ...options, [k]: e.target.checked }); setPending(true); }} />{label}</label>)}</div>
      <div className="overflow-auto"><table className="doc-table w-full border-collapse text-xs">
        <thead><tr>{["Column", "Trim spaces", "Letter case", "Empty cells", "Fill with", "Type errors", "Lowest allowed", "Highest allowed", "Out of range", "Unusual values"].map(h => <th key={h} className={cell}>{h}</th>)}</tr></thead>
        <tbody>{out.rules.map((base, i) => {
          const r = { ...base, ...rules[base.column] };
          const text = out.columns[i].type === "Text", numeric = ["Integer", "Decimal"].includes(out.columns[i].type);
          const pick = (key: keyof typeof CHOICES, on = true) => on
            ? <Select aria-label={`${key} for ${r.column}`} className={small} value={r[key]} onChange={e => set(r.column, { [key]: e.target.value })}>{CHOICES[key].map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select> : null;
          return <tr key={r.column}>
            <td className={`${cell} font-medium text-slate-900`}>{r.column}</td>
            <td className={cell}>{text && <input type="checkbox" aria-label={`Trim ${r.column}`} checked={r.trim} onChange={e => set(r.column, { trim: e.target.checked })} />}</td>
            <td className={cell}>{pick("case", text)}</td>
            <td className={cell}>{pick("missing")}</td>
            <td className={cell}>{r.missing === "value" && <Input aria-label={`Fill value for ${r.column}`} className={`${small} !w-24`} value={r.fill} onChange={e => set(r.column, { fill: e.target.value })} />}</td>
            <td className={cell}>{pick("errors", !text)}</td>
            {(["min", "max"] as const).map(k => <td key={k} className={cell}>{numeric && <Input aria-label={`${k} for ${r.column}`} type="number" className={`${small} !w-20`} value={r[k] ?? ""} onChange={e => set(r.column, { [k]: e.target.value === "" ? null : Number(e.target.value) })} />}</td>)}
            <td className={cell}>{pick("range", numeric)}</td>
            <td className={cell}>{pick("outliers", numeric)}</td>
          </tr>;
        })}</tbody>
      </table></div>
    </Card>

    <Card title="Changes" action={<div className="flex gap-2">
      <Button variant="ghost" disabled={pending} onClick={() => save("xlsx")}>Download Excel</Button>
      <Button variant="ghost" disabled={pending} onClick={() => save("csv")}>Download CSV</Button></div>}>
      {out.summary.length ? <ul className="mb-3 list-disc space-y-0.5 pl-5 text-sm text-slate-700">{out.summary.map(s => <li key={`${s.column} ${s.action}`}>{s.column}: {s.action.toLowerCase()} ({show(s.count)})</li>)}</ul>
        : <p className="text-sm text-slate-500">No changes were needed.</p>}
      {!!out.log.length && <div className="max-h-72 overflow-auto"><table className="doc-table w-full border-collapse text-xs">
        <thead><tr>{["Row", "Column", "Was", "Now", "Action"].map(h => <th key={h} className={cell}>{h}</th>)}</tr></thead>
        <tbody>{out.log.map((l, i) => <tr key={i}>{l.map((v, k) => <td key={k} className={cell}>{v}</td>)}</tr>)}</tbody>
      </table></div>}
    </Card>

    <Card title={`Cleaned data (first ${out.preview.length} rows)`}>
      <div className="max-h-80 overflow-auto"><table className="doc-table w-full border-collapse text-xs">
        <thead><tr>{out.columns.map(c => <th key={c.name} className={cell}>{c.name}</th>)}</tr></thead>
        <tbody>{out.preview.map((r, i) => <tr key={i}>{r.map((v, k) => <td key={k} className={cell}>{v}</td>)}</tr>)}</tbody>
      </table></div>
    </Card>
  </>);
}
