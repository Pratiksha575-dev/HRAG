"""Projects: owned by one department, optionally spanning others."""
from __future__ import annotations

from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import errors
from pydantic import BaseModel, Field

from .. import audit, db
from ..deps import CurrentUser, get_current_user, require_roles
from ..ingest import can_access_dept
from ..policy import Role

router = APIRouter(prefix="/projects", tags=["projects"])

COLS = "p.id, p.external_id, p.name, p.description, p.owner_dept_id, p.created_at"


class ProjectIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    owner_dept_id: UUID
    external_id: Optional[str] = Field(default=None, max_length=64)
    description: Optional[str] = Field(default=None, max_length=2000)
    participant_dept_ids: List[UUID] = []


def _with_participants(conn, rows):
    ids = [r["id"] for r in rows]
    parts: dict = {}
    if ids:
        for r in conn.execute("SELECT project_id, dept_id FROM project_departments "
                              "WHERE project_id = ANY(%s)", (ids,)):
            parts.setdefault(r["project_id"], []).append(r["dept_id"])
    return [{**r, "participant_dept_ids": parts.get(r["id"], [])} for r in rows]


@router.post("", status_code=201)
def create_project(body: ProjectIn,
                   user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD))):
    try:
        with db.connection() as conn:
            owner = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s",
                                 (body.owner_dept_id,)).fetchone()
            if not owner:
                raise HTTPException(404, "Owner department not found")
            if not can_access_dept(user.row, owner):
                raise HTTPException(403, "You cannot create projects for that department")
            parts = sorted(set(body.participant_dept_ids) - {body.owner_dept_id})
            if parts:
                found = conn.execute("SELECT count(*) AS n FROM departments WHERE id = ANY(%s)",
                                     (parts,)).fetchone()["n"]
                if found != len(parts):
                    raise HTTPException(404, "A participant department was not found")
            row = conn.execute(
                "INSERT INTO projects(external_id, name, owner_dept_id, description) "
                "VALUES (%s,%s,%s,%s) RETURNING id, external_id, name, description, owner_dept_id, created_at",
                (body.external_id, body.name, body.owner_dept_id, body.description),
            ).fetchone()
            for d in parts:
                conn.execute("INSERT INTO project_departments(project_id, dept_id) VALUES (%s,%s)",
                             (row["id"], d))
            audit.log(conn, str(user.row["id"]), "project_create",
                      {"project_id": str(row["id"]), "name": body.name,
                       "owner_dept_id": str(body.owner_dept_id), "participants": [str(p) for p in parts]})
            return {**row, "participant_dept_ids": parts}
    except errors.UniqueViolation:
        raise HTTPException(409, "A project with that name already exists in this department")


@router.get("")
def list_projects(user: CurrentUser = Depends(get_current_user)):
    r = user.row
    with db.connection() as conn:
        if user.role is Role.HQ:
            rows = conn.execute(f"SELECT {COLS} FROM projects p ORDER BY p.name").fetchall()
        elif user.role is Role.DIRECTOR:
            rows = conn.execute(
                f"SELECT {COLS} FROM projects p WHERE "
                "p.owner_dept_id IN (SELECT id FROM departments WHERE branch_id = %s) OR EXISTS "
                "(SELECT 1 FROM project_departments pd JOIN departments d ON d.id = pd.dept_id "
                " WHERE pd.project_id = p.id AND d.branch_id = %s) ORDER BY p.name",
                (r["branch_id"], r["branch_id"])).fetchall()
        else:
            rows = conn.execute(
                f"SELECT {COLS} FROM projects p WHERE p.owner_dept_id = %s OR EXISTS "
                "(SELECT 1 FROM project_departments pd WHERE pd.project_id = p.id AND pd.dept_id = %s) "
                "ORDER BY p.name", (r["dept_id"], r["dept_id"])).fetchall()
        return _with_participants(conn, rows)
