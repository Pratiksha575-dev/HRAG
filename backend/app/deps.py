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


def get_signed_in_user(
    creds: HTTPAuthorizationCredentials = Depends(_bearer),
) -> CurrentUser:
    """A valid, active sign-in. Only the "who am I" and "change my password" endpoints stop here."""
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or missing token")
    if creds is None:
        raise unauthorized
    claims = decode_token(creds.credentials)
    if not claims:
        raise unauthorized
    uid, version = claims
    with db.connection() as conn:
        row = conn.execute(
            "SELECT id, username, full_name, designation, role, branch_id, dept_id, is_active, clearance, "
            "must_change_password, token_version FROM users WHERE id = %s",
            (uid,),
        ).fetchone()
    if row is None or not row["is_active"] or row["token_version"] != version:
        raise unauthorized
    return CurrentUser(row)


def get_current_user(user: CurrentUser = Depends(get_signed_in_user)) -> CurrentUser:
    """Everything else: a temporary password has to be replaced first."""
    if user.row["must_change_password"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Change your temporary password before continuing")
    return user


def require_roles(*roles: Role):
    def guard(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Not allowed for your role")
        return user

    return guard
