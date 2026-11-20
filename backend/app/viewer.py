"""Document / cited-source viewer.

A user may open a document only through THEIR OWN current scopes (own department, grants, public tier), the
same engine that answers chat questions, so revoking a grant closes the viewer on the next request. Passages the
user may not read are never sent: they come back as a bare `restricted` marker (no text, no level, no length),
adjacent ones merged, so the client can draw a blurred/locked block. A document with no readable passage at all
is reported as 404 (its existence is not revealed)."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

from psycopg import sql

from . import audit, chat_service, db
from .config import get_settings
from .policy import ChunkLabel, Level, User, decide, effective_scopes
from .retrieval import SCHEMA_RE


class ViewError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def view_document(user_row: dict, policy_user: User, doc_id: UUID, focus_chunk: Optional[int] = None) -> dict:
    now = datetime.now(timezone.utc)
    s = get_settings()
    with db.connection() as conn:
        doc = conn.execute(
            "SELECT d.id, d.dept_id, d.project_id, d.filename, d.doc_type, d.default_level, d.created_at, "
            "p.name AS project_name FROM documents d LEFT JOIN projects p ON p.id = d.project_id "
            "WHERE d.id = %s", (doc_id,)).fetchone()
        if doc is None:
            raise ViewError(404, "Document not found")
        dept_branch, leaves, names = chat_service._load_org(conn)
        leaf = str(doc["dept_id"])
        schema = leaves.get(leaf)
        scopes = effective_scopes(policy_user, dept_branch, chat_service._load_grants(conn, now), now,
                                  s.public_org_wide)
        if schema is None or not SCHEMA_RE.match(schema) or not any(x.leaf_id == leaf for x in scopes):
            raise ViewError(404, "Document not found")
        rows = conn.execute(
            sql.SQL("SELECT id, ordinal, content, project_id, level, shareable FROM {}.chunks "
                    "WHERE document_id = %s ORDER BY ordinal").format(sql.Identifier(schema)), (doc_id,)).fetchall()

        passages: List[dict] = []
        readable = 0
        for r in rows:
            label = ChunkLabel(leaf, str(r["project_id"]) if r["project_id"] else None,
                               Level[r["level"].upper()], bool(r["shareable"]))
            if decide(scopes, label):                       # second line: the policy engine decides per passage
                readable += 1
                passages.append({"id": r["id"], "ordinal": r["ordinal"], "level": r["level"],
                                 "text": r["content"], "cited": r["id"] == focus_chunk})
            elif not passages or not passages[-1].get("restricted"):
                passages.append({"restricted": True})       # merged; reveals no text, level or length
        if readable == 0:
            raise ViewError(404, "Document not found")
        audit.log(conn, str(user_row["id"]), "document_view",
                  detail={"document_id": str(doc_id), "passages_shown": readable,
                          "focus_chunk": focus_chunk})
    return {
        "document": {"id": str(doc["id"]), "filename": doc["filename"], "doc_type": doc["doc_type"],
                     "department": names.get(leaf, ""), "project": doc["project_name"],
                     "created_at": doc["created_at"]},
        "passages": passages,
        "has_restricted": any(p.get("restricted") for p in passages),
    }
