import React, { useState } from "react";
import type { Me } from "../api";
import { useProfile, type Profile } from "../profile";

/* ------------------------------------------------------------------ icons (inline, offline) */
const PATHS: Record<string, string> = {
  chart: "M4 20h16M7 16v-5M12 16V5M17 16V9",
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
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM4 21a8 8 0 0 1 16 0",
  server: "M4 5h16v6H4zM4 13h16v6H4zM8 8h.01M8 16h.01",
  trash: "M5 7h14M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
  upload: "M12 16V4M7 9l5-5 5 5M4 20h16",
  clock: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Z",
  key: "M14 10a4 4 0 1 0-3.5 4L14 18h3v3h3v-3l-6-6",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-5a4 4 0 1 0 0-8 4 4 0 0 0 0 8Zm0-3a1 1 0 1 0 0-2 1 1 0 0 0 0 2Z",
  sun: "M12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8ZM12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4",
  moon: "M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z",
  eyeOff: "M3 3l18 18M10.6 5.1A11 11 0 0 1 12 5c6.4 0 10 7 10 7a18 18 0 0 1-3.2 4M6.6 6.6A17 17 0 0 0 2 12s3.600 7 10 7a10 10 0 0 0 5.4-1.600M9.900 9.9a3 3 0 0 0 4.200 4.2",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14Zm5-2 4.5 4.5",
  menu: "M4 6h16M4 12h16M4 18h16",
  chevron: "M9 6l6 6-6 6",
  download: "M12 4v12M7 11l5 5 5-5M4 20h16",
  eye: "M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12Zm10 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z",
  ext: "M14 4h6v6M20 4 10 14M18 14v6H4V6h6",
  edit: "M4 20h4L19 9l-4-4L4 16v4ZM13.5 6.5l4 4",
  bell: "M6 16v-5a6 6 0 0 1 12 0v5l2 2H4l2-2ZM10 21h4",
};
export const Icon = ({ name, className = "h-4 w-4" }: { name: keyof typeof PATHS | string; className?: string }) => (
  <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" className={className} aria-hidden>
    <path d={PATHS[name] ?? PATHS.file} />
  </svg>
);

/* ------------------------------------------------------------------ primitives */
export const Button = ({ variant = "primary", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" | "soft" }) => {
  const v = {
    primary: "bg-brand-600 text-onbrand hover:bg-brand-500",
    ghost: "border border-slate-200 bg-surface text-slate-700 hover:border-brand-300 hover:bg-brand-50",
    soft: "bg-brand-50 text-brand-700 hover:bg-brand-100",
    danger: "bg-rose-700 text-white hover:bg-rose-800",
  }[variant];
  return <button {...p} className={`inline-flex items-center justify-center gap-1.5 rounded px-3.5 py-2 text-sm font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 ${v} ${className}`} />;
};
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => (
  <input {...p} className={`w-full rounded-lg border border-slate-200 bg-surface px-3 py-2 text-sm placeholder:text-slate-400 ${p.className ?? ""}`} />
);
/** A password box with an eye button to show what was typed. */
export function PasswordInput(p: React.InputHTMLAttributes<HTMLInputElement>) {
  const [show, setShow] = useState(false);
  return (
    <span className="relative block">
      <Input {...p} type={show ? "text" : "password"} className={`pr-10 ${p.className ?? ""}`} />
      <button type="button" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"} title={show ? "Hide password" : "Show password"}
        className="absolute right-1.5 top-1/2 -translate-y-1/2 rounded p-1.5 text-slate-500 hover:text-slate-800"><Icon name={show ? "eyeOff" : "eye"} /></button>
    </span>
  );
}
/** A random 12-character password without look-alike characters. */
export const newPassword = () => {
  const chars = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789";
  const limit = 256 - (256 % chars.length);
  let out = "";
  while (out.length < 12) {
    for (const b of crypto.getRandomValues(new Uint8Array(16))) if (b < limit && out.length < 12) out += chars[b % chars.length];
  }
  return out;
};
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => (
  <select {...p} className={`rounded-lg border border-slate-200 bg-surface px-3 py-2 text-sm ${p.className ?? ""}`} />
);
export const Card = ({ title, children, className = "", action }: { title?: string; children: React.ReactNode; className?: string; action?: React.ReactNode }) => (
  <section className={`animate-fadeUp rounded-xl border border-slate-200 bg-surface p-5 ${className}`}>
    {(title || action) && (
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-3">
        {title && <h2 className="font-display text-base text-slate-900">{title}</h2>}
        {action}
      </div>)}
    {children}
  </section>
);
export const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <label className="block text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">{label}</span>{children}</label>
);
/** Like Field, for custom controls such as the pickers (a <label> would forward every click to their first button). */
export const Captioned = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div className="min-w-0 text-sm"><span className="mb-1.5 block text-xs font-medium text-slate-500">{label}</span>{children}</div>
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
  return level ? <span className={`inline-flex items-center whitespace-nowrap rounded px-1.5 py-0.5 text-[11px] font-medium ring-1 ring-inset ${LV[level] ?? "bg-slate-50 text-slate-600 ring-slate-200"}`}>{levelLabel(p, level)}</span> : null;
};

