"""
Policy engine for the Hierarchical RAG system.

Single source of truth for "who may read which chunk". It is pure Python (no DB,
no web framework) so it is easy to unit test. The retrieval layer uses
`effective_scopes()` to build a pre-filter for every leaf index, and calls
`decide()` again on each retrieved chunk as a second, independent check.

Organisation
------------
A tree of units (headquarters -> research clusters -> laboratories) whose leaves are
departments (headquarters divisions are departments directly under headquarters). Each
department owns its content. Projects live in a department and may have partner
departments anywhere in the organisation.

Content label (set by the owning department at upload, per file or paragraph):
    level           PUBLIC < CLUSTER < LAB < INTERNAL < CONFIDENTIAL
                    (shown as Institute-wide, Cluster, Laboratory, Department, Confidential)
    shareable       False => "department restricted": never visible through the wider
                    levels, grants or project partners. Still visible to the department
                    and its management chain.
    partner_shared  "share with project partners": the project's partner team, partner
                    heads and their management may read it without a request.

Who reads what:
    EMPLOYEE  own dept up to INTERNAL (confidential for projects where they are Principal
              Investigator or cleared; everything up to confidential with a raised clearance)
    HOD       own dept, everything
    DIRECTOR  heads a unit (cluster or laboratory): every dept under it, everything
    HQ        every dept, everything
    everyone  public content of every dept; CLUSTER content of the own cluster; LAB content
              of the own laboratory (shareable content only)

Beyond that, access comes only from Grants (to a department, a unit or a person; optional
project, maximum level, expiry; revocable; shareable content only) and from partner sharing.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum, IntEnum
from typing import Iterable, Mapping, Optional, Tuple, Union


class Level(IntEnum):
    PUBLIC = 0
    CLUSTER = 1
    LAB = 2
    INTERNAL = 3
    CONFIDENTIAL = 4


class Role(str, Enum):
    EMPLOYEE = "employee"
    HOD = "hod"
    DIRECTOR = "director"
    HQ = "hq"


@dataclass(frozen=True)
class DeptPlace:
    """Where a department sits in the tree."""
    units: Tuple[str, ...]            # parent unit first, then its parents up to the root
    lab: Optional[str] = None         # the laboratory above it (None for headquarters divisions)
    cluster: Optional[str] = None     # the research cluster above it


@dataclass(frozen=True)
class ProjectInfo:
    owner_dept_id: str
    partner_dept_ids: frozenset = frozenset()

    @property
    def departments(self) -> frozenset:
        """Owner and partners: each may store documents under the project and share them with the others."""
        return self.partner_dept_ids | {self.owner_dept_id}


@dataclass(frozen=True)
class Membership:
    project_id: str
    role: str = "member"              # "pi" | "member"
    cleared: bool = False             # may read confidential content of the project (own department only)


@dataclass(frozen=True)
class User:
    id: str
    role: Role
    branch_id: Optional[str] = None  # unit: the one a Director heads, or the parent unit of the dept; None for HQ
    dept_id: Optional[str] = None    # set for EMPLOYEE and HOD
    # Admin-set override of an EMPLOYEE's own-dept level (None = role default INTERNAL).
    # It can only raise access, and only inside the employee's own department.
    clearance: Optional[Level] = None
    memberships: frozenset = field(default_factory=frozenset)      # of Membership


@dataclass(frozen=True)
class Grant:
    id: str
    grantor_dept_id: str
    grantee_type: str            # "dept" | "branch" (any unit) | "user"
    grantee_id: str
    max_level: Level
    project_id: Optional[str] = None   # None => all shareable content of grantor
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None

    def is_active(self, now: datetime) -> bool:
        # Revoked is revoked, whatever the clocks say: the database stamps revoked_at with a finer clock than Python
        # reads (Windows: up to ~16 ms apart), so comparing it with `now` would keep a just-revoked grant alive.
        if self.revoked_at is not None:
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
    partner_shared: bool = False


@dataclass(frozen=True)
class LeafScope:
    """One way a user may read a leaf index. A user can hold several per leaf;
    the retrieval filter is the OR of them."""
    leaf_id: str
    max_level: Level
    project_ids: Optional[frozenset]   # None => any project
    shareable_only: bool
    source: str                        # own | branch | hq | grant | public | cluster | lab | project | partner
    partner_only: bool = False         # only chunks marked "share with project partners"


Places = Mapping[str, Union[DeptPlace, str]]      # dept_id -> place (a plain str means "directly in that lab")


def _place(value: Union[DeptPlace, str]) -> DeptPlace:
    return value if isinstance(value, DeptPlace) else DeptPlace((value,), lab=value)


def _unit_chain(user: User, places: Mapping[str, DeptPlace]) -> tuple:
    """(units the user belongs to, own laboratory, own cluster)."""
    if user.dept_id and user.dept_id in places:
        p = places[user.dept_id]
        return p.units, p.lab, p.cluster
    if user.branch_id:                              # a Director: seen from any department under the headed unit
        for p in places.values():
            if user.branch_id in p.units:
                chain = p.units[p.units.index(user.branch_id):]
                lab = p.lab if p.lab in chain else None
                cluster = p.cluster if p.cluster in chain else None
                return chain, lab, cluster
        return (user.branch_id,), None, None
    return (), None, None


def effective_scopes(
    user: User,
    depts: Places,
    grants: Iterable[Grant] = (),
    now: Optional[datetime] = None,
    public_org_wide: bool = True,
    projects: Optional[Mapping[str, ProjectInfo]] = None,
) -> list:
    now = now or datetime.now(timezone.utc)
    places = {d: _place(v) for d, v in depts.items()}
    projects = projects or {}
    scopes: list = []

    if user.role is Role.HQ:
        return [LeafScope(d, Level.CONFIDENTIAL, None, False, "hq") for d in places]  # HQ sees everything

    managed: set = set()
    if user.role is Role.DIRECTOR:
        managed = {d for d, p in places.items() if user.branch_id in p.units}
        scopes += [LeafScope(d, Level.CONFIDENTIAL, None, False, "branch") for d in places if d in managed]
    elif user.role is Role.HOD and user.dept_id:
        managed = {user.dept_id}
        scopes.append(LeafScope(user.dept_id, Level.CONFIDENTIAL, None, False, "own"))
    elif user.role is Role.EMPLOYEE and user.dept_id:
        lvl = max(Level.INTERNAL, user.clearance) if user.clearance is not None else Level.INTERNAL
        scopes.append(LeafScope(user.dept_id, lvl, None, False, "own"))
        # Principal Investigator / cleared team member: confidential content of THOSE projects of the own dept
        confidential = frozenset(
            m.project_id for m in user.memberships
            if (m.role == "pi" or m.cleared) and m.project_id in projects
            and user.dept_id in projects[m.project_id].departments)
        if confidential:
            scopes.append(LeafScope(user.dept_id, Level.CONFIDENTIAL, confidential, False, "project"))

    chain, lab, cluster = _unit_chain(user, places)

    # wider audiences, shareable content only
    if public_org_wide:
        scopes += [LeafScope(d, Level.PUBLIC, None, True, "public") for d in places]
    if cluster is not None:
        scopes += [LeafScope(d, Level.CLUSTER, None, True, "cluster") for d, p in places.items() if p.cluster == cluster]
    if lab is not None:
        scopes += [LeafScope(d, Level.LAB, None, True, "lab") for d, p in places.items() if p.lab == lab]

    # project partners: documents a participating department marked "share with project partners" are readable by the
    # project team members, and by the heads (and their management) of the OTHER participating departments
    member_of = {m.project_id for m in user.memberships}
    for pid, info in projects.items():
        for leaf in info.departments:
            if leaf not in places or leaf == user.dept_id or leaf in managed:
                continue
            if pid in member_of or (managed & (info.departments - {leaf})):
                scopes.append(LeafScope(leaf, Level.CONFIDENTIAL, frozenset([pid]), True, "partner",
                                        partner_only=True))

    for g in grants:
        if not g.is_active(now) or g.grantor_dept_id not in places:
            continue
        if g.grantor_dept_id == user.dept_id:
            continue   # a grant never changes access to the user's OWN dept (role/clearance/projects govern that)
        matches = ((g.grantee_type == "dept" and g.grantee_id == user.dept_id)
                   or (g.grantee_type == "branch" and g.grantee_id in chain)
                   or (g.grantee_type == "user" and g.grantee_id == user.id))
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
        and (not scope.partner_only or chunk.partner_shared)
    )


def decide(scopes: Iterable[LeafScope], chunk: ChunkLabel) -> bool:
    """Second-line check applied to every retrieved chunk."""
    return any(scope_allows(s, chunk) for s in scopes)
