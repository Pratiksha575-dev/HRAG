import { useEffect, useState } from "react";
import * as api from "../api";
import { Card, Empty, ErrorBox, LevelBadge, NewTag, StatusBadge, Tabs, errMsg, fmt } from "../components/ui";
import type { Intent } from "../nav";
import { useProfile } from "../profile";
import CoWorking, { Decisions } from "./CoWorking";
import Grants, { type Grant } from "./Grants";
import Requests from "./Requests";

type View = "decide" | "cowork" | "mine" | "grants";

/** Everything about getting and giving access, in one place: what waits for a decision, co-working on projects, the
 *  person's own requests, and what is shared. The counts come from the server (GET /notifications). */
export default function Access({ me, news, refresh, intent }: { me: api.Me; news: api.News; refresh: () => void; intent: Intent | null }) {
  const manager = me.role !== "employee", hq = me.role === "hq";
  const tabs = [
    ...(manager ? [{ id: "decide" as View, label: "To decide", icon: "inbox", count: news.inbox }] : []),
    ...(!hq ? [{ id: "cowork" as View, label: manager ? "Co-working" : "Joint projects", icon: "org", count: news.cowork },
      { id: "mine" as View, label: "My requests", icon: "send", count: news.mine }] : []),
    { id: "grants" as View, label: manager ? "Grants" : "Shared with me", icon: "share", count: news.grants },
  ];
  const wanted = () => tabs.find(t => t.id === intent?.section)?.id;
  const [view, setView] = useState<View>(() => wanted() ?? tabs.find(t => t.count > 0)?.id ?? (manager ? "decide" : "cowork"));
  useEffect(() => { const w = wanted(); if (w) setView(w); }, [intent?.n]);

  // when there is news on the open tab: mark it seen, remember since when (to tag the new rows) and fetch the list again
  const [since, setSince] = useState<string | null>(null);
  const [stamp, setStamp] = useState(0);
  const waiting = tabs.find(t => t.id === view)?.count ?? 0;
  useEffect(() => { setSince(null); }, [view]);
  useEffect(() => {
    if (view === "decide" || !waiting) return;
    api.post<{ previous: string }>("/notifications/seen", { box: view })
      .then(r => { setSince(r.previous); setStamp(s => s + 1); refresh(); }).catch(() => {});
  }, [view, waiting > 0]);

  return (
    <div className="space-y-4">
      <Tabs label="Requests and grants" tabs={tabs} value={view} onChange={setView} />
      {view === "decide" && <>
        <Decisions stamp={news.inbox} onChanged={refresh} />
        <Requests box="inbox" stamp={news.inbox} onChanged={refresh} />
      </>}
      {view === "cowork" && <CoWorking me={me} stamp={stamp} since={since} onChanged={refresh} />}
      {view === "mine" && <Requests box="mine" stamp={stamp} since={since} />}
      {view === "grants" && (manager ? <Grants me={me} stamp={stamp} since={since} /> : <SharedWithMe stamp={stamp} since={since} />)}
    </div>);
}

/** For people who cannot give access: what has been shared with them, and what has since been taken back. */
function SharedWithMe({ stamp, since }: { stamp: number; since: string | null }) {
  const p = useProfile();
  const [rows, setRows] = useState<Grant[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => { api.get<Grant[]>("/grants/received").then(setRows).catch(e => setErr(errMsg(e))); }, [stamp]);
  return (
    <div className="space-y-3">
      <ErrorBox msg={err} />
      <Card title="Content shared with you">
        {rows && !rows.length && <Empty icon="share" text={`Nothing from another ${p.unit_department.toLowerCase()} has been shared with you.`} />}
        {!!rows?.length && <table className="w-full text-left text-sm"><thead className="text-xs text-slate-500"><tr><th>From</th><th>Given to</th><th>Project</th><th>Level</th><th>Expires</th><th>Status</th></tr></thead>
          <tbody>{rows.map(x => <tr key={x.id} className="border-t"><td className="py-1">{x.grantor}<NewTag at={x.revoked_at ?? x.created_at} since={since} /></td>
            <td>{x.grantee_type === "user" ? "you" : x.grantee}</td><td>{x.project ?? "all"}</td><td><LevelBadge level={x.max_level} /></td>
            <td>{fmt(x.expires_at) || "never"}</td><td><StatusBadge status={x.status} /></td></tr>)}</tbody></table>}
      </Card>
    </div>);
}
