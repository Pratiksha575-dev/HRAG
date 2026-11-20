"""Organization admin: branches, departments (leaf nodes), users."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from psycopg import errors
from pydantic import BaseModel, Field

from .. import audit, db
from ..deps import CurrentUser, get_current_user, require_roles
from ..policy import Role
from ..security import hash_password

router = APIRouter(prefix="/org", tags=["org"])

USER_COLS = "id, username, full_name, role, branch_id, dept_id, is_active, clearance, created_at"


class BranchIn(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class DeptIn(BaseModel):
    branch_id: UUID
    name: str = Field(min_length=2, max_length=100)


class UserIn(BaseModel):
    username: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")
    password: str = Field(min_length=8, max_length=128)
    full_name: Optional[str] = None
    role: Role
    branch_id: Optional[UUID] = None
    dept_id: Optional[UUID] = None


class ActiveIn(BaseModel):
    is_active: bool


def _same(a, b) -> bool:
    return a is not None and b is not None and str(a) == str(b)


# ---------------------------------------------------------------- tree
@router.get("/tree")
def tree(user: CurrentUser = Depends(get_current_user)):
    """Org structure visible to the caller."""
    with db.connection() as conn:
        if user.role is Role.HQ:
            branches = conn.execute("SELECT id, name FROM branches ORDER BY name").fetchall()
            depts = conn.execute(
                "SELECT id, branch_id, name, rag_schema FROM departments ORDER BY name"
            ).fetchall()
        elif user.role is Role.DIRECTOR:
            branches = conn.execute(
                "SELECT id, name FROM branches WHERE id = %s", (user.row["branch_id"],)
            ).fetchall()
            depts = conn.execute(
                "SELECT id, branch_id, name, rag_schema FROM departments "
                "WHERE branch_id = %s ORDER BY name",
                (user.row["branch_id"],),
            ).fetchall()
        else:
            branches = conn.execute(
                "SELECT id, name FROM branches WHERE id = %s", (user.row["branch_id"],)
            ).fetchall()
            depts = conn.execute(
                "SELECT id, branch_id, name, rag_schema FROM departments WHERE id = %s",
                (user.row["dept_id"],),
            ).fetchall()
    return [
        {
            "id": b["id"],
            "name": b["name"],
            "departments": [
                {"id": d["id"], "name": d["name"], "rag_schema": d["rag_schema"]}
                for d in depts
                if _same(d["branch_id"], b["id"])
            ],
        }
        for b in branches
    ]


# ------------------------------------------------------------- branches
@router.post("/branches", status_code=201)
def create_branch(body: BranchIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    try:
        with db.connection() as conn:
            row = conn.execute(
                "INSERT INTO branches(name) VALUES (%s) RETURNING id, name", (body.name,)
            ).fetchone()
            audit.log(conn, str(user.row["id"]), "branch_create", {"name": body.name})
    except errors.UniqueViolation:
        raise HTTPException(409, "A branch with that name already exists")
    return row


# ---------------------------------------------------------- departments
@router.post("/departments", status_code=201)
def create_department(
    body: DeptIn, user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR))
):
    if user.role is Role.DIRECTOR and not _same(body.branch_id, user.row["branch_id"]):
        raise HTTPException(403, "Directors can only add departments to their own branch")
    try:
        with db.connection() as conn:
            if not conn.execute(
                "SELECT 1 FROM branches WHERE id = %s", (body.branch_id,)
            ).fetchone():
                raise HTTPException(404, "Branch not found")
            new = conn.execute(
                "INSERT INTO departments(branch_id, name) VALUES (%s, %s) RETURNING id",
                (body.branch_id, body.name),
            ).fetchone()
            # the AFTER INSERT trigger provisioned the isolated leaf schema
            row = conn.execute(
                "SELECT id, branch_id, name, rag_schema FROM departments WHERE id = %s",
                (new["id"],),
            ).fetchone()
            audit.log(conn, str(user.row["id"]), "department_create",
                      {"name": body.name, "branch_id": str(body.branch_id)})
    except errors.UniqueViolation:
        raise HTTPException(409, "That department already exists in this branch")
    return row


# ---------------------------------------------------------------- users
def _resolve_new_user_scope(actor: CurrentUser, body: UserIn, conn) -> tuple:
    """Validate who may create which user. Returns (branch_id, dept_id)."""
    role = body.role
    if role is Role.HQ:
        if actor.role is not Role.HQ:
            raise HTTPException(403, "Only HQ can create HQ users")
        if body.branch_id or body.dept_id:
            raise HTTPException(400, "HQ users have no branch or department")
        return None, None

    if role is Role.DIRECTOR:
        if actor.role is not Role.HQ:
            raise HTTPException(403, "Only HQ can create branch Directors")
        if not body.branch_id or body.dept_id:
            raise HTTPException(400, "A Director needs a branch and no department")
        if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (body.branch_id,)).fetchone():
            raise HTTPException(404, "Branch not found")
        return body.branch_id, None

    # employee / hod need a department
    if not body.dept_id:
        raise HTTPException(400, "Employees and HODs need a department")
    dept = conn.execute(
        "SELECT id, branch_id FROM departments WHERE id = %s", (body.dept_id,)
    ).fetchone()
    if not dept:
        raise HTTPException(404, "Department not found")
    if body.branch_id and not _same(body.branch_id, dept["branch_id"]):
        raise HTTPException(400, "Department does not belong to that branch")

    if actor.role is Role.DIRECTOR and not _same(dept["branch_id"], actor.row["branch_id"]):
        raise HTTPException(403, "Outside your branch")
    if actor.role is Role.HOD:
        if role is not Role.EMPLOYEE:
            raise HTTPException(403, "HODs can only create employees")
        if not _same(dept["id"], actor.row["dept_id"]):
            raise HTTPException(403, "Outside your department")
    return dept["branch_id"], dept["id"]


@router.post("/users", status_code=201)
def create_user(
    body: UserIn,
    actor: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD)),
):
    try:
        with db.connection() as conn:
            branch_id, dept_id = _resolve_new_user_scope(actor, body, conn)
            row = conn.execute(
                f"INSERT INTO users(username, full_name, password_hash, role, branch_id, dept_id) "
                f"VALUES (%s, %s, %s, %s, %s, %s) RETURNING {USER_COLS}",
                (body.username, body.full_name, hash_password(body.password),
                 body.role.value, branch_id, dept_id),
            ).fetchone()
            audit.log(conn, str(actor.row["id"]), "user_create",
                      {"username": body.username, "role": body.role.value})
    except errors.UniqueViolation:
        raise HTTPException(409, "Username already exists, or that department already has a HOD")
    return row


@router.get("/users")
def list_users(user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD))):
    with db.connection() as conn:
        if user.role is Role.HQ:
            return conn.execute(f"SELECT {USER_COLS} FROM users ORDER BY username").fetchall()
        if user.role is Role.DIRECTOR:
            return conn.execute(
                f"SELECT {USER_COLS} FROM users WHERE branch_id = %s ORDER BY username",
                (user.row["branch_id"],),
            ).fetchall()
        return conn.execute(
            f"SELECT {USER_COLS} FROM users WHERE dept_id = %s ORDER BY username",
            (user.row["dept_id"],),
        ).fetchall()


def _can_manage(actor: CurrentUser, target: dict) -> bool:
    if _same(actor.row["id"], target["id"]):
        return False  # nobody deactivates themselves
    if actor.role is Role.HQ:
        return True
    if actor.role is Role.DIRECTOR:
        return _same(target["branch_id"], actor.row["branch_id"]) and target["role"] in ("hod", "employee")
    if actor.role is Role.HOD:
        return _same(target["dept_id"], actor.row["dept_id"]) and target["role"] == "employee"
    return False


@router.patch("/users/{user_id}")
def set_user_active(
    user_id: UUID,
    body: ActiveIn,
    actor: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD)),
):
    with db.connection() as conn:
        target = conn.execute(f"SELECT {USER_COLS} FROM users WHERE id = %s", (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, "User not found")
        if not _can_manage(actor, target):
            raise HTTPException(403, "You cannot manage this user")
        row = conn.execute(
            f"UPDATE users SET is_active = %s WHERE id = %s RETURNING {USER_COLS}",
            (body.is_active, user_id),
        ).fetchone()
        audit.log(conn, str(actor.row["id"]), "user_set_active",
                  {"target": str(user_id), "is_active": body.is_active})
    return row


class ClearanceIn(BaseModel):
    clearance: Optional[Literal["internal", "confidential"]] = None


@router.patch("/users/{user_id}/clearance")
def set_user_clearance(
    user_id: UUID,
    body: ClearanceIn,
    actor: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD)),
):
    """Raise (or reset) an employee's level inside their own department. Same authority as
    deactivation: HQ anyone, Director their branch, HOD their own department's employees.
    Takes effect on the user's next request (scopes are recomputed per request)."""
    with db.connection() as conn:
        target = conn.execute(f"SELECT {USER_COLS} FROM users WHERE id = %s", (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, "User not found")
        if not _can_manage(actor, target):
            raise HTTPException(403, "You cannot manage this user")
        if target["role"] != "employee":
            raise HTTPException(400, "Only employees have a clearance override; other roles already see everything in scope")
        value = "confidential" if body.clearance == "confidential" else None   # "internal" = role default
        row = conn.execute(
            f"UPDATE users SET clearance = %s WHERE id = %s RETURNING {USER_COLS}", (value, user_id)
        ).fetchone()
        audit.log(conn, str(actor.row["id"]), "user_set_clearance",
                  {"target": str(user_id), "from": target["clearance"], "to": value})
    return row
