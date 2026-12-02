"""Project creation, shared by the API router and the dataset seeder."""
from __future__ import annotations

from typing import List, Optional

from psycopg import errors

from . import audit, db
from .access import can_access_dept


class ProjectError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def create_project(actor: dict, name: str, owner_dept_id, external_id: Optional[str] = None,
                   description: Optional[str] = None, participant_dept_ids: Optional[List] = None) -> dict:
    """Authority: HQ any; Director own branch; HOD own dept. 409 on duplicate name within the owner dept."""
    try:
        with db.connection() as conn:
            owner = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (owner_dept_id,)).fetchone()
            if not owner:
                raise ProjectError(404, "Owner department not found")
            if not can_access_dept(conn, actor, owner):
                raise ProjectError(403, "You cannot create projects for that department")
            parts = sorted(set(participant_dept_ids or []) - {owner_dept_id}, key=str)
            if parts:
                found = conn.execute("SELECT count(*) AS n FROM departments WHERE id = ANY(%s)", (parts,)).fetchone()["n"]
                if found != len(parts):
                    raise ProjectError(404, "A participant department was not found")
            row = conn.execute(
                "INSERT INTO projects(external_id, name, owner_dept_id, description) VALUES (%s,%s,%s,%s) "
                "RETURNING id, external_id, name, description, owner_dept_id, created_at",
                (external_id, name, owner_dept_id, description)).fetchone()
            for d in parts:
                conn.execute("INSERT INTO project_departments(project_id, dept_id) VALUES (%s,%s)", (row["id"], d))
            audit.log(conn, str(actor["id"]), "project_create",
                      {"project_id": str(row["id"]), "name": name, "owner_dept_id": str(owner_dept_id),
                       "participants": [str(p) for p in parts]})
            return {**row, "participant_dept_ids": parts}
    except errors.UniqueViolation:
        raise ProjectError(409, "A project with that name already exists in this department")
