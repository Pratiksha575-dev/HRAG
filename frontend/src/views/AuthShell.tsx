import React from "react";
import { ProductMark } from "../components/Brand";
import { Emblem, Icon } from "../components/ui";
import { APP_NAME, useProfile } from "../profile";
import { toggleTheme, useDark } from "../theme";

/* What HRAG does. The sign-in screen is about the application; the organisation using it is named quietly below. */
const POINTS = [
  ["doc", "Source-backed answers", "Every answer shows the documents it was drawn from."],
  ["lock", "Role-based access", "What you can read depends on your role, department and permissions."],
  ["share", "Controlled collaboration", "Departments share documents through requests, grants and joint projects."],
  ["server", "Completely on-premises", "No internet needed. Your data never leaves your own network."],
];

export default function AuthShell({ title, subtitle, children }: { title: string; subtitle: string; children: React.ReactNode }) {
  const p = useProfile();
  const dark = useDark();
  return (
    <div className="grid h-full grid-cols-1 lg:grid-cols-[1.15fr_1fr]">
      <div className="on-dark hidden overflow-y-auto bg-ink-900 px-12 py-10 text-white lg:flex lg:flex-col lg:justify-between lg:gap-8">
        <div className="flex items-center gap-4">
          <ProductMark className="h-14 w-14 text-white" />
          <div><div className="font-display text-4xl tracking-wide">{APP_NAME}</div>
            <div className="text-xs text-slate-300">Hierarchical, access-controlled knowledge assistant</div></div>
        </div>
        <div className="max-w-lg">
          <h2 className="font-display text-2xl leading-snug">Shared knowledge, protected boundaries.</h2>
          <div className="mt-4 h-0.5 w-16 bg-mark" />
          <ul className="mt-6 space-y-4">
            {POINTS.map(([icon, head, text]) => (
              <li key={head} className="flex items-start gap-3">
                <span className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded border border-ink-700 text-mark"><Icon name={icon} className="h-4 w-4" /></span>
                <span><span className="block text-sm font-medium">{head}</span><span className="block text-xs leading-relaxed text-slate-300">{text}</span></span>
              </li>))}
          </ul>
        </div>
        <div className="flex items-center justify-between gap-4 text-xs text-slate-400">
          <span>Authorised users only. Activity is recorded.</span>
          {p.org_name && <span className="flex min-w-0 items-center gap-2"><Emblem className="h-6 w-6 text-[9px] text-slate-300" /><span className="truncate" title={p.org_name}>{p.org_short_name}</span></span>}
        </div>
      </div>
      <div className="relative flex items-center justify-center overflow-y-auto p-8">
        <button type="button" onClick={toggleTheme} className="absolute right-4 top-4 flex items-center gap-1.5 rounded border border-slate-200 bg-surface px-2.5 py-1.5 text-xs text-slate-600 hover:border-brand-400">
          <Icon name={dark ? "sun" : "moon"} className="h-3.5 w-3.5" />{dark ? "Light theme" : "Dark theme"}
        </button>
        <div className="w-full max-w-sm animate-fadeUp">
          <div className="mb-5 flex items-center gap-2 lg:hidden"><ProductMark className="h-9 w-9 text-brand-700" /><span className="font-display text-2xl text-slate-900">{APP_NAME}</span></div>
          <h1 className="font-display text-2xl text-slate-900">{title}</h1>
          <p className="mb-6 mt-1 text-sm text-slate-500">{subtitle}</p>
          {children}
        </div>
      </div>
    </div>
  );
}
