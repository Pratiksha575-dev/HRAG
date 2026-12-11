import { useEffect, useMemo, useRef, useState } from "react";
import * as api from "../api";
import BranchStrip from "../components/BranchStrip";
import { childMap, groupsOf, type Group } from "../components/orgshape";
import Sheet from "../components/Sheet";
import { Badge, Button, Card, Empty, ErrorBox, Icon, Input, Select, Skeleton, errMsg, unitKindLabel } from "../components/ui";
import type { Go, Intent } from "../nav";
import { useProfile } from "../profile";

type Unit = api.ExploreUnit;
type Sort = "name" | "people" | "projects";

const n = (x: number, word: string) => `${x} ${word.toLowerCase()}${x === 1 ? "" : "s"}`;
const sum = (list: Unit[]) => ({
  units: list.length,
  departments: list.reduce((a, u) => a + u.departments.length, 0),
  people: list.reduce((a, u) => a + u.departments.reduce((b, d) => b + d.people, 0), 0),
  projects: list.reduce((a, u) => a + u.departments.reduce((b, d) => b + d.projects.filter(x => x.owner).length, 0), 0),
});
const SORTS: Record<Sort, (a: api.ExploreDept, b: api.ExploreDept) => number> = {
  name: (a, b) => a.name.localeCompare(b.name),
  people: (a, b) => b.people - a.people || a.name.localeCompare(b.name),
  projects: (a, b) => b.projects.length - a.projects.length || a.name.localeCompare(b.name),
};

/** Departments as tiles of one size, so a unit with four reads the same way as a unit with forty. */
function DeptTiles({ departments, colour, mine, onOpen }: { departments: api.ExploreDept[]; colour: string; mine?: string | null; onOpen: (id: string) => void }) {
  return (
    <ul className="grid gap-2 [grid-template-columns:repeat(auto-fill,minmax(min(100%,11rem),1fr))]">
      {departments.map(d => (
        <li key={d.id}>
          <button onClick={() => onOpen(d.id)} title={`${d.name}: ${n(d.people, "member")}, ${n(d.projects.length, "project")}`}
            className={`flex h-[5.5rem] w-full flex-col justify-between rounded border border-l-4 p-2.5 text-left transition-colors hover:bg-brand-50 ${d.id === mine ? "border-mark bg-brand-50" : "border-slate-200 bg-surface hover:border-brand-400"}`}
            style={{ borderLeftColor: colour }}>
            <span className="line-clamp-2 text-[13px] font-medium leading-snug text-slate-800">{d.name}</span>
            <span className="flex items-center justify-between gap-2 text-[11px] text-slate-500">
              <span className="truncate">{d.people} people | {n(d.projects.length, "project")}</span>
              {d.id === mine && <span className="shrink-0 font-semibold text-slate-900">yours</span>}
            </span>
          </button>
        </li>))}
    </ul>);
}

