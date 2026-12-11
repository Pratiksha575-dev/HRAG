"""Organisation admin: the unit tree (headquarters, clusters, laboratories), departments (leaf nodes) and users.
Everything can be created AND renamed here; no organisation names live in code.

`branches` is the unit table. A Director heads one unit and manages everything below it."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from psycopg import errors, sql
from pydantic import BaseModel, Field

from .. import audit, db
from ..access import can_access_dept, subtree
from ..deps import CurrentUser, get_current_user, require_roles
from ..policy import Role
from ..retrieval import SCHEMA_RE
from ..security import hash_password

router = APIRouter(prefix="/org", tags=["org"])

USER_COLS = ("id, username, full_name, role, branch_id, dept_id, is_active, clearance, designation, "
             "must_change_password, created_at")
UNIT_COLS = "id, name, kind, code, parent_id, town, about"
DEPT_COLS = "id, branch_id, name, rag_schema, audit_wide, about"
Kind = Literal["headquarters", "cluster", "laboratory"]
MANAGERS = (Role.HQ, Role.DIRECTOR, Role.HOD)


class BranchIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    kind: Kind = "laboratory"
    parent_id: Optional[UUID] = None
    code: Optional[str] = Field(default=None, max_length=32)


class BranchPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    code: Optional[str] = Field(default=None, max_length=32)
    kind: Optional[Kind] = None
    parent_id: Optional[UUID] = None
    about: Optional[str] = Field(default=None, max_length=1500)   # "" clears it
    town: Optional[str] = Field(default=None, max_length=80)


class DeptIn(BaseModel):
    branch_id: UUID
    name: str = Field(min_length=2, max_length=120)
    audit_wide: bool = False


class DeptPatch(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=120)
    branch_id: Optional[UUID] = None
    audit_wide: Optional[bool] = None
    about: Optional[str] = Field(default=None, max_length=1500)   # "" clears it


def Username(**kw):
    return Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$", **kw)


def NewPassword(**kw):
    return Field(min_length=8, max_length=128, **kw)


class UserIn(BaseModel):
    username: str = Username()
    password: str = NewPassword()
    require_change: bool = False            # make the person choose their own password at first sign-in
    full_name: Optional[str] = Field(default=None, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=120)
    role: Role
    branch_id: Optional[UUID] = None
    dept_id: Optional[UUID] = None


class UserPatch(BaseModel):
    is_active: Optional[bool] = None
    username: Optional[str] = Username(default=None)
    full_name: Optional[str] = Field(default=None, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=120)
    new_password: Optional[str] = NewPassword(default=None)
    require_change: bool = False            # with new_password: it is temporary
    dept_id: Optional[UUID] = None          # move an employee or HOD to another department


def _blank_to_none(values: dict, *keys: str) -> None:
    """Free text as typed in Administration: tidied, and nothing left means no value."""
    for key in keys:
        if isinstance(values.get(key), str):
            values[key] = values[key].replace("\r\n", "\n").strip() or None


def _same(a, b) -> bool:
    return a is not None and b is not None and str(a) == str(b)


def _in(value, ids) -> bool:
    return value is not None and str(value) in ids


def _scope_ids(conn, user: CurrentUser) -> set:
    """Units a Director manages (the headed unit and everything below)."""
    return subtree(conn, user.row["branch_id"]) if user.role is Role.DIRECTOR else set()


def _set(conn, table: str, row_id, values: dict, returning: str):
    assert table in ("branches", "departments", "users")
    cols = sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(k)) for k in values)
    q = sql.SQL("UPDATE {} SET {} WHERE id = %s RETURNING " + returning).format(sql.Identifier(table), cols)
    return conn.execute(q, list(values.values()) + [row_id]).fetchone()


# ---------------------------------------------------------------- tree
@router.get("/tree")
def tree(user: CurrentUser = Depends(get_current_user)):
    """Units (each with its departments) visible to the caller, as a flat list carrying parent_id."""
    with db.connection() as conn:
        if user.role is Role.HQ:
            units = conn.execute(f"SELECT {UNIT_COLS} FROM branches ORDER BY name").fetchall()
            depts = conn.execute(f"SELECT {DEPT_COLS} FROM departments ORDER BY name").fetchall()
        elif user.role is Role.DIRECTOR:
            ids = list(_scope_ids(conn, user))
            units = conn.execute(f"SELECT {UNIT_COLS} FROM branches WHERE id = ANY(%s::uuid[]) ORDER BY name",
                                 (ids,)).fetchall()
            depts = conn.execute(f"SELECT {DEPT_COLS} FROM departments WHERE branch_id = ANY(%s::uuid[]) "
                                 "ORDER BY name", (ids,)).fetchall()
        else:
            units = conn.execute(f"SELECT {UNIT_COLS} FROM branches WHERE id = %s",
                                 (user.row["branch_id"],)).fetchall()
            depts = conn.execute(f"SELECT {DEPT_COLS} FROM departments WHERE id = %s",
                                 (user.row["dept_id"],)).fetchall()
    return [{**u, "departments": [d for d in depts if _same(d["branch_id"], u["id"])]} for u in units]


@router.get("/directory")
def directory(user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Names of every unit and department, for managers choosing whom to share with or whom to add as a project
    partner. Names and places only: no people, projects, documents or stores."""
    with db.connection() as conn:
        units = conn.execute(f"SELECT {UNIT_COLS} FROM branches ORDER BY name").fetchall()
        depts = conn.execute("SELECT id, branch_id, name FROM departments ORDER BY name").fetchall()
    return [{**u, "departments": [{"id": d["id"], "name": d["name"]} for d in depts if _same(d["branch_id"], u["id"])]}
            for u in units]


