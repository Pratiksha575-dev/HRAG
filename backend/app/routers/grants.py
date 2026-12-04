"""Revocable grants: an owning department shares its SHAREABLE content with another department, a whole unit
(laboratory, cluster) or one person, optionally limited to one project, capped at a level, optionally expiring.
A Principal Investigator may grant their own project (up to Department level) to individual collaborators.
Scopes are recomputed on every /chat request, so revocation and expiry apply immediately."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import audit, db
from ..access import can_access_dept, subtree
from ..deps import CurrentUser, get_current_user, require_roles
from ..policy import Level, Role

router = APIRouter(prefix="/grants", tags=["grants"])

LevelName = Literal["public", "cluster", "lab", "internal", "confidential"]

LISTING = (
    "SELECT g.id, g.grantor_dept_id, gb.name || ' / ' || gd.name AS grantor, g.grantee_type, g.grantee_id, "
    "COALESCE(tdb.name || ' / ' || td.name, tb.name, COALESCE(tu.full_name, tu.username)) AS grantee, "
    "g.project_id, p.name AS project, "
    "g.max_level, g.expires_at, g.created_by, g.created_at, g.revoked_at, g.revoked_by, "
    "CASE WHEN g.revoked_at IS NOT NULL THEN 'revoked' "
    "     WHEN g.expires_at IS NOT NULL AND g.expires_at <= now() THEN 'expired' ELSE 'active' END AS status "
    "FROM grants g JOIN departments gd ON gd.id = g.grantor_dept_id JOIN branches gb ON gb.id = gd.branch_id "
    "LEFT JOIN departments td ON g.grantee_type = 'dept' AND td.id = g.grantee_id "
    "LEFT JOIN branches tdb ON tdb.id = td.branch_id "
    "LEFT JOIN branches tb ON g.grantee_type = 'branch' AND tb.id = g.grantee_id "
    "LEFT JOIN users tu ON g.grantee_type = 'user' AND tu.id = g.grantee_id "
    "LEFT JOIN projects p ON p.id = g.project_id "
)


class GrantIn(BaseModel):
    grantor_dept_id: UUID
    grantee_type: Literal["dept", "branch", "user"]
    grantee_id: UUID
    project_id: Optional[UUID] = None
    max_level: LevelName = "internal"
    expires_at: Optional[datetime] = None


def _future(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if dt <= datetime.now(timezone.utc):
        raise HTTPException(422, "expires_at must be in the future")
    return dt


def validate_project_for_grantor(conn, project_id, dept_id) -> None:
    ok = conn.execute(
        "SELECT 1 FROM projects p WHERE p.id = %s AND (p.owner_dept_id = %s OR EXISTS "
        "(SELECT 1 FROM project_departments pd WHERE pd.project_id = p.id AND pd.dept_id = %s))",
        (project_id, dept_id, dept_id)).fetchone()
    if not ok:
        raise HTTPException(400, "Project not found, or it does not include the granting department")


def create_grant_row(conn, actor_id, grantor_dept_id, grantee_type, grantee_id, project_id, max_level, expires_at):
    row = conn.execute(
        "INSERT INTO grants(grantor_dept_id, grantee_type, grantee_id, project_id, max_level, expires_at, created_by) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s) RETURNING id", (grantor_dept_id, grantee_type, grantee_id, project_id,
                                                      max_level, expires_at, actor_id)).fetchone()
    audit.log(conn, str(actor_id), "grant_create", {
        "grant_id": str(row["id"]), "grantor_dept_id": str(grantor_dept_id), "grantee_type": grantee_type,
        "grantee_id": str(grantee_id), "project_id": str(project_id) if project_id else None,
        "max_level": max_level, "expires_at": expires_at.isoformat() if expires_at else None})
    return row["id"]


def _is_pi_grant(conn, user: CurrentUser, body: GrantIn) -> bool:
    """A Principal Investigator sharing their own project with one person, up to Department level."""
    return (body.grantee_type == "user" and body.project_id is not None
            and str(user.row["dept_id"]) == str(body.grantor_dept_id)
            and Level[body.max_level.upper()] <= Level.INTERNAL
            and conn.execute("SELECT 1 FROM project_members WHERE project_id = %s AND user_id = %s AND role = 'pi'",
                             (body.project_id, user.row["id"])).fetchone() is not None)


@router.post("", status_code=201)
def create_grant(body: GrantIn, user: CurrentUser = Depends(get_current_user)):
    expires = _future(body.expires_at)
    with db.connection() as conn:
        dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (body.grantor_dept_id,)).fetchone()
        if not dept:
            raise HTTPException(404, "Granting department not found")
        manager = user.role is not Role.EMPLOYEE and can_access_dept(conn, user.row, dept)
        if not manager and not _is_pi_grant(conn, user, body):
            raise HTTPException(403, "You cannot grant access to this department's content")
        table = {"dept": "departments", "branch": "branches", "user": "users"}[body.grantee_type]
        if not conn.execute(f"SELECT 1 FROM {table} WHERE id = %s", (body.grantee_id,)).fetchone():
            raise HTTPException(404, "Grantee not found")
        if body.grantee_type == "dept" and str(body.grantee_id) == str(body.grantor_dept_id):
            raise HTTPException(400, "A department cannot grant to itself")
        if body.grantee_type == "user" and conn.execute(
                "SELECT 1 FROM users WHERE id = %s AND dept_id = %s", (body.grantee_id, body.grantor_dept_id)).fetchone():
            raise HTTPException(400, "That person belongs to the department: use clearance or the project team instead")
        if body.project_id is not None:
            validate_project_for_grantor(conn, body.project_id, body.grantor_dept_id)
        gid = create_grant_row(conn, user.row["id"], body.grantor_dept_id, body.grantee_type, body.grantee_id,
                               body.project_id, body.max_level, expires)
        return conn.execute(LISTING + "WHERE g.id = %s", (gid,)).fetchone()


def _units_of(conn, unit_id) -> list:
    """The unit and every unit above it: a grant to any of them reaches the people below."""
    if not unit_id:
        return []
    rows = conn.execute(
        "WITH RECURSIVE up AS (SELECT id, parent_id FROM branches WHERE id = %s "
        "UNION SELECT b.id, b.parent_id FROM branches b JOIN up ON b.id = up.parent_id) SELECT id FROM up",
        (unit_id,)).fetchall()
    return [str(r["id"]) for r in rows]


def received_by(conn, user: CurrentUser):
    """(condition, parameters) on LISTING for the grants that give this person something: to them, to their
    department, or to a unit they belong to."""
    r = user.row
    return ("((g.grantee_type = 'user' AND g.grantee_id = %(me)s) "
            "OR (g.grantee_type = 'dept' AND g.grantee_id = %(own)s) "
            "OR (g.grantee_type = 'branch' AND g.grantee_id = ANY(%(chain)s::uuid[])))",
            {"me": r["id"], "own": r["dept_id"], "chain": _units_of(conn, r["branch_id"])})


def concerning(conn, user: CurrentUser):
    """(condition, parameters) on LISTING for every grant that is this person's business: what they receive and, for
    management, what their departments give or their people receive. Headquarters: every grant."""
    if user.role is Role.HQ:
        return "true", {}
    where, args = received_by(conn, user)
    if user.role is Role.DIRECTOR:
        args["u"] = list(subtree(conn, user.row["branch_id"]))
        where = (f"({where} OR gd.branch_id = ANY(%(u)s::uuid[]) OR td.branch_id = ANY(%(u)s::uuid[]) "
                 "OR tu.branch_id = ANY(%(u)s::uuid[]) "
                 "OR (g.grantee_type = 'branch' AND g.grantee_id = ANY(%(u)s::uuid[])))")
    elif user.role is Role.HOD:
        where = f"({where} OR g.grantor_dept_id = %(own)s OR tu.dept_id = %(own)s)"
    return where, args


ACTIVE = " AND g.revoked_at IS NULL AND (g.expires_at IS NULL OR g.expires_at > now())"


@router.get("")
def list_grants(active_only: bool = False,
                user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD))):
    with db.connection() as conn:
        where, args = concerning(conn, user)
        return conn.execute(LISTING + f"WHERE {where}{ACTIVE if active_only else ''} ORDER BY g.created_at DESC",
                            args).fetchall()


@router.get("/received")
def list_received(user: CurrentUser = Depends(get_current_user)):
    """Anyone: what has been shared with them, including what has since been revoked or has expired."""
    if user.role is Role.HQ:
        return []                                        # headquarters reads everything without being given it
    with db.connection() as conn:
        where, args = received_by(conn, user)
        return conn.execute(LISTING + f"WHERE {where} ORDER BY g.created_at DESC", args).fetchall()


@router.post("/{grant_id}/revoke")
def revoke_grant(grant_id: UUID, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        g = conn.execute("SELECT g.id, g.revoked_at, g.created_by, d.id AS dept_id, d.branch_id FROM grants g "
                         "JOIN departments d ON d.id = g.grantor_dept_id WHERE g.id = %s FOR UPDATE OF g",
                         (grant_id,)).fetchone()
        if not g:
            raise HTTPException(404, "Grant not found")
        manager = user.role is not Role.EMPLOYEE and can_access_dept(
            conn, user.row, {"id": g["dept_id"], "branch_id": g["branch_id"]})
        if not manager and str(g["created_by"]) != str(user.row["id"]):
            raise HTTPException(403, "Only the granting department's management (or whoever created it) can revoke")
        if g["revoked_at"] is not None:
            raise HTTPException(409, "Grant is already revoked")
        conn.execute("UPDATE grants SET revoked_at = now(), revoked_by = %s WHERE id = %s",
                     (user.row["id"], grant_id))
        audit.log(conn, str(user.row["id"]), "grant_revoke", {"grant_id": str(grant_id)})
        return conn.execute(LISTING + "WHERE g.id = %s", (grant_id,)).fetchone()
