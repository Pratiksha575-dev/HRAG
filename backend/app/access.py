"""Loads the facts the permission engine needs (unit tree, grants, project teams) from the database.

policy.py stays the only place that DECIDES; this module only gathers its inputs. Everything is read afresh on
each request, so revoking a grant, removing a partner or a team member takes effect immediately."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from typing import Dict, List, Set

from .config import get_settings
from .policy import DeptPlace, Grant, Level, Membership, ProjectInfo, Role, User, effective_scopes


def load_org(conn):
    """(dept_id -> DeptPlace, dept_id -> store schema, dept_id -> "Unit / Department")."""
    units = {str(r["id"]): r for r in conn.execute("SELECT id, parent_id, kind, name FROM branches").fetchall()}
    places: Dict[str, DeptPlace] = {}
    leaves: Dict[str, str] = {}
    names: Dict[str, str] = {}
    for r in conn.execute("SELECT id, branch_id, name, rag_schema FROM departments "
                          "WHERE rag_schema IS NOT NULL").fetchall():
        chain, cur = [], str(r["branch_id"])
        while cur and cur in units and cur not in chain:
            chain.append(cur)
            cur = str(units[cur]["parent_id"]) if units[cur]["parent_id"] else None
        lab = next((u for u in chain if units[u]["kind"] == "laboratory"), None)
        cluster = next((u for u in chain if units[u]["kind"] == "cluster"), None)
        did = str(r["id"])
        places[did] = DeptPlace(tuple(chain), lab, cluster)
        leaves[did] = r["rag_schema"]
        names[did] = f"{units[chain[0]]['name']} / {r['name']}"
    return places, leaves, names


def unit_path_sql(unit_id_column: str) -> str:
    """SQL giving a unit's name after the names of those above it, "Cluster / Laboratory" (headquarters is named only
    for itself); NULL when there is no unit. The column name comes from our own queries, never from a request."""
    return ("(WITH RECURSIVE up AS (SELECT parent_id, kind, name, 1 AS n FROM branches WHERE id = "
            f"{unit_id_column} UNION ALL SELECT b.parent_id, b.kind, b.name, up.n + 1 FROM branches b "
            "JOIN up ON b.id = up.parent_id WHERE up.n < 8) "
            "SELECT string_agg(name, ' / ' ORDER BY n DESC) FROM up WHERE n = 1 OR kind <> 'headquarters')")


def full_names(conn) -> Dict[str, str]:
    """dept_id -> "Cluster / Laboratory / Department", for the screens where access is asked for and given."""
    return {str(r["id"]): r["name"] for r in conn.execute(
        f"SELECT d.id, {unit_path_sql('d.branch_id')} || ' / ' || d.name AS name FROM departments d").fetchall()}


def load_grants(conn, now: datetime) -> List[Grant]:
    """Active grants only; policy.Grant.is_active re-checks expiry/revocation."""
    out = []
    for r in conn.execute(
        "SELECT id, grantor_dept_id, grantee_type, grantee_id, project_id, max_level, expires_at, revoked_at "
        "FROM grants WHERE revoked_at IS NULL AND (expires_at IS NULL OR expires_at > %s)",
        (now,)):
        out.append(Grant(str(r["id"]), str(r["grantor_dept_id"]), r["grantee_type"], str(r["grantee_id"]),
                         Level[r["max_level"].upper()],
                         str(r["project_id"]) if r["project_id"] else None, r["expires_at"], r["revoked_at"]))
    return out


def load_projects(conn) -> Dict[str, ProjectInfo]:
    partners: Dict[str, set] = {}
    for r in conn.execute("SELECT project_id, dept_id FROM project_departments").fetchall():
        partners.setdefault(str(r["project_id"]), set()).add(str(r["dept_id"]))
    return {str(r["id"]): ProjectInfo(str(r["owner_dept_id"]), frozenset(partners.get(str(r["id"]), set())))
            for r in conn.execute("SELECT id, owner_dept_id FROM projects").fetchall()}


def load_memberships(conn, user_id) -> frozenset:
    return frozenset(Membership(str(r["project_id"]), r["role"], r["cleared"]) for r in conn.execute(
        "SELECT project_id, role, cleared FROM project_members WHERE user_id = %s", (user_id,)).fetchall())


def scopes_for(conn, user: User, places, now: datetime) -> list:
    """The user's effective scopes right now (grants, partners and project teams included)."""
    user = replace(user, memberships=load_memberships(conn, user.id))
    return effective_scopes(user, places, load_grants(conn, now), now, get_settings().public_org_wide,
                            load_projects(conn))


def subtree(conn, unit_id) -> Set[str]:
    """The unit and every unit below it."""
    if not unit_id:
        return set()
    rows = conn.execute(
        "WITH RECURSIVE s AS (SELECT id FROM branches WHERE id = %s "
        "UNION SELECT b.id FROM branches b JOIN s ON b.parent_id = s.id) SELECT id FROM s", (unit_id,)).fetchall()
    return {str(r["id"]) for r in rows}


def can_access_dept(conn, actor: dict, dept: dict) -> bool:
    """Management authority over a department (dept: row with id, branch_id): HQ any, a Director every department
    under the headed unit, HOD and employee their own."""
    role = Role(actor["role"])
    if role is Role.HQ:
        return True
    if role is Role.DIRECTOR:
        return str(dept["branch_id"]) in subtree(conn, actor["branch_id"])
    return str(dept["id"]) == str(actor["dept_id"])


def manages(conn, actor: dict, dept_id) -> bool:
    """Management authority over the department with this id (never for employees)."""
    if Role(actor["role"]) is Role.EMPLOYEE:
        return False
    dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (dept_id,)).fetchone()
    return bool(dept) and can_access_dept(conn, actor, dept)


def managed_ids(conn, actor: dict) -> Set[str]:
    """Ids of the departments the actor manages: headquarters all, a Director every department under the headed unit,
    a HOD their own, anyone else none."""
    role = Role(actor["role"])
    if role is Role.HQ:
        rows = conn.execute("SELECT id FROM departments").fetchall()
    elif role is Role.DIRECTOR:
        rows = conn.execute("SELECT id FROM departments WHERE branch_id = ANY(%s::uuid[])",
                            (list(subtree(conn, actor["branch_id"])),)).fetchall()
    elif role is Role.HOD:
        return {str(actor["dept_id"])}
    else:
        return set()
    return {str(r["id"]) for r in rows}


def is_project_confidential(conn, actor: dict, project_id, dept_id) -> bool:
    """Principal Investigator or cleared member of the project, in a department that takes part in it."""
    if project_id is None or str(actor.get("dept_id")) != str(dept_id):
        return False
    return conn.execute(
        "SELECT 1 FROM project_members WHERE project_id = %s AND user_id = %s AND (role = 'pi' OR cleared)",
        (project_id, actor["id"])).fetchone() is not None


def check_partner_sharing(conn, project_id, shareable: bool) -> None:
    """Raises ValueError if "share with project partners" makes no sense for this document."""
    if not shareable:
        raise ValueError("A department-restricted document cannot be shared with project partners")
    if project_id is None or not conn.execute(
            "SELECT 1 FROM project_departments WHERE project_id = %s", (project_id,)).fetchone():
        raise ValueError("Sharing with partners needs a project that has partner departments")
