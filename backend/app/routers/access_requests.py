"""Access requests, raised from a RESTRICTED chat reply or for a joint project (coprojects.py).

From a chat reply the client sends only the chat message id; the server reads the restricted department ids from that
message's server-side metadata, so the client never learns or chooses them. The target department's
HOD (or the Directors above it / HQ) approves or denies. Approval creates a revocable grant to the requester's
department (or unit, for a Director), or to that one person if the decider chooses. A same-department request
(the user lacks the clearance, not the department) is approved by raising that employee's clearance instead,
since a grant never changes access to the grantor's own department."""
from __future__ import annotations

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import audit, db
from ..access import can_access_dept, subtree, unit_path_sql
from ..deps import CurrentUser, get_current_user, require_roles
from ..policy import Role
from .grants import LevelName, _future, create_grant_row, validate_project_for_grantor

router = APIRouter(prefix="/access-requests", tags=["access-requests"])

LISTING = (
    "SELECT ar.id, ar.status, ar.question, ar.created_at, ar.decided_at, ar.grant_id, ar.decision_note, "
    f"{unit_path_sql('td.branch_id')} || ' / ' || td.name AS target, COALESCE(u.full_name, u.username) AS requester, u.designation AS requester_title, "
    f"{unit_path_sql('u.branch_id')} AS requester_branch, "
    "rd.name AS requester_dept, td.branch_id AS _target_branch, ar.project_id, p.name AS project "
    "FROM access_requests ar JOIN departments td ON td.id = ar.target_dept_id "
    "JOIN users u ON u.id = ar.requester_id "
    "LEFT JOIN projects p ON p.id = ar.project_id "
    "LEFT JOIN departments rd ON rd.id = u.dept_id "
)


class RequestIn(BaseModel):
    message_id: UUID


class DecisionIn(BaseModel):
    approve: bool
    max_level: LevelName = "internal"
    grant_to: Literal["department", "person"] = "department"
    project_id: Optional[UUID] = None
    expires_at: Optional[datetime] = None
    note: Optional[str] = Field(default=None, max_length=500)


def _public(row: dict, inbox: bool) -> dict:
    row = dict(row)
    row.pop("_target_branch", None)
    if not inbox:
        for k in ("requester", "requester_title", "requester_branch", "requester_dept"):
            row.pop(k, None)
    return row


@router.post("", status_code=201)
def create_requests(body: RequestIn, user: CurrentUser = Depends(get_current_user)):
    """One request per restricted department named in the user's own restricted chat reply."""
    uid = user.row["id"]
    with db.connection() as conn:
        msg = conn.execute(
            "SELECT m.id, m.session_id, m.created_at, m.meta FROM chat_messages m "
            "JOIN chat_sessions s ON s.id = m.session_id "
            "WHERE m.id = %s AND s.user_id = %s AND m.role = 'assistant'", (body.message_id, uid)).fetchone()
        if not msg:
            raise HTTPException(404, "Chat message not found")
        meta = msg["meta"] or {}
        dept_ids = meta.get("restricted_dept_ids") or []
        # restricted_dept_ids is only ever set by the server for a RESTRICTED reply or an answered reply that carries
        # the "more information is restricted" notice, so it is the one thing to check
        if not dept_ids:
            raise HTTPException(400, "That reply was not a restricted one, so there is nothing to request")
        q = conn.execute(
            "SELECT content FROM chat_messages WHERE session_id = %s AND role = 'user' AND created_at <= %s "
            "ORDER BY created_at DESC LIMIT 1", (msg["session_id"], msg["created_at"])).fetchone()
        question = q["content"] if q else None
        out = []
        for did in dept_ids:
            if not conn.execute("SELECT 1 FROM departments WHERE id = %s", (did,)).fetchone():
                continue                                   # the department was removed since the reply
            existing = conn.execute(LISTING + "WHERE ar.requester_id = %s AND ar.target_dept_id = %s "
                                    "AND ar.project_id IS NULL AND ar.status = 'open'", (uid, did)).fetchone()
            if existing:
                out.append(_public(existing, False))
                continue
            rid = conn.execute(
                "INSERT INTO access_requests(requester_id, target_dept_id, question, message_id) "
                "VALUES (%s,%s,%s,%s) RETURNING id", (uid, did, question, body.message_id)).fetchone()["id"]
            audit.log(conn, str(uid), "access_request_create",
                      {"request_id": str(rid), "target_dept_id": str(did), "message_id": str(body.message_id)})
            out.append(_public(conn.execute(LISTING + "WHERE ar.id = %s", (rid,)).fetchone(), False))
        return out


