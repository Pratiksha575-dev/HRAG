"""Pluggable dataset loader interface. A loader turns a public corpus into the organisation's shape
(branch -> department -> project -> documents). To use another corpus (e.g. NASA NTRS) write a new
module with a class implementing DatasetLoader and register it in loaders/__init__.py."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, Iterator, List, Optional, Set


@dataclass
class ProjectRecord:
    external_id: str                 # e.g. World Bank P-number
    name: str
    branch: str                      # must be a branch name of the org (see app.cli.DEMO_BRANCHES)
    department: str                  # must be a department name of the org (see app.cli.DEMO_DEPTS)
    secondary_departments: List[str] = field(default_factory=list)   # other depts the project touches
    meta: Dict[str, object] = field(default_factory=dict)


@dataclass
class DocRecord:
    project_id: str
    doc_type: str
    text: str


class DatasetLoader:
    name = "base"

    def projects(self) -> Iterable[ProjectRecord]:
        """All mappable projects (unmappable ones are skipped, and counted in `skipped`)."""
        raise NotImplementedError

    def documents(self, project_ids: Optional[Set[str]] = None) -> Iterator[DocRecord]:
        """Stream documents (only for `project_ids` if given). Must stream: corpora can be GBs."""
        raise NotImplementedError

    skipped: Dict[str, int] = {}
