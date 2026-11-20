"""Report how usable the downloaded corpus is for the org mapping (no database needed).

    python data\\analyze_documents.py [--loader worldbank]
"""
from __future__ import annotations

import argparse
import collections
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from loaders import get_loader          # noqa: E402
from text_clean import clean_text, is_english   # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loader", default="worldbank")
    args = ap.parse_args()
    loader = get_loader(args.loader)
    projects = {p.external_id: p for p in loader.projects()}
    print(f"mappable projects: {len(projects)}   skipped: {dict(sorted(loader.skipped.items()))}")

    total = mapped = english = 0
    types = collections.Counter()
    lens, per_project = [], collections.defaultdict(lambda: [0, 0])   # id -> [docs, usable docs]
    unknown_ids = set()
    para_counts = []
    for d in loader.documents():
        total += 1
        types[d.doc_type] += 1
        if d.project_id not in projects:
            unknown_ids.add(d.project_id)
            continue
        mapped += 1
        t = clean_text(d.text)
        per_project[d.project_id][0] += 1
        if is_english(t) and 2000 <= len(t) <= 400_000:
            english += 1
            per_project[d.project_id][1] += 1
            lens.append(len(t))
            para_counts.append(t.count("\n\n") + 1)
    print(f"documents: {total}   in mappable projects: {mapped}   usable (English, 2k-400k chars): {english}")
    print(f"document types: {dict(types.most_common(8))}")
    print(f"dataset projects not in mappable set: {len(unknown_ids)}")
    if lens:
        q = statistics.quantiles(lens, n=10)
        print(f"usable doc length chars: median {statistics.median(lens):.0f}, p10 {q[0]:.0f}, p90 {q[-1]:.0f}")
        print(f"paragraphs per usable doc (split on blank lines): median {statistics.median(para_counts)}")
    cell = collections.Counter()
    for pid, (n, ok) in per_project.items():
        if ok:
            cell[(projects[pid].branch, projects[pid].department)] += 1
    branches = sorted({b for b, _ in cell})
    depts = sorted({d for _, d in cell})
    print("\nprojects with >=1 usable doc per (branch, department):")
    print(" " * 28 + "".join(f"{d[:10]:>11}" for d in depts))
    for b in branches:
        print(f"{b:28}" + "".join(f"{cell[(b, d)]:>11}" for d in depts))
    print(f"\ncells with fewer than 5 usable projects: {sum(1 for b in branches for d in depts if cell[(b, d)] < 5)}")


if __name__ == "__main__":
    main()
