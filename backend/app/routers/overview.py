"""Read-only summaries for the organisation explorer and the home dashboard.

Nothing here widens access: the explorer shows the same units and departments as /org/tree, activity figures follow
the activity-log rules (own, department, unit or organisation) and are counts only, and document counts are given only
for what the caller could list anyway."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .. import db
from ..access import subtree
from ..deps import CurrentUser, get_current_user
from ..ingest import own_dept_level
from ..policy import Role
from .notifications import _cowork_waiting
from .org import tree as org_tree

router = APIRouter(tags=["overview"])

DAYS = 14


def managed_departments(conn, user: CurrentUser) -> list:
    """Ids of the departments the caller manages."""
    r = user.row
    if user.role is Role.HQ:
        rows = conn.execute("SELECT id FROM departments").fetchall()
    elif user.role is Role.DIRECTOR:
        rows = conn.execute("SELECT id FROM departments WHERE branch_id = ANY(%s::uuid[])",
                            (list(subtree(conn, r["branch_id"])),)).fetchall()
    elif user.role is Role.HOD:
        return [r["dept_id"]]
    else:
        return []
    return [x["id"] for x in rows]


@router.get("/org/explore")
def explore(user: CurrentUser = Depends(get_current_user)):
    """The caller's part of the organisation with heads, head counts, projects and (where managed) document counts."""
    units = org_tree(user)
    unit_ids = [u["id"] for u in units]
    dept_ids = [d["id"] for u in units for d in u["departments"]]
    with db.connection() as conn:
        managed = {str(i) for i in managed_departments(conn, user)}
        heads: dict = {}
        for r in conn.execute(
                "SELECT role, branch_id, dept_id, COALESCE(full_name, username) AS name FROM users WHERE is_active AND "
                "((role = 'hod' AND dept_id = ANY(%s::uuid[])) OR (role = 'director' AND branch_id = ANY(%s::uuid[]))) "
                "ORDER BY name", (dept_ids, unit_ids)).fetchall():
            heads.setdefault(str(r["dept_id"] if r["role"] == "hod" else r["branch_id"]), []).append(r["name"])
        for u in units:                                  # the headquarters unit is headed by the headquarters accounts
            if u["kind"] == "headquarters" and u["parent_id"] is None and str(u["id"]) not in heads:
                heads[str(u["id"])] = [r["name"] for r in conn.execute(
                    "SELECT COALESCE(full_name, username) AS name FROM users WHERE role = 'hq' AND is_active "
                    "ORDER BY created_at").fetchall()]
        staff = {str(r["dept_id"]): r["n"] for r in conn.execute(
            "SELECT dept_id, count(*) AS n FROM users WHERE is_active AND dept_id = ANY(%s::uuid[]) GROUP BY dept_id",
            (dept_ids,)).fetchall()}
        docs = {str(r["dept_id"]): r["n"] for r in conn.execute(
            "SELECT dept_id, count(*) AS n FROM documents WHERE dept_id = ANY(%s::uuid[]) GROUP BY dept_id",
            (dept_ids,)).fetchall()}
        projects: dict = {}
        for r in conn.execute(
                "SELECT p.id, p.name, p.external_id, x.dept_id, (x.dept_id = p.owner_dept_id) AS owner, "
                "(SELECT count(*) FROM project_departments q WHERE q.project_id = p.id) AS partners "
                "FROM (SELECT id AS project_id, owner_dept_id AS dept_id FROM projects "
                "      UNION SELECT project_id, dept_id FROM project_departments) x "
                "JOIN projects p ON p.id = x.project_id WHERE x.dept_id = ANY(%s::uuid[]) ORDER BY p.name",
                (dept_ids,)).fetchall():
            projects.setdefault(str(r["dept_id"]), []).append(
                {"id": r["id"], "name": r["name"], "reference": r["external_id"], "owner": r["owner"],
                 "partners": r["partners"]})
    return [{"id": u["id"], "name": u["name"], "kind": u["kind"], "code": u["code"], "parent_id": u["parent_id"],
             "town": u.get("town"), "about": u.get("about"),
             "heads": heads.get(str(u["id"]), []),
             "departments": [{"id": d["id"], "name": d["name"], "about": d.get("about"),
                              "heads": heads.get(str(d["id"]), []),
                              "people": staff.get(str(d["id"]), 0), "projects": projects.get(str(d["id"]), []),
                              "documents": docs.get(str(d["id"]), 0) if str(d["id"]) in managed else None}
                             for d in u["departments"]]} for u in units]


