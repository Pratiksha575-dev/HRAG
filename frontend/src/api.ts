// Thin HTTP client. The client holds no permission logic: every decision is made by the server.
// The JWT lives in memory only (never written to disk); closing the app signs the user out.
export type Role = "employee" | "hod" | "director" | "hq";
export interface Me { id: string; username: string; full_name: string | null; role: Role; branch_id: string | null; dept_id: string | null }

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
export const del = <T,>(p: string) => call<T>("DELETE", p);
export const upload = <T,>(p: string, f: FormData) => call<T>("POST", p, undefined, f);

export interface Citation { filename?: string; level?: string; [k: string]: unknown }
export interface ChatReply {
  session_id: string; message_id: string; status: "answered" | "restricted" | "no_match" | "guard_blocked";
  answer: string; citations: Citation[]; restricted: { dept_names: string[]; can_request_access: boolean } | null;
}
export interface Dept { id: string; name: string; rag_schema: string }
export interface Branch { id: string; name: string; departments: Dept[] }
export const LEVELS = ["public", "internal", "confidential"] as const;
