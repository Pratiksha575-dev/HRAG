"""Admin CLI.  Run from the backend folder:

    python -m app.cli init-db
    python -m app.cli create-hq --username admin --password 'S3cret-pass'
    python -m app.cli seed-demo --password 'Demo-pass-123'
    python -m app.cli import-org ../data/niart --replace  (load an organisation from a folder)
    python -m app.cli reindex                              (cut and embed the stored documents again)
    python -m app.cli list-users
    python -m app.cli reset-password --username admin      (asks for the new password)
    python -m app.cli empty-data documents      (or: everything)
"""
from __future__ import annotations

import argparse
import csv
import re
from pathlib import Path

from . import db
from .config import ROOT, get_settings
from .security import hash_password

DEMO_BRANCHES = [
    "Africa", "East Asia & Pacific", "Europe & Central Asia",
    "Latin America & Caribbean", "South Asia",
]
DEMO_DEPTS = ["Health", "Education", "Energy", "Transport", "Water", "Agriculture", "Finance"]


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")


def bootstrap_hq(conn, username: str, password: str, full_name: str = "HQ Admin") -> bool:
    cur = conn.execute(
        "INSERT INTO users(username, full_name, password_hash, role) "
        "VALUES (%s, %s, %s, 'hq') ON CONFLICT DO NOTHING",
        (username, full_name, hash_password(password)),
    )
    return cur.rowcount == 1


def seed_demo(conn, password: str) -> dict:
    """5 branches x 7 departments, 1 Director per branch, 1 HOD + 2 employees per dept."""
    pw = hash_password(password)  # same demo password for everybody
    rows = []
    created = {"branches": 0, "departments": 0, "users": 0}

    def add_user(username, full, role, branch_id, dept_id):
        cur = conn.execute(
            "INSERT INTO users(username, full_name, password_hash, role, branch_id, dept_id) "
            "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
            (username, full, pw, role, branch_id, dept_id),
        )
        created["users"] += cur.rowcount
        rows.append((username, role, branch_id and bname, dept_id and dname))

    for bname in DEMO_BRANCHES:
        cur = conn.execute("INSERT INTO branches(name) VALUES (%s) ON CONFLICT DO NOTHING", (bname,))
        created["branches"] += cur.rowcount
        bid = conn.execute("SELECT id FROM branches WHERE name=%s", (bname,)).fetchone()["id"]
        add_user(f"dir.{slug(bname)}", f"Director {bname}", "director", bid, None)
        for dname in DEMO_DEPTS:
            cur = conn.execute(
                "INSERT INTO departments(branch_id, name) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                (bid, dname),
            )
            created["departments"] += cur.rowcount
            did = conn.execute(
                "SELECT id FROM departments WHERE branch_id=%s AND name=%s", (bid, dname)
            ).fetchone()["id"]
            key = f"{slug(bname)}.{slug(dname)}"
            add_user(f"hod.{key}", f"HOD {dname} ({bname})", "hod", bid, did)
            for i in (1, 2):
                add_user(f"emp{i}.{key}", f"Employee {i} {dname} ({bname})", "employee", bid, did)

    out = ROOT / "data" / "processed"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "demo_users.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["username", "role", "branch", "department"])
        w.writerows(rows)
    return created


def list_users(conn) -> list:
    """Sign-in names with role and place. Passwords are stored only as hashes and cannot be shown by anyone."""
    return conn.execute(
        "SELECT u.username, u.role, u.full_name, COALESCE(d.name, b.name, '') AS place, u.is_active "
        "FROM users u LEFT JOIN branches b ON b.id = u.branch_id LEFT JOIN departments d ON d.id = u.dept_id "
        "ORDER BY CASE u.role WHEN 'hq' THEN 0 WHEN 'director' THEN 1 WHEN 'hod' THEN 2 ELSE 3 END, place, u.username"
    ).fetchall()


def reset_password(conn, username: str, password: str) -> bool:
    """Set a new password from the server PC (for example when headquarters has forgotten its own)."""
    if len(password) < 8:
        raise ValueError("The password needs at least 8 characters")
    return conn.execute(
        "UPDATE users SET password_hash = %s, must_change_password = false, token_version = token_version + 1 "
        "WHERE username = %s", (hash_password(password), username)).rowcount == 1


def check_ollama() -> int:
    """Report Ollama reachability, model presence and the real embedding dimension."""
    from .embeddings import EmbeddingError, OllamaEmbedder, ollama_status
    s = get_settings()
    st = ollama_status()
    print(f"Ollama URL: {s.ollama_url}")
    if not st["reachable"]:
        print("Reachable: NO -", st["error"])
        return 1
    print("Reachable: yes")
    print("Installed models:", ", ".join(st["models"]) or "(none)")
    print(f"Embed model {s.embed_model!r}: {'present' if st['embed_model_present'] else 'MISSING'}")
    print(f"Chat model  {s.chat_model!r}: {'present' if st['chat_model_present'] else 'MISSING'}")
    ok = st["embed_model_present"] and st["chat_model_present"]
    if st["embed_model_present"]:
        try:
            vec = OllamaEmbedder(s.ollama_url, s.embed_model).embed_documents(["Rural health clinics in Kenya."])[0]
            print(f"Sample embedding OK: dimension={len(vec)}, norm={float((vec @ vec) ** 0.5):.3f}")
        except EmbeddingError as e:
            print("Sample embedding FAILED:", e)
            ok = False
    return 0 if ok else 1


