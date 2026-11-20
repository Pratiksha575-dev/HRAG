"""ONLINE step 1/2: fetch World Bank project metadata (region, sectors, country, name, status ...) from the
public World Bank Projects API and write data/raw/wb_projects.jsonl (one JSON object per project).

The Hugging Face dataset has only project_id / document_text / document_type, so region and sector must come
from here. Small JSON pages (~22k projects, a few MB total); resumable; polite delay between requests.

    python data\\fetch_metadata.py            (from the repo root, with the venv active)
"""
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

RAW = Path(__file__).resolve().parent / "raw"
OUT = RAW / "wb_projects.jsonl"
API = "https://search.worldbank.org/api/v2/projects"
FIELDS = "id,project_name,regionname,countryname,sector1,sector,mjsector_namecode,boardapprovaldate,status,totalcommamt"
PAGE = 500


def fetch_page(offset: int) -> dict:
    url = f"{API}?format=json&rows={PAGE}&os={offset}&fl={FIELDS}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "hrag-dataset-loader"}),
                                        timeout=90) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
            wait = 2 ** attempt
            print(f"  retry in {wait}s ({e})", file=sys.stderr)
            time.sleep(wait)
    raise SystemExit(f"giving up at offset {offset}")


def main() -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    have = 0
    if OUT.exists():
        have = sum(1 for _ in OUT.open(encoding="utf-8"))
    first = fetch_page(have)
    total = int(first["total"])
    print(f"{total} projects at the API, {have} already saved")
    page = first
    with OUT.open("a", encoding="utf-8") as f:
        while have < total:
            projects = list(page.get("projects", {}).values())
            if not projects:
                break
            for p in projects:
                f.write(json.dumps(p, ensure_ascii=False) + "\n")
            have += len(projects)
            print(f"  {have}/{total}")
            if have >= total:
                break
            time.sleep(0.4)
            page = fetch_page(have)
    print("done ->", OUT)


if __name__ == "__main__":
    main()
