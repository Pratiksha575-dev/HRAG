"""Quality score and rule-driven cleaning. The file itself is never changed: a cleaned copy is returned."""
from __future__ import annotations

import re
from collections import Counter
from statistics import mean, median
from typing import Dict, List, Optional

from .analyse import _quartiles
from .table import Table, bad, missing, number, when

CASES = ("none", "upper", "lower", "title")
MISSING = ("keep", "median", "mean", "mode", "value", "remove")
ERRORS = ("keep", "blank", "remove")
RANGE = ("keep", "blank", "cap", "remove")
OUTLIERS = ("keep", "cap", "remove")
LOG_LIMIT = 50_000
OPTIONS = {"empty_rows": True, "duplicates": True, "placeholders": True, "standardise": True}


def standard(value: str, kind: str, day_first: bool) -> str:
    """One way of writing a number or date: no currency sign or thousands commas, dates as yyyy-mm-dd. Digits are kept
    as written; a code with a leading zero ("007") and anything that does not read as its type are left alone."""
    if kind in ("Integer", "Decimal"):
        x = number(value)
        digits = re.sub(r"[^0-9.eE+%-]", "", value).lstrip("+")
        if x is None or re.match(r"-?0\d", digits):
            return value
        if value.strip().startswith("(") and x < 0:
            digits = "-" + digits.lstrip("-")
        return digits.replace("-+", "-")
    if kind in ("Date", "DateTime"):
        d = when(value, day_first)
        if d is None:
            return value
        return d.strftime("%Y-%m-%d" if kind == "Date" else "%Y-%m-%d %H:%M:%S")
    return value


def quality(table: Table, rows: List[List[str]]) -> dict:
    """Four shares between 0 and 1, and their average."""
    cells = len(rows) * len(table.columns) or 1
    filled = typed = errors = texts = untidy = 0
    for r in rows:
        for column, value in zip(table.columns, r):
            if missing(value):
                continue
            filled += 1
            typed += column.type != "Text"
            if bad(value, column.type, table.day_first):
                errors += 1
            if column.type == "Text":
                texts += 1
                untidy += value != " ".join(value.split())
    repeats = len(rows) - len({tuple(r) for r in rows})
    out = {"completeness": filled / cells, "validity": 1 - errors / (typed or 1),
           "uniqueness": 1 - repeats / (len(rows) or 1), "consistency": 1 - untidy / (texts or 1)}
    out["overall"] = mean(out.values())
    return {**{k: round(v, 4) for k, v in out.items()}, "missing": cells - filled if rows else 0,
            "type_errors": errors, "duplicates": repeats, "rows": len(rows)}


def default_rules(table: Table) -> List[dict]:
    out = []
    for i, column in enumerate(table.columns):
        values = table.values(i)
        gaps = sum(missing(v) for v in values) / (len(values) or 1)
        rule = {"column": column.name, "trim": column.type == "Text", "case": "none", "missing": "keep", "fill": "",
                "errors": "blank", "min": None, "max": None, "range": "keep", "outliers": "keep"}
        if column.role == "Measure" and 0 < gaps <= 0.4:
            rule["missing"] = "median"
        elif column.role == "Category" and column.type == "Text" and gaps > 0:      # "Unknown" is no number
            rule["missing"], rule["fill"] = "value", "Unknown"
        out.append(rule)
    return out


def merge_rules(table: Table, changes: dict) -> List[dict]:
    """The defaults with the person's own choices over them; anything unknown is ignored."""
    rules = default_rules(table)
    allowed = {"case": CASES, "missing": MISSING, "errors": ERRORS, "range": RANGE, "outliers": OUTLIERS}
    for rule in rules:
        wanted = changes.get(rule["column"])
        if not isinstance(wanted, dict):
            continue
        for key, value in wanted.items():
            if key in allowed and value in allowed[key]:
                rule[key] = value
            elif key == "trim" and isinstance(value, bool):
                rule[key] = value
            elif key == "fill" and isinstance(value, str):
                rule[key] = value[:200]
            elif key in ("min", "max"):
                rule[key] = number(str(value)) if value not in (None, "") else None
    return rules


def _text(x: float, kind: str) -> str:
    if kind == "Integer" or x == int(x) and abs(x) < 1e15:
        return str(int(round(x)))
    return f"{x:.10g}"