# ------------------------------------------------------------- units
@router.post("/branches", status_code=201)
def create_branch(body: BranchIn, user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR))):
    try:
        with db.connection() as conn:
            if user.role is Role.DIRECTOR and not _in(body.parent_id, _scope_ids(conn, user)):
                raise HTTPException(403, "Directors can only add units below their own unit")
            if body.parent_id and not conn.execute("SELECT 1 FROM branches WHERE id = %s",
                                                   (body.parent_id,)).fetchone():
                raise HTTPException(404, "Parent unit not found")
            if body.kind == "headquarters" and body.parent_id:
                raise HTTPException(400, "Headquarters has no parent unit")
            row = conn.execute(
                f"INSERT INTO branches(name, kind, parent_id, code) VALUES (%s,%s,%s,%s) RETURNING {UNIT_COLS}",
                (body.name, body.kind, body.parent_id, body.code)).fetchone()
            audit.log(conn, str(user.row["id"]), "branch_create", {"name": body.name, "kind": body.kind})
    except errors.UniqueViolation:
        raise HTTPException(409, "A unit with that name already exists")
    return row


@router.patch("/branches/{unit_id}")
def edit_branch(unit_id: UUID, body: BranchPatch,
                user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR))):
    """Rename or describe a unit; moving it or changing its kind is for headquarters."""
    values = body.model_dump(exclude_unset=True)
    _blank_to_none(values, "about", "town", "code")
    if not values:
        raise HTTPException(422, "Nothing to change")
    try:
        with db.connection() as conn:
            if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (unit_id,)).fetchone():
                raise HTTPException(404, "Unit not found")
            if user.role is Role.DIRECTOR:
                if not _in(unit_id, _scope_ids(conn, user)):
                    raise HTTPException(403, "Outside your unit")
                if {"parent_id", "kind"} & set(values):
                    raise HTTPException(403, "Only headquarters can move a unit or change its kind")
            if values.get("parent_id") is not None:
                if str(values["parent_id"]) in subtree(conn, unit_id):
                    raise HTTPException(400, "A unit cannot be placed under itself")
                if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (values["parent_id"],)).fetchone():
                    raise HTTPException(404, "Parent unit not found")
            if "name" in values and values["name"] is None:
                values.pop("name")
            fields = sorted(values)
            if {"about", "town"} & set(values):
                values["about_edited"] = True          # importing a file again keeps what was typed here
            row = _set(conn, "branches", unit_id, values, UNIT_COLS)
            audit.log(conn, str(user.row["id"]), "branch_update", {"unit_id": str(unit_id), "fields": fields})
    except errors.UniqueViolation:
        raise HTTPException(409, "A unit with that name already exists")
    return row


