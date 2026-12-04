"""Projects: owned by one department, optionally with partner departments anywhere in the organisation, and a team
(Principal Investigator and members). A department becomes a partner through cowork.py: at once when the caller
manages both sides, otherwise by invitation."""
from __future__ import annotations

from typing import List, Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import errors, sql
from pydantic import BaseModel, Field

from .. import audit, db, projects_service
from ..access import manages, subtree
from ..deps import CurrentUser, get_current_user, require_roles
from ..policy import Role
from .cowork import end_partnership, invite_or_add

router = APIRouter(prefix="/projects", tags=["projects"])

COLS = "p.id, p.external_id, p.name, p.description, p.owner_dept_id, p.created_at"
MANAGERS = (Role.HQ, Role.DIRECTOR, Role.HOD)


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    owner_dept_id: UUID
    external_id: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = Field(default=None, max_length=2000)
    participant_dept_ids: List[UUID] = []


class ProjectPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=200)
    external_id: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = Field(default=None, max_length=2000)


class PartnerIn(BaseModel):
    dept_id: UUID


class MemberIn(BaseModel):
    user_id: UUID
    role: Literal["pi", "member"] = "member"
    cleared: bool = False


def _with_participants(conn, rows):
    ids = [r["id"] for r in rows]
    parts: dict = {}
    if ids:
        for r in conn.execute("SELECT project_id, dept_id FROM project_departments "
                              "WHERE project_id = ANY(%s)", (ids,)):
            parts.setdefault(r["project_id"], []).append(r["dept_id"])
    return [{**r, "participant_dept_ids": parts.get(r["id"], [])} for r in rows]


