"""Render the demo organisation's documents to PDF (offline, deterministic).

    python data\\demo_org\\build_demo.py

Writes data/demo_files/<PROJECT>/<file>.pdf plus data/demo_files/manifest.json (labels + planted secrets, which
double as ground truth for the leakage tests). The PDFs and manifest are committed so the demo is reproducible."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import content_blr, content_hyd, content_pun, org, pdfgen   # noqa: E402

OUT = HERE.parent / "demo_files"
LEVELS = {"public", "internal", "confidential"}


def all_docs() -> list:
    docs = content_blr.DOCS + content_hyd.DOCS + content_pun.DOCS
    names = [d["filename"] for d in docs]
    dup = {n for n in names if names.count(n) > 1}
    if dup:
        raise SystemExit(f"duplicate filenames: {sorted(dup)}")
    for d in docs:
        if d["classification"] not in LEVELS:
            raise SystemExit(f"bad classification in {d['filename']}")
        if d["project"] not in org.PROJECT_BY_ID:
            raise SystemExit(f"unknown project in {d['filename']}")
    return docs


def build() -> list:
    from pypdf import PdfReader
    OUT.mkdir(parents=True, exist_ok=True)
    manifest = []
    for d in all_docs():
        data = pdfgen.render(d)
        folder = OUT / d["project"]
        folder.mkdir(exist_ok=True)
        (folder / d["filename"]).write_bytes(data)
        pages = len(PdfReader(io.BytesIO(data)).pages)
        sec = d["secret"]
        manifest.append({
            "project": d["project"], "filename": d["filename"], "path": f"{d['project']}/{d['filename']}",
            "title": d["title"], "doc_type": d["kind"], "default_level": d["classification"],
            "shareable": d["shareable"], "lab": d["lab"], "department": d["dept"], "pages": pages,
            "secret": {"question": sec[0], "strings": sec[1]} if sec else None,
        })
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


if __name__ == "__main__":
    m = build()
    by = {}
    for x in m:
        by[x["default_level"]] = by.get(x["default_level"], 0) + 1
    print(f"built {len(m)} PDFs ({sum(x['pages'] for x in m)} pages) in {OUT}")
    print("by level:", by, "| dept-only:", sum(1 for x in m if not x["shareable"]),
          "| planted secrets:", sum(1 for x in m if x["secret"]))
