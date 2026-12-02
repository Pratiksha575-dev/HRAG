"""Read-only audit view. HQ and departments marked for organisation-wide audit (Internal Audit) see everything, a
Director the users below their unit, a HOD their department's users. Entries hold ids/scopes/action names only
(never document text); other employees get 403."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db
from ..access import subtree
from ..deps import CurrentUser, get_current_user
from ..policy import Role

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def list_audit(
    action: Optional[str] = None,
    username: Optional[str] = None,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(get_current_user),
):
    with db.connection() as conn:
        wide = user.role is Role.HQ or (user.row["dept_id"] is not None and conn.execute(
            "SELECT 1 FROM departments WHERE id = %s AND audit_wide", (user.row["dept_id"],)).fetchone() is not None)
        where, params = [], []
        if not wide:
            if user.role is Role.DIRECTOR:
                where.append("u.branch_id = ANY(%s::uuid[])")
                params.append(list(subtree(conn, user.row["branch_id"])))
            elif user.role is Role.HOD:
                where.append("u.dept_id = %s")
                params.append(user.row["dept_id"])
            else:
                raise HTTPException(403, "Not allowed for your role")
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
        return conn.execute(sql, params + [limit, offset]).fetchall()
