// Thin HTTP client. The client holds no permission logic: every decision is made by the server.
// The JWT lives in memory only (never written to disk); closing the app signs the user out.
export type Role = "employee" | "hod" | "director" | "hq";
export interface Me { id: string; username: string; full_name: string | null; designation?: string | null; role: Role; branch_id: string | null; dept_id: string | null; place?: string | null; unit_name?: string | null; unit_kind?: UnitKind | null; dept_name?: string | null; audit_wide?: boolean; must_change_password?: boolean }
export type UnitKind = "headquarters" | "cluster" | "laboratory";

let base = "";
let token: string | null = null;
let onUnauthorized: () => void = () => {};

export const setBase = (u: string) => { base = u.replace(/\/+$/, ""); };
export const getBase = () => base;
export const setToken = (t: string | null) => { token = t; };
export const setUnauthorizedHandler = (f: () => void) => { onUnauthorized = f; };

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

async function call<T>(method: string, path: string, body?: unknown, form?: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(base + path, { method, headers, body: form ?? (body !== undefined ? JSON.stringify(body) : undefined) });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check the address and that the server PC is on.");
  }
  if (res.status === 401 && token) onUnauthorized();
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const j = await res.json();
      msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
    } catch { /* keep statusText */ }
    throw new ApiError(res.status, msg);
  }
  return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
}

export const get = <T,>(p: string) => call<T>("GET", p);
export const post = <T,>(p: string, b?: unknown) => call<T>("POST", p, b ?? {});
export const patch = <T,>(p: string, b: unknown) => call<T>("PATCH", p, b);
export const put = <T,>(p: string, b: unknown) => call<T>("PUT", p, b);
export const del = <T,>(p: string) => call<T>("DELETE", p);
/** Fetches the original file with the sign-in token and hands it to the system's save dialog. */
export const download = (id: string, filename: string) => downloadFile(`/documents/${id}/download`, filename);
export async function downloadFile(path: string, filename: string, form?: FormData): Promise<void> {
  let res: Response;
  try {
    res = await fetch(base + path, { method: form ? "POST" : "GET", body: form, headers: token ? { Authorization: `Bearer ${token}` } : {} });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check the address and that the server PC is on.");
  }
  if (res.status === 401 && token) onUnauthorized();
  if (!res.ok) {
    let msg = res.statusText;
    try { const j = await res.json(); if (typeof j.detail === "string") msg = j.detail; } catch { /* keep */ }
    throw new ApiError(res.status, msg);
  }
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30_000);
}
export const upload = <T,>(p: string, f: FormData) => call<T>("POST", p, undefined, f);

export interface Citation { n?: number; chunk_id?: number | null; document_id?: string; filename?: string; department?: string; level?: string; snippet?: string; [k: string]: unknown }
export interface ChartSpec {
  type: "bar" | "line" | "pie"; title: string; x: string; unit: string; labels: string[];
  series: { name: string; values: (number | null)[] }[]; source: number; filename: string;
}
export interface ChatReply {
  charts?: ChartSpec[]; note?: string;
  session_id: string; message_id: string; status: "answered" | "restricted" | "no_match" | "guard_blocked" | "smalltalk" | "general" | "listing";
  suggestions?: string[]; clarify?: boolean;
  answer: string; citations: Citation[]; restricted: { dept_names: string[]; can_request_access: boolean } | null;
}
export interface Dept { id: string; name: string; rag_schema: string; branch_id?: string; audit_wide?: boolean; about?: string | null }
export interface Branch { id: string; name: string; kind: UnitKind; code: string | null; parent_id: string | null; town?: string | null; about?: string | null; departments: Dept[] }
export const LEVELS = ["public", "cluster", "lab", "internal", "confidential"] as const;
export type LevelName = (typeof LEVELS)[number];