/** The chosen unit: who heads it, and its departments with a box to narrow them down and a choice of order. */
function UnitPanel({ title, code, note, about, colour, departments, mine, sort, onSort, onOpen }: {
  title: string; code?: string | null; note: string; about?: string | null; colour: string; departments: api.ExploreDept[]; mine?: string | null;
  sort: Sort; onSort: (s: Sort) => void; onOpen: (id: string) => void;
}) {
  const p = useProfile();
  const [find, setFind] = useState("");
  const word = p.unit_department.toLowerCase();
  const needle = find.trim().toLowerCase();
  const hit = (text: string) => text.toLowerCase().includes(needle);
  const shown = departments.filter(d => !needle || hit(d.name) || d.heads.some(hit) || d.projects.some(j => hit(j.name) || hit(j.reference ?? ""))).sort(SORTS[sort]);
  return (
    <section className="rounded-xl border border-slate-200 border-t-4 bg-surface p-4" style={{ borderTopColor: colour }} aria-label={title}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h4 className="font-display text-lg leading-snug text-slate-900">{title}</h4>
          <p className="text-xs text-slate-600">{note}</p>
          <p className="mt-0.5 text-[11px] text-slate-500">{n(departments.length, word)} | {departments.reduce((a, d) => a + d.people, 0)} people | {n(departments.reduce((a, d) => a + d.projects.filter(x => x.owner).length, 0), "project")} led here</p>
        </div>
        {code && <span className="shrink-0 rounded px-1.5 py-0.5 font-mono text-[11px] text-white" style={{ backgroundColor: colour }}>{code}</span>}
      </div>
      {about && <p className="mt-2 max-w-3xl whitespace-pre-line border-t border-slate-200 pt-2 text-[13px] leading-relaxed text-slate-700">{about}</p>}
      {departments.length > 1 && (
        <div className="mt-3 flex flex-wrap items-center gap-2">
          <Input className="!w-auto min-w-0 flex-1 basis-48" placeholder={`Find a ${word} here`} aria-label={`Find a ${word} in ${title}`} value={find} onChange={e => setFind(e.target.value)} />
          <Select aria-label={`Order of the ${word}s`} value={sort} onChange={e => onSort(e.target.value as Sort)}>
            <option value="name">By name</option>
            <option value="people">Most people first</option>
            <option value="projects">Most projects first</option>
          </Select>
        </div>)}
      <div className="mt-3">
        {!departments.length ? <p className="text-sm text-slate-400">No {word}s yet.</p>
          : !shown.length ? <Empty icon="search" text={`No ${word} here matches "${find}".`} />
          : <DeptTiles departments={shown} colour={colour} mine={mine} onOpen={onOpen} />}
      </div>
    </section>);
}

/** The units under a head, named by what they are (in the organisation's own word), or "units" when mixed. */
function unitsWord(p: Record<string, string>, group: { head: Unit; units: Unit[] }): string {
  const under = group.units.filter(u => u.id !== group.head.id);
  const kinds = new Set(under.map(u => u.kind));
  const word = kinds.size === 1 ? (p[`unit_${[...kinds][0]}`] ?? "unit").toLowerCase() : "unit";
  return under.length === 1 ? word : /[^aeiou]y$/.test(word) ? word.slice(0, -1) + "ies" : word + "s";
}

/** The organisation as a map: a row of its top branches, the units of the chosen one as a list, the departments of the
 *  chosen unit beside it, and a panel for one department. Shows exactly what the server returns for this person. */
