"""Admin CLI.  Run from the backend folder:

    python -m app.cli init-db
    python -m app.cli create-hq --username admin --password 'S3cret-pass'
    python -m app.cli seed-demo --password 'Demo-pass-123'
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
    e = sub.add_parser("empty-data", help="delete data so an organisation can load its own")
    e.add_argument("mode", choices=["documents", "everything"])
    args = p.parse_args(argv)

    if args.cmd == "check-ollama":
        raise SystemExit(check_ollama())

    s = get_settings()
    if args.cmd == "empty-data":
        from psycopg.conninfo import conninfo_to_dict
        phrase = "EMPTY " + args.mode.upper()
        print(f"This permanently deletes {args.mode} in database '{conninfo_to_dict(s.database_url).get('dbname')}'.")
        if input(f"Type {phrase} to continue: ").strip() != phrase:
            raise SystemExit("aborted")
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
            elif args.cmd == "create-hq":
                print("HQ user created" if bootstrap_hq(conn, args.username, args.password)
                      else "user already exists")
            elif args.cmd == "seed-demo":
                print("seeded:", seed_demo(conn, args.password))
                print("user list written to data/processed/demo_users.csv")
    finally:
        db.close_pool()


if __name__ == "__main__":
    main()
