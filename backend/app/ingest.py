"""Ingestion service: parse -> chunk -> embed -> store. Used by the API (and, in Phase 5, by the
dataset seeder) so that every document goes through the same labelling and storage path."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

from psycopg import sql

from . import audit, db
from .chunking import make_chunks
from .config import get_settings
from .embeddings import EmbeddingError, get_embedder, to_bytes
from .parsing import SUPPORTED, UnsupportedFile, extract_text
from .policy import Level, Role

SCHEMA_RE = re.compile(r"^leaf_[0-9a-f]{32}$")
LEVEL_NAMES = {l.name.lower(): l for l in Level}


class IngestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass
class IngestResult:
    document_id: str
    chunk_count: int
    max_level: Level


def can_access_dept(actor: dict, dept: dict) -> bool:
    """Upload/list/delete authority over a department (dept: row with id, branch_id)."""
    role = Role(actor["role"])
    if role is Role.HQ:
        return True
    if role is Role.DIRECTOR:
        return str(dept["branch_id"]) == str(actor["branch_id"])
    return str(dept["id"]) == str(actor["dept_id"])


def own_dept_level(actor: dict) -> Level:
    """Highest level the actor may read/store in their own department scope."""
    if Role(actor["role"]) is not Role.EMPLOYEE:
        return Level.CONFIDENTIAL
    c = actor.get("clearance")
    return max(Level.INTERNAL, LEVEL_NAMES[c]) if c else Level.INTERNAL


def ingest_document(actor: dict, dept_id, filename: str, data: bytes, *,
                    default_level: Level = Level.INTERNAL, shareable: bool = True,
                    project_id=None, doc_type: Optional[str] = None) -> IngestResult:
    s = get_settings()
    role = Role(actor["role"])
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise IngestError(413, f"File exceeds the {s.max_upload_mb} MB limit")

    with db.connection() as conn:
        dept = conn.execute(
            "SELECT id, branch_id, name, rag_schema FROM departments WHERE id = %s", (dept_id,)
        ).fetchone()
        if not dept:
            raise IngestError(404, "Department not found")
        if not can_access_dept(actor, dept):
            raise IngestError(403, "You cannot upload to that department")
        if project_id is not None:
            ok = conn.execute(
                "SELECT 1 FROM projects p WHERE p.id = %s AND (p.owner_dept_id = %s OR EXISTS "
                "(SELECT 1 FROM project_departments pd WHERE pd.project_id = p.id AND pd.dept_id = %s))",
                (project_id, dept_id, dept_id),
            ).fetchone()
            if not ok:
                raise IngestError(400, "Project not found, or it does not include that department")
    schema = dept["rag_schema"]
    if not schema or not SCHEMA_RE.match(schema):
        raise IngestError(500, "Department has no valid RAG schema")

    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED:
        raise IngestError(415, f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED))}")
    try:
        text = extract_text(filename, data)
    except UnsupportedFile as e:
        raise IngestError(415, str(e))
    except Exception as e:  # noqa: BLE001 - corrupt pdf/docx
        raise IngestError(422, f"Could not read the file: {type(e).__name__}")
    drafts = make_chunks(text, default_level, shareable, s.chunk_chars)
    if not drafts:
        raise IngestError(422, "The file contains no text")

    max_level = max(d.level for d in drafts)
    if max_level > own_dept_level(actor):
        raise IngestError(403, "Your clearance does not allow storing confidential content")

    try:                                   # network/CPU work: outside any DB transaction
        vectors = get_embedder().embed_documents([d.text for d in drafts])
    except EmbeddingError as e:
        raise IngestError(502, f"Embedding service failed: {e}")

    with db.connection() as conn:          # one transaction: all or nothing
        doc = conn.execute(
            "INSERT INTO documents(dept_id, project_id, filename, doc_type, default_level, shareable, "
            "uploaded_by, status, chunk_count, size_bytes, sha256, max_level) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'indexed',%s,%s,%s,%s) RETURNING id",
            (dept_id, project_id, filename, doc_type, default_level.name.lower(), shareable,
             actor["id"], len(drafts), len(data), hashlib.sha256(data).hexdigest(),
             max_level.name.lower()),
        ).fetchone()
        ins = sql.SQL(
            "INSERT INTO {}.chunks(document_id, project_id, ordinal, content, level, shareable, embedding) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s)"
        ).format(sql.Identifier(schema))
        with conn.cursor() as cur:
            cur.executemany(ins, [
                (doc["id"], project_id, i, d.text, d.level.name.lower(), d.shareable, to_bytes(v))
                for i, (d, v) in enumerate(zip(drafts, vectors))
            ])
        counts: dict = {}
        for d in drafts:
            counts[d.level.name.lower()] = counts.get(d.level.name.lower(), 0) + 1
        audit.log(conn, str(actor["id"]), "upload", {
            "document_id": str(doc["id"]), "dept_id": str(dept_id), "filename": filename,
            "chunks": len(drafts), "by_level": counts,
            "dept_only_chunks": sum(1 for d in drafts if not d.shareable),
        })
    return IngestResult(str(doc["id"]), len(drafts), max_level)


def delete_document(actor: dict, doc_id) -> None:
    with db.connection() as conn:
        doc = conn.execute(
            "SELECT d.id, d.dept_id, d.filename, dp.branch_id, dp.rag_schema FROM documents d "
            "JOIN departments dp ON dp.id = d.dept_id WHERE d.id = %s", (doc_id,)
        ).fetchone()
        if not doc:
            raise IngestError(404, "Document not found")
        dept = {"id": doc["dept_id"], "branch_id": doc["branch_id"]}
        if Role(actor["role"]) is Role.EMPLOYEE or not can_access_dept(actor, dept):
            raise IngestError(403, "You cannot delete this document")
        if not SCHEMA_RE.match(doc["rag_schema"] or ""):
            raise IngestError(500, "Department has no valid RAG schema")
        conn.execute(sql.SQL("DELETE FROM {}.chunks WHERE document_id = %s")
                     .format(sql.Identifier(doc["rag_schema"])), (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        audit.log(conn, str(actor["id"]), "document_delete",
                  {"document_id": str(doc_id), "dept_id": str(doc["dept_id"]), "filename": doc["filename"]})
