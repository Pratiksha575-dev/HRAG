import React from "react";

export const Button = ({ variant = "primary", className = "", ...p }: React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "ghost" | "danger" }) => {
  const v = { primary: "bg-indigo-600 text-white hover:bg-indigo-700", ghost: "border border-slate-300 hover:bg-slate-100", danger: "bg-red-600 text-white hover:bg-red-700" }[variant];
  return <button {...p} className={`rounded px-3 py-1.5 text-sm font-medium disabled:opacity-50 ${v} ${className}`} />;
};
export const Input = (p: React.InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={`w-full rounded border border-slate-300 px-2 py-1.5 text-sm ${p.className ?? ""}`} />;
export const Select = (p: React.SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={`rounded border border-slate-300 px-2 py-1.5 text-sm ${p.className ?? ""}`} />;
export const Card = ({ title, children, className = "" }: { title?: string; children: React.ReactNode; className?: string }) => (
  <section className={`rounded-lg border border-slate-200 bg-white p-4 shadow-sm ${className}`}>
    {title && <h2 className="mb-3 text-sm font-semibold uppercase tracking-wide text-slate-500">{title}</h2>}
    {children}
  </section>
);
export const Field = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <label className="block text-sm"><span className="mb-1 block text-slate-600">{label}</span>{children}</label>
);
export const ErrorBox = ({ msg }: { msg: string | null }) => msg ? <p role="alert" className="rounded bg-red-50 px-3 py-2 text-sm text-red-700">{msg}</p> : null;
export const Ok = ({ msg }: { msg: string | null }) => msg ? <p className="rounded bg-green-50 px-3 py-2 text-sm text-green-700">{msg}</p> : null;

const LV: Record<string, string> = { public: "bg-green-100 text-green-800", internal: "bg-amber-100 text-amber-800", confidential: "bg-red-100 text-red-800" };
export const LevelBadge = ({ level }: { level?: string }) => level ? <span className={`rounded px-1.5 py-0.5 text-xs ${LV[level] ?? "bg-slate-100"}`}>{level}</span> : null;

export const fmt = (iso?: string | null) => iso ? new Date(iso).toLocaleString() : "";
export const errMsg = (e: unknown) => e instanceof Error ? e.message : String(e);
