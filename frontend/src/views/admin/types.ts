import * as api from "../../api";

export interface User { id: string; username: string; full_name: string | null; designation: string | null; role: api.Role; branch_id: string | null; dept_id: string | null; is_active: boolean; clearance: string | null }
export interface Project { id: string; external_id: string | null; name: string; owner_dept_id: string; participant_dept_ids: string[] }
export interface Member { user_id: string; role: "pi" | "member"; cleared: boolean; username: string; full_name: string | null; department: string | null }
/** Run a change, report the outcome and reload. */
export type Run = (f: () => Promise<unknown>, msg: string) => Promise<void>;

export const deptLabels = (tree: api.Branch[]) => new Map(tree.flatMap(b => b.departments.map(d => [d.id, `${b.name} / ${d.name}`] as const)));