@router.delete("/branches/{unit_id}", status_code=204)
def delete_branch(unit_id: UUID, user: CurrentUser = Depends(require_roles(Role.HQ))):
    with db.connection() as conn:
        used = conn.execute(
            "SELECT (SELECT count(*) FROM branches WHERE parent_id = %(u)s) + "
            "(SELECT count(*) FROM departments WHERE branch_id = %(u)s) + "
            "(SELECT count(*) FROM users WHERE branch_id = %(u)s) + "
            "(SELECT count(*) FROM grants WHERE grantee_type = 'branch' AND grantee_id = %(u)s) AS n",
            {"u": unit_id}).fetchone()["n"]
        if used:
            raise HTTPException(409, "This unit still has units, departments, people or grants. Move or remove them first")
        if not conn.execute("DELETE FROM branches WHERE id = %s", (unit_id,)).rowcount:
            raise HTTPException(404, "Unit not found")
        audit.log(conn, str(user.row["id"]), "branch_delete", {"unit_id": str(unit_id)})
    return Response(status_code=204)


# ---------------------------------------------------------- departments
@router.post("/departments", status_code=201)
def create_department(body: DeptIn, user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR))):
    if body.audit_wide and user.role is not Role.HQ:
        raise HTTPException(403, "Only headquarters can give a department organisation-wide audit access")
    try:
        with db.connection() as conn:
            if user.role is Role.DIRECTOR and not _in(body.branch_id, _scope_ids(conn, user)):
                raise HTTPException(403, "Directors can only add departments below their own unit")
            if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (body.branch_id,)).fetchone():
                raise HTTPException(404, "Unit not found")
            new = conn.execute(
                "INSERT INTO departments(branch_id, name, audit_wide) VALUES (%s, %s, %s) RETURNING id",
                (body.branch_id, body.name, body.audit_wide)).fetchone()
            # the AFTER INSERT trigger provisioned the isolated leaf schema
            row = conn.execute(f"SELECT {DEPT_COLS} FROM departments WHERE id = %s", (new["id"],)).fetchone()
            audit.log(conn, str(user.row["id"]), "department_create",
                      {"name": body.name, "branch_id": str(body.branch_id)})
    except errors.UniqueViolation:
        raise HTTPException(409, "That department already exists in this unit")
    return row


@router.patch("/departments/{dept_id}")
def edit_department(dept_id: UUID, body: DeptPatch, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    values = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    _blank_to_none(values, "about")
    if not values:
        raise HTTPException(422, "Nothing to change")
    try:
        with db.connection() as conn:
            dept = conn.execute(f"SELECT {DEPT_COLS} FROM departments WHERE id = %s", (dept_id,)).fetchone()
            if not dept:
                raise HTTPException(404, "Department not found")
            if not can_access_dept(conn, user.row, dept):
                raise HTTPException(403, "You cannot manage this department")
            if "audit_wide" in values and user.role is not Role.HQ:
                raise HTTPException(403, "Only headquarters can change audit access")
            if "branch_id" in values:
                if user.role is not Role.HQ:
                    raise HTTPException(403, "Only headquarters can move a department")
                if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (values["branch_id"],)).fetchone():
                    raise HTTPException(404, "Unit not found")
                conn.execute("UPDATE users SET branch_id = %s WHERE dept_id = %s", (values["branch_id"], dept_id))
            row = _set(conn, "departments", dept_id, values, DEPT_COLS)
            audit.log(conn, str(user.row["id"]), "department_update",
                      {"dept_id": str(dept_id), "fields": sorted(values)})
    except errors.UniqueViolation:
        raise HTTPException(409, "That department name is already used in this unit")
    return row


@router.delete("/departments/{dept_id}", status_code=204)
def delete_department(dept_id: UUID, user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR))):
    with db.connection() as conn:
        dept = conn.execute(f"SELECT {DEPT_COLS} FROM departments WHERE id = %s", (dept_id,)).fetchone()
        if not dept or not can_access_dept(conn, user.row, dept):
            raise HTTPException(404, "Department not found")
        used = conn.execute(
            "SELECT (SELECT count(*) FROM documents WHERE dept_id = %(d)s) + "
            "(SELECT count(*) FROM users WHERE dept_id = %(d)s) + "
            "(SELECT count(*) FROM projects WHERE owner_dept_id = %(d)s) + "
            "(SELECT count(*) FROM project_departments WHERE dept_id = %(d)s) + "
            "(SELECT count(*) FROM grants WHERE grantor_dept_id = %(d)s OR (grantee_type = 'dept' AND grantee_id = %(d)s)) "
            "+ (SELECT count(*) FROM access_requests WHERE target_dept_id = %(d)s) AS n", {"d": dept_id}).fetchone()["n"]
        if used:
            raise HTTPException(409, "This department still has documents, people, projects, grants or requests")
        if SCHEMA_RE.match(dept["rag_schema"] or ""):
            conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(dept["rag_schema"])))
        conn.execute("DELETE FROM departments WHERE id = %s", (dept_id,))
        audit.log(conn, str(user.row["id"]), "department_delete", {"dept_id": str(dept_id), "name": dept["name"]})
    return Response(status_code=204)


