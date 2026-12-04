"""Co-working between departments on a project. A department joins only when both sides agree:

  invite   the owning department's management invites a department; that department's management accepts or declines
  request  another department's management asks to join a project its owner marked "open to co-working"; the owning
           department's management approves or declines

Someone who manages both departments (a Director above both, headquarters) simply adds the partner. "Open to
co-working" is off unless the owner turns it on, and shows other departments' management only the project name, the
owning department and the summary the owner wrote. Joining gives no access by itself beyond partner sharing; the owner
may additionally offer the project's other shareable documents up to a level, which is an ordinary revocable grant
limited to that project. Either side can end co-working, and every access that came with it stops at once."""
from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit, db
from ..access import load_org, managed_ids, manages
from ..deps import CurrentUser, require_roles
from ..policy import Role
from .grants import LevelName, _units_of, create_grant_row

router = APIRouter(prefix="/cowork", tags=["co-working"])

MANAGERS = (Role.HQ, Role.DIRECTOR, Role.HOD)

ITEMS = (
    "SELECT c.id, c.kind, c.status, c.message, c.offer_level, c.created_at, c.decided_at, c.decision_note, "
    "c.project_id, p.name AS project, c.dept_id, db.name || ' / ' || d.name AS department, p.owner_dept_id, "
    "ob.name || ' / ' || od.name AS owner, COALESCE(cu.full_name, cu.username) AS asked_by, "
    "COALESCE(du.full_name, du.username) AS decided_by_name "
    "FROM cowork_requests c JOIN projects p ON p.id = c.project_id "
    "JOIN departments d ON d.id = c.dept_id JOIN branches db ON db.id = d.branch_id "
    "JOIN departments od ON od.id = p.owner_dept_id JOIN branches ob ON ob.id = od.branch_id "
    "LEFT JOIN users cu ON cu.id = c.created_by LEFT JOIN users du ON du.id = c.decided_by "
)


class InviteIn(BaseModel):
    project_id: UUID
    dept_id: UUID
    message: Optional[str] = Field(default=None, max_length=500)
    offer_level: Optional[LevelName] = None


class JoinIn(BaseModel):
    project_id: UUID
    dept_id: UUID                                    # the caller's department that wants to join
    message: str = Field(min_length=3, max_length=500)


class DecisionIn(BaseModel):
    accept: bool
    level: Optional[LevelName] = None                # approving a request: other project documents to give as well
    note: Optional[str] = Field(default=None, max_length=500)


class OpenIn(BaseModel):
    open: bool
    summary: Optional[str] = Field(default=None, max_length=500)


# ---------------------------------------------------------------- shared with projects.py
def _project(conn, project_id) -> dict:
    row = conn.execute("SELECT id, name, owner_dept_id, open_to_cowork FROM projects WHERE id = %s",
                       (project_id,)).fetchone()
    if not row:
        raise HTTPException(404, "Project not found")
    return row


def _is_partner(conn, project_id, dept_id) -> bool:
    return conn.execute("SELECT 1 FROM project_departments WHERE project_id = %s AND dept_id = %s",
                        (project_id, dept_id)).fetchone() is not None


def _open_item(conn, project_id, dept_id):
    return conn.execute("SELECT id, kind FROM cowork_requests WHERE project_id = %s AND dept_id = %s "
                        "AND status = 'open' FOR UPDATE", (project_id, dept_id)).fetchone()


def _view(conn, item_id, managed: set) -> dict:
    return _public(conn.execute(ITEMS + "WHERE c.id = %s", (item_id,)).fetchone(), managed)


def _public(row: dict, managed: set) -> dict:
    row = dict(row)
    owner, dept = str(row["owner_dept_id"]) in managed, str(row["dept_id"]) in managed
    asker, answerer = (owner, dept) if row["kind"] == "invite" else (dept, owner)
    waiting = row["status"] == "open"
    return {**row, "can_decide": waiting and answerer, "can_withdraw": waiting and asker}


