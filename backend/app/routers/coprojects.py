"""Joint projects (a project with partner departments): who takes part, what the caller can already read of each
department's share of it, asking for more, and what the caller's own departments give.

Only projects the caller TAKES PART IN are ever listed or accepted: through their own department, through being on the
team, or (Directors) through a department under their unit. A project they have nothing to do with answers 404, so
this cannot be used to find out which projects exist. Access is reported from the permission engine's own scopes."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import access, audit, db
from ..deps import CurrentUser, get_current_user
from ..policy import Role
from .access_requests import LISTING, _public

router = APIRouter(tags=["joint-projects"])


class ProjectRequestIn(BaseModel):
    project_id: UUID
    dept_id: UUID                                   # the department whose share of the project is asked for
    reason: Optional[str] = Field(default=None, max_length=500)


def _joint_projects(conn, user: CurrentUser) -> list:
    """The caller's joint projects: [{id, name, owner, departments: [ids], mine: departments that are theirs}].
    Headquarters reads everything already, so it has nothing to ask for here."""
    if user.role is Role.HQ:
        return []
    managed = access.managed_ids(conn, user.row)
    own = str(user.row["dept_id"]) if user.row["dept_id"] else None
    member_of = {str(r["project_id"]) for r in conn.execute(
        "SELECT project_id FROM project_members WHERE user_id = %s", (user.row["id"],)).fetchall()}
    names = {str(r["id"]): r["name"] for r in conn.execute("SELECT id, name FROM projects").fetchall()}
    out = []
    for pid, info in access.load_projects(conn).items():
        if not info.partner_dept_ids:
            continue
        theirs = {d for d in info.departments if d == own or d in managed}
        if theirs or pid in member_of:
            out.append({"id": pid, "name": names[pid], "owner": info.owner_dept_id,
                        "departments": sorted(info.departments, key=lambda d: d != info.owner_dept_id),
                        "mine": theirs, "managed": theirs & managed})
    return sorted(out, key=lambda p: p["name"].lower())


@router.get("/joint-projects")
def list_joint_projects(user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        projects = _joint_projects(conn, user)
        if not projects:
            return []
        places, _, _ = access.load_org(conn)
        names = access.full_names(conn)
        scopes = access.scopes_for(conn, user.policy_user, places, datetime.now(timezone.utc))
        waiting = {(str(r["project_id"]), str(r["target_dept_id"])) for r in conn.execute(
            "SELECT project_id, target_dept_id FROM access_requests WHERE requester_id = %s AND status = 'open' "
            "AND project_id IS NOT NULL", (user.row["id"],)).fetchall()}
        given = conn.execute(
            "SELECT g.id, g.project_id, g.grantor_dept_id, g.grantee_type, g.grantee_id, g.max_level, g.expires_at, "
            f"COALESCE({access.unit_path_sql('td.branch_id')} || ' / ' || td.name, "
            f"{access.unit_path_sql('tb.id')}, COALESCE(tu.full_name, tu.username)) AS grantee "
            "FROM grants g LEFT JOIN departments td ON g.grantee_type = 'dept' AND td.id = g.grantee_id "
            "LEFT JOIN branches tb ON g.grantee_type = 'branch' AND tb.id = g.grantee_id "
            "LEFT JOIN users tu ON g.grantee_type = 'user' AND tu.id = g.grantee_id "
            "WHERE g.project_id IS NOT NULL AND g.revoked_at IS NULL AND (g.expires_at IS NULL OR g.expires_at > now()) "
            "ORDER BY g.created_at").fetchall()
    out = []
    for p in projects:
        departments = []
        for d in p["departments"]:
            here = [s for s in scopes if s.leaf_id == d and (s.project_ids is None or p["id"] in s.project_ids)]
            granted = [s.max_level for s in here if s.source == "grant"]
            departments.append({
                "id": d, "name": names.get(d, ""), "owner": d == p["owner"], "yours": d in p["mine"],
                "granted_level": max(granted).name.lower() if granted else None,
                "partner_documents": any(s.source == "partner" for s in here),
                "requested": (p["id"], d) in waiting})
        mine = "owner" if p["owner"] in p["mine"] else "partner" if p["mine"] else "member"
        out.append({
            "id": p["id"], "name": p["name"], "your_part": mine, "departments": departments,
            "share_from": [d for d in p["departments"] if d in p["managed"]],
            "shared": [{"grant_id": str(g["id"]), "from": names.get(str(g["grantor_dept_id"]), ""), "to": g["grantee"],
                        "level": g["max_level"], "expires_at": g["expires_at"]} for g in given
                       if str(g["project_id"]) == p["id"] and str(g["grantor_dept_id"]) in p["managed"]]})
    return out


@router.post("/access-requests/project", status_code=201)
def request_project_access(body: ProjectRequestIn, user: CurrentUser = Depends(get_current_user)):
    """Ask another department on one of the caller's joint projects for access to its share of that project."""
    pid, did = str(body.project_id), str(body.dept_id)
    reason = (body.reason or "").strip() or None
    with db.connection() as conn:
        p = next((x for x in _joint_projects(conn, user) if x["id"] == pid), None)
        if not p or did not in p["departments"]:
            raise HTTPException(404, "Project not found among your joint projects")
        if did in p["mine"]:
            raise HTTPException(400, "That department is your own: nothing to request")
        existing = conn.execute(LISTING + "WHERE ar.requester_id = %s AND ar.target_dept_id = %s "
                                "AND ar.project_id = %s AND ar.status = 'open'", (user.row["id"], did, pid)).fetchone()
        if existing:
            return _public(existing, False)
        rid = conn.execute(
            "INSERT INTO access_requests(requester_id, target_dept_id, project_id, question) VALUES (%s,%s,%s,%s) "
            "RETURNING id", (user.row["id"], did, pid, reason)).fetchone()["id"]
        audit.log(conn, str(user.row["id"]), "access_request_create",
                  {"request_id": str(rid), "target_dept_id": did, "project_id": pid})
        return _public(conn.execute(LISTING + "WHERE ar.id = %s", (rid,)).fetchone(), False)
