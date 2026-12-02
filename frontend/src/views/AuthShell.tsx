import React from "react";
import { Icon } from "../components/ui";
import { useProfile } from "../profile";

const POINTS = [
  ["lock", "Answers use only what your role is allowed to see"],
  ["shield", "Restricted content is never revealed, only flagged, with a one-click access request"],
  ["server", "Fully offline: your documents never leave your organisation's server"],
];

export default function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  const p = useProfile();
  return (
    <div className="grid h-full grid-cols-1 lg:grid-cols-[1.1fr_1fr]">
      <div className="on-dark relative hidden overflow-hidden bg-gradient-to-br from-ink-900 via-ink-800 to-brand-800 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="pointer-events-none absolute -right-24 -top-24 h-96 w-96 rounded-full bg-brand-500/30 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-32 -left-16 h-96 w-96 rounded-full bg-violet-500/20 blur-3xl" />
        <div className="relative flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/10 ring-1 ring-white/20 backdrop-blur"><Icon name="spark" className="h-5 w-5" /></div>
          <span className="text-xl font-semibold tracking-tight">{p.org_short_name}</span>
        </div>
        <div className="relative max-w-md">
          <h2 className="text-4xl font-semibold leading-tight tracking-tight">Ask your organisation anything.<br /><span className="bg-gradient-to-r from-brand-300 to-violet-300 bg-clip-text text-transparent">Securely.</span></h2>
          <ul className="mt-8 space-y-4">
            {POINTS.map(([icon, text]) => (
              <li key={text} className="flex items-start gap-3 text-sm text-slate-300">
                <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-white/10 ring-1 ring-white/10"><Icon name={icon} className="h-3.5 w-3.5" /></span>{text}
              </li>))}
          </ul>
        </div>
        <p className="relative text-xs text-slate-400">{p.org_name}{p.org_tagline ? ` - ${p.org_tagline}` : ""}</p>
      </div>
      <div className="flex items-center justify-center p-8">
        <div className="w-full max-w-sm animate-fadeUp">
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">{title}</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}