def _join(conn, actor_id, project: dict, dept_id, level: Optional[str], offered_by) -> Optional[UUID]:
    """The department becomes a partner; with a level, it also gets a grant limited to this project."""
    conn.execute("INSERT INTO project_departments(project_id, dept_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                 (project["id"], dept_id))
    if not level:
        return None
    return create_grant_row(conn, offered_by or actor_id, project["owner_dept_id"], "dept", dept_id,
                            project["id"], level, None)


def add_directly(conn, actor: dict, project: dict, dept_id, level: Optional[str] = None,
                 message: Optional[str] = None) -> UUID:
    """For someone who manages both sides: no agreement is needed, but both departments are told."""
    grant_id = _join(conn, actor["id"], project, dept_id, level, actor["id"])
    open_item = _open_item(conn, project["id"], dept_id)
    if open_item:
        item_id = open_item["id"]
        conn.execute("UPDATE cowork_requests SET status = 'accepted', decided_by = %s, decided_at = now(), "
                     "grant_id = %s WHERE id = %s", (actor["id"], grant_id, item_id))
    else:
        item_id = conn.execute(
            "INSERT INTO cowork_requests(project_id, dept_id, kind, status, message, offer_level, created_by, "
            "decided_by, decided_at, grant_id) VALUES (%s,%s,'invite','accepted',%s,%s,%s,%s,now(),%s) RETURNING id",
            (project["id"], dept_id, message, level, actor["id"], actor["id"], grant_id)).fetchone()["id"]
    audit.log(conn, str(actor["id"]), "project_partner_add",
              {"project_id": str(project["id"]), "dept_id": str(dept_id)})
    return item_id


def invite_or_add(conn, actor: dict, project: dict, dept_id, level: Optional[str] = None,
                  message: Optional[str] = None) -> tuple:
    """(item id, True if the department joined at once). The caller has checked authority over the owner."""
    if str(dept_id) == str(project["owner_dept_id"]):
        raise HTTPException(400, "The owning department is already part of the project")
    if not conn.execute("SELECT 1 FROM departments WHERE id = %s", (dept_id,)).fetchone():
        raise HTTPException(404, "Department not found")
    if _is_partner(conn, project["id"], dept_id):
        raise HTTPException(409, "That department is already a partner of this project")
    if manages(conn, actor, dept_id):
        return add_directly(conn, actor, project, dept_id, level, message), True
    waiting = _open_item(conn, project["id"], dept_id)
    if waiting:
        if waiting["kind"] == "request":
            raise HTTPException(409, "That department has already asked to co-work: answer its request")
        return waiting["id"], False
    item_id = conn.execute(
        "INSERT INTO cowork_requests(project_id, dept_id, kind, message, offer_level, created_by) "
        "VALUES (%s,%s,'invite',%s,%s,%s) RETURNING id",
        (project["id"], dept_id, message, level, actor["id"])).fetchone()["id"]
    audit.log(conn, str(actor["id"]), "cowork_invite",
              {"item_id": str(item_id), "project_id": str(project["id"]), "dept_id": str(dept_id),
               "offer_level": level})
    return item_id, False


def end_partnership(conn, actor: dict, project: dict, dept_id) -> None:
    """The department stops being a partner and everything that came with the co-working stops with it: its team
    members leave, grants on this project to it, to its people or from it are revoked (a unit-wide grant too, when no
    other department of that unit is still on the project), and requests about it that were still open are closed."""
    pid, did = project["id"], str(dept_id)
    conn.execute("DELETE FROM project_departments WHERE project_id = %s AND dept_id = %s", (pid, did))
    conn.execute("DELETE FROM project_members WHERE project_id = %s AND user_id IN "
                 "(SELECT id FROM users WHERE dept_id = %s)", (pid, did))
    gone = conn.execute("SELECT branch_id FROM departments WHERE id = %s", (did,)).fetchone()
    staying = conn.execute(
        "SELECT d.branch_id FROM departments d WHERE d.id = %s OR d.id IN "
        "(SELECT dept_id FROM project_departments WHERE project_id = %s)", (project["owner_dept_id"], pid)).fetchall()
    dead_units = set(_units_of(conn, gone["branch_id"]))
    for r in staying:
        dead_units -= set(_units_of(conn, r["branch_id"]))
    revoked = conn.execute(
        "UPDATE grants SET revoked_at = now(), revoked_by = %(me)s WHERE project_id = %(p)s AND revoked_at IS NULL "
        "AND (grantor_dept_id = %(d)s OR (grantee_type = 'dept' AND grantee_id = %(d)s) "
        "OR (grantee_type = 'user' AND grantee_id IN (SELECT id FROM users WHERE dept_id = %(d)s)) "
        "OR (grantee_type = 'branch' AND grantee_id = ANY(%(units)s::uuid[]))) RETURNING id",
        {"me": actor["id"], "p": pid, "d": did, "units": list(dead_units)}).fetchall()
    conn.execute(
        "UPDATE access_requests SET status = 'denied', decided_by = %(me)s, decided_at = now(), "
        "decision_note = 'The co-working ended' WHERE project_id = %(p)s AND status = 'open' "
        "AND (target_dept_id = %(d)s OR requester_id IN (SELECT id FROM users WHERE dept_id = %(d)s))",
        {"me": actor["id"], "p": pid, "d": did})
    conn.execute("INSERT INTO cowork_requests(project_id, dept_id, kind, status, created_by, decided_by, decided_at) "
                 "VALUES (%s,%s,'end','ended',%s,%s,now())", (pid, did, actor["id"], actor["id"]))
    audit.log(conn, str(actor["id"]), "project_partner_remove",
              {"project_id": str(pid), "dept_id": did, "revoked_grants": [str(g["id"]) for g in revoked]})


# ---------------------------------------------------------------- endpoints
@router.get("/requests")
def list_items(user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Invitations, requests and endings that involve a department the caller manages, newest first."""
    with db.connection() as conn:
        managed = managed_ids(conn, user.row)
        where, args = "", {}
        if user.role is not Role.HQ:
            where = "WHERE c.dept_id = ANY(%(m)s::uuid[]) OR p.owner_dept_id = ANY(%(m)s::uuid[]) "
            args = {"m": list(managed)}
        rows = conn.execute(ITEMS + where + "ORDER BY c.created_at DESC LIMIT 200", args).fetchall()
    return [_public(r, managed) for r in rows]


@router.get("/projects")
def my_projects(user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Projects owned by a department the caller manages: whether they are open to co-working and who has joined."""
    with db.connection() as conn:
        _, _, names = load_org(conn)
        rows = conn.execute("SELECT id, name, owner_dept_id, open_to_cowork, cowork_summary FROM projects "
                            "WHERE owner_dept_id = ANY(%s::uuid[]) ORDER BY lower(name)",
                            (list(managed_ids(conn, user.row)),)).fetchall()
        partners: dict = {}
        for r in conn.execute("SELECT project_id, dept_id FROM project_departments WHERE project_id = ANY(%s)",
                              ([p["id"] for p in rows],)).fetchall():
            partners.setdefault(r["project_id"], []).append(str(r["dept_id"]))
    return [{"id": str(p["id"]), "name": p["name"], "owner_dept_id": str(p["owner_dept_id"]),
             "owner": names.get(str(p["owner_dept_id"]), ""), "open": p["open_to_cowork"],
             "summary": p["cowork_summary"],
             "partners": sorted(({"id": d, "name": names.get(d, "")} for d in partners.get(p["id"], [])),
                                key=lambda x: x["name"].lower())} for p in rows]


@router.get("/open")
def open_projects(user: CurrentUser = Depends(require_roles(*MANAGERS))):
    """Projects their owners opened to co-working that a department of the caller could still join. Only the name,
    the owning department and the owner's summary: nothing else about the project is revealed."""
    with db.connection() as conn:
        managed = managed_ids(conn, user.row)
        _, _, names = load_org(conn)
        rows = conn.execute("SELECT id, name, owner_dept_id, cowork_summary FROM projects WHERE open_to_cowork "
                            "ORDER BY lower(name)").fetchall()
        taking: dict = {}
        for r in conn.execute("SELECT project_id, dept_id FROM project_departments").fetchall():
            taking.setdefault(str(r["project_id"]), set()).add(str(r["dept_id"]))
        asked: dict = {}
        for r in conn.execute("SELECT project_id, dept_id FROM cowork_requests WHERE status = 'open'").fetchall():
            asked.setdefault(str(r["project_id"]), set()).add(str(r["dept_id"]))
    out = []
    for p in rows:
        pid, owner = str(p["id"]), str(p["owner_dept_id"])
        on_it = taking.get(pid, set()) | {owner}
        if user.role is not Role.HQ and not managed - on_it:
            continue                                  # every department of the caller already takes part
        out.append({"id": pid, "name": p["name"], "owner_dept_id": owner, "owner": names.get(owner, ""),
                    "summary": p["cowork_summary"], "waiting": sorted(asked.get(pid, set()) & managed)})
    return out


@router.put("/projects/{project_id}")
def set_open(project_id: UUID, body: OpenIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    summary = (body.summary or "").strip() or None
    with db.connection() as conn:
        p = _project(conn, project_id)
        if not manages(conn, user.row, p["owner_dept_id"]):
            raise HTTPException(403, "Only the owning department's management can open a project to co-working")
        if body.open and not summary:
            raise HTTPException(422, "Write a short summary: with the project name it is all other departments see")
        conn.execute("UPDATE projects SET open_to_cowork = %s, cowork_summary = %s WHERE id = %s",
                     (body.open, summary, project_id))
        audit.log(conn, str(user.row["id"]), "cowork_open", {"project_id": str(project_id), "open": body.open})
    return {"id": str(project_id), "open": body.open, "summary": summary}


@router.post("/invite", status_code=201)
def invite(body: InviteIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    with db.connection() as conn:
        p = _project(conn, body.project_id)
        if not manages(conn, user.row, p["owner_dept_id"]):
            raise HTTPException(403, "Only the owning department's management can invite a department")
        item_id, _ = invite_or_add(conn, user.row, p, body.dept_id, body.offer_level,
                                   (body.message or "").strip() or None)
        return _view(conn, item_id, managed_ids(conn, user.row))


@router.post("/request", status_code=201)
def ask_to_join(body: JoinIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    with db.connection() as conn:
        if not manages(conn, user.row, body.dept_id):
            raise HTTPException(403, "You can only ask for a department you manage")
        p = conn.execute("SELECT id, name, owner_dept_id, open_to_cowork FROM projects WHERE id = %s",
                         (body.project_id,)).fetchone()
        # a project that is not open looks the same as one that does not exist
        if not p or not p["open_to_cowork"]:
            raise HTTPException(404, "Project not found among those open to co-working")
        if str(body.dept_id) == str(p["owner_dept_id"]) or _is_partner(conn, p["id"], body.dept_id):
            raise HTTPException(409, "That department already takes part in this project")
        managed = managed_ids(conn, user.row)
        message = body.message.strip()
        if str(p["owner_dept_id"]) in managed:
            return _view(conn, add_directly(conn, user.row, p, body.dept_id, None, message), managed)
        waiting = _open_item(conn, p["id"], body.dept_id)
        if waiting:
            if waiting["kind"] == "invite":
                raise HTTPException(409, "That department has already been invited: accept the invitation")
            return _view(conn, waiting["id"], managed)
        item_id = conn.execute(
            "INSERT INTO cowork_requests(project_id, dept_id, kind, message, created_by) "
            "VALUES (%s,%s,'request',%s,%s) RETURNING id", (p["id"], body.dept_id, message, user.row["id"])).fetchone()["id"]
        audit.log(conn, str(user.row["id"]), "cowork_request",
                  {"item_id": str(item_id), "project_id": str(p["id"]), "dept_id": str(body.dept_id)})
        return _view(conn, item_id, managed)


def _locked(conn, item_id):
    return conn.execute("SELECT id, project_id, dept_id, kind, status, offer_level, created_by FROM cowork_requests "
                        "WHERE id = %s FOR UPDATE", (item_id,)).fetchone()


@router.post("/requests/{item_id}/decide")
def decide(item_id: UUID, body: DecisionIn, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    with db.connection() as conn:
        c = _locked(conn, item_id)
        p = _project(conn, c["project_id"]) if c else None
        managed = managed_ids(conn, user.row)
        # an invitation is answered by the invited department, a request by the owner; strangers see "not found"
        if not c or str(c["dept_id"] if c["kind"] == "invite" else p["owner_dept_id"]) not in managed:
            raise HTTPException(404, "Invitation or request not found")
        if c["status"] != "open":
            raise HTTPException(409, f"This was already {c['status']}")
        if c["kind"] == "invite" and body.level is not None:
            raise HTTPException(400, "Only the owning department decides what is shared")
        grant_id = None
        if body.accept:
            if c["kind"] == "invite":
                level, offered_by = c["offer_level"], c["created_by"]
            else:
                level, offered_by = body.level, user.row["id"]
            grant_id = _join(conn, user.row["id"], p, c["dept_id"], level, offered_by)
        conn.execute(
            "UPDATE cowork_requests SET status = %s, decided_by = %s, decided_at = now(), decision_note = %s, "
            "grant_id = %s, offer_level = CASE WHEN kind = 'request' THEN %s::sensitivity ELSE offer_level END "
            "WHERE id = %s",
            ("accepted" if body.accept else "declined", user.row["id"], (body.note or "").strip() or None, grant_id,
             body.level if body.accept else None, item_id))
        audit.log(conn, str(user.row["id"]), "cowork_decide",
                  {"item_id": str(item_id), "project_id": str(p["id"]), "dept_id": str(c["dept_id"]),
                   "kind": c["kind"], "accepted": body.accept, "grant_id": str(grant_id) if grant_id else None})
        return _view(conn, item_id, managed)


@router.post("/requests/{item_id}/withdraw")
def withdraw(item_id: UUID, user: CurrentUser = Depends(require_roles(*MANAGERS))):
    with db.connection() as conn:
        c = _locked(conn, item_id)
        p = _project(conn, c["project_id"]) if c else None
        managed = managed_ids(conn, user.row)
        if not c or str(p["owner_dept_id"] if c["kind"] == "invite" else c["dept_id"]) not in managed:
            raise HTTPException(404, "Invitation or request not found")
        if c["status"] != "open":
            raise HTTPException(409, f"This was already {c['status']}")
        conn.execute("UPDATE cowork_requests SET status = 'withdrawn', decided_by = %s, decided_at = now() "
                     "WHERE id = %s", (user.row["id"], item_id))
        audit.log(conn, str(user.row["id"]), "cowork_withdraw",
                  {"item_id": str(item_id), "project_id": str(p["id"]), "dept_id": str(c["dept_id"]),
                   "kind": c["kind"]})
        return _view(conn, item_id, managed)
