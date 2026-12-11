"""Document / cited-source viewer, and download of the original file.

A user may open a document only through THEIR OWN current scopes (own department, grants, public tier), the
same engine that answers chat questions, so revoking a grant closes the viewer on the next request. Passages the
user may not read are never sent: they come back as a bare `restricted` marker (no text, no level, no length),
adjacent ones merged, so the client can draw a blurred/locked block. A document with no readable passage at all
is reported as 404 (its existence is not revealed).

DOWNLOAD hands over the whole original file, so it needs more than viewing: EVERY passage must be readable, and so
must the file at its own default level (an original can hold things, such as pictures, that never became passages).
A document the owning department marked view-only can be downloaded only by that department's management."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from psycopg import sql

from . import access, audit, db
from .policy import ChunkLabel, Level, Role, User, decide
from .retrieval import SCHEMA_RE, _scope_sql

PARTLY = "Parts of this document are restricted for you, so the file cannot be downloaded."
VIEW_ONLY = "The owning department has made this document view-only."
NOT_STORED = "The original file was not kept for this document (it was added before downloads existed)."


class ViewError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _open(conn, policy_user: User, doc_id: UUID):
    """The document, its passages and what the user may read of it. 404 if they may read none of it."""
    doc = conn.execute(
        "SELECT d.id, d.dept_id, d.project_id, d.filename, d.doc_type, d.default_level, d.shareable, d.partner_shared, "
        "d.view_only, d.created_at, dp.branch_id, p.name AS project_name, "
        "EXISTS (SELECT 1 FROM document_files f WHERE f.document_id = d.id) AS stored "
        "FROM documents d JOIN departments dp ON dp.id = d.dept_id LEFT JOIN projects p ON p.id = d.project_id "
        "WHERE d.id = %s", (doc_id,)).fetchone()
    if doc is None:
        raise ViewError(404, "Document not found")
    places, leaves, names = access.load_org(conn)
    leaf = str(doc["dept_id"])
    schema = leaves.get(leaf)
    scopes = access.scopes_for(conn, policy_user, places, datetime.now(timezone.utc))
    if schema is None or not SCHEMA_RE.match(schema) or not any(x.leaf_id == leaf for x in scopes):
        raise ViewError(404, "Document not found")
    rows = conn.execute(
        sql.SQL("SELECT id, ordinal, content, project_id, level, shareable, partner_shared FROM {}.chunks "
                "WHERE document_id = %s ORDER BY ordinal").format(sql.Identifier(schema)), (doc_id,)).fetchall()
    allowed = []
    for r in rows:
        label = ChunkLabel(leaf, str(r["project_id"]) if r["project_id"] else None,
                           Level[r["level"].upper()], bool(r["shareable"]), bool(r["partner_shared"]))
        allowed.append(decide(scopes, label))                      # second line: the policy engine, per passage
    if not any(allowed):
        raise ViewError(404, "Document not found")
    return doc, rows, allowed, scopes, names.get(leaf, "")


def _download_block(conn, user_row: dict, doc: dict, allowed: list, scopes: list) -> Optional[str]:
    """Why this user may not download the file, or None if they may."""
    whole = ChunkLabel(str(doc["dept_id"]), str(doc["project_id"]) if doc["project_id"] else None,
                       Level[doc["default_level"].upper()], bool(doc["shareable"]), bool(doc["partner_shared"]))
    if not all(allowed) or not decide(scopes, whole):
        return PARTLY
    if doc["view_only"]:
        manages = Role(user_row["role"]) is not Role.EMPLOYEE and access.can_access_dept(
            conn, user_row, {"id": doc["dept_id"], "branch_id": doc["branch_id"]})
        if not manages:
            return VIEW_ONLY
    if not doc["stored"]:
        return NOT_STORED
    return None


def shared_documents(user_row: dict, policy_user: User) -> List[dict]:
    """Documents of OTHER departments that have come the caller's way and that they can open right now: given by a
    grant, shared with project partners, or readable and filed under a project the caller takes part in. (The rest of
    what everyone may read, such as public papers of unrelated departments, is not listed.) The level reported is the
    highest among the passages the caller may read, so nothing is said about passages they may not."""
    if policy_user.role is Role.HQ:
        return []                                          # headquarters lists any department directly
    with db.connection() as conn:
        places, leaves, names = access.load_org(conn)
        scopes = access.scopes_for(conn, policy_user, places, datetime.now(timezone.utc))
        mine = access.managed_ids(conn, user_row) | ({str(user_row["dept_id"])} if user_row["dept_id"] else set())
        member_of = {str(r["project_id"]) for r in conn.execute(
            "SELECT project_id FROM project_members WHERE user_id = %s", (user_row["id"],)).fetchall()}
        projects = sorted(pid for pid, info in access.load_projects(conn).items()
                          if pid in member_of or info.departments & mine)
        readable: dict = {}                                # document id -> highest level the caller may read
        for leaf, schema in leaves.items():
            here = [s for s in scopes if s.leaf_id == leaf]
            if leaf in mine or not here or not SCHEMA_RE.match(schema):
                continue
            anything, args = _scope_sql(here)
            given = [s for s in here if s.source in ("grant", "partner")]
            wanted, more = _scope_sql(given) if given else ("false", [])
            rows = conn.execute(                           # first line: the filter built from the scopes
                sql.SQL("SELECT DISTINCT document_id, project_id, level, shareable, partner_shared FROM {}.chunks "
                        "WHERE (" + anything + ") AND ((" + wanted + ") OR COALESCE(project_id = ANY(%s::uuid[]), false))")
                .format(sql.Identifier(schema)), args + more + [projects]).fetchall()
            for r in rows:
                label = ChunkLabel(leaf, str(r["project_id"]) if r["project_id"] else None,
                                   Level[r["level"].upper()], bool(r["shareable"]), bool(r["partner_shared"]))
                if decide(scopes, label):                  # second line: the policy engine
                    key = r["document_id"]
                    readable[key] = max(readable.get(key, Level.PUBLIC), label.level)
        if not readable:
            return []
        docs = conn.execute(
            "SELECT d.id, d.dept_id, d.project_id, p.name AS project, d.filename, d.doc_type, d.created_at "
            "FROM documents d LEFT JOIN projects p ON p.id = d.project_id WHERE d.id = ANY(%s) "
            "ORDER BY d.created_at DESC", (list(readable),)).fetchall()
    return [{**d, "department": names.get(str(d["dept_id"]), ""), "level": readable[d["id"]].name.lower()}
            for d in docs]


def project_file_counts(user_row: dict, policy_user: User) -> Dict[str, int]:
    """Project id -> how many of its files hold at least one passage the caller may read right now. A project that is
    not in the answer has none for this person (it may have none at all, or only files they may not read)."""
    with db.connection() as conn:
        places, leaves, _ = access.load_org(conn)
        scopes = access.scopes_for(conn, policy_user, places, datetime.now(timezone.utc))
        found: Dict[str, set] = {}
        for leaf, schema in leaves.items():
            here = [s for s in scopes if s.leaf_id == leaf]
            if not here or not SCHEMA_RE.match(schema):
                continue
            anything, args = _scope_sql(here)
            rows = conn.execute(                           # first line: the filter built from the scopes
                sql.SQL("SELECT DISTINCT document_id, project_id, level, shareable, partner_shared FROM {}.chunks "
                        "WHERE project_id IS NOT NULL AND (" + anything + ")").format(sql.Identifier(schema)),
                args).fetchall()
            for r in rows:
                label = ChunkLabel(leaf, str(r["project_id"]), Level[r["level"].upper()], bool(r["shareable"]),
                                   bool(r["partner_shared"]))
                if decide(scopes, label):                  # second line: the policy engine
                    found.setdefault(label.project_id, set()).add(r["document_id"])
    return {project: len(files) for project, files in found.items()}


def view_document(user_row: dict, policy_user: User, doc_id: UUID, focus_chunk: Optional[int] = None) -> dict:
    with db.connection() as conn:
        doc, rows, allowed, scopes, department = _open(conn, policy_user, doc_id)
        passages: List[dict] = []
        for r, ok in zip(rows, allowed):
            if ok:
                passages.append({"id": r["id"], "ordinal": r["ordinal"], "level": r["level"],
                                 "text": r["content"], "cited": r["id"] == focus_chunk})
            elif not passages or not passages[-1].get("restricted"):
                passages.append({"restricted": True})       # merged; reveals no text, level or length
        block = _download_block(conn, user_row, doc, allowed, scopes)
        audit.log(conn, str(user_row["id"]), "document_view",
                  detail={"document_id": str(doc_id), "passages_shown": sum(allowed),
                          "focus_chunk": focus_chunk})
    return {
        "document": {"id": str(doc["id"]), "filename": doc["filename"], "doc_type": doc["doc_type"],
                     "department": department, "project": doc["project_name"], "created_at": doc["created_at"]},
        "passages": passages,
        "has_restricted": any(p.get("restricted") for p in passages),
        "download": {"allowed": block is None, "reason": block},
    }


def download_document(user_row: dict, policy_user: User, doc_id: UUID,
                      action: str = "document_download") -> Tuple[str, bytes]:
    """(filename, original bytes). Every download, and every refusal, is recorded. The Analyse screen reads a stored
    file through here too (action "document_analyse"): the same rule, only the record differs."""
    with db.connection() as conn:
        doc, _, allowed, scopes, _ = _open(conn, policy_user, doc_id)
        block = _download_block(conn, user_row, doc, allowed, scopes)
        data = None
        if block is None:
            data = bytes(conn.execute("SELECT content FROM document_files WHERE document_id = %s",
                                      (doc_id,)).fetchone()["content"])
        audit.log(conn, str(user_row["id"]), action if block is None else f"{action}_refused",
                  detail={"document_id": str(doc_id), "filename": doc["filename"]})
    if block is not None:
        raise ViewError(404 if block == NOT_STORED else 403, block)
    return doc["filename"], data
