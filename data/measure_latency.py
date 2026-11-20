"""Time the retrieval pipeline per role on a seeded database (decides whether a vector cache is needed).

    cd backend
    ..\\.venv\\Scripts\\python.exe ..\\data\\measure_latency.py [--runs 5] [--with-llm]

Reports, per role: effective scopes, chunks the user may read, and median ms for query embedding, retrieval
(SQL pre-filter + numpy cosine + tsvector + RRF + second-line check) and, with --with-llm, generation. Read-only:
it builds policy Users from DB rows and calls the pipeline pieces directly (no chat history is written)."""
from __future__ import annotations

import argparse
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))

from psycopg.conninfo import conninfo_to_dict   # noqa: E402

from app import chat_service, db                # noqa: E402
from app.config import get_settings             # noqa: E402
from app.embeddings import get_embedder         # noqa: E402
from app.policy import Role, User, effective_scopes   # noqa: E402
from app.retrieval import _scope_sql, fetch_chunks, search  # noqa: E402

QUESTIONS = [
    "What are the main objectives of the project and how will it be implemented?",
    "What is the total project cost and how is the financing split?",
    "Which procurement approach and contractors are used for civil works?",
    "What are the main risks and what mitigation measures are planned?",
    "How many beneficiaries does the programme reach and what were the outcomes?",
]


def ms(f):
    t = time.perf_counter()
    out = f()
    return out, (time.perf_counter() - t) * 1000


def readable_chunks(conn, leaves, scopes) -> int:
    by_leaf = {}
    for sc in scopes:
        by_leaf.setdefault(sc.leaf_id, []).append(sc)
    total = 0
    for leaf, scs in by_leaf.items():
        clause, params = _scope_sql(scs)
        total += conn.execute(f'SELECT count(*) AS n FROM "{leaves[leaf]}".chunks WHERE ' + clause, params).fetchone()["n"]
    return total


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--with-llm", action="store_true")
    args = ap.parse_args()
    s = get_settings()
    print(f"database: {conninfo_to_dict(s.database_url).get('dbname')}   embed: {s.embed_model}")
    db.init_pool(s.database_url)
    try:
        with db.connection() as conn:
            dept_branch, leaves, names = chat_service._load_org(conn)
            n_chunks = sum(conn.execute(f'SELECT count(*) AS n FROM "{sch}".chunks').fetchone()["n"]
                           for sch in leaves.values())
            pick = lambda role: conn.execute(
                "SELECT id, role, branch_id, dept_id FROM users WHERE role = %s AND is_active ORDER BY username LIMIT 1",
                (role,)).fetchone()
            rows = {r: pick(r) for r in ("director", "hod", "employee")}
        print(f"chunks in the database: {n_chunks}\n")
        users = {"hq": User("hq", Role.HQ)}
        for role, r in rows.items():
            users[role] = User(str(r["id"]), Role(role), str(r["branch_id"]), str(r["dept_id"]) if r["dept_id"] else None)

        emb = get_embedder()
        emb.embed_query("warm up")
        print(f"{'role':10}{'scopes':>8}{'readable':>10}{'embed ms':>10}{'retrieve ms':>13}{'p-max ms':>10}"
              + (f"{'llm ms':>9}" if args.with_llm else ""))
        for role, u in users.items():
            with db.connection() as conn:
                scopes = effective_scopes(u, dept_branch, [], datetime.now(timezone.utc), s.public_org_wide)
                readable = readable_chunks(conn, leaves, scopes)
                e_t, r_t, l_t, found = [], [], [], 0
                for _ in range(args.runs):
                    for q in QUESTIONS:
                        qv, e = ms(lambda: emb.embed_query(q))
                        (cands, _), r = ms(lambda: search(conn, leaves, scopes, q, qv, min_similarity=s.min_similarity))
                        e_t.append(e)
                        r_t.append(r)
                        found += len(cands)
                        if args.with_llm and cands:
                            top = cands[: s.top_k]
                            ch = fetch_chunks(conn, top, leaves)
                            src = [{"text": ch[(c.leaf_id, c.chunk_id)]["content"],
                                    "filename": ch[(c.leaf_id, c.chunk_id)]["filename"]} for c in top]
                            msgs = [{"role": "system", "content": chat_service.SYSTEM_PROMPT},
                                    {"role": "user", "content": chat_service._build_user_message(q, src, [])}]
                            _, l = ms(lambda: chat_service.get_llm().chat(msgs))
                            l_t.append(l)
            print(f"{role:10}{len(scopes):>8}{readable:>10}{statistics.median(e_t):>10.0f}"
                  f"{statistics.median(r_t):>13.0f}{max(r_t):>10.0f}"
                  + (f"{statistics.median(l_t):>9.0f}" if l_t else ""))
            print(f"           ({found} relevant candidates over {len(r_t)} queries)")
        print("\n'readable' = chunks the role may read = embeddings loaded and ranked on every query.")
    finally:
        db.close_pool()


if __name__ == "__main__":
    main()