def _project(conn, project_id):
    row = conn.execute(f"SELECT {COLS} FROM projects p WHERE p.id = %s", (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return _with_participants(conn, [row])[0]


def _manages(conn, user: CurrentUser, dept_id) -> bool:
    return manages(conn, user.row, dept_id)


def _is_pi(conn, user: CurrentUser, project_id) -> bool:
    return conn.execute("SELECT 1 FROM project_members WHERE project_id = %s AND user_id = %s AND role = 'pi'",
                        (project_id, user.row["id"])).fetchone() is not None


@router.post("", status_code=201)
def create_project(body: ProjectIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Partner departments the caller manages join at once; any other named one is invited and has to accept."""
    wanted = [d for d in dict.fromkeys(body.participant_dept_ids) if d != body.owner_dept_id]
    with db.connection() as conn:
        if wanted and conn.execute("SELECT count(*) AS n FROM departments WHERE id = ANY(%s)",
                                   (wanted,)).fetchone()["n"] != len(wanted):
            raise HTTPException(404, "A participant department was not found")
        direct = [d for d in wanted if _manages(conn, user, d)]
    try:
        created = projects_service.create_project(
            user.row, body.name, body.owner_dept_id, body.external_id, body.description, direct)
    except projects_service.ProjectError as e:
        raise HTTPException(e.status, e.message)
    invited = [d for d in wanted if d not in direct]
    if invited:
        with db.connection() as conn:
            project = {"id": created["id"], "owner_dept_id": created["owner_dept_id"]}
            for dept_id in invited:
                invite_or_add(conn, user.row, project, dept_id)
    return {**created, "invited_dept_ids": invited}


@router.get("")
def list_projects(user: CurrentUser = Depends(get_current_user)):
    r = user.row
    with db.connection() as conn:
        if user.role is Role.HQ:
            rows = conn.execute(f"SELECT {COLS} FROM projects p ORDER BY p.name").fetchall()
        elif user.role is Role.DIRECTOR:
            ids = list(subtree(conn, r["branch_id"]))
            rows = conn.execute(
                f"SELECT {COLS} FROM projects p WHERE "
                "p.owner_dept_id IN (SELECT id FROM departments WHERE branch_id = ANY(%(u)s::uuid[])) OR EXISTS "
                "(SELECT 1 FROM project_departments pd JOIN departments d ON d.id = pd.dept_id "
                " WHERE pd.project_id = p.id AND d.branch_id = ANY(%(u)s::uuid[])) ORDER BY p.name",
                {"u": ids}).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {COLS} FROM projects p WHERE p.owner_dept_id = %(d)s OR EXISTS "
                "(SELECT 1 FROM project_departments pd WHERE pd.project_id = p.id AND pd.dept_id = %(d)s) OR EXISTS "
                "(SELECT 1 FROM project_members m WHERE m.project_id = p.id AND m.user_id = %(u)s) "
                "ORDER BY p.name", {"d": r["dept_id"], "u": r["id"]}).fetchall()
        return _with_participants(conn, rows)


@router.patch("/{project_id}")
def edit_project(project_id: UUID, body: ProjectPatch, user: CurrentUser = Depends(get_current_user)):
    values = body.model_dump(exclude_unset=True)
    if values.get("name") is None:
        values.pop("name", None)
    if not values:
        raise HTTPException(422, "Nothing to change")
    try:
        with db.connection() as conn:
            p = _project(conn, project_id)
            if not (_manages(conn, user, p["owner_dept_id"]) or _is_pi(conn, user, project_id)):
                raise HTTPException(403, "You cannot edit this project")
            cols = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in values)
            conn.execute(sql.SQL("UPDATE projects SET {} WHERE id = %s").format(cols),
                         list(values.values()) + [project_id])
            audit.log(conn, str(user.row["id"]), "project_update",
                      {"project_id": str(project_id), "fields": sorted(values)})
            return _project(conn, project_id)
    except errors.UniqueViolation:
        raise HTTPException(409, "A project with that name already exists in this department")


# ---------------------------------------------------------------- partners
@router.post("/{project_id}/partners", status_code=201)
def add_partner(project_id: UUID, body: PartnerIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Adds the department at once if the caller manages it too; otherwise sends it an invitation ("invited")."""
    with db.connection() as conn:
        p = _project(conn, project_id)
        if not _manages(conn, user, p["owner_dept_id"]):
            raise HTTPException(403, "Only the owning department's management can add partners")
        if any(str(body.dept_id) == str(d) for d in p["participant_dept_ids"]):
            return {**p, "invited": False}
        _, joined = invite_or_add(conn, user.row, p, body.dept_id)
        return {**_project(conn, project_id), "invited": not joined}


@router.delete("/{project_id}/partners/{dept_id}", status_code=204)
def remove_partner(project_id: UUID, dept_id: UUID, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Ends co-working: all access that came with it stops at once (cowork.end_partnership)."""
    with db.connection() as conn:
        p = _project(conn, project_id)
        if not (_manages(conn, user, p["owner_dept_id"]) or _manages(conn, user, dept_id)):
            raise HTTPException(403, "Only the owning or the partner department's management can end co-working")
        if not any(str(dept_id) == str(d) for d in p["participant_dept_ids"]):
            raise HTTPException(404, "That department is not a partner of this project")
        end_partnership(conn, user.row, p, dept_id)
    return Response(status_code=204)


# ---------------------------------------------------------------- team
MEMBER_SQL = ("SELECT m.user_id, m.role, m.cleared, u.username, u.full_name, u.designation, u.dept_id, "
              "d.name AS department FROM project_members m JOIN users u ON u.id = m.user_id "
              "LEFT JOIN departments d ON d.id = u.dept_id WHERE m.project_id = %s ORDER BY m.role DESC, u.username")


@router.get("/{project_id}/members")
def list_members(project_id: UUID, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        p = _project(conn, project_id)
        parts = [p["owner_dept_id"], *p["participant_dept_ids"]]
        mine = conn.execute("SELECT 1 FROM project_members WHERE project_id = %s AND user_id = %s",
                            (project_id, user.row["id"])).fetchone()
        if not (mine or any(str(user.row["dept_id"]) == str(d) for d in parts)
                or any(_manages(conn, user, d) for d in parts)):
            raise HTTPException(404, "Project not found")
        return conn.execute(MEMBER_SQL, (project_id,)).fetchall()


@router.post("/{project_id}/members", status_code=201)
def add_member(project_id: UUID, body: MemberIn, user: CurrentUser = Depends(get_current_user)):
    """Authority: management of the person's own department may set anything (including Principal Investigator and
    confidential clearance); management of the owning department may name PIs and members; the PI may add members."""
    with db.connection() as conn:
        p = _project(conn, project_id)
        target = conn.execute("SELECT id, dept_id, is_active FROM users WHERE id = %s", (body.user_id,)).fetchone()
        if not target or not target["is_active"]:
            raise HTTPException(404, "User not found")
        parts = {str(p["owner_dept_id"]), *(str(d) for d in p["participant_dept_ids"])}
        if str(target["dept_id"]) not in parts:
            raise HTTPException(400, "Add that person's department as a project partner first")
        own_mgmt = _manages(conn, user, target["dept_id"])
        owner_mgmt = _manages(conn, user, p["owner_dept_id"])
        if not own_mgmt:
            if body.cleared:
                raise HTTPException(403, "Only the person's own management can clear them for confidential content")
            if not owner_mgmt and not (_is_pi(conn, user, project_id) and body.role == "member"):
                raise HTTPException(403, "You cannot change this project team")
        conn.execute(
            "INSERT INTO project_members(project_id, user_id, role, cleared, added_by) VALUES (%s,%s,%s,%s,%s) "
            "ON CONFLICT (project_id, user_id) DO UPDATE SET role = EXCLUDED.role, cleared = EXCLUDED.cleared, "
            "added_by = EXCLUDED.added_by", (project_id, body.user_id, body.role, body.cleared, user.row["id"]))
        audit.log(conn, str(user.row["id"]), "project_member_set",
                  {"project_id": str(project_id), "target": str(body.user_id), "role": body.role,
                   "cleared": body.cleared})
        return conn.execute(MEMBER_SQL, (project_id,)).fetchall()


@router.delete("/{project_id}/members/{user_id}", status_code=204)
def remove_member(project_id: UUID, user_id: UUID, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        p = _project(conn, project_id)
        row = conn.execute("SELECT m.role, u.dept_id FROM project_members m JOIN users u ON u.id = m.user_id "
                           "WHERE m.project_id = %s AND m.user_id = %s", (project_id, user_id)).fetchone()
        if not row:
            raise HTTPException(404, "Not a member of this project")
        if not (_manages(conn, user, row["dept_id"]) or _manages(conn, user, p["owner_dept_id"])
                or (_is_pi(conn, user, project_id) and row["role"] == "member")):
            raise HTTPException(403, "You cannot change this project team")
        conn.execute("DELETE FROM project_members WHERE project_id = %s AND user_id = %s", (project_id, user_id))
        audit.log(conn, str(user.row["id"]), "project_member_remove",
                  {"project_id": str(project_id), "target": str(user_id)})
    return Response(status_code=204)
