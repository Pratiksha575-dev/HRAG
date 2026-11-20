"""Seed the Meridian Institute demo organisation through the SAME services the API uses.

    cd backend
    ..\\.venv\\Scripts\\python.exe ..\\data\\demo_org\\seed_demo.py --password "Demo-pass-123" [--reset]

Creates (idempotently): 3 labs (branches), 9 departments, a Director per lab, a HOD + 2 employees per department,
one extra HQ user, 18 projects (some spanning labs), the 44 PDF documents (uploaded as each department's HOD, with the
labels from manifest.json), and 4 sharing grants. Needs Ollama (nomic-embed-text) unless HRAG_EMBEDDER=fake.

--reset first DELETES all organisation data in the target database (every branch, department, user except HQ users,
project, document, chat, grant, request and the department RAG stores). It asks you to type RESET. The target database
NAME is printed first; run it only against the database you mean to replace."""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent.parent / "backend"))

from psycopg import sql                                    # noqa: E402
from psycopg.conninfo import conninfo_to_dict              # noqa: E402

import org                                                 # noqa: E402
from app import cli, db                                    # noqa: E402
from app.config import get_settings                        # noqa: E402
from app.ingest import IngestError, ingest_document       # noqa: E402
from app.policy import Level                               # noqa: E402
from app.projects_service import ProjectError, create_project   # noqa: E402
from app.routers.grants import create_grant_row            # noqa: E402
from app.security import hash_password                     # noqa: E402

FILES = HERE.parent / "demo_files"
PROCESSED = HERE.parent / "processed"


def wipe_org(conn) -> dict:
    """Delete all organisation data but keep HQ users. Order respects the foreign keys."""
    counts = {}
    schemas = [r["rag_schema"] for r in conn.execute("SELECT rag_schema FROM departments WHERE rag_schema IS NOT NULL")]
    for sch in schemas:
        conn.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(sch)))
    for table in ("access_requests", "grants", "documents", "project_departments", "projects", "chat_sessions"):
        counts[table] = conn.execute(f"DELETE FROM {table}").rowcount          # chat_messages cascade
    counts["audit_log"] = conn.execute(
        "DELETE FROM audit_log WHERE user_id IS NULL OR user_id IN (SELECT id FROM users WHERE role <> 'hq')").rowcount
    counts["users"] = conn.execute("DELETE FROM users WHERE role <> 'hq'").rowcount
    counts["departments"] = conn.execute("DELETE FROM departments").rowcount
    counts["branches"] = conn.execute("DELETE FROM branches").rowcount
    return counts


def create_people(conn, password: str) -> dict:
    pw = hash_password(password)
    ids = {"branch": {}, "dept": {}}
    rows = []

    def add(username, full, role, bid, did, lab="", dept=""):
        cur = conn.execute(
            "INSERT INTO users(username, full_name, password_hash, role, branch_id, dept_id) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (username) DO UPDATE SET password_hash = EXCLUDED.password_hash, "
            "full_name = EXCLUDED.full_name, is_active = true", (username, full, pw, role, bid, did))
        rows.append((username, full, role, lab, dept))
        return cur.rowcount

    created = 0
    for full, _title in org.HQ_PEOPLE:
        created += int(cli.bootstrap_hq(conn, org.username(full), password, full))
        conn.execute("UPDATE users SET password_hash = %s WHERE username = %s AND role = 'hq'",
                     (pw, org.username(full)))                # the demo HQ account always matches --password
        rows.append((org.username(full), full, "hq", "", ""))
    for lab, info in org.LABS.items():
        conn.execute("INSERT INTO branches(name) VALUES (%s) ON CONFLICT DO NOTHING", (lab,))
        bid = conn.execute("SELECT id FROM branches WHERE name = %s", (lab,)).fetchone()["id"]
        ids["branch"][lab] = bid
        created += add(org.username(info["director"]), info["director"], "director", bid, None, lab)
        for dept, d in info["depts"].items():
            conn.execute("INSERT INTO departments(branch_id, name) VALUES (%s,%s) ON CONFLICT DO NOTHING", (bid, dept))
            did = conn.execute("SELECT id FROM departments WHERE branch_id = %s AND name = %s", (bid, dept)).fetchone()["id"]
            ids["dept"][(lab, dept)] = did
            created += add(org.username(d["hod"]), d["hod"], "hod", bid, did, lab, dept)
            for s in d["staff"]:
                created += add(org.username(s), s, "employee", bid, did, lab, dept)
    ids["users_created"] = created
    ids["roster"] = rows
    return ids


def hod_row(conn, dept_id):
    return conn.execute("SELECT id, role, branch_id, dept_id, clearance FROM users "
                        "WHERE role = 'hod' AND dept_id = %s AND is_active", (dept_id,)).fetchone()


