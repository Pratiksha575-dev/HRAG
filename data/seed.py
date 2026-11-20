"""Seed the database from data/processed/ through the SAME services the API uses (projects_service and
ingest.ingest_document), acting as each department's HOD. No raw SQL inserts of content.

    cd backend
    ..\\.venv\\Scripts\\python.exe ..\\data\\seed.py [--password PW] [--limit-projects N]

The target database is whatever HRAG_DATABASE_URL / .env says (its NAME is printed, never the password).
Needs Ollama (embeddings) unless HRAG_EMBEDDER=fake. Idempotent: re-running skips existing projects/documents.
--password is only used to create the demo org (5 branches x 7 departments + users) if it does not exist yet."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from psycopg.conninfo import conninfo_to_dict      # noqa: E402

from app import cli, db                            # noqa: E402
from app.config import get_settings                # noqa: E402
from app.ingest import IngestError, ingest_document   # noqa: E402
from app.policy import Level                       # noqa: E402
from app.projects_service import ProjectError, create_project   # noqa: E402

PROCESSED = HERE / "processed"


def load_org(conn):
    depts = {}
    for r in conn.execute("SELECT d.id, d.branch_id, d.name AS dname, b.name AS bname FROM departments d "
                          "JOIN branches b ON b.id = d.branch_id").fetchall():
        hod = conn.execute("SELECT id, role, branch_id, dept_id, clearance FROM users "
                           "WHERE role = 'hod' AND dept_id = %s AND is_active", (r["id"],)).fetchone()
        depts[(r["bname"], r["dname"])] = {"id": r["id"], "hod": hod}
    return depts


def seed(projects, by_project, *, password=None, log=print) -> dict:
    """Create projects and ingest documents. Assumes the DB pool is initialised and migrations applied.
    projects: list of project dicts (projects.json); by_project: project external_id -> list of doc dicts."""
    t0 = time.time()
    stats = {"projects_created": 0, "projects_existing": 0, "docs_uploaded": 0, "docs_existing": 0, "chunks": 0,
             "by_level": {}}
    with db.connection() as conn:
        depts = load_org(conn)
        if not all(k in depts for k in {(p["branch"], p["department"]) for p in projects}):
            if not password:
                raise SystemExit("The demo org (5 branches x 7 departments) is missing: re-run with --password PW "
                                 "to create it, or run `python -m app.cli seed-demo --password PW` first.")
            log(f"creating demo org: {cli.seed_demo(conn, password)}")
    with db.connection() as conn:
        depts = load_org(conn)
    for n, p in enumerate(projects, 1):
        owner = depts[(p["branch"], p["department"])]
        if owner["hod"] is None:
            raise SystemExit(f"no active HOD for {p['branch']} / {p['department']}")
        with db.connection() as conn:
            row = conn.execute("SELECT id FROM projects WHERE owner_dept_id = %s AND external_id = %s",
                               (owner["id"], p["external_id"])).fetchone()
        if row:
            pid = row["id"]
            stats["projects_existing"] += 1
        else:
            parts = [depts[(q["branch"], q["department"])]["id"] for q in p["participants"]]
            for attempt in (p["name"], f"{p['name']} ({p['external_id']})"):
                try:
                    pid = create_project(owner["hod"], attempt, owner["id"], p["external_id"],
                                         f"World Bank project {p['external_id']} (dataset import)", parts)["id"]
                    break
                except ProjectError as e:
                    if e.status != 409:
                        raise
            else:
                raise SystemExit(f"cannot create project {p['external_id']}")
            stats["projects_created"] += 1
        for d in by_project.get(p["external_id"], []):
            with db.connection() as conn:
                have = conn.execute("SELECT 1 FROM documents WHERE dept_id = %s AND filename = %s",
                                    (owner["id"], d["filename"])).fetchone()
            if have:
                stats["docs_existing"] += 1
                continue
            for attempt in range(3):
                try:
                    res = ingest_document(owner["hod"], owner["id"], d["filename"], d["text"].encode("utf-8"),
                                          default_level=Level[d["default_level"].upper()],
                                          shareable=d["shareable"], project_id=pid, doc_type=d["doc_type"])
                    break
                except IngestError as e:
                    if e.status != 502 or attempt == 2:
                        raise SystemExit(f"ingest failed for {d['filename']}: {e.status} {e.message}")
                    time.sleep(3)
            stats["docs_uploaded"] += 1
            stats["chunks"] += res.chunk_count
            lvl = res.max_level.name.lower()
            stats["by_level"][lvl] = stats["by_level"].get(lvl, 0) + 1
        if n % 5 == 0 or n == len(projects):
            log(f"  {n}/{len(projects)} projects  docs={stats['docs_uploaded']} chunks={stats['chunks']} "
                f"({time.time() - t0:.0f}s)")
    stats["seconds"] = round(time.time() - t0)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--password", help="only used to create the demo org if it is missing")
    ap.add_argument("--limit-projects", type=int, default=0, help="seed only the first N projects (testing)")
    args = ap.parse_args()

    s = get_settings()
    print(f"target database: {conninfo_to_dict(s.database_url).get('dbname')}   embedder: {s.embedder}")
    projects = json.loads((PROCESSED / "projects.json").read_text(encoding="utf-8"))
    by_project: dict = {}
    for line in (PROCESSED / "dataset.jsonl").open(encoding="utf-8"):
        d = json.loads(line)
        by_project.setdefault(d["project_id"], []).append(d)
    if args.limit_projects:
        projects = projects[: args.limit_projects]

    db.init_pool(s.database_url)
    try:
        with db.connection() as conn:
            db.apply_migrations(conn, s.migrations_dir)
        stats = seed(projects, by_project, password=args.password, log=lambda m: print(m, flush=True))
    finally:
        db.close_pool()
    (PROCESSED / "seed_report.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