# ---------------------------------------------------------------- users
def resolve_new_user_scope(actor: CurrentUser, role: Role, branch_id, dept_id, conn) -> tuple:
    """Validate who may add (HQ) or ask for (others) which kind of user. Returns (branch_id, dept_id)."""
    if role is Role.HQ:
        if actor.role is not Role.HQ:
            raise HTTPException(403, "Only HQ can create HQ users")
        if branch_id or dept_id:
            raise HTTPException(400, "HQ users have no branch or department")
        return None, None

    if role is Role.DIRECTOR:
        if actor.role is Role.HOD:
            raise HTTPException(403, "A department head can only add staff")
        if not branch_id or dept_id:
            raise HTTPException(400, "A Director needs a unit and no department")
        if actor.role is Role.DIRECTOR and (not _in(branch_id, _scope_ids(conn, actor))
                                            or _same(branch_id, actor.row["branch_id"])):
            raise HTTPException(403, "Directors can only appoint directors of units below their own")
        if not conn.execute("SELECT 1 FROM branches WHERE id = %s", (branch_id,)).fetchone():
            raise HTTPException(404, "Unit not found")
        return branch_id, None

    # employee / hod need a department
    if not dept_id:
        raise HTTPException(400, "Employees and HODs need a department")
    dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (dept_id,)).fetchone()
    if not dept:
        raise HTTPException(404, "Department not found")
    if branch_id and not _same(branch_id, dept["branch_id"]):
        raise HTTPException(400, "Department does not belong to that unit")

    if actor.role is Role.DIRECTOR and not can_access_dept(conn, actor.row, dept):
        raise HTTPException(403, "Outside your unit")
    if actor.role is Role.HOD:
        if role is not Role.EMPLOYEE:
            raise HTTPException(403, "A department head can only add staff")
        if not _same(dept["id"], actor.row["dept_id"]):
            raise HTTPException(403, "Outside your department")
    return dept["branch_id"], dept["id"]


def insert_user(conn, actor_id, *, username, password, role: Role, branch_id, dept_id, full_name=None,
                designation=None, require_change=False) -> dict:
    try:
        row = conn.execute(
            f"INSERT INTO users(username, full_name, password_hash, role, branch_id, dept_id, designation, "
            f"must_change_password) VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING {USER_COLS}",
            (username, full_name, hash_password(password), role.value, branch_id, dept_id, designation,
             require_change)).fetchone()
    except errors.UniqueViolation:
        raise HTTPException(409, "Username already exists, or that department already has a HOD")
    audit.log(conn, str(actor_id), "user_create", {"username": username, "role": role.value})
    return row


@router.post("/users", status_code=201)
def create_user(body: UserIn, actor: CurrentUser = Depends(require_roles(Role.HQ))):
    """Headquarters only. Directors and department heads ask through /account-requests."""
    with db.connection() as conn:
        branch_id, dept_id = resolve_new_user_scope(actor, body.role, body.branch_id, body.dept_id, conn)
        return insert_user(conn, actor.row["id"], username=body.username, password=body.password, role=body.role,
                           branch_id=branch_id, dept_id=dept_id, full_name=body.full_name,
                           designation=body.designation, require_change=body.require_change)


@router.get("/users")
def list_users(user: CurrentUser = Depends(require_roles(*MANAGERS))):
    with db.connection() as conn:
        if user.role is Role.HQ:
            return conn.execute(f"SELECT {USER_COLS} FROM users ORDER BY username").fetchall()
        if user.role is Role.DIRECTOR:
            return conn.execute(
                f"SELECT {USER_COLS} FROM users WHERE branch_id = ANY(%s::uuid[]) ORDER BY username",
                (list(_scope_ids(conn, user)),),
            ).fetchall()
        return conn.execute(
            f"SELECT {USER_COLS} FROM users WHERE dept_id = %s ORDER BY username",
            (user.row["dept_id"],),
        ).fetchall()