export const Badge = ({ children, tone = "slate" }: { children: React.ReactNode; tone?: "slate" | "brand" | "green" | "amber" | "red" }) => {
  const t = { slate: "bg-slate-100 text-slate-600", brand: "bg-brand-50 text-brand-700", green: "bg-emerald-50 text-emerald-700", amber: "bg-amber-50 text-amber-700", red: "bg-rose-50 text-rose-700" }[tone];
  return <span className={`inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-medium ${t}`}>{children}</span>;
};
export const StatusBadge = ({ status }: { status: string }) => {
  const tone = ({ approved: "green", accepted: "green", active: "green", open: "amber", denied: "red", declined: "red", rejected: "red", revoked: "red", expired: "slate" } as const)[status as "approved"] ?? "slate";
  return <Badge tone={tone}>{status}</Badge>;
};

/** Marks a row that changed since the person last looked. */
export const NewTag = ({ at, since }: { at?: string | null; since?: string | null }) =>
  at && since && new Date(at) > new Date(since) ? <span className="ml-1.5 inline-flex rounded bg-rose-700 px-1.5 py-0.5 align-middle text-[10px] font-semibold text-white">New</span> : null;

/** A row of tabs; a count in red asks for attention. */
export function Tabs<T extends string>({ label, tabs, value, onChange }: { label: string; tabs: { id: T; label: string; icon: string; count?: number }[]; value: T; onChange: (id: T) => void }) {
  return (
    <div role="tablist" aria-label={label} className="flex flex-wrap gap-x-1 border-b border-slate-200">
      {tabs.map(t => (
        <button key={t.id} role="tab" aria-selected={value === t.id} onClick={() => onChange(t.id)}
          className={`-mb-px inline-flex shrink-0 items-center gap-2 border-b-[3px] px-2.5 py-2.5 text-sm sm:px-3.5 ${value === t.id ? "border-mark font-semibold text-slate-900" : "border-transparent text-slate-600 hover:text-slate-900"}`}>
          <Icon name={t.icon} />{t.label}
          {!!t.count && <span className="rounded-full bg-rose-700 px-1.5 text-[11px] font-semibold text-white">{t.count}</span>}
        </button>))}
    </div>);
}

export const PageHeader = ({ title, subtitle, action }: { title: string; subtitle?: string; action?: React.ReactNode }) => (
  <div className="mb-5 flex items-end justify-between border-b border-slate-200 pb-3">
    <div><h1 className="font-display text-2xl text-slate-900">{title}</h1>{subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}</div>
    {action}
  </div>
);
export const Empty = ({ icon = "file", text }: { icon?: string; text: string }) => (
  <div className="flex flex-col items-center gap-2 py-4 text-center text-slate-400"><Icon name={icon} className="h-7 w-7" /><p className="text-sm">{text}</p></div>
);
export const Avatar = ({ name, className = "" }: { name: string; className?: string }) => (
  <div className={`flex h-9 w-9 items-center justify-center rounded-full border border-slate-300 bg-brand-100 text-sm font-semibold uppercase text-brand-700 ${className}`}>{name.slice(0, 2)}</div>
);
export const Spinner = () => <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-brand-200 border-t-brand-600" />;

export const fmt = (iso?: string | null) => iso ? new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "";
export const errMsg = (e: unknown) => e instanceof Error ? e.message : String(e);

/** Role title in the organisation's own words; a Director's title depends on the kind of unit they head. */
export const roleTitle = (p: Profile, me: { role: Me["role"]; unit_kind?: Me["unit_kind"] }) =>
  me.role === "director" ? p[`role_director_${me.unit_kind ?? "laboratory"}`] : p[`role_${me.role}`];
/** What to call a person under their name: the job title they gave (Scientist B...), else the role's title. */
export const personTitle = (p: Profile, me: { role: Me["role"]; unit_kind?: Me["unit_kind"]; designation?: string | null }) =>
  me.designation?.trim() || roleTitle(p, me);
export const unitKindLabel = (p: Profile, kind: string) => p[`unit_${kind}`] ?? kind;

/** The organisation's mark: its uploaded emblem, otherwise the initials of its short name. */
export const initials = (name: string) => {
  const words = name.split(/[\s\-_]+/).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[1][0] : (words[0] ?? "").slice(0, 2)).toUpperCase();
};
export const Emblem = ({ className = "h-9 w-9 text-sm" }: { className?: string }) => {
  const p = useProfile();
  return p.org_emblem
    ? <img src={p.org_emblem} alt="" className={`shrink-0 rounded object-contain ${className}`} />
    : <span aria-hidden className={`flex shrink-0 items-center justify-center rounded-sm border-[1.5px] border-mark font-brandmark ${className}`}>{initials(p.org_short_name)}</span>;
};

/** Grey bars standing in for content that is still loading. */
export const Skeleton = ({ rows = 3, className = "" }: { rows?: number; className?: string }) => (
  <div role="status" aria-label="Loading" className={`animate-pulse space-y-2 ${className}`}>
    {Array.from({ length: rows }, (_, i) => <div key={i} className="h-4 rounded bg-slate-200" style={{ width: `${95 - (i % 3) * 18}%` }} />)}
  </div>
);
