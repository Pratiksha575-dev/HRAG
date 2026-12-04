"""Empty the data in one step, so an organisation can replace the demo with its own.

  documents   every document, its search data, all chats and access requests. Organisation, users, projects and
              grants stay.
  everything  additionally projects, teams, grants, departments (and their stores), units, every user except
              headquarters accounts, and the organisation profile. The activity log is kept (names of removed
              users are detached)."""
from __future__ import annotations

from typing import Dict

from psycopg import sql

from .retrieval import SCHEMA_RE, clear_vector_cache

MODES = ("documents", "everything")


def _leaf_schemas(conn):
    return [r["rag_schema"] for r in conn.execute(
        "SELECT rag_schema FROM departments WHERE rag_schema IS NOT NULL").fetchall()
        if SCHEMA_RE.match(r["rag_schema"])]


def empty_documents(conn) -> Dict[str, int]:
    chunks = 0
    for schema in _leaf_schemas(conn):
        chunks += conn.execute(sql.SQL("DELETE FROM {}.chunks").format(sql.Identifier(schema))).rowcount
    counts = {"chunks": chunks}
    counts["access_requests"] = conn.execute("DELETE FROM access_requests").rowcount
    counts["chats"] = conn.execute("DELETE FROM chat_sessions").rowcount          # messages cascade
    counts["documents"] = conn.execute("DELETE FROM documents").rowcount
    return counts


def empty_everything(conn) -> Dict[str, int]:
    counts = empty_documents(conn)
    counts["grants"] = conn.execute("DELETE FROM grants").rowcount
    conn.execute("DELETE FROM project_members")
    conn.execute("DELETE FROM project_departments")
    counts["projects"] = conn.execute("DELETE FROM projects").rowcount
    for schema in _leaf_schemas(conn):
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
    conn.execute("UPDATE audit_log SET user_id = NULL WHERE user_id IN (SELECT id FROM users WHERE role <> 'hq')")
    counts["users"] = conn.execute("DELETE FROM users WHERE role <> 'hq'").rowcount
    counts["departments"] = conn.execute("DELETE FROM departments").rowcount
    counts["units"] = conn.execute("DELETE FROM branches").rowcount
    conn.execute("DELETE FROM org_settings")
    return counts


def empty(conn, mode: str) -> Dict[str, int]:
    if mode not in MODES:
        raise ValueError("mode must be 'documents' or 'everything'")
    clear_vector_cache()
    return empty_documents(conn) if mode == "documents" else empty_everything(conn)