def _can_manage(conn, actor: CurrentUser, target: dict) -> bool:
    if _same(actor.row["id"], target["id"]):
        return False  # nobody deactivates themselves
    if actor.role is Role.HQ:
        return True
    if actor.role is Role.DIRECTOR:
        if not _in(target["branch_id"], _scope_ids(conn, actor)):
            return False
        if target["role"] in ("hod", "employee"):
            return True
        return target["role"] == "director" and not _same(target["branch_id"], actor.row["branch_id"])
    if actor.role is Role.HOD:
        return _same(target["dept_id"], actor.row["dept_id"]) and target["role"] == "employee"
    return False


def target_version(conn, user_id) -> int:
    return conn.execute("SELECT token_version FROM users WHERE id = %s", (user_id,)).fetchone()["token_version"]


@router.patch("/users/{user_id}")
def edit_user(user_id: UUID, body: UserPatch, actor: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Rename, retitle, reset the password, (de)activate or move a person. Anyone may correct their own name.
    Sign-in names and passwords belong to headquarters."""
    sent = body.model_dump(exclude_unset=True)
    require_change = sent.pop("require_change", False)
    if not sent:
        raise HTTPException(422, "Nothing to change")
    if actor.role is not Role.HQ and ("username" in sent or sent.get("new_password")):
        raise HTTPException(403, "Only headquarters can change sign-in names and passwords")
    try:
        with db.connection() as conn:
            target = conn.execute(f"SELECT {USER_COLS} FROM users WHERE id = %s", (user_id,)).fetchone()
            if not target:
                raise HTTPException(404, "User not found")
            own_name_only = _same(actor.row["id"], user_id) and set(sent) <= {"full_name", "designation"}
            if not own_name_only and not _can_manage(conn, actor, target):
                raise HTTPException(403, "You cannot manage this user")
            values = {k: sent[k] for k in ("is_active", "username", "full_name", "designation")
                      if k in sent and (sent[k] is not None or k in ("full_name", "designation"))}
            if sent.get("new_password"):
                values.update(password_hash=hash_password(sent["new_password"]), must_change_password=require_change,
                              token_version=target_version(conn, user_id) + 1)      # old sign-ins end
            if sent.get("dept_id"):
                if target["role"] not in ("hod", "employee"):
                    raise HTTPException(400, "Only employees and HODs belong to a department")
                dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s", (sent["dept_id"],)).fetchone()
                if not dept:
                    raise HTTPException(404, "Department not found")
                if actor.role is Role.HOD or not can_access_dept(conn, actor.row, dept):
                    raise HTTPException(403, "You cannot move people to that department")
                values.update(dept_id=dept["id"], branch_id=dept["branch_id"], clearance=None)
                conn.execute("DELETE FROM project_members WHERE user_id = %s", (user_id,))   # fail safe
            if not values:
                raise HTTPException(422, "Nothing to change")
            row = _set(conn, "users", user_id, values, USER_COLS)
            audit.log(conn, str(actor.row["id"]), "user_set_active" if set(sent) == {"is_active"} else "user_update",
                      {"target": str(user_id), "fields": sorted(sent),
                       **({"is_active": sent["is_active"]} if "is_active" in sent else {})})
    except errors.UniqueViolation:
        raise HTTPException(409, "Username already exists, or that department already has a HOD")
    return row


class ClearanceIn(BaseModel):
    clearance: Optional[Literal["internal", "confidential"]] = None


@router.patch("/users/{user_id}/clearance")
def set_user_clearance(user_id: UUID, body: ClearanceIn,
                       actor: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Raise (or reset) an employee's level inside their own department. Same authority as
    deactivation: HQ anyone, a Director below their unit, a HOD their own department's employees.
    Takes effect on the user's next request (scopes are recomputed per request)."""
    with db.connection() as conn:
        target = conn.execute(f"SELECT {USER_COLS} FROM users WHERE id = %s", (user_id,)).fetchone()
        if not target:
            raise HTTPException(404, "User not found")
        if not _can_manage(conn, actor, target):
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