def clean(table: Table, changes: Optional[dict] = None, options: Optional[dict] = None) -> dict:
    changes, options = changes or {}, {**OPTIONS, **{k: bool(v) for k, v in (options or {}).items() if k in OPTIONS}}
    rules = merge_rules(table, changes)
    rows = [list(r) for r in table.rows]
    dropped: set = set()
    summary: Counter = Counter()
    log: List[list] = []

    def note(i: int, column: str, old: str, new: str, action: str) -> None:
        summary[(column, action)] += 1
        if len(log) < LOG_LIMIT:
            log.append([str(i + 2), column, old, new, action])             # the row number as the file shows it

    def remove(i: int, column: str, old: str, why: str) -> None:
        if i not in dropped:
            dropped.add(i)
            note(i, column, old, "", f"{why}: row removed")

    if options["empty_rows"]:                                              # judged before anything is filled in
        for i, r in enumerate(rows):
            if all(missing(v) for v in r):
                dropped.add(i)
                note(i, "(all columns)", "", "", "Empty row removed")

    for c, (column, rule) in enumerate(zip(table.columns, rules)):
        if column.role == "Ignore":
            continue
        name, kind = column.name, column.type
        numeric, text = kind in ("Integer", "Decimal"), kind == "Text"

        def put(i: int, new: str, action: str) -> None:
            note(i, name, rows[i][c], new, action)
            rows[i][c] = new

        for i, r in enumerate(rows):
            if i in dropped:
                continue
            value = r[c]
            if rule["trim"] and text and value != " ".join(value.split()):
                put(i, " ".join(value.split()), "Spaces trimmed")
            if options["placeholders"] and r[c] and missing(r[c]):
                put(i, "", "Placeholder made blank")
            if options["standardise"] and not text and not missing(r[c]):
                new = standard(r[c], kind, table.day_first)
                if new != r[c]:
                    put(i, new, "Number standardised" if numeric else "Date standardised")
            if text and rule["case"] != "none" and not missing(r[c]):
                new = {"upper": str.upper, "lower": str.lower, "title": str.title}[rule["case"]](r[c])
                if new != r[c]:
                    put(i, new, "Letter case changed")
            if not missing(r[c]) and bad(r[c], kind, table.day_first):
                if rule["errors"] == "blank":
                    put(i, "", "Type error made blank")
                elif rule["errors"] == "remove":
                    remove(i, name, r[c], "Type error")
                else:
                    summary[(name, "Type error kept")] += 1

        if numeric:
            found = {i: number(r[c]) for i, r in enumerate(rows) if i not in dropped}
            found = {i: x for i, x in found.items() if x is not None}
            low, high = rule["min"], rule["max"]
            if rule["range"] != "keep" and (low is not None or high is not None):
                for i, x in list(found.items()):
                    limit = low if low is not None and x < low else high if high is not None and x > high else None
                    if limit is None:
                        continue
                    if rule["range"] == "blank":
                        put(i, "", "Out of range made blank")
                        del found[i]
                    elif rule["range"] == "cap":
                        put(i, _text(limit, kind), "Out of range capped")
                        found[i] = limit
                    else:
                        remove(i, name, rows[i][c], "Out of range")
                        del found[i]
            if len(found) >= 8 and (column.role == "Measure" or rule["outliers"] != "keep"):
                q1, q3 = _quartiles(sorted(found.values()))
                lo, hi = q1 - 1.5 * (q3 - q1), q3 + 1.5 * (q3 - q1)
                for i, x in list(found.items()):
                    if lo == hi or lo <= x <= hi:
                        continue
                    if rule["outliers"] == "cap":
                        edge = lo if x < lo else hi
                        edge = round(edge) if kind == "Integer" else round(edge, 6)
                        put(i, _text(edge, kind), "Unusual value capped")
                        found[i] = edge
                    elif rule["outliers"] == "remove":
                        remove(i, name, rows[i][c], "Unusual value")
                        del found[i]
                    else:
                        summary[(name, "Unusual value kept")] += 1

        action = rule["missing"]
        if action == "keep":
            continue
        gaps = [i for i, r in enumerate(rows) if i not in dropped and missing(r[c])]
        if action == "remove":
            for i in gaps:
                remove(i, name, rows[i][c], "Missing")
            continue
        present = [r[c] for i, r in enumerate(rows) if i not in dropped and not missing(r[c])]
        fill = None
        if action in ("median", "mean") and numeric:
            numbers = [x for x in (number(v) for v in present) if x is not None]
            if numbers:
                x = median(numbers) if action == "median" else mean(numbers)
                fill = _text(round(x) if kind == "Integer" else round(x, 6), kind)
        elif action == "mode" and present:
            fill = Counter(present).most_common(1)[0][0]
        elif action == "value" and rule["fill"] and not bad(rule["fill"], kind, table.day_first):
            fill = rule["fill"]
        if fill is not None:
            for i in gaps:
                put(i, fill, "Missing filled")

    if options["duplicates"]:
        seen: set = set()
        for i, r in enumerate(rows):
            if i not in dropped and tuple(r) in seen:
                dropped.add(i)
                note(i, "(row)", "duplicate", "", "Duplicate row removed")
            seen.add(tuple(r))

    kept = [r for i, r in enumerate(rows) if i not in dropped]
    return {"rows": kept, "rules": rules, "options": options, "before": quality(table, table.rows),
            "after": quality(table, kept), "log": log,
            "summary": [{"column": k[0], "action": k[1], "count": n} for k, n in summary.items()]}