/* ---------------------------------------------------------------- streaming chat (NDJSON) */
export type StreamEvent =
  | { type: "stage"; stage: "searching" | "reading" | "writing" | "verifying"; done?: number; total?: number }
  | { type: "sources"; citations: Citation[] }
  | { type: "token"; text: string }
  | ({ type: "final" } & ChatReply & { timings_ms?: { retrieval: number; generation: number; total: number } })
  | { type: "error"; status: number; message: string };

export async function streamChat(body: { message: string; session_id: string | null; focus?: { kind: "document" | "project"; id: string }[] }, onEvent: (e: StreamEvent) => void): Promise<void> {
  let res: Response;
  try {
    res = await fetch(base + "/chat/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body),
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check the address and that the server PC is on.");
  }
  if (res.status === 401 && token) onUnauthorized();
  if (!res.ok || !res.body) {
    let msg = res.statusText;
    try { const j = await res.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch { /* keep */ }
    throw new ApiError(res.status, msg);
  }
  const reader = res.body.getReader();
  const dec = new TextDecoder();
  let buf = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buf += dec.decode(value, { stream: true });
    let i: number;
    while ((i = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, i).trim();
      buf = buf.slice(i + 1);
      if (line) onEvent(JSON.parse(line) as StreamEvent);
    }
  }
}

/* ---------------------------------------------------------------- source / document viewer */
export interface Passage { id?: number; ordinal?: number; level?: string; text?: string; cited?: boolean; restricted?: boolean }
export interface DocView {
  document: { id: string; filename: string; doc_type: string | null; department: string; project: string | null; created_at: string };
  passages: Passage[];
  has_restricted: boolean;
  download: { allowed: boolean; reason: string | null };
}
export const viewDocument = (id: string, chunk?: number) => get<DocView>(`/documents/${id}/view${chunk != null ? `?chunk=${chunk}` : ""}`);

/* ---------------------------------------------------------------- explorer and dashboard */
export interface ExploreProject { id: string; name: string; reference: string | null; owner: boolean; partners: number }
export interface ExploreDept { id: string; name: string; about?: string | null; heads: string[]; people: number; projects: ExploreProject[]; documents: number | null }
export interface ExploreUnit { id: string; name: string; kind: UnitKind; code: string | null; parent_id: string | null; about?: string | null; heads: string[]; departments: ExploreDept[] }
/* ---------------------------------------------------------------- requests, co-working and the bell */
export interface News { inbox: number; mine: number; grants: number; cowork: number; accounts: number; total: number }
export const NO_NEWS: News = { inbox: 0, mine: 0, grants: 0, cowork: 0, accounts: 0, total: 0 };
export interface CoworkItem {
  id: string; kind: "invite" | "request" | "end"; status: "open" | "accepted" | "declined" | "withdrawn" | "ended";
  message: string | null; offer_level: string | null; created_at: string; decided_at: string | null; decision_note: string | null;
  project_id: string; project: string; dept_id: string; department: string; owner_dept_id: string; owner: string;
  asked_by: string | null; decided_by_name: string | null; can_decide: boolean; can_withdraw: boolean;
}
export interface JointDept { id: string; name: string; owner: boolean; yours: boolean; granted_level: string | null; partner_documents: boolean; requested: boolean }
export interface JointProject {
  id: string; name: string; your_part: "owner" | "partner" | "member"; departments: JointDept[]; share_from: string[];
  shared: { grant_id: string; from: string; to: string; level: string; expires_at: string | null }[];
}
export interface OwnProject { id: string; name: string; owner_dept_id: string; owner: string; open: boolean; summary: string | null; partners: { id: string; name: string }[] }
export interface OpenProject { id: string; name: string; owner_dept_id: string; owner: string; summary: string | null; waiting: string[] }

export interface Dashboard {
  scope: "own" | "department" | "unit" | "organisation";
  activity: { day: string; questions: number }[];
  outcomes: { status: string; count: number }[];
  documents_by_level: { level: string; count: number }[];
  pending: { my_requests: number; access_requests: number; cowork: number; account_requests: number };
  totals: { departments: number; people: number; projects: number } | null;
  recent: { session_id: string; at: string; title: string | null }[];
}
