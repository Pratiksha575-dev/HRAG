from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from .. import audit, db
from ..deps import CurrentUser, get_current_user
from ..security import create_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])

_PUBLIC_COLS = "id, username, full_name, role, branch_id, dept_id"


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordChangeIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8, max_length=128)


def _public(row: dict) -> dict:
    out = {k: row[k] for k in ("id", "username", "full_name", "role", "branch_id", "dept_id")}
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
        "access_token": create_token(str(ok_row["id"])),
        "token_type": "bearer",
        "user": _public(ok_row),
    }


@router.get("/me")
def me(user: CurrentUser = Depends(get_current_user)):
    return _public(user.row)


@router.post("/change-password", status_code=204)
def change_password(body: PasswordChangeIn, user: CurrentUser = Depends(get_current_user)):
    with db.connection() as conn:
        row = conn.execute(
            "SELECT password_hash FROM users WHERE id = %s", (user.row["id"],)
        ).fetchone()
        if not verify_password(row["password_hash"], body.old_password):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Old password is incorrect")
        conn.execute(
            "UPDATE users SET password_hash = %s WHERE id = %s",
            (hash_password(body.new_password), user.row["id"]),
        )
        audit.log(conn, str(user.row["id"]), "password_change")
