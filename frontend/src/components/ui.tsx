import React from "react";
import type { Me } from "../api";
import { useProfile, type Profile } from "../profile";

/* ------------------------------------------------------------------ icons (inline, offline) */
const PATHS: Record<string, string> = {
  home: "M3 10.5 12 3l9 7.5M5 9.5V21h14V9.5M10 21v-6h4v6",
  chat: "M21 12a8 8 0 0 1-11.5 7.2L4 20l1-4.6A8 8 0 1 1 21 12Z",
  doc: "M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6",
  inbox: "M3 13l3-8h12l3 8v6H3zM3 13h5l1 3h6l1-3h5",
  send: "M4 12 20 4l-4 16-4-6-8-2ZM12 14l8-10",
  share: "M18 8a3 3 0 1 0-3-3M6 15a3 3 0 1 0 0 .01M18 21a3 3 0 1 0 0-.01M8.6 13.5l6.8 4M15.4 6.5l-6.8 4",
  org: "M12 3v5M5 21v-5a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v5M12 8v6M9 3h6v5H9zM2 21h6v-5H2zM16 21h6v-5h-6z",
  shield: "M12 3 4 6v6c0 4.5 3.2 7.8 8 9 4.8-1.2 8-4.5 8-9V6l-8-3Zm-3 9 2 2 4-4",
  lock: "M6 11h12v9H6zM8 11V8a4 4 0 0 1 8 0v3",
  logout: "M10 4H5v16h5M15 8l4 4-4 4M19 12H9",
  plus: "M12 5v14M5 12h14",
  check: "M5 12l5 5 9-10",
  x: "M6 6l12 12M18 6 6 18",
  file: "M7 3h7l5 5v13H7zM14 3v5h5",
  spark: "M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 16l.8 2.2L22 19l-2.2.8L19 22l-.8-2.2L16 19l2.2-.8z",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21a8 8 0 0 1 16 0",
  server: "M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01",
  trash: "M5 7h14M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  clock: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z",
  key: "M14 10a4 4 0 1 0-3.5 4L14 18h3v3h3v-3l-6-6",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-5a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm0-3a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z",
  eye: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  ext: "M14 4h6v6M20 4 10 14M18 14v6H4V6h6",
};
export const Icon = ({ name, className = "h-4 w-4" }: { name: keyof typeof PATHS | string; className?: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
    <path d={PATHS[name] ?? PATHS.file} />
  </svg>
);

/* ------------------------------------------------------------------ primitives */
export const Button = ({ variant = "primary", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" | "soft" }) => {
  const v = {
    primary: "bg-gradient-to-b from-brand-500 to-brand-600 text-white shadow-sm hover:from-brand-600 hover:to-brand-700 hover:shadow-lift",
    ghost: "border border-slate-200 bg-surface/80 text-slate-700 hover:bg-brand-50 hover:border-brand-200",
    soft: "bg-brand-50 text-brand-700 hover:bg-brand-100",
    danger: "bg-gradient-to-b from-rose-500 to-rose-600 text-white hover:from-rose-600 hover:to-rose-700",
  }[variant];
  return <button {...p} className={`inline-flex items-center justify-center gap-1.5 rounded-lg px-3.5 py-2 text-sm font-medium transition-all active:scale-[.98] disabled:cursor-not-allowed disabled:opacity-50 disabled:hover:shadow-none ${v} ${className}`} />;
};
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => (
  <input {...p} className={`w-full rounded-lg border border-slate-200 bg-surface/80 px-3 py-2 text-sm placeholder:text-slate-400 transition-shadow ${p.className ?? ""}`} />
);
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...p} className={`rounded-lg border border-slate-200 bg-surface/80 px-3 py-2 text-sm ${p.className ?? ""}`} />
);
export const Card = ({ title, children, className = "", action }: { title?: string; children: React.ReactNode; className?: string; action?: React.ReactNode }) => (
  <section className={`relative animate-fadeUp overflow-hidden rounded-2xl border border-slate-200/80 bg-surface/80 p-5 shadow-soft backdrop-blur ${className}`}>
    <div className="absolute inset-x-0 top-0 h-[3px] bg-gradient-to-r from-brand-500 via-violet-500 to-sky-400" />
    {(title || action) && (
      <div className="mb-4 flex items-center justify-between">
        {title && <h2 className="text-[15px] font-semibold text-slate-800">{title}</h2>}
        {action}
      </div>)}
    {children}
  </section>
);
export const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <label className="block text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">{label}</span>{children}</label>
);
export const ErrorBox = ({ msg }: { msg: string | null }) => msg ? (
  <p role="alert" className="animate-fadeUp flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700"><Icon name="x" className="mt-0.5 h-4 w-4 shrink-0" />{msg}</p>) : null;
