"""What the bell shows: counts only, never anyone's words.

  inbox   access requests, co-working invitations and requests to join waiting for the caller's decision (they stay
          until decided)
  mine    the caller's own requests that were approved or refused since they last looked
  grants  grants concerning the caller that were made or revoked by somebody else since they last looked
  cowork  for management: co-working that somebody else accepted, declined or ended since they last looked
  accounts  for headquarters: requests for new accounts waiting for a decision (shown on Administration, not in `total`,
          which belongs to Requests & grants)

The client marks "mine", "grants" or "cowork" as seen when the person opens that list."""
from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .. import db
from ..access import managed_ids, subtree
from ..deps import CurrentUser, get_current_user
from ..policy import Role
from .grants import LISTING, concerning

router = APIRouter(prefix="/notifications", tags=["notifications"])

# an account made after the table was created has seen nothing since it began
SINCE = ("COALESCE((SELECT seen_at FROM access_seen WHERE user_id = %(me)s AND box = '{box}'), "
         "(SELECT created_at FROM users WHERE id = %(me)s))")


class SeenIn(BaseModel):
    box: Literal["mine", "grants", "cowork"]


def _waiting(conn, user: CurrentUser) -> int:
    if user.role is Role.EMPLOYEE:
        return 0
    if user.role is Role.HQ:
        where, args = "true", ()
    elif user.role is Role.DIRECTOR:
        where, args = "d.branch_id = ANY(%s::uuid[])", (list(subtree(conn, user.row["branch_id"])),)
    else:
        where, args = "d.id = %s", (user.row["dept_id"],)
    return conn.execute("SELECT count(*) AS n FROM access_requests ar JOIN departments d ON d.id = ar.target_dept_id "
                        f"WHERE ar.status = 'open' AND {where}", args).fetchone()["n"]


COWORK = "SELECT count(*) AS n FROM cowork_requests c JOIN projects p ON p.id = c.project_id WHERE "


def _cowork_waiting(conn, user: CurrentUser) -> int:
    """Invitations to the caller's departments and requests to join their projects that are still open."""
    if user.role is Role.EMPLOYEE:
        return 0
    return conn.execute(
        COWORK + "c.status = 'open' AND ((c.kind = 'invite' AND c.dept_id = ANY(%(m)s::uuid[])) "
        "OR (c.kind = 'request' AND p.owner_dept_id = ANY(%(m)s::uuid[])))",
        {"m": list(managed_ids(conn, user.row))}).fetchone()["n"]


def _cowork_news(conn, user: CurrentUser) -> int:
    """Headquarters manages co-working from Administration and has nothing to be told here."""
    if user.role not in (Role.HOD, Role.DIRECTOR):
        return 0
    return conn.execute(
        COWORK + "c.status IN ('accepted', 'declined', 'ended') AND c.decided_by IS DISTINCT FROM %(me)s "
        "AND c.decided_at > " + SINCE.format(box="cowork") +
        " AND (c.dept_id = ANY(%(m)s::uuid[]) OR p.owner_dept_id = ANY(%(m)s::uuid[]))",
        {"me": user.row["id"], "m": list(managed_ids(conn, user.row))}).fetchone()["n"]


def _since(conn, me, box: str):
    return conn.execute("SELECT " + SINCE.format(box=box) + " AS at", {"me": me}).fetchone()["at"]


@router.get("")
def counts(user: CurrentUser = Depends(get_current_user)):
    me = user.row["id"]
    with db.connection() as conn:
        inbox = _waiting(conn, user) + _cowork_waiting(conn, user)
        cowork = _cowork_news(conn, user)
        accounts = (conn.execute("SELECT count(*) AS n FROM account_requests WHERE status = 'open'").fetchone()["n"]
                    if user.role is Role.HQ else 0)
        mine = conn.execute(
            "SELECT count(*) AS n FROM access_requests WHERE requester_id = %(me)s AND status <> 'open' "
            "AND decided_by IS DISTINCT FROM %(me)s AND decided_at > " + SINCE.format(box="mine"),
            {"me": me}).fetchone()["n"]
        where, args = concerning(conn, user)
        args["me"] = me
        since = SINCE.format(box="grants")
        # each event is announced once: a grant that answered the caller's own request is under "mine", and for
        # management whatever came with joining or ending co-working is under "cowork"
        made = ("NOT EXISTS (SELECT 1 FROM access_requests a WHERE a.grant_id = g.id AND a.requester_id = %(me)s)")
        gone = "true"
        if user.role in (Role.HOD, Role.DIRECTOR):
            made += " AND NOT EXISTS (SELECT 1 FROM cowork_requests c WHERE c.grant_id = g.id)"
            gone = ("NOT EXISTS (SELECT 1 FROM cowork_requests c WHERE c.kind = 'end' "
                    "AND c.project_id = g.project_id AND c.decided_at = g.revoked_at)")
        grants = conn.execute(
            f"SELECT count(*) AS n FROM ({LISTING} WHERE {where} AND ("
            f"(g.created_at > {since} AND g.created_by <> %(me)s AND {made}) "
            f"OR (g.revoked_at > {since} AND g.revoked_by IS DISTINCT FROM %(me)s AND {gone}))) AS changed",
            args).fetchone()["n"]
    return {"inbox": inbox, "mine": mine, "grants": grants, "cowork": cowork, "accounts": accounts,
            "total": inbox + mine + grants + cowork}


@router.post("/seen")
def mark_seen(body: SeenIn, user: CurrentUser = Depends(get_current_user)):
    """Returns when the list was looked at before, so the screen can mark what is new."""
    me = user.row["id"]
    with db.connection() as conn:
        before = _since(conn, me, body.box)
        conn.execute("INSERT INTO access_seen(user_id, box, seen_at) VALUES (%s,%s,now()) "
                     "ON CONFLICT (user_id, box) DO UPDATE SET seen_at = now()", (me, body.box))
    return {"previous": before}