export default function Explorer({ me, go, intent }: { me: api.Me; go: Go; intent: Intent | null }) {
  const p = useProfile();
  const [units, setUnits] = useState<Unit[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [at, setAt] = useState<string | null>(null);              // chosen top branch
  const [chosen, setChosen] = useState<string | null>(null);      // chosen unit inside it
  const [open, setOpen] = useState<string | null>(null);          // department shown in the side panel
  const [find, setFind] = useState("");
  const [sort, setSort] = useState<Sort>("name");
  const panel = useRef<HTMLDivElement>(null);

  useEffect(() => { api.get<Unit[]>("/org/explore").then(setUnits).catch(e => setErr(errMsg(e))); }, []);

  const groups = useMemo(() => groupsOf(units ?? []).filter(g => !g.own || g.head.departments.length > 0), [units]);
  const kids = useMemo(() => childMap(units ?? []), [units]);
  const groupOfUnit = (id: string) => groups.find(g => g.units.some(u => u.id === id));

  useEffect(() => {
    if (!units?.length) return;
    const holding = (dept: string) => units.find(u => u.departments.some(d => d.id === dept));
    const show = (unit: string) => { setAt(groupOfUnit(unit)?.id ?? null); setChosen(unit); setFind(""); };
    if (intent?.dept && holding(intent.dept)) { show(holding(intent.dept)!.id); setOpen(intent.dept); return; }
    if (intent?.unit && groupOfUnit(intent.unit)) { show(intent.unit); setOpen(null); return; }
    if (!at) {
      const mine = me.dept_id ? holding(me.dept_id)?.id : units.find(u => u.name === me.unit_name)?.id;
      if (mine && groupOfUnit(mine)) show(mine);
      else setAt((groups.find(g => !g.own) ?? groups[0])?.id ?? null);
    }
  }, [units, intent?.n]);

  if (err) return <ErrorBox msg={err} />;
  if (!units) return <Card><Skeleton rows={8} /></Card>;
  if (!units.length) return <Card><Empty icon="org" text="There is no organisation to show yet." /></Card>;

  const word = p.unit_department.toLowerCase();
  const root = (kids.get("") ?? [])[0];
  const showRoot = (kids.get("") ?? []).length === 1 && root.kind === "headquarters" && (kids.get(root.id)?.length ?? 0) > 0;
  const group = groups.find(g => g.id === at) ?? groups[0];
  const nameOf = (g: Group<Unit>) => g.own ? `${unitKindLabel(p, g.head.kind)} ${word}s` : g.head.name;
  const headRole = (u: Unit) => p[`role_director_${u.kind}`] ?? p.role_director;
  const headLine = (u: Unit) => u.heads.length ? `${headRole(u)}: ${u.heads.join(", ")}` : "No head assigned";

  // a branch head with no departments of its own is already described by the line above the list
  const list = group ? group.units.filter(u => u.departments.length || u.id !== group.head.id) : [];
  const current = list.find(u => u.id === chosen) ?? list.find(u => u.departments.some(d => d.id === me.dept_id)) ?? list[0];
  const depth = (u: Unit) => {
    let steps = 0;
    for (let x: Unit | undefined = u; x && x.id !== group.head.id && steps < 6; steps++) { const up: string | null = x.parent_id; x = units.find(y => y.id === up); }
    return Math.max(0, steps - 1);
  };
  const choose = (id: string) => {
    setChosen(id);
    // on a narrow window the departments sit below the list, so bring them into view
    if (window.matchMedia("(max-width: 767px)").matches) requestAnimationFrame(() => panel.current?.scrollIntoView({ block: "start", behavior: "smooth" }));
  };

  // searching looks through every branch, not only the chosen one
  const needle = find.trim().toLowerCase();
  const hit = (text: string) => text.toLowerCase().includes(needle);
  const matches = !needle ? [] : groups.flatMap(g => g.units.map(u => {
    const unitHit = hit(u.name) || hit(u.code ?? "") || (needle.length > 3 && hit(u.about ?? ""));
    const departments = unitHit ? u.departments : u.departments.filter(d => hit(d.name) || (needle.length > 3 && hit(d.about ?? "")) || d.heads.some(hit) || d.projects.some(j => hit(j.name) || hit(j.reference ?? "")));
    return departments.length || unitHit ? { g, u, departments } : null;
  })).filter(Boolean) as { g: Group<Unit>; u: Unit; departments: api.ExploreDept[] }[];

  const picked = units.flatMap(u => u.departments.map(d => ({ u, d }))).find(x => x.d.id === open);
  const total = sum(units);
  const kindsShown = new Set(groups.filter(g => !g.own).map(g => g.head.kind));
  const allTitle = kindsShown.size === 1 ? `All ${unitKindLabel(p, [...kindsShown][0]).toLowerCase()}s` : "All branches";

  return (
    <div className="space-y-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="min-w-0">
          {showRoot && <><h2 className="truncate font-display text-lg text-slate-900" title={root.name}>{root.name}</h2>
            {!!root.heads.length && <p className="truncate text-xs text-slate-500" title={root.heads.join(", ")}>Headed by {root.heads.join(", ")}</p>}</>}
          <p className="text-xs text-slate-500">{n(total.departments, word)} | {total.people} people | {n(total.projects, "project")}</p>
        </div>
        <div className="relative w-full sm:w-80">
          <span className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400"><Icon name="search" /></span>
          <Input className="!pl-9" placeholder={`Find a ${word}, unit, topic or project`} aria-label="Search the organisation" value={find} onChange={e => setFind(e.target.value)} />
        </div>
      </div>

      {groups.length > 1 && !needle && (
        <BranchStrip label="Branches of the organisation" allTitle={allTitle} value={group?.id} onChange={setAt}
          items={groups.map(g => ({ id: g.id, code: g.own ? g.head.code ?? "HQ" : g.head.code ?? g.head.name.slice(0, 3).toUpperCase(), name: nameOf(g), note: n(sum(g.units).departments, word), colour: g.colour }))} />)}

      {group && !needle && (() => {
        const t = sum(group.units);
        return (
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 border-l-4 bg-surface px-4 py-3" style={{ borderLeftColor: group.colour }}>
            <div className="min-w-0 flex-1 basis-80">
              <p className="text-[11px] text-slate-500">{unitKindLabel(p, group.head.kind)}{group.head.code ? ` - ${group.head.code}` : ""}</p>
              <h3 className="font-display text-xl text-slate-900">{nameOf(group)}</h3>
              {!group.own && <p className="text-xs text-slate-600">{headLine(group.head)}</p>}
            </div>
            <dl className="flex gap-6 text-center">
              {([[t.units - 1, unitsWord(p, group)], [t.departments, `${word}${t.departments === 1 ? "" : "s"}`],
                [t.people, t.people === 1 ? "person" : "people"], [t.projects, t.projects === 1 ? "project" : "projects"]] as const)
                .filter(([v], i) => v > 0 || i > 0).map(([v, label]) => (
                  <div key={label}><dd className="text-2xl leading-tight text-slate-900">{v}</dd><dt className="text-[11px] text-slate-500">{label}</dt></div>))}
            </dl>
            {group.head.about && <p className="w-full max-w-4xl whitespace-pre-line border-t border-slate-200 pt-2 text-[13px] leading-relaxed text-slate-700">{group.head.about}</p>}
          </div>);
      })()}

      {group && !needle && !current && <Card><Empty icon="org" text={`There is nothing under ${nameOf(group)} yet.`} /></Card>}

      {group && !needle && current && (
        <div className={list.length > 1 ? "grid items-start gap-3 md:grid-cols-[14rem_minmax(0,1fr)] lg:grid-cols-[18rem_minmax(0,1fr)] 2xl:grid-cols-[21rem_minmax(0,1fr)]" : ""}>
          {list.length > 1 && (
            <ul className="space-y-2 md:sticky md:top-0 md:max-h-[calc(100vh-2rem)] md:overflow-y-auto md:pr-1" aria-label={`Units of ${nameOf(group)}`}>
              {list.map(u => {
                const t = sum([u]), on = u.id === current.id;
                return (
                  <li key={u.id} style={{ paddingLeft: depth(u) * 12 }}>
                    <button onClick={() => choose(u.id)} aria-current={on}
                      className={`flex h-[6.25rem] w-full flex-col justify-between rounded border border-l-4 px-3 py-2 text-left transition-colors ${on ? "border-mark bg-brand-50" : "border-slate-200 bg-surface hover:border-brand-400 hover:bg-brand-50"}`}
                      style={{ borderLeftColor: group.colour }}>
                      <span className="flex items-start justify-between gap-2">
                        <span className="line-clamp-2 font-display text-sm leading-snug text-slate-900" title={u.name}>{u.name}</span>
                        {u.code && <span className="shrink-0 rounded px-1.5 font-mono text-[10px] text-white" style={{ backgroundColor: group.colour }}>{u.code}</span>}
                      </span>
                      <span className="block truncate text-xs text-slate-600" title={u.heads.join(", ")}>{u.heads.length ? u.heads.join(", ") : "No head assigned"}</span>
                      <span className="block truncate text-[11px] text-slate-500">{n(t.departments, word)}<span className="md:hidden xl:inline"> | {t.people} people</span> | {n(t.projects, "project")}</span>
                    </button>
                  </li>);
              })}
            </ul>)}
          <div ref={panel} className="min-w-0 scroll-mt-3">
            <UnitPanel key={current.id} title={group.own ? nameOf(group) : current.name} code={group.own ? null : current.code}
              about={group.own || current.id === group.head.id ? null : current.about}
              note={group.own ? `Part of ${current.name}` : headLine(current)} colour={group.colour} departments={current.departments}
              mine={me.dept_id} sort={sort} onSort={setSort} onOpen={setOpen} />
          </div>
        </div>)}

      {needle && !matches.length && <Card><Empty icon="search" text={`Nothing matches "${find}".`} /></Card>}

      {matches.map(({ g, u, departments }) => {
        const parent = u.id !== g.head.id ? units.find(x => x.id === u.parent_id) : undefined;
        return (
          <section key={u.id} className="rounded-xl border border-slate-200 border-t-4 bg-surface p-4" style={{ borderTopColor: g.colour }}>
            <h4 className="font-display text-[15px] leading-snug text-slate-900">{g.own ? nameOf(g) : u.name}</h4>
            <p className="mb-2.5 text-xs text-slate-500">{parent ? `${parent.name} | ` : ""}{g.own ? `Part of ${u.name}` : headLine(u)}</p>
            {departments.length ? <DeptTiles departments={departments} colour={g.colour} mine={me.dept_id} onOpen={setOpen} />
              : <p className="text-xs text-slate-400">No {word}s yet.</p>}
          </section>);
      })}

      {picked && (() => {
        const { u, d } = picked;
        const g = groupOfUnit(u.id);
        return (
          <Sheet label={d.name} colour={g?.colour} onClose={() => setOpen(null)}
            header={<><p className="text-xs text-white/75">{u.name}{d.id === me.dept_id ? " | your " + word : ""}</p>
              <h2 className="mt-1 font-display text-xl">{d.name}</h2>
              <p className="mt-1 text-sm text-white/85">{d.heads.length ? `${p.role_hod}: ${d.heads.join(", ")}` : "No head assigned"}</p></>}>
            {d.about && <p className="whitespace-pre-line text-[13px] leading-relaxed text-slate-700">{d.about}</p>}
            <div className="grid grid-cols-3 gap-2">
              {([["People", d.people], ["Projects", d.projects.length], ["Documents", d.documents ?? "-"]] as const).map(([label, v]) => (
                <div key={label} className="rounded-xl border border-slate-200 bg-surface p-3"><div className="text-2xl leading-tight text-slate-900">{v}</div><div className="text-[11px] text-slate-500">{label}</div></div>))}
            </div>
            <div className="flex flex-wrap gap-2">
              <Button onClick={() => go("chat", { ask: `What is the ${d.name} working on?` })}><Icon name="chat" /> Ask about it</Button>
              <Button variant="ghost" onClick={() => go("upload", { dept: d.id })}><Icon name="doc" /> Open its documents</Button>
              {me.role !== "employee" && <Button variant="ghost" onClick={() => go("admin", { find: d.name })}><Icon name="user" /> Manage its people</Button>}
            </div>
            <div>
              <h3 className="mb-2 border-b border-slate-200 pb-1.5 font-display text-base text-slate-900">Projects</h3>
              {!d.projects.length && <Empty icon="target" text="No projects recorded yet." />}
              <ul className="space-y-2">{d.projects.map(j => (
                <li key={j.id} className="rounded-xl border border-slate-200 bg-surface p-3">
                  <div className="flex flex-wrap items-center gap-1.5">{j.reference && <Badge>{j.reference}</Badge>}<Badge tone={j.owner ? "brand" : "amber"}>{j.owner ? "led here" : "partner"}</Badge>
                    {j.partners > 0 && <span className="text-[11px] text-slate-500">{n(j.partners, "partner")}</span>}</div>
                  <div className="mt-1.5 text-sm font-medium text-slate-800">{j.name}</div>
                  <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1">
                    <button className="inline-flex items-center gap-1.5 text-xs text-brand-700 hover:underline" onClick={() => go("upload", { dept: d.id, project: j.id })}><Icon name="doc" className="h-3.5 w-3.5" /> Open its documents</button>
                    <button className="inline-flex items-center gap-1.5 text-xs text-brand-700 hover:underline" onClick={() => go("chat", { ask: `What is the ${j.name} project about?` })}><Icon name="chat" className="h-3.5 w-3.5" /> Ask about it</button>
                  </div>
                </li>))}</ul>
            </div>
          </Sheet>);
      })()}
    </div>
  );
}
