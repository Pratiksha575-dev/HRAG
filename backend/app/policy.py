"""
Policy engine for the Hierarchical RAG system.

Single source of truth for "who may read which chunk". It is pure Python (no DB,
no web framework) so it is easy to unit test. The retrieval layer uses
`effective_scopes()` to build a pre-filter for every leaf index, and calls
`decide()` again on each retrieved chunk as a second, independent check.

Model
-----
Content label (set by the owning department at upload, per file or paragraph):
    level      PUBLIC < INTERNAL < CONFIDENTIAL
    shareable  False => "dept only": never visible through grants or the public
               tier. Still visible to the department's own HOD, the branch
               Director and HQ (no secrets from the management chain).

Roles:
    EMPLOYEE  own dept, up to INTERNAL
    HOD       own dept, everything
    DIRECTOR  every dept in own branch, everything
    HQ        every dept, everything

Cross-dept / cross-branch access happens only through Grants:
    grantor dept -> grantee dept or grantee branch, optional project limit,
    max level, optional expiry, revocable. Grants only ever expose shareable
    content.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Iterable, Mapping, Optional


class Level(IntEnum):
    PUBLIC = 0
    INTERNAL = 1
    CONFIDENTIAL = 2


class Role(str, Enum):
    EMPLOYEE = "employee"
    HOD = "hod"
    DIRECTOR = "director"
    HQ = "hq"


@dataclass(frozen=True)
class User:
    id: str
    role: Role
    branch_id: Optional[str] = None  # None only for HQ
    dept_id: Optional[str] = None    # set for EMPLOYEE and HOD
    # Admin-set override of an EMPLOYEE's own-dept level (None = role default INTERNAL).
    # It can only raise access, and only inside the employee's own department.
    clearance: Optional[Level] = None


@dataclass(frozen=True)
class Grant:
    id: str
    grantor_dept_id: str
    grantee_type: str            # "dept" | "branch"
    grantee_id: str
    max_level: Level
    project_id: Optional[str] = None   # None => all shareable content of grantor
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None

    def is_active(self, now: datetime) -> bool:
        if self.revoked_at is not None and self.revoked_at <= now:
            return False
        if self.expires_at is not None and self.expires_at <= now:
            return False
        return True


@dataclass(frozen=True)
class ChunkLabel:
    leaf_id: str                 # owning department
    project_id: Optional[str]
    level: Level
    shareable: bool = True


@dataclass(frozen=True)
class LeafScope:
    """One way a user may read a leaf index. A user can hold several per leaf;
    the retrieval filter is the OR of them."""
    leaf_id: str
    max_level: Level
    project_ids: Optional[frozenset]   # None => any project
    shareable_only: bool
    source: str                        # own | branch | hq | grant | public


def effective_scopes(
    user: User,
    dept_branch: Mapping[str, str],    # dept_id -> branch_id (all leaves)
    grants: Iterable[Grant] = (),
    now: Optional[datetime] = None,
    public_org_wide: bool = True,
) -> list:
    now = now or datetime.now(timezone.utc)
    scopes: list = []

    if user.role is Role.HQ:
        scopes += [
            LeafScope(d, Level.CONFIDENTIAL, None, False, "hq") for d in dept_branch
        ]
        return scopes  # HQ already sees everything

    if user.role is Role.DIRECTOR:
        scopes += [
            LeafScope(d, Level.CONFIDENTIAL, None, False, "branch")
            for d, b in dept_branch.items()
            if b == user.branch_id
        ]
    elif user.role is Role.HOD and user.dept_id:
        scopes.append(LeafScope(user.dept_id, Level.CONFIDENTIAL, None, False, "own"))
    elif user.role is Role.EMPLOYEE and user.dept_id:
        lvl = max(Level.INTERNAL, user.clearance) if user.clearance is not None else Level.INTERNAL
        scopes.append(LeafScope(user.dept_id, lvl, None, False, "own"))

    if public_org_wide:
        scopes += [
            LeafScope(d, Level.PUBLIC, None, True, "public") for d in dept_branch
        ]

    for g in grants:
        if not g.is_active(now) or g.grantor_dept_id not in dept_branch:
            continue
        if g.grantor_dept_id == user.dept_id:
            continue   # a grant never changes access to the user's OWN dept (role/clearance govern that)
        matches = (g.grantee_type == "dept" and g.grantee_id == user.dept_id) or (
            g.grantee_type == "branch" and g.grantee_id == user.branch_id
        )
        if matches:
            pids = frozenset([g.project_id]) if g.project_id else None
            scopes.append(LeafScope(g.grantor_dept_id, g.max_level, pids, True, "grant"))

    return scopes


def scope_allows(scope: LeafScope, chunk: ChunkLabel) -> bool:
    return (
        chunk.leaf_id == scope.leaf_id
        and chunk.level <= scope.max_level
        and (scope.project_ids is None or chunk.project_id in scope.project_ids)
        and (not scope.shareable_only or chunk.shareable)
    )


def decide(scopes: Iterable[LeafScope], chunk: ChunkLabel) -> bool:
    """Second-line check applied to every retrieved chunk."""
    return any(scope_allows(s, chunk) for s in scopes)
