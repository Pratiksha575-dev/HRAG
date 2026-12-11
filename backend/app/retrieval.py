"""Scope-filtered hybrid retrieval (cosine over numpy + tsvector rank, fused with RRF).

Security shape (see CLAUDE.md "Security rules"):
  * First line: every leaf query carries a SQL PRE-FILTER built from the user's LeafScopes, so
    unauthorised rows are never even loaded.
  * Second line: policy.decide() is re-run on every candidate and failures are dropped.
  * `search(..., negate=True)` is the EXISTENCE-ONLY shadow mode: it looks at the complement of the
    user's scopes, loads only labels + scores (never chunk text), and callers must expose nothing but
    a boolean and department display names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from psycopg import Connection, sql

from .embeddings import from_bytes
from .policy import ChunkLabel, LeafScope, Level, decide

RRF_K = 60
SCHEMA_RE = re.compile(r"^leaf_[0-9a-f]{32}$")

# Vectors only, never text and never labels: (store schema) -> {chunk id: (row version, vector)}. WHICH rows a user
# may touch, and their labels, still come from the scope-filtered query on every request, so nothing in here can grant
# access or go stale in a way that matters. A changed row gets a new version (PostgreSQL's xmin) and is read again.
_VECTORS: Dict[str, Dict[int, Tuple[str, np.ndarray]]] = {}


def clear_vector_cache() -> None:
    _VECTORS.clear()


def _vectors(conn: Connection, schema: str, rows: list, where: str, cparams: list, dim: int) -> Tuple[list, np.ndarray]:
    """(rows that have a usable vector, their matrix) for rows ALREADY selected by the pre-filter."""
    cache = _VECTORS.setdefault(schema, {})
    missing = [r["id"] for r in rows if cache.get(r["id"], (None,))[0] != r["ver"]]
    if missing:
        for r in conn.execute(
                sql.SQL("SELECT id, xmin::text AS ver, embedding FROM {}.chunks WHERE id = ANY(%s) AND " + where)
                .format(sql.Identifier(schema)), [missing] + cparams):
            raw = bytes(r["embedding"]) if r["embedding"] is not None else b""
            cache[r["id"]] = (r["ver"], from_bytes(raw) if raw and len(raw) % 4 == 0 else np.empty(0, np.float32))
    usable = [r for r in rows if r["id"] in cache and cache[r["id"]][1].size == dim]
    return usable, (np.stack([cache[r["id"]][1] for r in usable]) if usable else np.empty((0, dim), np.float32))


@dataclass
class Candidate:
    leaf_id: str
    chunk_id: int
    label: ChunkLabel
    vec: Optional[float] = None      # cosine similarity (None if not in the vector top-N)
    fts: Optional[float] = None      # ts_rank (None if no full-text hit)
    strict: bool = False             # ALL query words occur in the chunk
    score: float = 0.0               # reciprocal-rank-fusion score


def _scope_sql(scopes: Sequence[LeafScope]) -> Tuple[str, list]:
    """OR of the scopes as a SQL boolean over chunks columns. Contains placeholders only (no data)
    and mirrors policy.scope_allows(); NULL project_id never matches a project-limited scope."""
    parts: List[str] = []
    params: list = []
    for s in scopes:
        conds = ["level <= %s::sensitivity"]
        params.append(s.max_level.name.lower())
        if s.project_ids is not None:
            conds.append("COALESCE(project_id = ANY(%s::uuid[]), false)")
            params.append(sorted(s.project_ids))
        if s.shareable_only:
            conds.append("shareable")
        if s.partner_only:
            conds.append("partner_shared")
        parts.append("(" + " AND ".join(conds) + ")")
    return " OR ".join(parts), params


def query_terms(text: str, limit: int = 24) -> List[str]:
    seen: List[str] = []
    for t in re.findall(r"[a-z0-9]+", text.lower()):
        if len(t) >= 2 and t not in seen:
            seen.append(t)
    return seen[:limit]


def _label(leaf_id: str, row: dict) -> ChunkLabel:
    return ChunkLabel(leaf_id, str(row["project_id"]) if row["project_id"] else None,
                      Level[row["level"].upper()], bool(row["shareable"]), bool(row["partner_shared"]))


FOCUS_COLUMN = {"document": "document_id", "project": "project_id"}


def _leaf_candidates(conn: Connection, leaf_id: str, schema: str, clause: str, cparams: list,
                     negate: bool, qvec: np.ndarray, question: str, terms: List[str],
                     per_leaf: int, focus: Optional[Sequence[Tuple[str, str]]] = None) -> Dict[int, Candidate]:
    if not SCHEMA_RE.match(schema):
        raise ValueError("invalid leaf schema name")
    where = f"NOT ({clause})" if negate else f"({clause})"
    if focus:        # "ask about these documents / projects": only ever NARROWS what the access rules already select
        parts, extra = [], []
        for kind, column in FOCUS_COLUMN.items():
            ids = sorted({fid for k, fid in focus if k == kind})
            if ids:
                parts.append(f"COALESCE({column} = ANY(%s::uuid[]), false)")
                extra.append(ids)
        where = f"({where}) AND ({' OR '.join(parts)})"
        cparams = cparams + extra
    out: Dict[int, Candidate] = {}

    # --- vector ranking: the filter picks the rows (and reads their labels) every time; vectors come from the cache
    rows = conn.execute(
        sql.SQL("SELECT id, project_id, level, shareable, partner_shared, xmin::text AS ver FROM {}.chunks WHERE " + where)
        .format(sql.Identifier(schema)), cparams).fetchall()
    rows, mat = _vectors(conn, schema, rows, where, cparams, qvec.size) if rows else ([], None)
    if rows:
        sims = mat @ qvec
        for i in np.argsort(-sims)[:per_leaf]:
            r = rows[int(i)]
            out[r["id"]] = Candidate(leaf_id, r["id"], _label(leaf_id, r), vec=float(sims[i]))

    # --- full-text ranking: OR query for ranking, strict (AND) query tells "all words matched"
    if terms:
        or_q = " | ".join(terms)
        fts = conn.execute(
            sql.SQL("SELECT id, project_id, level, shareable, partner_shared, "
                    "ts_rank(tsv, to_tsquery('english', %s)) AS r, "
                    "(tsv @@ plainto_tsquery('english', %s)) AS strict "
                    "FROM {}.chunks WHERE " + where + " AND tsv @@ to_tsquery('english', %s) "
                    "ORDER BY r DESC LIMIT %s").format(sql.Identifier(schema)),
            [or_q, question] + cparams + [or_q, per_leaf]).fetchall()
        for r in fts:
            c = out.get(r["id"]) or out.setdefault(
                r["id"], Candidate(leaf_id, r["id"], _label(leaf_id, r)))
            c.fts, c.strict = float(r["r"]), bool(r["strict"])
    return out


def search(conn: Connection, leaves: Dict[str, str], scopes: Sequence[LeafScope], question: str,
           qvec: np.ndarray, *, min_similarity: float, per_leaf: int = 30,
           negate: bool = False, focus: Optional[Sequence[Tuple[str, str]]] = None) -> Tuple[List[Candidate], int]:
    """Return (relevant candidates ranked by RRF, number dropped by the second-line check).

    leaves: leaf_id -> schema name. negate=False: chunks the user MAY read.
    negate=True: chunks the user may NOT read (shadow check; labels and scores only).
    focus: [(kind, id), ...] with kind "document" or "project": look only inside those documents and projects."""
    by_leaf: Dict[str, List[LeafScope]] = {}
    for s in scopes:
        by_leaf.setdefault(s.leaf_id, []).append(s)
    terms = query_terms(question)

    found: List[Candidate] = []
    for leaf_id, schema in leaves.items():
        leaf_scopes = by_leaf.get(leaf_id, [])
        if leaf_scopes:
            clause, cparams = _scope_sql(leaf_scopes)
            neg = negate
        elif negate:
            clause, cparams, neg = "true", [], False        # no scope at all: everything is off-limits
        else:
            continue                                        # positive mode, nothing readable here
        found += _leaf_candidates(conn, leaf_id, schema, clause, cparams, neg, qvec,
                                  question, terms, per_leaf, focus).values()

    relevant = [c for c in found if (c.vec is not None and c.vec >= min_similarity) or c.strict]

    # second line: re-check every candidate with the policy engine (single source of truth)
    kept: List[Candidate] = []
    dropped = 0
    for c in relevant:
        allowed = decide(scopes, c.label)
        if allowed != (not negate):
            dropped += 1
            continue
        kept.append(c)

    for ranked, key in ((sorted([c for c in kept if c.vec is not None], key=lambda c: -c.vec), "vec"),
                        (sorted([c for c in kept if c.fts is not None], key=lambda c: -c.fts), "fts")):
        for rank, c in enumerate(ranked):
            c.score += 1.0 / (RRF_K + rank + 1)
    kept.sort(key=lambda c: -c.score)
    return kept, dropped


def fetch_chunks(conn: Connection, cands: Sequence[Candidate], leaves: Dict[str, str]) -> Dict[Tuple[str, int], dict]:
    """Chunk text + document info for already-authorised candidates (never used in shadow mode)."""
    out: Dict[Tuple[str, int], dict] = {}
    by_leaf: Dict[str, List[int]] = {}
    for c in cands:
        by_leaf.setdefault(c.leaf_id, []).append(c.chunk_id)
    for leaf_id, ids in by_leaf.items():
        schema = leaves[leaf_id]
        if not SCHEMA_RE.match(schema):
            raise ValueError("invalid leaf schema name")
        for r in conn.execute(
            sql.SQL("SELECT c.id, c.content, c.document_id, d.filename FROM {}.chunks c "
                    "JOIN public.documents d ON d.id = c.document_id WHERE c.id = ANY(%s)")
            .format(sql.Identifier(schema)), (ids,)):
            out[(leaf_id, r["id"])] = r
    return out


def document_passages(conn: Connection, leaves: Dict[str, str], scopes: Sequence[LeafScope],
                      documents: Sequence[Tuple[str, str]]) -> Tuple[List[dict], set]:
    """EVERY passage the user may read of these documents, in reading order: [(leaf_id, document_id), ...].
    Same two checks as search(): the SQL pre-filter, then decide() on each row. Also returns the ids of documents that
    hold passages the user may NOT read (a figure added up from such a file covers only part of it)."""
    out: List[dict] = []
    partial: set = set()
    for leaf_id, document_id in dict.fromkeys(documents):
        leaf_scopes = [s for s in scopes if s.leaf_id == leaf_id]
        schema = leaves.get(leaf_id)
        if not leaf_scopes or schema is None or not SCHEMA_RE.match(schema):
            continue
        clause, cparams = _scope_sql(leaf_scopes)
        rows = conn.execute(
            # the scope clause names columns without a table, so it filters the chunks on their own, before the joins
            sql.SQL("SELECT c.id, c.content, c.project_id, c.level, c.shareable, c.partner_shared, d.filename, "
                    "p.name AS project_name FROM (SELECT * FROM {}.chunks WHERE document_id = %s AND (" + clause +
                    ")) c JOIN public.documents d ON d.id = c.document_id "
                    "LEFT JOIN public.projects p ON p.id = c.project_id ORDER BY c.ordinal")
            .format(sql.Identifier(schema)), [document_id] + cparams).fetchall()
        total = conn.execute(sql.SQL("SELECT count(*) AS n FROM {}.chunks WHERE document_id = %s")
                             .format(sql.Identifier(schema)), (document_id,)).fetchone()["n"]
        kept = 0
        for r in rows:
            label = _label(leaf_id, r)
            if not decide(scopes, label):
                continue
            kept += 1
            out.append({"leaf_id": leaf_id, "chunk_id": r["id"], "level": label.level.name.lower(),
                        "project_id": label.project_id, "project_name": r["project_name"], "text": r["content"],
                        "filename": r["filename"], "document_id": str(document_id)})
        if kept < total:
            partial.add(str(document_id))
    return out, partial
