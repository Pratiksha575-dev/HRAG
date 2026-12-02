"""Organisation profile (names and titles shown by the app) and the one-step data emptying for headquarters."""
from __future__ import annotations

from typing import Dict, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import audit, db, maintenance, profile
from ..deps import CurrentUser, require_roles
from ..policy import Role
from ..security import verify_password

router = APIRouter(tags=["admin"])

PHRASES = {"documents": "EMPTY DOCUMENTS", "everything": "EMPTY EVERYTHING"}


@router.get("/org/profile")
def get_profile():
    """Public on purpose: the sign-in screen shows the organisation's name. Holds names and titles only."""
    with db.connection() as conn:
        return profile.load(conn)


@router.patch("/org/profile")
def set_profile(changes: Dict[str, str], user: CurrentUser = Depends(require_roles(Role.HQ))):
    try:
        with db.connection() as conn:
            result = profile.update(conn, changes)
            audit.log(conn, str(user.row["id"]), "profile_update", {"keys": sorted(changes)})
            return result
    except ValueError as e:
        raise HTTPException(422, str(e))


class EmptyIn(BaseModel):
    mode: Literal["documents", "everything"]
    confirm: str          # the exact phrase, e.g. "EMPTY DOCUMENTS"
    password: str         # the caller's own password again


@router.post("/admin/empty-data")
def empty_data(body: EmptyIn, user: CurrentUser = Depends(require_roles(Role.HQ))):
    if body.confirm != PHRASES[body.mode]:
        raise HTTPException(400, f'To confirm, type exactly: {PHRASES[body.mode]}')
    with db.connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = %s", (user.row["id"],)).fetchone()
        if not verify_password(row["password_hash"], body.password):
            raise HTTPException(403, "Wrong password")
        counts = maintenance.empty(conn, body.mode)
        audit.log(conn, str(user.row["id"]), "empty_data", {"mode": body.mode, "removed": counts})
    return {"mode": body.mode, "removed": counts}
