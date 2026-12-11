import { useEffect } from "react";
import { createPortal } from "react-dom";
import ResultChart from "../../components/ResultChart";
import { Button } from "../../components/ui";
import type { Analysis } from "../Analyse";
import { cell, show } from "./shared";

/* The figures and charts of one file on a page of their own, saved as PDF from the print window. It is drawn in the
 * light colours whatever the app is set to, and the rest of the app is left out of the print (index.css). */

export default function Report({ data, onClose }: { data: Analysis; onClose: () => void }) {
  useEffect(() => {
    const root = document.documentElement, dark = root.classList.contains("dark"), title = document.title;
    root.classList.remove("dark");
    document.body.classList.add("reporting");
    document.title = `${data.filename.replace(/\.[^.]*$/, "")} - report`;          // the suggested PDF name
    return () => { document.body.classList.remove("reporting"); document.title = title; if (dark) root.classList.add("dark"); };
  }, []);

  const measures = data.columns.filter(c => c.role === "Measure" && c.stats);
  const heading = "mb-2 mt-6 border-b border-slate-300 pb-1 font-display text-base text-slate-900";
  const pct = (x: number) => `${(x * 100).toFixed(1)}%`;

  return createPortal(
    <div className="report-sheet fixed inset-0 z-50 overflow-auto bg-white p-6 text-sm text-slate-800">
      <div className="mx-auto max-w-3xl">
        <div className="no-print mb-4 flex justify-end gap-2">
          <Button onClick={() => window.print()}>Print or save as PDF</Button>
          <Button variant="ghost" onClick={onClose}>Close</Button>
        </div>
        <h1 className="font-display text-xl text-slate-900">Data report: {data.filename}</h1>
        <p className="mt-1 text-xs text-slate-500">{data.sheet && `Sheet ${data.sheet}. `}{show(data.rows)} rows, {data.columns.length} columns. Prepared {new Date().toLocaleString("en-IN")}.
          {data.truncated && " The file was longer; only its first rows are covered."} Figures are computed from the file.</p>

        <h2 className={heading}>Quality score: {pct(data.quality.overall)}</h2>
        <p>Completeness {pct(data.quality.completeness)}, validity {pct(data.quality.validity)}, uniqueness {pct(data.quality.uniqueness)}, consistency {pct(data.quality.consistency)}.</p>

        <h2 className={heading}>Insights</h2>
        <ul className="list-disc space-y-1 pl-5">{data.insights.map(x => <li key={x}>{x}</li>)}</ul>
        {data.stands_out && <div className="mt-3 whitespace-pre-wrap">{data.stands_out.replace(/\*\*/g, "")}</div>}

        {!!measures.length && <>
          <h2 className={heading}>Figures</h2>
          <table className="doc-table w-full border-collapse text-xs">
            <thead><tr>{["Column", "Total", "Average", "Median", "Lowest", "Highest", "Unusual", "Empty"].map(h => <th key={h} className={cell}>{h}</th>)}</tr></thead>
            <tbody>{measures.map(c => <tr key={c.name}><td className={cell}>{c.name}</td>
              {[c.stats!.sum, c.stats!.mean, c.stats!.median, c.stats!.min, c.stats!.max, c.stats!.outliers, c.missing].map((v, i) => <td key={i} className={`${cell} text-right tabular-nums`}>{show(v)}</td>)}</tr>)}</tbody>
          </table>
        </>}

        {!!data.charts.length && <>
          <h2 className={heading}>Charts</h2>
          <div className="space-y-3">{data.charts.map(c => <ResultChart key={c.title} chart={c} />)}</div>
        </>}
      </div>
    </div>, document.body);
}
