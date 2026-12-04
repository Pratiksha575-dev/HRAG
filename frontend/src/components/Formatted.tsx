import React from "react";
import type { Citation } from "../api";

/** Shows an answer with simple formatting (paragraphs, bullet and numbered lists, **bold**, headings) and turns [1]
 *  into a button that opens that source. Builds React elements only: the model's text is never treated as HTML. */
export default function Formatted({ text, citations, onOpen }: { text: string; citations?: Citation[]; onOpen: (c: Citation) => void }) {
  const inline = (s: string): React.ReactNode[] => s.split(/(\*\*[^*\n]+\*\*|\[\d+\])/g).map((part, i) => {
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={i} className="font-semibold text-slate-900">{part.slice(2, -2)}</strong>;
    const m = /^\[(\d+)\]$/.exec(part);
    const cited = m && citations?.find((c, k) => (c.n ?? k + 1) === Number(m[1]));
    if (cited) return <button key={i} type="button" onClick={() => onOpen(cited)} title={cited.filename ?? "Open source"}
      className="mx-0.5 align-baseline font-mono text-[11px] font-semibold text-brand-700 hover:underline">{part}</button>;
    return part;
  });

  const blocks: React.ReactNode[] = [];
  let para: string[] = [];
  let list: { ordered: boolean; items: string[] } | null = null;
  const flush = () => {
    if (para.length) blocks.push(<p key={blocks.length} className="whitespace-pre-wrap">{inline(para.join("\n"))}</p>);
    if (list) {
      const items = list.items.map((it, i) => <li key={i}>{inline(it)}</li>);
      blocks.push(list.ordered ? <ol key={blocks.length} className="list-decimal space-y-1 pl-5">{items}</ol>
        : <ul key={blocks.length} className="list-disc space-y-1 pl-5 marker:text-mark">{items}</ul>);
    }
    para = []; list = null;
  };
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    const bullet = /^\s*[-*•]\s+(.*)$/.exec(line), number = /^\s*\d{1,2}[.)]\s+(.*)$/.exec(line), head = /^\s*#{1,4}\s+(.*)$/.exec(line);
    if (!line.trim()) flush();
    else if (head) { flush(); blocks.push(<p key={blocks.length} className="font-display text-slate-900">{inline(head[1])}</p>); }
    else if (bullet || number) {
      const ordered = !bullet;
      if (para.length || (list && list.ordered !== ordered)) flush();
      list ??= { ordered, items: [] };
      list.items.push((bullet ?? number)![1]);
    } else if (list && /^\s{2,}/.test(raw)) list.items[list.items.length - 1] += " " + line.trim();
    else { if (list) flush(); para.push(line); }
  }
  flush();
  return <div className="space-y-2">{blocks}</div>;
}
