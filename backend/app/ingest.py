"""Ingestion service: parse -> chunk -> embed -> store. Used by the API (and, in Phase 5, by the
dataset seeder) so that every document goes through the same labelling and storage path."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from typing import Optional

from psycopg import sql

from . import audit, db
from .access import can_access_dept, check_partner_sharing, is_project_confidential
from .chunking import MARK, embedding_text, make_chunks
from .config import get_settings
from .embeddings import EmbeddingError, get_embedder, to_bytes
from .parsing import SUPPORTED, UnsupportedFile, read_document
from .policy import Level, Role

SCHEMA_RE = re.compile(r"^leaf_[0-9a-f]{32}$")
LEVEL_NAMES = {l.name.lower(): l for l in Level}


def _plain(text: str) -> str:
    return " ".join(text.split())


class IngestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


@dataclass
class IngestResult:
    document_id: str
    chunk_count: int
    max_level: Level


def own_dept_level(actor: dict) -> Level:
    """Highest level the actor may read/store in their own department scope."""
    if Role(actor["role"]) is not Role.EMPLOYEE:
        return Level.CONFIDENTIAL
    c = actor.get("clearance")
    return max(Level.INTERNAL, LEVEL_NAMES[c]) if c else Level.INTERNAL


def shared_chunk(partner_shared: bool, shareable: bool, level: Level, default_level: Level) -> bool:
    """"Share with project partners" covers the document up to its own level: a paragraph marked higher, or marked
    department restricted, is never shared."""
    return partner_shared and shareable and level <= default_level


def embed_passages(drafts, filename: str, project_name: Optional[str]) -> list:
    """One vector per passage, made from the passage under its project and file name."""
    return get_embedder().embed_documents([embedding_text(d.text, filename, project_name) for d in drafts])


def insert_passages(conn, schema: str, doc_id, project_id, drafts, vectors, partner_shared: bool,
                    default_level: Level) -> None:
    """Store a document's passages in its department's own store. `schema` must already be checked."""
    ins = sql.SQL(
        "INSERT INTO {}.chunks(document_id, project_id, ordinal, content, level, shareable, partner_shared, embedding) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)"
    ).format(sql.Identifier(schema))
    with conn.cursor() as cur:
        cur.executemany(ins, [
            (doc_id, project_id, i, d.text, d.level.name.lower(), d.shareable,
             shared_chunk(partner_shared, d.shareable, d.level, default_level), to_bytes(v))
            for i, (d, v) in enumerate(zip(drafts, vectors))
        ])


def ingest_document(actor: dict, dept_id, filename: str, data: bytes, *,
                    default_level: Level = Level.INTERNAL, shareable: bool = True,
                    project_id=None, doc_type: Optional[str] = None,
                    partner_shared: bool = False, view_only: bool = False,
                    labelled_text: Optional[str] = None) -> IngestResult:
    """`labelled_text`: the file's own text with [[LABEL]] markers added by hand (any file type). It is accepted only
    if, with the markers taken out, it is the text the server reads from the file itself: nothing can be added or
    changed that way, only labels."""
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
        if not can_access_dept(conn, actor, dept):
            raise IngestError(403, "You cannot upload to that department")
        project_name = None
        if project_id is not None:
            ok = conn.execute(
                "SELECT p.name FROM projects p WHERE p.id = %s AND (p.owner_dept_id = %s OR EXISTS "
                "(SELECT 1 FROM project_departments pd WHERE pd.project_id = p.id AND pd.dept_id = %s))",
                (project_id, dept_id, dept_id),
            ).fetchone()
            if not ok:
                raise IngestError(400, "Project not found, or it does not include that department")
            project_name = ok["name"]
        if partner_shared:
            try:
                check_partner_sharing(conn, project_id, shareable)
            except ValueError as e:
                raise IngestError(400, str(e))
        allowed_level = own_dept_level(actor)
        if is_project_confidential(conn, actor, project_id, dept_id):
            allowed_level = Level.CONFIDENTIAL
    schema = dept["rag_schema"]
    if not schema or not SCHEMA_RE.match(schema):
        raise IngestError(500, "Department has no valid RAG schema")

    ext = "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in SUPPORTED:
        raise IngestError(415, f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED))}")
    try:
        reading = read_document(filename, data, pictures=labelled_text is None)
    except UnsupportedFile as e:
        raise IngestError(415, str(e))
    except Exception as e:  # noqa: BLE001 - corrupt pdf/docx
        raise IngestError(422, f"Could not read the file: {type(e).__name__}")
    text, source_text = reading.text, None
    if labelled_text is not None:
        if _plain(MARK.sub("", labelled_text)) != _plain(reading.text):
            raise IngestError(400, "The labelled text no longer matches the file. Only labels may be added: open the "
                                   "file again to label it.")
        text = source_text = labelled_text
    elif reading.pictures:
        source_text = reading.text                 # the descriptions took minutes to make: keep them
    drafts = make_chunks(text, default_level, shareable, s.chunk_chars)
    if not drafts:
        raise IngestError(422, "The file contains no text")

    max_level = max(d.level for d in drafts)
    if max_level > allowed_level:
        raise IngestError(403, "Your clearance does not allow storing confidential content")

    try:                                   # network/CPU work: outside any DB transaction
        vectors = embed_passages(drafts, filename, project_name)
    except EmbeddingError as e:
        raise IngestError(502, f"Embedding service failed: {e}")

    with db.connection() as conn:          # one transaction: all or nothing
        doc = conn.execute(
            "INSERT INTO documents(dept_id, project_id, filename, doc_type, default_level, shareable, "
            "uploaded_by, status, chunk_count, size_bytes, sha256, max_level, partner_shared, view_only) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,'indexed',%s,%s,%s,%s,%s,%s) RETURNING id",
            (dept_id, project_id, filename, doc_type, default_level.name.lower(), shareable,
             actor["id"], len(drafts), len(data), hashlib.sha256(data).hexdigest(),
             max_level.name.lower(), partner_shared, view_only),
        ).fetchone()
        conn.execute("INSERT INTO document_files(document_id, content, source_text) VALUES (%s, %s, %s)",
                     (doc["id"], data, source_text))
        insert_passages(conn, schema, doc["id"], project_id, drafts, vectors, partner_shared, default_level)
        counts: dict = {}
        for d in drafts:
            counts[d.level.name.lower()] = counts.get(d.level.name.lower(), 0) + 1
        audit.log(conn, str(actor["id"]), "upload", {
            "document_id": str(doc["id"]), "dept_id": str(dept_id), "filename": filename,
            "chunks": len(drafts), "by_level": counts,
            "dept_only_chunks": sum(1 for d in drafts if not d.shareable),
            **({"pictures_read": reading.pictures} if reading.pictures else {}),
            **({"labelled_by_hand": True} if labelled_text is not None else {}),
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
        if Role(actor["role"]) is Role.EMPLOYEE or not can_access_dept(conn, actor, dept):
            raise IngestError(403, "You cannot delete this document")
        if not SCHEMA_RE.match(doc["rag_schema"] or ""):
            raise IngestError(500, "Department has no valid RAG schema")
        conn.execute(sql.SQL("DELETE FROM {}.chunks WHERE document_id = %s")
                     .format(sql.Identifier(doc["rag_schema"])), (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = %s", (doc_id,))
        audit.log(conn, str(actor["id"]), "document_delete",
                  {"document_id": str(doc_id), "dept_id": str(doc["dept_id"]), "filename": doc["filename"]})


def set_partner_sharing(actor: dict, doc_id, partner_shared: bool) -> None:
    """Tick or untick "share with project partners" on a stored document (effective on the next question)."""
    with db.connection() as conn:
        doc = conn.execute(
            "SELECT d.id, d.dept_id, d.project_id, d.default_level, d.shareable, dp.branch_id, dp.rag_schema "
            "FROM documents d JOIN departments dp ON dp.id = d.dept_id WHERE d.id = %s", (doc_id,)).fetchone()
        if not doc:
            raise IngestError(404, "Document not found")
        dept = {"id": doc["dept_id"], "branch_id": doc["branch_id"]}
        manager = Role(actor["role"]) is not Role.EMPLOYEE and can_access_dept(conn, actor, dept)
        if not manager and not is_project_confidential(conn, actor, doc["project_id"], doc["dept_id"]):
            raise IngestError(404, "Document not found")
        if partner_shared:
            try:
                check_partner_sharing(conn, doc["project_id"], doc["shareable"])
            except ValueError as e:
                raise IngestError(400, str(e))
        if not SCHEMA_RE.match(doc["rag_schema"] or ""):
            raise IngestError(500, "Department has no valid RAG schema")
        conn.execute("UPDATE documents SET partner_shared = %s WHERE id = %s", (partner_shared, doc_id))
        conn.execute(sql.SQL("UPDATE {}.chunks SET partner_shared = (%s AND shareable AND level <= %s::sensitivity) "
                             "WHERE document_id = %s").format(sql.Identifier(doc["rag_schema"])),
                     (partner_shared, doc["default_level"], doc_id))
        audit.log(conn, str(actor["id"]), "document_partner_sharing",
                  {"document_id": str(doc_id), "partner_shared": partner_shared})


def set_view_only(actor: dict, doc_id, view_only: bool) -> None:
    """The owning department's management decides whether others may download the file."""
    with db.connection() as conn:
        doc = conn.execute("SELECT d.id, d.dept_id, dp.branch_id FROM documents d JOIN departments dp ON dp.id = d.dept_id "
                           "WHERE d.id = %s", (doc_id,)).fetchone()
        if not doc:
            raise IngestError(404, "Document not found")
        if Role(actor["role"]) is Role.EMPLOYEE or not can_access_dept(
                conn, actor, {"id": doc["dept_id"], "branch_id": doc["branch_id"]}):
            raise IngestError(403, "Only the owning department's management can change this")
        conn.execute("UPDATE documents SET view_only = %s WHERE id = %s", (view_only, doc_id))
        audit.log(conn, str(actor["id"]), "document_view_only", {"document_id": str(doc_id), "view_only": view_only})
