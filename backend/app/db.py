"""Connection pool + migration runner."""
from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

_pool: Optional[ConnectionPool] = None


def init_pool(url: str) -> None:
    global _pool
    if _pool is None:
        _pool = ConnectionPool(
            url, min_size=1, max_size=10, kwargs={"row_factory": dict_row}, open=True
        )


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connection() -> Iterator[Connection]:
    """Yields a connection; commits on success, rolls back on error."""
    assert _pool is not None, "pool not initialised"
    with _pool.connection() as conn:
        yield conn


def apply_migrations(conn: Connection, directory: Path) -> list:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations("
        "name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
    )
    done = {r["name"] for r in conn.execute("SELECT name FROM schema_migrations")}
    applied = []
    for f in sorted(directory.glob("*.sql")):
        if f.name in done:
            continue
        conn.execute(f.read_text(encoding="utf-8"))
        conn.execute("INSERT INTO schema_migrations(name) VALUES (%s)", (f.name,))
        conn.commit()                 # one transaction per migration (new enum values need it before use)
        applied.append(f.name)
    return applied