@router.get("")
def list_requests(box: Literal["mine", "inbox"] = "mine", status: Optional[Literal["open", "approved", "denied"]] = None,
                  user: CurrentUser = Depends(get_current_user)):
    r = user.row
    with db.connection() as conn:
        args: list = []
        if box == "mine":
            where = "ar.requester_id = %s"
            args.append(r["id"])
        else:
            if user.role is Role.EMPLOYEE:
                raise HTTPException(403, "Only HODs, Directors and HQ have an inbox")
            if user.role is Role.HQ:
                where = "true"
            elif user.role is Role.DIRECTOR:
                where, args = "td.branch_id = ANY(%s::uuid[])", [list(subtree(conn, r["branch_id"]))]
            else:
                where, args = "ar.target_dept_id = %s", [r["dept_id"]]
        if status:
            where += " AND ar.status = %s"
            args.append(status)
        rows = conn.execute(LISTING + f"WHERE {where} ORDER BY ar.created_at DESC", args).fetchall()
    return [_public(x, box == "inbox") for x in rows]


@router.post("/{request_id}/decide")
def decide_request(request_id: UUID, body: DecisionIn,
                   user: CurrentUser = Depends(require_roles(Role.HQ, Role.DIRECTOR, Role.HOD))):
    expires = _future(body.expires_at) if body.approve else None
    with db.connection() as conn:
        ar = conn.execute("SELECT id, requester_id, target_dept_id, project_id, status FROM access_requests "
                          "WHERE id = %s FOR UPDATE", (request_id,)).fetchone()
        dept = conn.execute("SELECT id, branch_id FROM departments WHERE id = %s",
                            (ar["target_dept_id"],)).fetchone() if ar else None
        # not found and not-yours look the same to a stranger
        if not ar or not can_access_dept(conn, user.row, dept):
            raise HTTPException(404, "Access request not found")
        if ar["status"] != "open":
            raise HTTPException(409, f"This request was already {ar['status']}")
        grant_id, effect = None, None
        if body.approve:
            req = conn.execute("SELECT id, role, branch_id, dept_id FROM users WHERE id = %s",
                               (ar["requester_id"],)).fetchone()
            project_id = body.project_id
            if ar["project_id"] is not None:
                # asked for one project: approval can never give more than that project
                if project_id is not None and str(project_id) != str(ar["project_id"]):
                    raise HTTPException(400, "This request is for one project: it can only be approved for that project")
                project_id = ar["project_id"]
            if project_id is not None:
                validate_project_for_grantor(conn, project_id, ar["target_dept_id"])
            if req["dept_id"] is not None and str(req["dept_id"]) == str(ar["target_dept_id"]):
                # own department, insufficient clearance: raise the employee's clearance
                if req["role"] != "employee":
                    raise HTTPException(400, "Requester already has full access to their own department")
                conn.execute("UPDATE users SET clearance = 'confidential' WHERE id = %s", (req["id"],))
                audit.log(conn, str(user.row["id"]), "user_set_clearance",
                          {"target": str(req["id"]), "to": "confidential", "via_access_request": str(request_id)})
                effect = "clearance_raised"
            else:
                if body.grant_to == "person":
                    gtype, gid = "user", req["id"]
                else:
                    gtype, gid = ("dept", req["dept_id"]) if req["dept_id"] is not None else ("branch", req["branch_id"])
                if gid is None:
                    raise HTTPException(400, "Requester has no department or unit to grant to")
                grant_id = create_grant_row(conn, user.row["id"], ar["target_dept_id"], gtype, gid,
                                            project_id, body.max_level, expires)
                effect = f"grant_to_{gtype}"
        conn.execute(
            "UPDATE access_requests SET status = %s, decided_by = %s, decided_at = now(), grant_id = %s, "
            "decision_note = %s WHERE id = %s",
            ("approved" if body.approve else "denied", user.row["id"], grant_id, body.note, request_id))
        audit.log(conn, str(user.row["id"]), "access_request_decide",
                  {"request_id": str(request_id), "approved": body.approve, "effect": effect,
                   "grant_id": str(grant_id) if grant_id else None})
        row = conn.execute(LISTING + "WHERE ar.id = %s", (request_id,)).fetchone()
    return {**_public(row, True), "effect": effect}