@router.get("/dashboard")
def dashboard(user: CurrentUser = Depends(get_current_user)):
    r = user.row
    with db.connection() as conn:
        wide = user.role is Role.HQ or (r["dept_id"] is not None and conn.execute(
            "SELECT 1 FROM departments WHERE id = %s AND audit_wide", (r["dept_id"],)).fetchone() is not None)
        # whose questions are counted: the same people whose activity-log entries the caller may read
        if wide:
            scope, who, args = "organisation", "true", []
        elif user.role is Role.DIRECTOR:
            scope, who, args = "unit", "u.branch_id = ANY(%s::uuid[])", [list(subtree(conn, r["branch_id"]))]
        elif user.role is Role.HOD:
            scope, who, args = "department", "u.dept_id = %s", [r["dept_id"]]
        else:
            scope, who, args = "own", "u.id = %s", [r["id"]]
        asked = f"FROM audit_log a JOIN users u ON u.id = a.user_id WHERE a.action = 'query' AND {who}"
        activity = conn.execute(
            f"SELECT to_char(day, 'YYYY-MM-DD') AS day, COALESCE(n, 0) AS questions "
            f"FROM generate_series(current_date - {DAYS - 1}, current_date, interval '1 day') AS day "
            f"LEFT JOIN (SELECT a.at::date AS d, count(*) AS n {asked} AND a.at >= current_date - {DAYS - 1} "
            f"           GROUP BY 1) q ON q.d = day::date ORDER BY day", args).fetchall()
        outcomes = conn.execute(
            f"SELECT a.detail->>'status' AS status, count(*) AS count {asked} AND a.at >= now() - interval '30 days' "
            f"AND a.detail->>'status' <> 'smalltalk' GROUP BY 1 ORDER BY 2 DESC", args).fetchall()

        managed = managed_departments(conn, user)
        if user.role is Role.EMPLOYEE:
            levels = conn.execute(
                "SELECT max_level AS level, count(*) AS count FROM documents d WHERE d.dept_id = %s AND "
                "(d.max_level <= %s OR d.project_id IN (SELECT project_id FROM project_members WHERE user_id = %s "
                "AND (role = 'pi' OR cleared))) GROUP BY 1 ORDER BY 1",
                (r["dept_id"], own_dept_level(r).name.lower(), r["id"])).fetchall()
        else:
            levels = conn.execute("SELECT max_level AS level, count(*) AS count FROM documents "
                                  "WHERE dept_id = ANY(%s::uuid[]) GROUP BY 1 ORDER BY 1", (managed,)).fetchall()

        count = lambda query, params=(): conn.execute(query, params).fetchone()["n"]
        pending = {"my_requests": count("SELECT count(*) AS n FROM access_requests WHERE requester_id = %s "
                                        "AND status = 'open'", (r["id"],)),
                   "access_requests": 0, "cowork": _cowork_waiting(conn, user), "account_requests": 0}
        if user.role is not Role.EMPLOYEE:
            pending["access_requests"] = count(
                "SELECT count(*) AS n FROM access_requests WHERE status = 'open' AND target_dept_id = ANY(%s::uuid[])",
                (managed,))
            pending["account_requests"] = count(
                "SELECT count(*) AS n FROM account_requests WHERE status = 'open'"
                + ("" if user.role is Role.HQ else " AND requested_by = %s"),
                () if user.role is Role.HQ else (r["id"],))
        totals = None
        if user.role is not Role.EMPLOYEE:
            totals = {"departments": len(managed),
                      "people": count("SELECT count(*) AS n FROM users WHERE is_active" +
                                      ("" if user.role is Role.HQ else " AND dept_id = ANY(%s::uuid[])"),
                                      () if user.role is Role.HQ else (managed,)),
                      "projects": count("SELECT count(*) AS n FROM projects" +
                                        ("" if user.role is Role.HQ else " WHERE owner_dept_id = ANY(%s::uuid[])"),
                                        () if user.role is Role.HQ else (managed,))}
        recent = conn.execute(
            "SELECT s.id AS session_id, s.created_at AS at, "
            "COALESCE(s.title, (SELECT content FROM chat_messages m WHERE m.session_id = s.id AND m.role = 'user' "
            " ORDER BY m.created_at LIMIT 1)) AS title "
            "FROM chat_sessions s WHERE s.user_id = %s ORDER BY s.created_at DESC LIMIT 5", (r["id"],)).fetchall()
    return {"scope": scope, "activity": activity, "outcomes": outcomes, "documents_by_level": levels,
            "pending": pending, "totals": totals, "recent": recent}
