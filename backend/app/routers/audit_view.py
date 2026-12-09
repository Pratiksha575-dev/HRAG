"""Read-only audit view. HQ and departments marked for organisation-wide audit (Internal Audit) see everything, a
Director the users below their unit, a HOD their department's users. Entries hold ids/scopes/action names only
(never document text); other employees get 403."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query

from .. import db, profile
from ..access import subtree, unit_path_sql
from ..audit_text import Describer
from ..deps import CurrentUser, get_current_user
from ..policy import Role
from .overview import managed_departments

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
        sql = ("SELECT a.id, a.at, u.username, u.full_name, u.designation, "
               f"COALESCE({unit_path_sql('u.branch_id')} || ' / ' || ud.name, {unit_path_sql('u.branch_id')}) AS place, "
               "a.action, a.detail, a.chunk_ids "
               "FROM audit_log a LEFT JOIN users u ON u.id = a.user_id LEFT JOIN departments ud ON ud.id = u.dept_id")
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY a.id DESC LIMIT %s OFFSET %s"
        rows = conn.execute(sql, params + [limit, offset]).fetchall()
        # the same entries in plain words; the stored record stays in "detail". The passage ids are only counted and the
        # permission lists are not sent at all: no screen shows them, and for headquarters they made the reply over a megabyte
        words = Describer(conn, profile.load(conn),
                          None if user.role is Role.HQ else {str(i) for i in managed_departments(conn, user)})
        out = []
        for r in rows:
            passages = r.pop("chunk_ids") or []
            out.append({**r, **words.describe(r["action"], r["detail"] or {}, len(passages))})
        return out
