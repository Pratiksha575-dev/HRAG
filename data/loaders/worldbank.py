"""World Bank loader. Metadata (region, sectors) comes from data/raw/wb_projects.jsonl (fetch_metadata.py);
document text from data/raw/wb_project_documents.jsonl.gz (download_documents.py).

Mapping, decided with the user after inspecting the real metadata (see data/README.md):
  * Regions: Africa + Eastern and Southern Africa + Western and Central Africa -> branch "Africa";
    East Asia and Pacific, Europe and Central Asia, Latin America and Caribbean, South Asia -> the demo
    branches. Middle East and North Africa, "Other" and missing regions are DROPPED (5 branches are locked).
  * Sectors: a project's major sectors (mjsector_namecode) are mapped to the 7 demo departments; the FIRST
    mapped one owns the project, later mapped ones become secondary departments. "(Historic)" sectors are
    folded into their modern equivalents. Projects with no mappable major sector are dropped."""
from __future__ import annotations

import gzip
import json
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional, Set

from .base import DatasetLoader, DocRecord, ProjectRecord

RAW = Path(__file__).resolve().parents[1] / "raw"

REGION_TO_BRANCH = {
    "Africa": "Africa", "Eastern and Southern Africa": "Africa", "Western and Central Africa": "Africa",
    "East Asia and Pacific": "East Asia & Pacific",
    "Europe and Central Asia": "Europe & Central Asia",
    "Latin America and Caribbean": "Latin America & Caribbean",
    "South Asia": "South Asia",
}
SECTOR_TO_DEPT = {
    "Health": "Health", "(Historic)Health and other social services": "Health",
    "Education": "Education",
    "Energy and Extractives": "Energy", "(Historic)Electric Power & Other Energy": "Energy",
    "(Historic)Oil & Gas": "Energy", "(Historic)Mining": "Energy",
    "Transportation": "Transport",
    "Water, Sanitation and Waste Management": "Water",
    "Agriculture, Fishing and Forestry": "Agriculture",
    "Financial Sector": "Finance",
}


def map_project(raw: dict):
    """-> (ProjectRecord | None, skip_reason | None). Pure function, unit-tested."""
    branch = REGION_TO_BRANCH.get((raw.get("regionname") or "").strip())
    if branch is None:
        return None, "region_unmapped:" + ((raw.get("regionname") or "").strip() or "missing")
    depts: List[str] = []
    for m in raw.get("mjsector_namecode") or []:
        d = SECTOR_TO_DEPT.get((m.get("name") or "").strip())
        if d and d not in depts:
            depts.append(d)
    if not depts:
        return None, "sector_unmapped"
    name = (raw.get("project_name") or "").strip() or raw["id"]
    return ProjectRecord(
        external_id=raw["id"], name=name, branch=branch, department=depts[0],
        secondary_departments=depts[1:],
        meta={"countries": raw.get("countryname"), "status": raw.get("status"),
              "approved": (raw.get("boardapprovaldate") or "")[:10], "wb_region": raw.get("regionname")},
    ), None


class WorldBankLoader(DatasetLoader):
    name = "worldbank"

    def __init__(self, metadata: Path = RAW / "wb_projects.jsonl",
                 documents: Path = RAW / "wb_project_documents.jsonl.gz"):
        self.metadata_path, self.documents_path = Path(metadata), Path(documents)
        self.skipped: Dict[str, int] = {}

    def projects(self) -> Iterable[ProjectRecord]:
        seen: Set[str] = set()
        out: List[ProjectRecord] = []
        self.skipped = {}
        with self.metadata_path.open(encoding="utf-8") as f:
            for line in f:
                raw = json.loads(line)
                if raw["id"] in seen:                       # the API returns ~160 duplicate ids
                    self.skipped["duplicate_id"] = self.skipped.get("duplicate_id", 0) + 1
                    continue
                seen.add(raw["id"])
                rec, why = map_project(raw)
                if rec is None:
                    self.skipped[why] = self.skipped.get(why, 0) + 1
                else:
                    out.append(rec)
        return out

    def documents(self, project_ids: Optional[Set[str]] = None) -> Iterator[DocRecord]:
        with gzip.open(self.documents_path, "rt", encoding="utf-8") as f:
            for line in f:
                d = json.loads(line)
                if project_ids is None or d["project_id"] in project_ids:
                    yield DocRecord(d["project_id"], d.get("document_type") or "", d.get("document_text") or "")