export const Ok = ({ msg }: { msg: string | null }) => msg ? (
  <p className="animate-fadeUp flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700"><Icon name="check" className="mt-0.5 h-4 w-4 shrink-0" />{msg}</p>) : null;

const LV: Record<string, string> = {
  public: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  cluster: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  lab: "bg-brand-50 text-brand-700 ring-brand-200",
  internal: "bg-amber-50 text-amber-700 ring-amber-200",
  confidential: "bg-rose-50 text-rose-700 ring-rose-200",
};
export const levelLabel = (p: Profile, level: string) => p[`level_${level}`] ?? level;
export const LevelBadge = ({ level }: { level?: string }) => {
  const p = useProfile();
  return level ? <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset ${LV[level] ?? "bg-slate-50 text-slate-600 ring-slate-200"}`}>{levelLabel(p, level)}</span> : null;
};

export const Badge = ({ children, tone = "slate" }: { children: React.ReactNode; tone?: "slate" | "brand" | "green" | "amber" | "red" }) => {
  const t = { slate: "bg-slate-100 text-slate-600", brand: "bg-brand-50 text-brand-700", green: "bg-emerald-50 text-emerald-700", amber: "bg-amber-50 text-amber-700", red: "bg-rose-50 text-rose-700" }[tone];
  return <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${t}`}>{children}</span>;
};
export const StatusBadge = ({ status }: { status: string }) => {
  const tone = ({ approved: "green", active: "green", open: "amber", denied: "red", revoked: "red", expired: "slate" } as const)[status as "approved"] ?? "slate";
  return <Badge tone={tone}>{status}</Badge>;
};

export const PageHeader = ({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) => (
  <div className="mb-5 flex items-end justify-between">
    <div><h1 className="bg-gradient-to-r from-brand-700 via-violet-600 to-sky-600 bg-clip-text text-2xl font-semibold tracking-tight text-transparent dark:from-brand-300 dark:via-violet-300 dark:to-sky-300">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>
    {action}
  </div>
);
export const Empty = ({ icon = "file", text }: { icon?: string; text: string }) => (
  <div className="flex flex-col items-center gap-2 py-8 text-slate-400"><Icon name={icon} className="h-8 w-8" /><p className="text-sm">{text}</p></div>
);
export const Avatar = ({ name, className = "" }: { name: string; className?: string }) => (
  <div className={`flex h-9 w-9 items-center justify-center rounded-full bg-gradient-to-br from-brand-400 to-violet-500 text-sm font-semibold uppercase text-white ${className}`}>{name.slice(0, 2)}</div>
);
export const Spinner = () => <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" />;

export const fmt = (iso?: string | null) => iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
export const errMsg = (e: unknown) => e instanceof Error ? e.message : String(e);

/** Role title in the organisation's own words; a Director's title depends on the kind of unit they head. */
export const roleTitle = (p: Profile, me: { role: Me["role"]; unit_kind?: Me["unit_kind"] }) =>
  me.role === "director" ? p[`role_director_${me.unit_kind ?? "laboratory"}`] : p[`role_${me.role}`];
export const unitKindLabel = (p: Profile, kind: string) => p[`unit_${kind}`] ?? kind;
