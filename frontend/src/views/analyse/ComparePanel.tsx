import { useState } from "react";
import * as api from "../../api";
import { Button, Card, ErrorBox, Field, Select, errMsg } from "../../components/ui";
import type { Analysis } from "../Analyse";
import { addSource, type Source, cell, show } from "./shared";

/* The chosen file against a second one: rows added, deleted and changed, matched by key columns or by position. */

interface Difference { kind: "added" | "deleted" | "changed"; old_row: number | null; new_row: number | null; values: string[]; was: Record<string, string> }
interface Compared {
  columns: string[]; only_old: string[]; only_new: string[]; counts: Record<"added" | "deleted" | "changed" | "unchanged", number>;
  by_column: Record<string, number>; repeated_keys: number; differences: Difference[]; total: number; other_sheets: string[]; other_sheet: string; truncated: boolean;
}
const TINT = { added: "bg-emerald-50", deleted: "bg-rose-50", changed: "" };

export default function ComparePanel({ file, data }: { file: Source; data: Analysis }) {
  const [other, setOther] = useState<File | null>(null);
  const [sheet, setSheet] = useState("");
  const [keys, setKeys] = useState<string[]>([]);
  const [ignoreCase, setIgnoreCase] = useState(false);
  const [out, setOut] = useState<Compared | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const form = () => {
    const f = new FormData();
    addSource(f, file); f.append("other", other!);
    if (data.sheet) f.append("sheet", data.sheet);
    if (sheet) f.append("other_sheet", sheet);
    f.append("keys", JSON.stringify(keys));
    f.append("ignore_case", String(ignoreCase));
    return f;
  };
  const run = async () => {
    setBusy(true); setErr(null);
    try { setOut(await api.upload<Compared>("/analytics/compare", form())); }
    catch (e) { setErr(errMsg(e)); setOut(null); }
    finally { setBusy(false); }
  };
  const save = async (kind: "csv" | "xlsx") => {
    const f = form(); f.append("form", kind);
    setErr(null);
    try { await api.downloadFile("/analytics/compare/download", `${file.name.replace(/\.[^.]*$/, "")} - differences.${kind}`, f); }
    catch (e) { setErr(errMsg(e)); }
  };
  const changed = () => setOut(null);

  return (<>
    <Card title={`Compare ${file.name} with a second file`}>
      <div className="space-y-3">
        <div className="flex flex-wrap items-end gap-3">
          <Field label="Second (newer) file, not stored">
            <input type="file" accept=".csv,.tsv,.txt,.xlsx,.xlsm" className="text-sm" onChange={e => { setOther(e.target.files?.[0] ?? null); setSheet(""); changed(); }} />
          </Field>
          {out && out.other_sheets.length > 1 && <Field label="Sheet of the second file">
            <Select value={sheet || out.other_sheet} onChange={e => { setSheet(e.target.value); changed(); }}>{out.other_sheets.map(s => <option key={s}>{s}</option>)}</Select></Field>}
        </div>
        <fieldset className="text-sm">
          <legend className="mb-1 text-xs font-medium text-slate-500">Match rows by these columns (none chosen: row by row)</legend>
          <div className="flex flex-wrap gap-x-4 gap-y-1">{data.columns.map(c =>
            <label key={c.name} className="flex items-center gap-1.5"><input type="checkbox" checked={keys.includes(c.name)}
              onChange={e => { setKeys(e.target.checked ? [...keys, c.name] : keys.filter(k => k !== c.name)); changed(); }} />{c.name}</label>)}</div>
        </fieldset>
        <label className="flex items-center gap-1.5 text-sm"><input type="checkbox" checked={ignoreCase} onChange={e => { setIgnoreCase(e.target.checked); changed(); }} />Ignore capital and small letters</label>
        <Button onClick={run} disabled={!other || busy}>{busy ? "Comparing..." : "Compare"}</Button>
        <ErrorBox msg={err} />
      </div>
    </Card>

    {out && <Card title="Differences" action={!!out.total && <div className="flex gap-2">
      <Button variant="ghost" onClick={() => save("xlsx")}>Download Excel</Button>
      <Button variant="ghost" onClick={() => save("csv")}>Download CSV</Button></div>}>
      <div className="space-y-1 text-sm text-slate-700">
        <p className="font-semibold">{show(out.counts.added)} added, {show(out.counts.deleted)} deleted, {show(out.counts.changed)} changed, {show(out.counts.unchanged)} the same.</p>
        {!!Object.keys(out.by_column).length && <p>Changes by column: {Object.entries(out.by_column).map(([k, n]) => `${k} (${show(n)})`).join(", ")}.</p>}
        {!!out.only_old.length && <p>Columns only in the first file: {out.only_old.join(", ")}.</p>}
        {!!out.only_new.length && <p>Columns only in the second file: {out.only_new.join(", ")}.</p>}
        {!!out.repeated_keys && <p className="text-amber-700">{show(out.repeated_keys)} rows repeat a key; they were paired in order. Choose more columns for an exact match.</p>}
        {out.truncated && <p className="text-amber-700">A file was too long and only its first rows were compared.</p>}
        {out.total > out.differences.length && <p>The first {show(out.differences.length)} of {show(out.total)} differences are shown; the download has all.</p>}
      </div>
      {!!out.differences.length && <div className="mt-3 max-h-96 overflow-auto"><table className="doc-table w-full border-collapse text-xs">
        <thead><tr>{["Difference", "Row (first / second)", ...out.columns].map((h, i) => <th key={i} className={cell}>{h}</th>)}</tr></thead>
        <tbody>{out.differences.map((d, i) => <tr key={i} className={TINT[d.kind]}>
          <td className={cell}>{d.kind}</td><td className={cell}>{d.old_row ?? "-"} / {d.new_row ?? "-"}</td>
          {d.values.map((v, k) => k in d.was
            ? <td key={k} className={`${cell} bg-amber-50 text-amber-700`}><span className="line-through opacity-70">{d.was[k]}</span> {v}</td>
            : <td key={k} className={cell}>{v}</td>)}
        </tr>)}</tbody>
      </table></div>}
    </Card>}
  </>);
}
