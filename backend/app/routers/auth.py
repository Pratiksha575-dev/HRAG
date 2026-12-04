from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import audit, db
from ..deps import CurrentUser, get_signed_in_user
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

_PUBLIC_COLS = "id, username, full_name, role, branch_id, dept_id, must_change_password, token_version"


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordChangeIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


def _public(row: dict) -> dict:
    out = {k: row[k] for k in ("id", "username", "full_name", "role", "branch_id", "dept_id", "must_change_password")}
    with db.connection() as conn:                       # names shown by the app come from the data, never from code
        names = conn.execute(
            "SELECT b.name AS unit_name, b.kind AS unit_kind, d.name AS dept_name, "
            "COALESCE(d.audit_wide, false) AS audit_wide FROM (SELECT 1) x "
            "LEFT JOIN branches b ON b.id = %s LEFT JOIN departments d ON d.id = %s",
            (row["branch_id"], row["dept_id"])).fetchone()
    return {**out, **names}


@router.post("/login")
def login(body: LoginIn):
    ok_row = None
    with db.connection() as conn:
        row = conn.execute(
            f"SELECT {_PUBLIC_COLS}, password_hash, is_active FROM users WHERE username = %s",
            (body.username,),
        ).fetchone()
        if row and row["is_active"] and verify_password(row["password_hash"], body.password):
            ok_row = row
            audit.log(conn, str(row["id"]), "login")
        else:
            audit.log(conn, None, "login_failed", {"username": body.username})
    if ok_row is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid username or password")
    return {
        "access_token": create_token(str(ok_row["id"]), ok_row["token_version"]),
        "token_type": "bearer",
        "user": _public(ok_row),
    }


@router.get("/me")
def me(user: CurrentUser = Depends(get_signed_in_user)):
    return _public(user.row)


@router.post("/change-password")
def change_password(body: PasswordChangeIn, user: CurrentUser = Depends(get_signed_in_user)):
    """The person proves the current password and chooses a new one. Other sign-ins of the account end; the reply
    carries a fresh token for this one."""
    uid = user.row["id"]
    with db.connection() as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = %s FOR UPDATE", (uid,)).fetchone()
        if not verify_password(row["password_hash"], body.old_password):
            audit.log(conn, str(uid), "password_change_failed")
            wrong = True
        else:
            wrong = False
            if body.new_password == body.old_password:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose a password different from the current one")
            updated = conn.execute(
                f"UPDATE users SET password_hash = %s, must_change_password = false, token_version = token_version + 1 "
                f"WHERE id = %s RETURNING {_PUBLIC_COLS}", (hash_password(body.new_password), uid)).fetchone()
            audit.log(conn, str(uid), "password_change")
    if wrong:                                       # raised outside the transaction so the audit entry is kept
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Current password is incorrect")
    return {"access_token": create_token(str(uid), updated["token_version"]), "token_type": "bearer",
            "user": _public(updated)}