def main(argv=None) -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db")
    h = sub.add_parser("create-hq")
    h.add_argument("--username", required=True)
    h.add_argument("--password", required=True)
    d = sub.add_parser("seed-demo")
    d.add_argument("--password", required=True)
    sub.add_parser("check-ollama")
    sub.add_parser("reindex", help="cut and embed the stored documents again (after an update); keeps all other data")
    sub.add_parser("list-users")
    i = sub.add_parser("import-org", help="load an organisation (and its documents) from a folder")
    i.add_argument("folder")
    i.add_argument("--password", help="first password for accounts that get created (asked for if left out)")
    i.add_argument("--require-change", action="store_true", help="everyone must replace that password at first sign-in")
    i.add_argument("--replace", action="store_true", help="first delete ALL current data except headquarters accounts")
    i.add_argument("--check", action="store_true", help="only check the folder; change nothing")
    r = sub.add_parser("reset-password")
    r.add_argument("--username", required=True)
    e = sub.add_parser("empty-data", help="delete data so an organisation can load its own")
    e.add_argument("mode", choices=["documents", "everything"])
    args = p.parse_args(argv)

    s = get_settings()
    if args.cmd == "check-ollama":
        raise SystemExit(check_ollama())

    if args.cmd == "empty-data":
        from psycopg.conninfo import conninfo_to_dict
        phrase = "EMPTY " + args.mode.upper()
        print(f"This permanently deletes {args.mode} in database '{conninfo_to_dict(s.database_url).get('dbname')}'.")
        if input(f"Type {phrase} to continue: ").strip() != phrase:
            raise SystemExit("aborted")
    spec = None
    if args.cmd == "import-org":
        from psycopg.conninfo import conninfo_to_dict
        from . import importer
        try:
            spec = importer.read(Path(args.folder))
        except importer.ImportProblem as e:
            raise SystemExit("\n  ".join(["The folder cannot be imported:", *e.problems]))
        counts = ", ".join(f"{len(spec[k])} {k}" for k in ("units", "departments", "people", "projects", "grants", "documents"))
        print(f"folder is valid: {counts}")
        if args.check:
            return
        dbname = conninfo_to_dict(s.database_url).get("dbname")
        print(f"target database: {dbname}")
        if args.replace:
            print(f"--replace DELETES every unit, department, project, document, chat, the audit log and non-headquarters account in '{dbname}'.")
            if input("Type REPLACE to continue: ").strip() != "REPLACE":
                raise SystemExit("aborted")
        if not args.password:
            from getpass import getpass
            args.password = getpass("First password for the new accounts (8+ characters): ")
        if len(args.password) < 8:
            raise SystemExit("the password needs at least 8 characters; nothing changed")
    new_password = None
    if args.cmd == "reset-password":
        from getpass import getpass
        new_password = getpass("New password (8+ characters, not shown while typing): ")
        if new_password != getpass("Type it again: "):
            raise SystemExit("the two entries differ; nothing changed")
        if len(new_password) < 8:
            raise SystemExit("the password needs at least 8 characters; nothing changed")
    db.init_pool(s.database_url)
    try:
        with db.connection() as conn:
            applied = db.apply_migrations(conn, s.migrations_dir)
            if args.cmd == "init-db":
                print("migrations applied:", applied or "none (up to date)")
            elif args.cmd == "empty-data":
                from . import audit, maintenance
                counts = maintenance.empty(conn, args.mode)
                audit.log(conn, None, "empty_data", {"mode": args.mode, "removed": counts, "via": "command line"})
                print("removed:", counts)
            elif args.cmd in ("import-org", "reindex"):
                pass                                       # runs below with its own transactions
            elif args.cmd == "list-users":
                for u in list_users(conn):
                    off = "" if u["is_active"] else "  (deactivated)"
                    print(f"{u['username']:<28} {u['role']:<9} {u['full_name'] or '':<28} {u['place']}{off}")
            elif args.cmd == "reset-password":
                from . import audit
                if not reset_password(conn, args.username, new_password):
                    raise SystemExit(f"no user called {args.username}")
                audit.log(conn, None, "password_reset", {"username": args.username, "via": "command line"})
                print("password changed")
            elif args.cmd == "create-hq":
                print("HQ user created" if bootstrap_hq(conn, args.username, args.password)
                      else "user already exists")
            elif args.cmd == "seed-demo":
                print("seeded:", seed_demo(conn, args.password))
                print("user list written to data/processed/demo_users.csv")
        if args.cmd == "reindex":
            from .embeddings import EmbeddingError
            from .reindex import reindex
            try:
                r = reindex(log=lambda m: print(m, flush=True))
            except EmbeddingError as e:
                raise SystemExit(f"nothing changed: {e}")
            print(f"documents processed again: {r['done']} ({r['passages']} passages)")
            for title, key in (("Highest label changed (check these)", "relabelled"),
                               ("Left as they were: no stored original, upload them again", "no_original"),
                               ("Left as they were: could not be processed", "failed")):
                if r[key]:
                    print(f"{title}:")
                    for line in r[key]:
                        print("  ", line)
        if args.cmd == "import-org":
            from . import importer
            try:
                stats = importer.run(spec, args.password, require_change=args.require_change, replace=args.replace,
                                     log=lambda m: print(m, flush=True))
            except importer.ImportProblem as e:
                raise SystemExit("\n  ".join(["Import stopped:", *e.problems]))
            print(f"documents added: {stats['documents']}")
            for line in stats["failed"]:
                print("  failed:", line)
    finally:
        db.close_pool()


if __name__ == "__main__":
    main()