def seed(password: str, *, reset: bool = False, log=print) -> dict:
    t0 = time.time()
    stats = {"projects": 0, "documents": 0, "chunks": 0, "grants": 0, "by_level": {}}
    with db.connection() as conn:
        if reset:
            log(f"wiped: {wipe_org(conn)}")
        ids = create_people(conn, password)
    log(f"people: {ids['users_created']} new users, {len(ids['dept'])} departments, {len(ids['branch'])} labs")

    manifest = json.loads((FILES / "manifest.json").read_text(encoding="utf-8"))
    by_project = {}
    for m in manifest:
        by_project.setdefault(m["project"], []).append(m)

    pid_of = {}
    for p in org.PROJECTS:
        owner = ids["dept"][(p["branch"], p["department"])]
        with db.connection() as conn:
            hod = hod_row(conn, owner)
            row = conn.execute("SELECT id FROM projects WHERE owner_dept_id = %s AND external_id = %s",
                               (owner, p["external_id"])).fetchone()
        if row:
            pid_of[p["external_id"]] = row["id"]
        else:
            parts = [ids["dept"][(b, d)] for b, d in p["participants"]]
            try:
                pid_of[p["external_id"]] = create_project(hod, p["name"], owner, p["external_id"],
                                                          p["description"], parts)["id"]
            except ProjectError as e:
                raise SystemExit(f"project {p['external_id']}: {e.status} {e.message}")
            stats["projects"] += 1
        for m in by_project.get(p["external_id"], []):
            with db.connection() as conn:
                if conn.execute("SELECT 1 FROM documents WHERE dept_id = %s AND filename = %s",
                                (owner, m["filename"])).fetchone():
                    continue
            data = (FILES / m["path"]).read_bytes()
            for attempt in range(3):
                try:
                    res = ingest_document(hod, owner, m["filename"], data,
                                          default_level=Level[m["default_level"].upper()], shareable=m["shareable"],
                                          project_id=pid_of[p["external_id"]], doc_type=m["doc_type"])
                    break
                except IngestError as e:
                    if e.status != 502 or attempt == 2:
                        raise SystemExit(f"ingest failed for {m['filename']}: {e.status} {e.message}")
                    time.sleep(3)
            stats["documents"] += 1
            stats["chunks"] += res.chunk_count
            lvl = res.max_level.name.lower()
            stats["by_level"][lvl] = stats["by_level"].get(lvl, 0) + 1
        log(f"  {p['external_id']:10} {p['name'][:42]:42} docs so far={stats['documents']} chunks={stats['chunks']} "
            f"({time.time() - t0:.0f}s)")

    for g in org.GRANTS:
        gl, gd = g["grantor"]
        grantor = ids["dept"][(gl, gd)]
        if g["grantee"][0] == "dept":
            gtype, gid = "dept", ids["dept"][(g["grantee"][1], g["grantee"][2])]
        else:
            gtype, gid = "branch", ids["branch"][g["grantee"][1]]
        with db.connection() as conn:
            exists = conn.execute(
                "SELECT 1 FROM grants WHERE grantor_dept_id = %s AND grantee_type = %s AND grantee_id = %s "
                "AND project_id = %s AND revoked_at IS NULL", (grantor, gtype, gid, pid_of[g["project"]])).fetchone()
            if exists:
                continue
            hod = hod_row(conn, grantor)
            exp = datetime.now(timezone.utc) + timedelta(days=g["days"]) if g["days"] else None
            create_grant_row(conn, hod["id"], grantor, gtype, gid, pid_of[g["project"]], g["level"], exp)
            stats["grants"] += 1

    PROCESSED.mkdir(exist_ok=True)
    with open(PROCESSED / "demo_users.csv", "w", newline="", encoding="utf-8") as f:   # no passwords in the file
        w = csv.writer(f)
        w.writerow(["username", "full_name", "role", "lab", "department"])
        for username, full, role, lab, dept in ids["roster"]:
            w.writerow([username, full, role, lab, dept])
    stats["seconds"] = round(time.time() - t0)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--password", required=True, help="demo password given to every demo user")
    ap.add_argument("--reset", action="store_true", help="delete ALL organisation data first (asks for confirmation)")
    args = ap.parse_args()

    s = get_settings()
    dbname = conninfo_to_dict(s.database_url).get("dbname")
    print(f"target database: {dbname}   embedder: {s.embedder}")
    if args.reset:
        print(f"--reset will DELETE every branch, department, non-HQ user, project, document, chat and grant in '{dbname}'.")
        if input("Type RESET to continue: ").strip() != "RESET":
            raise SystemExit("aborted")
    db.init_pool(s.database_url)
    try:
        with db.connection() as conn:
            db.apply_migrations(conn, s.migrations_dir)
        stats = seed(args.password, reset=args.reset, log=lambda m: print(m, flush=True))
    finally:
        db.close_pool()
    (PROCESSED / "demo_seed_report.json").write_text(json.dumps(stats, indent=1), encoding="utf-8")
    print(json.dumps(stats, indent=1))
    print("users listed (without passwords) in data/processed/demo_users.csv")


if __name__ == "__main__":
    main()
