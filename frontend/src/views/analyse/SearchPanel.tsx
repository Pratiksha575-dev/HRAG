import { useState } from "react";
import * as api from "../../api";
import { Button, Card, ErrorBox, Input, Select, errMsg } from "../../components/ui";
import type { Analysis } from "../Analyse";
import { addSource, type Source, cell, show } from "./shared";

/* Up to three conditions (all or any) and a word to look for anywhere; the matching rows can be downloaded. */

const OPERATORS = ["contains", "equals", "not equals", "starts with", "ends with", ">", ">=", "<", "<=", "between", "is blank", "not blank"];
interface Condition { column: string; op: string; value: string; value2: string }
interface Found { columns: string[]; total: number; of: number; rows: string[][]; truncated: boolean }

export default function SearchPanel({ file, data, columns }: { file: Source; data: Analysis; columns: object }) {
  const blank = (): Condition => ({ column: data.columns[0].name, op: "contains", value: "", value2: "" });
  const [conditions, setConditions] = useState<Condition[]>([blank()]);
  const [match, setMatch] = useState("all");
  const [text, setText] = useState("");
  const [out, setOut] = useState<Found | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const form = () => {
    const f = new FormData();
    addSource(f, file);
    if (data.sheet) f.append("sheet", data.sheet);
    f.append("columns", JSON.stringify(columns));
    // a condition left empty is not a condition
    f.append("conditions", JSON.stringify(conditions.filter(c => c.value.trim() || c.op.endsWith("blank"))));
    f.append("match", match);
    f.append("text", text);
    return f;
  };
  const run = async () => {
    setBusy(true); setErr(null);
    try { setOut(await api.upload<Found>("/analytics/search", form())); }
    catch (e) { setErr(errMsg(e)); setOut(null); }
    finally { setBusy(false); }
  };
  const save = async (kind: "csv" | "xlsx") => {
    const f = form(); f.append("form", kind);
    setErr(null);
    try { await api.downloadFile("/analytics/search/download", `${file.name.replace(/\.[^.]*$/, "")} - search.${kind}`, f); }
    catch (e) { setErr(errMsg(e)); }
  };
  const change = (i: number, patch: Partial<Condition>) => { setConditions(conditions.map((c, k) => k === i ? { ...c, ...patch } : c)); setOut(null); };

  return (<>
    <Card title="Search">
      <form className="space-y-2" onSubmit={e => { e.preventDefault(); run(); }}>
        {conditions.map((c, i) => <div key={i} className="flex flex-wrap items-center gap-2">
          <Select aria-label="Column" value={c.column} onChange={e => change(i, { column: e.target.value })}>{data.columns.map(x => <option key={x.name}>{x.name}</option>)}</Select>
          <Select aria-label="Comparison" value={c.op} onChange={e => change(i, { op: e.target.value })}>{OPERATORS.map(o => <option key={o}>{o}</option>)}</Select>
          {!c.op.endsWith("blank") && <Input aria-label="Value" className="!w-48" value={c.value} onChange={e => change(i, { value: e.target.value })} />}
          {c.op === "between" && <><span className="text-sm text-slate-500">and</span><Input aria-label="Second value" className="!w-48" value={c.value2} onChange={e => change(i, { value2: e.target.value })} /></>}
          {conditions.length > 1 && <Button type="button" variant="ghost" onClick={() => { setConditions(conditions.filter((_, k) => k !== i)); setOut(null); }}>Remove</Button>}
        </div>)}
        <div className="flex flex-wrap items-center gap-3">
          {conditions.length < 3 && <Button type="button" variant="ghost" onClick={() => setConditions([...conditions, blank()])}>Add condition</Button>}
          {conditions.length > 1 && <Select aria-label="Match" value={match} onChange={e => { setMatch(e.target.value); setOut(null); }}>
            <option value="all">All conditions (and)</option><option value="any">Any condition (or)</option></Select>}
          <Input aria-label="Word in any column" className="!w-56" placeholder="Word in any column" value={text} onChange={e => { setText(e.target.value); setOut(null); }} />
          <Button type="submit" disabled={busy}>{busy ? "Searching..." : "Search"}</Button>
        </div>
      </form>
      <div className="mt-3"><ErrorBox msg={err} /></div>
    </Card>

    {out && <Card title={`${show(out.total)} of ${show(out.of)} rows match`} action={!!out.total && <div className="flex gap-2">
      <Button variant="ghost" onClick={() => save("xlsx")}>Download Excel</Button>
      <Button variant="ghost" onClick={() => save("csv")}>Download CSV</Button></div>}>
      {out.truncated && <p className="mb-2 text-sm text-amber-700">The file was too long and only its first rows were searched.</p>}
      {out.total > out.rows.length && <p className="mb-2 text-sm text-slate-500">The first {show(out.rows.length)} rows are shown; the download has all.</p>}
      {!!out.rows.length && <div className="max-h-96 overflow-auto"><table className="doc-table w-full border-collapse text-xs">
        <thead><tr>{out.columns.map(c => <th key={c} className={cell}>{c}</th>)}</tr></thead>
        <tbody>{out.rows.map((r, i) => <tr key={i}>{r.map((v, k) => <td key={k} className={cell}>{v}</td>)}</tr>)}</tbody>
      </table></div>}
    </Card>}
  </>);
}
