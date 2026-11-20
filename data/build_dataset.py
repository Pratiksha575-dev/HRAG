"""Select ~5 projects per (branch, department) cell, label their documents, write the dataset + ground truth.

    python data\\build_dataset.py [--per-cell 5] [--docs-per-project 3] [--max-chars 30000] [--seed 1]

Offline (reads data/raw/). Deterministic for a given seed. Output (git-ignored, in data/processed/):
    dataset.jsonl      one record per document, text WITH [[...]] markers, ready for the ingestion service
    projects.json      the selected projects (owner dept, participant depts, ...)
    ground_truth.json  every injected label / secret, for the Phase 7 leakage tests
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import random
import re
import sys
from pathlib import Path
from typing import Dict, List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "backend"))

from app.cli import DEMO_BRANCHES, DEMO_DEPTS   # noqa: E402
from labels import (annex_kind, doc_policy, inject, make_annex, neutralise_markers,   # noqa: E402
                    verify_against_chunker)
from loaders import get_loader                    # noqa: E402
from text_clean import clean_text, is_english     # noqa: E402

OUT = HERE / "processed"
CROSS_BRANCH_SHARE = 0.10          # share of projects given a SYNTHETIC participant dept in another branch


def h(seed: int, key: str) -> str:
    return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()


def truncate_at_paragraph(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    cut = text.rfind("\n\n", 0, max_chars)
    return text[: cut if cut > max_chars // 2 else max_chars].rstrip()


def collect_candidates(loader, projects: Dict[str, object], seed: int, per_cell: int, oversample: int,
                       max_chars: int):
    cells = collections.defaultdict(list)
    for p in projects.values():
        cells[(p.branch, p.department)].append(p.external_id)
    cand: Dict[tuple, List[str]] = {}
    for cell, ids in cells.items():
        ids.sort(key=lambda i: h(seed, i))
        cand[cell] = ids[: per_cell * oversample]
    wanted = {i for ids in cand.values() for i in ids}
    docs = collections.defaultdict(list)
    for d in loader.documents(wanted):
        if len(docs[d.project_id]) >= 8:
            continue
        t = clean_text(d.text)
        if len(t) >= 2000 and is_english(t):
            docs[d.project_id].append((d.doc_type, truncate_at_paragraph(t, max_chars)))
    return cand, docs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loader", default="worldbank")
    ap.add_argument("--per-cell", type=int, default=5)
    ap.add_argument("--docs-per-project", type=int, default=3)
    ap.add_argument("--max-chars", type=int, default=30000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--oversample", type=int, default=4, help="candidate projects per wanted project")
    args = ap.parse_args()

    loader = get_loader(args.loader)
    projects = {p.external_id: p for p in loader.projects()}
    print(f"{len(projects)} mappable projects; skipped: {dict(sorted(loader.skipped.items()))}")
    cand, docs = collect_candidates(loader, projects, args.seed, args.per_cell, args.oversample, args.max_chars)

    selected: List[object] = []
    for cell in sorted(cand):
        ids = cand[cell]
        ok = [i for i in ids if docs.get(i)]
        ok.sort(key=lambda i: (len(docs[i]) < 2, ids.index(i)))      # prefer projects with >= 2 usable docs
        selected += [projects[i] for i in ok[: args.per_cell]]
    short = [c for c in cand if sum(1 for p in selected if (p.branch, p.department) == c) < args.per_cell]
    print(f"selected {len(selected)} projects in {len(cand)} cells; cells short of {args.per_cell}: {short}")

    out_projects, out_docs, secrets, gt_docs = [], [], [], []
    for p in selected:
        rng = random.Random(h(args.seed, "proj:" + p.external_id))
        participants = [{"branch": p.branch, "department": d, "synthetic": False} for d in p.secondary_departments]
        if rng.random() < CROSS_BRANCH_SHARE:        # SYNTHETIC: WB projects have a single region
            b = rng.choice([b for b in DEMO_BRANCHES if b != p.branch])
            participants.append({"branch": b, "department": rng.choice(DEMO_DEPTS), "synthetic": True})
        out_projects.append({"external_id": p.external_id, "name": p.name, "branch": p.branch,
                             "department": p.department, "participants": participants, "meta": p.meta})

        chosen = sorted(docs[p.external_id], key=lambda t: h(args.seed, p.external_id + t[0] + t[1][:50]))
        chosen = chosen[: args.docs_per_project]
        for i, (dtype, text) in enumerate(chosen):
            drng = random.Random(h(args.seed, f"doc:{p.external_id}:{i}"))
            level, shareable = doc_policy(drng)
            lab = inject(text, level, shareable, drng)
            verify_against_chunker(lab)
            fname = f"{p.external_id}_{(dtype or 'doc').lower()}_{i + 1}.txt"
            out_docs.append({"project_id": p.external_id, "branch": p.branch, "department": p.department,
                             "filename": fname, "doc_type": dtype, "default_level": lab.default_level,
                             "shareable": lab.shareable, "synthetic": False, "text": lab.text})
            gt_docs.append({"filename": fname, "project_id": p.external_id, "branch": p.branch,
                            "department": p.department, "default_level": lab.default_level,
                            "shareable": lab.shareable, "synthetic": False,
                            "labelled_paragraphs": [vars(x) for x in lab.paragraphs]})
        kind = annex_kind(random.Random(h(args.seed, "annex:" + p.external_id)))
        if kind:
            a = make_annex(p.external_id, p.name, p.department, p.branch, kind,
                           random.Random(h(args.seed, "annexdata:" + p.external_id)))
            fname = f"{p.external_id}_SYNTHETIC_annex.txt"
            out_docs.append({"project_id": p.external_id, "branch": p.branch, "department": p.department,
                             "filename": fname, "doc_type": "SYNTHETIC_ANNEX", "default_level": a.default_level,
                             "shareable": a.shareable, "synthetic": True, "text": a.text})
            gt_docs.append({"filename": fname, "project_id": p.external_id, "branch": p.branch,
                            "department": p.department, "default_level": a.default_level,
                            "shareable": a.shareable, "synthetic": True, "labelled_paragraphs": []})
            secrets.append({**a.secret, "filename": fname})

    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT / "dataset.jsonl").open("w", encoding="utf-8") as f:
        for d in out_docs:
            f.write(json.dumps(d, ensure_ascii=False) + "\n")
    (OUT / "projects.json").write_text(json.dumps(out_projects, ensure_ascii=False, indent=1), encoding="utf-8")
    levels = collections.Counter(d["default_level"] for d in out_docs)
    para_labels = collections.Counter(x["category"] for g in gt_docs for x in g["labelled_paragraphs"])
    gt = {"meta": {"seed": args.seed, "loader": args.loader, "projects": len(out_projects), "documents": len(out_docs),
                   "doc_default_levels": dict(levels), "dept_only_docs": sum(not d["shareable"] for d in out_docs),
                   "labelled_paragraph_categories": dict(para_labels), "synthetic_annexes": len(secrets),
                   "synthetic_cross_branch_participants": sum(1 for p in out_projects for q in p["participants"] if q["synthetic"]),
                   "note": "Labels are SYNTHETIC. Real WB documents are public; confidentiality was injected for testing."},
          "documents": gt_docs, "secrets": secrets}
    (OUT / "ground_truth.json").write_text(json.dumps(gt, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(gt["meta"], indent=1))
    print("chars of text:", sum(len(d["text"]) for d in out_docs))
    print("written to", OUT)


if __name__ == "__main__":
    main()
