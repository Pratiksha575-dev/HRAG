"""Shared bootstrap for API test modules. Import this BEFORE importing anything from `app`.

Provides a scratch PostgreSQL via either
  1. HRAG_TEST_DATABASE_URL (database name must end in "_test"; wiped once per test run), or
  2. the `pgserver` package (Linux/macOS throw-away server).
Raises unittest.SkipTest if neither is available. Never touches any other database.
Sets HRAG_EMBEDDER=fake and HRAG_LLM=fake so no Ollama is needed. All API modules share one DB, so each must use
its own branch / user names.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import psycopg  # noqa: E402
from psycopg.conninfo import conninfo_to_dict  # noqa: E402

PW = "Passw0rd-test"


def _reset_scratch_db(url: str) -> None:
    dbname = conninfo_to_dict(url).get("dbname", "")
    if not dbname.endswith("_test"):
        raise SystemExit(f"Refusing to wipe database '{dbname}': name must end with _test")
    with psycopg.connect(url, autocommit=True) as conn:
        for (schema,) in conn.execute(
            "SELECT schema_name FROM information_schema.schemata WHERE schema_name LIKE 'leaf\\_%'"
        ).fetchall():
            conn.execute(f'DROP SCHEMA "{schema}" CASCADE')
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")


if "HRAG_TESTDB_READY" not in os.environ:      # first import in this process does the work
    _url = os.environ.get("HRAG_TEST_DATABASE_URL")
    if _url:
        _reset_scratch_db(_url)
    else:
        try:
            import pgserver
        except ImportError:
            raise unittest.SkipTest(
                "No test database: set HRAG_TEST_DATABASE_URL (database name ending _test) "
                "or install pgserver"
            )
        _tmp = tempfile.TemporaryDirectory()
        _srv = pgserver.get_server(Path(_tmp.name) / "pg", cleanup_mode="stop")
        _url = _srv.get_uri()
    os.environ["HRAG_DATABASE_URL"] = _url
    os.environ["HRAG_ENV"] = "dev"
    os.environ["HRAG_EMBEDDER"] = "fake"
    os.environ["HRAG_LLM"] = "fake"
    os.environ["HRAG_MIN_SIMILARITY"] = "0.3"   # bag-of-words fake embedder scores lower than nomic
    os.environ["HRAG_TESTDB_READY"] = "1"
