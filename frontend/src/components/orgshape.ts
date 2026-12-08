/* Shared reading of the unit tree: which units sit at the top, what hangs under each, and a colour per top branch,
 * so a cluster looks the same in the explorer, the pickers and the administration tree. */

export interface UnitLike { id: string; name: string; parent_id: string | null; kind: string; code?: string | null; departments: { id: string; name: string }[] }

/** Muted, print-like hues; white text is readable on every one of them in both themes. */
export const HUES = ["#14284b", "#1f6f5c", "#8a5a12", "#7a2e3a", "#2f5597", "#5b4a8a", "#356b2c", "#8c4a1e", "#1d6a7a", "#6b3f6e"];

export function childMap<T extends UnitLike>(units: T[]): Map<string, T[]> {
  const ids = new Set(units.map(u => u.id));
  const by = new Map<string, T[]>();
  units.forEach(u => { const k = u.parent_id && ids.has(u.parent_id) ? u.parent_id : ""; by.set(k, [...(by.get(k) ?? []), u]); });
  return by;
}

/** A unit's name after those of the units above it, "Cluster / Laboratory" (headquarters only for itself). */
export function pathOf<T extends UnitLike>(unit: T, units: T[]): string {
  const names = [unit.name];
  for (let up = units.find(u => u.id === unit.parent_id); up && up.kind !== "headquarters" && names.length < 8;
    up = units.find(u => u.id === up!.parent_id)) names.unshift(up.name);
  return names.join(" / ");
}

/** The unit and everything below it, top first. */
export function below<T extends UnitLike>(unit: T, kids: Map<string, T[]>, seen = new Set<string>()): T[] {
  if (seen.has(unit.id)) return [];
  seen.add(unit.id);
  return [unit, ...(kids.get(unit.id) ?? []).flatMap(c => below(c, kids, seen))];
}

export interface Group<T> { id: string; head: T; units: T[]; own: boolean; colour: string }

/** The top branches. When the headquarters is visible, each unit directly under it is a branch and the headquarters'
 *  own departments form one more (`own`); otherwise each visible top unit is a branch. */
export function groupsOf<T extends UnitLike>(units: T[]): Group<T>[] {
  const kids = childMap(units);
  const out: Group<T>[] = [];
  const add = (head: T, list: T[], own: boolean) => out.push({ id: own ? `${head.id}:own` : head.id, head, units: list, own, colour: HUES[out.length % HUES.length] });
  for (const root of kids.get("") ?? []) {
    const children = kids.get(root.id) ?? [];
    if (root.kind === "headquarters" && children.length) {
      add(root, [root], true);                       // may be empty: screens that list departments leave it out
      children.forEach(c => add(c, below(c, kids), false));
    } else add(root, below(root, kids), false);
  }
  return out;
}

/** unit id -> the colour of its branch (the headquarters itself takes the first hue). */
export function colourOf<T extends UnitLike>(units: T[]): (id: string) => string {
  const map = new Map<string, string>();
  groupsOf(units).forEach(g => g.units.forEach(u => map.set(u.id, g.colour)));
  return id => map.get(id) ?? HUES[0];
}
