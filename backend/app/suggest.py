"""Question suggestions. Everything offered is built from documents the asking user may read (same scope filter and
second check as search), so a suggestion can never hint at something hidden."""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from psycopg import Connection, sql

from .policy import LeafScope, decide
from .retrieval import SCHEMA_RE, _label, _scope_sql

MAX_STORES = 12
GENERIC = ["What can you do?", "What can I see?"]


def title(filename: str) -> str:
    stem = filename.rsplit(".", 1)[0]
    return " ".join(re.sub(r"[_\-]+", " ", stem).split())


def readable_documents(conn: Connection, leaves: Dict[str, str], scopes: List[LeafScope],
                       own_dept: Optional[str], limit: int = 12) -> List[dict]:
    """A few recent documents with a passage this user may read: own department first, then others."""
    by_leaf: Dict[str, list] = {}
    for s in scopes:
        by_leaf.setdefault(s.leaf_id, []).append(s)
    order = sorted((i for i in by_leaf if i in leaves),
                   key=lambda i: (i != own_dept, all(s.source == "public" for s in by_leaf[i]), i))
    found: List[dict] = []
    visited = 0
    for leaf in order:
        schema = leaves[leaf]
        if not SCHEMA_RE.match(schema):
            raise ValueError("invalid leaf schema name")
        clause, params = _scope_sql(by_leaf[leaf])
        rows = conn.execute(
            sql.SQL("SELECT c.id, c.project_id, c.level, c.shareable, c.partner_shared, d.filename, d.id AS document_id, "
                    "p.name AS project FROM (SELECT * FROM {}.chunks WHERE " + clause + ") c "   # filter first
                    "JOIN public.documents d ON d.id = c.document_id "
                    "LEFT JOIN public.projects p ON p.id = d.project_id "
                    "ORDER BY d.created_at DESC, c.id LIMIT 20").format(sql.Identifier(schema)), params).fetchall()
        seen = {x["document_id"] for x in found}
        for r in rows:
            if r["document_id"] not in seen and decide(scopes, _label(leaf, r)):
                seen.add(r["document_id"])
                found.append(dict(r))
        visited += bool(rows)
        if len(found) >= limit or visited >= MAX_STORES:
            break
    return found[:limit]


def starters(documents: List[dict], limit: int = 4) -> List[str]:
    """Opening questions for an empty chat."""
    out: List[str] = []
    projects = list(dict.fromkeys(d["project"] for d in documents if d["project"]))
    templates = ("What is the {} project about?", "What results has the {} project reported?",
                 "What risks are noted for the {} project?")
    for i, name in enumerate(projects[:3]):
        out.append(templates[i].format(name))
    for d in documents:
        if len(out) >= limit:
            break
        if not d["project"]:
            out.append(f"Summarise the {title(d['filename'])} document.")
    for q in GENERIC:
        if len(out) < limit:
            out.append(q)
    return out[:limit]


def _mentions(question: str, name: str) -> bool:
    words = {w for w in re.findall(r"[a-z0-9]+", name.lower()) if len(w) > 3}
    asked = set(re.findall(r"[a-z0-9]+", question.lower()))
    return bool(words & asked)


def follow_ups(question: str, projects: List[str]):
    """(suggestions, clarify) after an answer. `projects`: names behind the authorised sources, best first.
    clarify=True when the sources span several projects and the question names none of them."""
    if len(projects) > 1 and not any(_mentions(question, n) for n in projects):
        # the earlier question is part of the next search anyway, so the follow-up need not repeat the user's words
        return [f"What does the {n} project say about this?" for n in projects[:3]], True
    if not projects:
        return [], False
    name = next((n for n in projects if _mentions(question, n)), projects[0])
    options = [("result", f"What results has the {name} project reported?"),
               ("risk", f"What risks are noted for the {name} project?"),
               ("budget", f"What is the budget of the {name} project?"),
               ("next", f"What are the next steps for the {name} project?")]
    asked = question.lower()
    return [q for word, q in options if word not in asked][:3], False
