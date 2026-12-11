"""What differs between two files: rows added, deleted and changed, matched by key columns or by position."""
from __future__ import annotations

from typing import Dict, List, Sequence

from .table import Table, Unreadable, missing, number, when


def _norm(value: str, ignore_case: bool, table: Table) -> str:
    """Values that mean the same ("1,200" and "1200", "05/01/2025" and "2025-01-05") compare as equal."""
    if missing(value):
        return ""
    x = number(value)
    if x is not None and not (value.strip().startswith("0") and value.strip().isdigit() and len(value.strip()) > 1):
        return f"{x:.12g}"                                     # "007" stays a code, not the number 7
    d = when(value, table.day_first)
    if d:
        return d.isoformat()
    text = " ".join(value.split())
    return text.lower() if ignore_case else text


def compare(old: Table, new: Table, keys: Sequence[str] = (), ignore_case: bool = False) -> dict:
    where_new = {c.name.lower(): i for i, c in enumerate(new.columns)}
    where_old = {c.name.lower(): i for i, c in enumerate(old.columns)}
    shared = [(c.name, i, where_new[c.name.lower()]) for i, c in enumerate(old.columns) if c.name.lower() in where_new]
    if not shared:
        raise Unreadable("The two files have no column heading in common")
    names = [s[0] for s in shared]
    wanted = [k.lower() for k in keys if k]
    for k in wanted:
        if k not in where_old or k not in where_new:
            raise Unreadable(f"Key column '{k}' is not in both files")

    def keyed(table: Table, where: Dict[str, int]) -> dict:
        out, seen = {}, {}
        for n, row in enumerate(table.rows):
            key = tuple(_norm(row[where[k]], ignore_case, table) for k in wanted) if wanted else (n,)
            seen[key] = seen.get(key, 0) + 1
            out[(key, seen[key])] = (n, row)                   # a repeated key pairs in order of appearance
        return out

    a, b = keyed(old, where_old), keyed(new, where_new)
    columns = [i for _, i, _ in shared]
    differences: List[dict] = []
    unchanged = changed = 0
    by_column: Dict[str, int] = {}
    for key, (n, row) in a.items():
        other = b.get(key)
        if other is None:
            differences.append({"kind": "deleted", "old_row": n + 2, "new_row": None,
                                "values": [row[i] for i in columns], "was": {}})
            continue
        m, row2 = other
        was = {}
        for p, (name, i, j) in enumerate(shared):
            if _norm(row[i], ignore_case, old) != _norm(row2[j], ignore_case, new):
                was[str(p)] = row[i]
                by_column[name] = by_column.get(name, 0) + 1
        if was:
            changed += 1
            differences.append({"kind": "changed", "old_row": n + 2, "new_row": m + 2,
                                "values": [row2[j] for _, _, j in shared], "was": was})
        else:
            unchanged += 1
    added = [{"kind": "added", "old_row": None, "new_row": m + 2, "values": [row[j] for _, _, j in shared], "was": {}}
             for key, (m, row) in b.items() if key not in a]
    repeated = sum(1 for _, k in a if k > 1) + sum(1 for _, k in b if k > 1)
    return {"columns": names, "keys": [names[[x.lower() for x in names].index(k)] for k in wanted],
            "only_old": [c.name for c in old.columns if c.name.lower() not in where_new],
            "only_new": [c.name for c in new.columns if c.name.lower() not in where_old],
            "counts": {"added": len(added), "deleted": sum(d["kind"] == "deleted" for d in differences),
                       "changed": changed, "unchanged": unchanged},
            "by_column": by_column, "repeated_keys": repeated if wanted else 0, "differences": differences + added}


def as_rows(result: dict) -> tuple:
    """(heading, rows) for a download: a changed cell reads "old -> new"."""
    header = ["Difference", "Row in first", "Row in second", *result["columns"]]
    rows = []
    for d in result["differences"]:
        values = [f"{d['was'][str(i)]} -> {v}" if str(i) in d["was"] else v for i, v in enumerate(d["values"])]
        rows.append([d["kind"], str(d["old_row"] or ""), str(d["new_row"] or ""), *values])
    return header, rows
