"""Read-only audit view. HQ sees everything, a Director their branch's users, a HOD their department's users.
Entries hold ids/scopes/action names only (never document text); employees get 403."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query

from .. import db
from ..deps import CurrentUser, require_roles
from ..policy import Role

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_audit(
    action: Optional[str] = None,
    username: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD)),
):
    where, params = [], []
    if user.role is Role.DIRECTOR:
        where.append("u.branch_id = %s")
        params.append(user.row["branch_id"])
    elif user.role is Role.HOD:
        where.append("u.dept_id = %s")
        params.append(user.row["dept_id"])
    if action:
        where.append("a.action = %s")
        params.append(action)
    if username:
        where.append("u.username = %s")
        params.append(username)
    sql = ("SELECT a.id, a.at, u.username, a.action, a.detail, a.scope, a.chunk_ids "
           "FROM audit_log a LEFT JOIN users u ON u.id = a.user_id")
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY a.id DESC LIMIT %s OFFSET %s"
    with db.connection() as conn:
        return conn.execute(sql, params + [limit, offset]).fetchall()
