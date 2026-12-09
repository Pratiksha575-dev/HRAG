"""Requests for new accounts. Only headquarters creates accounts (and so sets sign-in names and first passwords);
a unit director or department head asks for one here, within the same limits on who they may add, and headquarters
approves or rejects. Passwords are never stored in a request or shown to the requester."""
from __future__ import annotations

from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit, db
from ..deps import CurrentUser, require_roles
from ..policy import Role
from ..access import unit_path_sql
from .org import MANAGERS, NewPassword, Username, insert_user, resolve_new_user_scope

router = APIRouter(prefix="/account-requests", tags=["account-requests"])

LISTING = (
    "SELECT r.id, r.status, r.full_name, r.designation, r.username, r.role, r.branch_id, r.dept_id, r.note, "
    "r.created_at, r.decided_at, r.decision_note, nu.username AS created_username, "
    "COALESCE(q.full_name, q.username) AS requester, "
    f"{unit_path_sql('r.branch_id')} AS unit_name, d.name AS dept_name "
    "FROM account_requests r JOIN users q ON q.id = r.requested_by "
    "LEFT JOIN users nu ON nu.id = r.user_id "
    "LEFT JOIN branches b ON b.id = r.branch_id LEFT JOIN departments d ON d.id = r.dept_id "
)


class RequestIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    designation: Optional[str] = Field(default=None, max_length=120)
    username: Optional[str] = Username(default=None)
    role: Literal["employee", "hod", "director"] = "employee"
    branch_id: Optional[UUID] = None
    dept_id: Optional[UUID] = None
    note: Optional[str] = Field(default=None, max_length=500)


class ApproveIn(BaseModel):
    username: str = Username()
    password: str = NewPassword()
    require_change: bool = True          # make the person choose their own password at first sign-in
    note: Optional[str] = Field(default=None, max_length=500)


class RejectIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)


@router.post("", status_code=201)
def create_request(body: RequestIn, user: CurrentUser = Depends(require_roles(Role.DIRECTOR, Role.HOD))):
    with db.connection() as conn:
        branch_id, dept_id = resolve_new_user_scope(user, Role(body.role), body.branch_id, body.dept_id, conn)
        rid = conn.execute(
            "INSERT INTO account_requests(requested_by, full_name, designation, username, role, branch_id, dept_id, note) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id",
            (user.row["id"], body.full_name.strip(), body.designation, body.username, body.role, branch_id, dept_id,
             body.note)).fetchone()["id"]
        audit.log(conn, str(user.row["id"]), "account_request_create", {"request_id": str(rid), "role": body.role})
        return conn.execute(LISTING + "WHERE r.id = %s", (rid,)).fetchone()


@router.get("")
def list_requests(status: Optional[Literal["open", "approved", "rejected"]] = None,
                  user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Headquarters sees every request; others see the ones they made."""
    where, args = [], []
    if user.role is not Role.HQ:
        where.append("r.requested_by = %s")
        args.append(user.row["id"])
    if status:
        where.append("r.status = %s")
        args.append(status)
    sql = LISTING + (("WHERE " + " AND ".join(where)) if where else "") + " ORDER BY r.created_at DESC"
    with db.connection() as conn:
        return conn.execute(sql, args).fetchall()


def _open_request(conn, request_id: UUID) -> dict:
    row = conn.execute("SELECT * FROM account_requests WHERE id = %s FOR UPDATE", (request_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Account request not found")
    if row["status"] != "open":
        raise HTTPException(409, f"This request was already {row['status']}")
    return row


def _close(conn, actor_id, request_id, status: str, note, user_id=None) -> dict:
    conn.execute("UPDATE account_requests SET status = %s, decided_by = %s, decided_at = now(), decision_note = %s, "
                 "user_id = %s WHERE id = %s", (status, actor_id, note, user_id, request_id))
    audit.log(conn, str(actor_id), "account_request_decide", {"request_id": str(request_id), "result": status})
    return conn.execute(LISTING + "WHERE r.id = %s", (request_id,)).fetchone()


@router.post("/{request_id}/approve")
def approve(request_id: UUID, body: ApproveIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    with db.connection() as conn:
        r = _open_request(conn, request_id)
        created = insert_user(conn, user.row["id"], username=body.username, password=body.password,
                              role=Role(r["role"]), branch_id=r["branch_id"], dept_id=r["dept_id"],
                              full_name=r["full_name"], designation=r["designation"],
                              require_change=body.require_change)
        return _close(conn, user.row["id"], request_id, "approved", body.note, created["id"])


@router.post("/{request_id}/reject")
def reject(request_id: UUID, body: RejectIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    with db.connection() as conn:
        _open_request(conn, request_id)
        return _close(conn, user.row["id"], request_id, "rejected", body.note)
