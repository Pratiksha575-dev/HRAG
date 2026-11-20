"""FastAPI dependencies: current user + role guards."""
from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import db
from .policy import Level, Role, User
from .security import decode_token

_bearer = HTTPBearer(auto_error=False)


@dataclass
class CurrentUser:
    row: dict

    @property
    def policy_user(self) -> User:
        r = self.row
        return User(
            id=str(r["id"]),
            role=Role(r["role"]),
            branch_id=str(r["branch_id"]) if r["branch_id"] else None,
            dept_id=str(r["dept_id"]) if r["dept_id"] else None,
            clearance=Level[r["clearance"].upper()] if r.get("clearance") else None,
        )

    @property
    def role(self) -> Role:
        return Role(self.row["role"])


def get_current_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
) -> CurrentUser:
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing token")
    if creds is None:
        raise unauthorized
    uid = decode_token(creds.credentials)
    if not uid:
        raise unauthorized
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, username, full_name, role, branch_id, dept_id, is_active, clearance "
            "FROM users WHERE id = %s",
            (uid,),
        ).fetchone()
    if row is None or not row["is_active"]:
        raise unauthorized
    return CurrentUser(row)


def require_roles(*roles: Role):
    def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return user

    return guard
