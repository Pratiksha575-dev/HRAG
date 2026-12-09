"""Cut and embed the stored documents again, after the way of doing it has improved.

Works from the original file kept with each document, so nothing has to be uploaded or imported a second time. A
document keeps its label settings; the labels written inside it are read again. Each document is replaced in one
transaction, and one that cannot be processed keeps the passages it has."""
from __future__ import annotations

from typing import Callable, Dict, List

from psycopg import sql

from . import audit, db
from .chunking import make_chunks
from .config import get_settings
from .embeddings import get_embedder
from .ingest import LEVEL_NAMES, SCHEMA_RE, embed_passages, insert_passages
from .parsing import extract_text

_DOCUMENT = ("SELECT d.id, d.filename, d.project_id, d.default_level, d.shareable, p.name AS project_name, "
             "dp.rag_schema, f.content AS original, f.source_text FROM documents d JOIN departments dp ON dp.id = d.dept_id "
             "LEFT JOIN projects p ON p.id = d.project_id LEFT JOIN document_files f ON f.document_id = d.id "
             "WHERE d.id = %s")


def reindex(log: Callable[[str], None] = print) -> Dict:
    """{"done", "passages", "no_original": [file names], "failed": [lines], "relabelled": [lines]}. Raises
    EmbeddingError, before anything changes, when the embedding model cannot be reached."""
    get_embedder().embed_query("ready?")
    with db.connection() as conn:
        ids = [r["id"] for r in conn.execute("SELECT id FROM documents ORDER BY filename").fetchall()]
    done, passages = 0, 0
    no_original: List[str] = []
    failed: List[str] = []
    relabelled: List[str] = []
    for n, doc_id in enumerate(ids, 1):
        with db.connection() as conn:
            doc = conn.execute(_DOCUMENT, (doc_id,)).fetchone()
        if not doc:
            continue                                              # deleted while we were working
        name, schema = doc["filename"], doc["rag_schema"]
        if doc["original"] is None:
            no_original.append(name)
            continue
        if not SCHEMA_RE.match(schema or ""):
            failed.append(f"{name}: its department has no valid store")
            continue
        try:
            text = doc["source_text"] if doc["source_text"] is not None else extract_text(name, bytes(doc["original"]))
            drafts = make_chunks(text, LEVEL_NAMES[doc["default_level"]], doc["shareable"], get_settings().chunk_chars)
            if not drafts:
                raise ValueError("no text found")
            vectors = embed_passages(drafts, name, doc["project_name"])
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the rest
            failed.append(f"{name}: {type(e).__name__}: {e}"[:200])
            continue
        highest = max(d.level for d in drafts).name.lower()
        with db.connection() as conn:
            row = conn.execute("SELECT partner_shared, max_level FROM documents WHERE id = %s FOR UPDATE",
                               (doc_id,)).fetchone()
            if not row:
                continue
            conn.execute(sql.SQL("DELETE FROM {}.chunks WHERE document_id = %s").format(sql.Identifier(schema)),
                         (doc_id,))
            insert_passages(conn, schema, doc_id, doc["project_id"], drafts, vectors, row["partner_shared"],
                            LEVEL_NAMES[doc["default_level"]])
            conn.execute("UPDATE documents SET chunk_count = %s, max_level = %s WHERE id = %s",
                         (len(drafts), highest, doc_id))
        if row["max_level"] and row["max_level"] != highest:
            relabelled.append(f"{name}: highest label was {row['max_level']}, now {highest}")
        done += 1
        passages += len(drafts)
        if n % 10 == 0:
            log(f"  {n} of {len(ids)} documents")
    with db.connection() as conn:
        audit.log(conn, None, "reindex", {"documents": done, "passages": passages, "skipped": len(no_original),
                                          "failed": len(failed), "via": "command line"})
    return {"done": done, "passages": passages, "no_original": no_original, "failed": failed, "relabelled": relabelled}
