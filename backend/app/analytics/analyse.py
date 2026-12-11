"""Column figures, insights and charts for one table."""
from __future__ import annotations

import math
from collections import Counter
from statistics import mean, median, pstdev
from typing import List, Optional

from .. import datasets, tables
from .table import Table, bad, missing, number, when

TOP = 12                    # bars on a category chart
SHOWN = 4                   # measures and categories described


def _fmt(value: float) -> str:
    return tables.fmt(round(value, 2))


def _numbers(table: Table, i: int) -> List[Optional[float]]:
    return [number(v) for v in table.values(i)]


def _quartiles(ordered: List[float]) -> tuple:
    def at(q: float) -> float:
        pos = (len(ordered) - 1) * q
        low = int(pos)
        return ordered[low] + (ordered[min(low + 1, len(ordered) - 1)] - ordered[low]) * (pos - low)
    return at(0.25), at(0.75)


def column_summary(table: Table, i: int) -> dict:
    column = table.columns[i]
    filled = [v.strip() for v in table.values(i) if not missing(v)]
    out = {"name": column.name, "type": column.type, "role": column.role, "missing": len(table.rows) - len(filled),
           "distinct": len(set(filled)), "example": filled[0][:40] if filled else "", "stats": None}
    values = table.values(i)
    rows = len(values) or 1
    out["placeholders"] = sum(1 for v in values if v.strip() and missing(v))       # "NA", "?", "-" and the like
    out["untidy"] = sum(1 for v in values if not missing(v) and v != " ".join(v.split())) if column.type == "Text" else 0
    common = Counter(filled).most_common(1)
    out["common"], out["common_share"] = (common[0][0][:40], common[0][1] / len(filled)) if common else ("", 0)
    wrong = sum(1 for v in filled if bad(v, column.type, table.day_first))
    out["errors"] = wrong
    # as the workbook scores a column: completeness, validity and tidiness
    out["quality"] = max(0.0, 1 - out["missing"] / rows - wrong / rows - 0.5 * out["untidy"] / (len(filled) or 1))
    if column.type in ("Integer", "Decimal"):
        values = sorted(x for x in (number(v) for v in filled) if x is not None)
        if values:
            q1, q3 = _quartiles(values)
            reach = 1.5 * (q3 - q1)
            out["stats"] = {"sum": sum(values), "mean": mean(values), "median": median(values), "min": values[0],
                            "max": values[-1], "std": pstdev(values), "q1": q1, "q3": q3,
                            "outliers": sum(1 for x in values if x < q1 - reach or x > q3 + reach) if reach else 0}
    return out


def _spec(kind: str, title: str, x: str, labels: List[str], name: str, values: list, filename: str) -> dict:
    return {"type": kind, "title": title, "x": x, "unit": "", "labels": labels,
            "series": [{"name": name, "values": values}], "source": 0, "filename": filename}


def _histogram(values: List[float], name: str, filename: str) -> Optional[dict]:
    low, high = min(values), max(values)
    if high == low or len(values) < 10:
        return None
    bins = min(12, max(5, int(math.log2(len(values))) + 1))
    width = (high - low) / bins
    counts = [0] * bins
    for v in values:
        counts[min(bins - 1, int((v - low) / width))] += 1
    labels = [f"{_fmt(low + k * width)} to {_fmt(low + (k + 1) * width)}" for k in range(bins)]
    return _spec("bar", f"Spread of {name}", name, labels, "Rows", counts, filename)


def _pearson(a: List[Optional[float]], b: List[Optional[float]]) -> Optional[float]:
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if len(pairs) < 5:
        return None
    xs, ys = [x for x, _ in pairs], [y for _, y in pairs]
    sx, sy = pstdev(xs), pstdev(ys)
    if not sx or not sy:
        return None
    mx, my = mean(xs), mean(ys)
    return sum((x - mx) * (y - my) for x, y in pairs) / len(pairs) / (sx * sy)


def _periods(table: Table, i: int) -> tuple:
    """(unit, the period of every row): days for a short span, then months, then years."""
    dates = [when(v, table.day_first) for v in table.values(i)]
    found = [d for d in dates if d]
    if not found:
        return "", []
    span = (max(found) - min(found)).days
    unit, form = ("day", "%Y-%m-%d") if span <= 45 else ("month", "%Y-%m") if span <= 1100 else ("year", "%Y")
    return unit, [d.strftime(form) if d else None for d in dates]


def analyse(table: Table, measure: Optional[str] = None, group: Optional[str] = None) -> dict:
    """measure / group: the columns the person wants the charts to be about."""
    names = [c.name for c in table.columns]
    by_role = lambda role: [i for i, c in enumerate(table.columns) if c.role == role]          # noqa: E731
    measures = [i for i in by_role("Measure") if any(x is not None for x in _numbers(table, i))]
    categories = [i for i in by_role("Category") if len({v.strip() for v in table.values(i) if not missing(v)}) > 1]
    dates = by_role("Date")
    if measure in names and names.index(measure) in measures:
        measures.insert(0, measures.pop(measures.index(names.index(measure))))
    if group in names and names.index(group) in categories:
        categories.insert(0, categories.pop(categories.index(names.index(group))))
    summary = [column_summary(table, i) for i in range(len(table.columns))]
    rows, name = len(table.rows), table.filename
    gaps = sum(c["missing"] for c in summary)
    repeats = rows - len({tuple(r) for r in table.rows})
    insights = [f"{rows:,} rows and {len(table.columns)} columns.",
                f"{gaps:,} empty cell{'' if gaps == 1 else 's'} ({_fmt(100 * gaps / (rows * len(table.columns)))}% of all); "
                f"{repeats:,} row{' repeats' if repeats == 1 else 's repeat'} an earlier row."]
    charts: List[dict] = []

    for i in measures[:SHOWN]:
        s = summary[i]["stats"]
        if s:
            odd = f"; {s['outliers']:,} unusually high or low" if s["outliers"] else ""
            insights.append(f"{names[i]}: total {_fmt(s['sum'])}, average {_fmt(s['mean'])}, "
                            f"from {_fmt(s['min'])} to {_fmt(s['max'])}{odd}.")

    main = measures[0] if measures else None
    values = _numbers(table, main) if main is not None else []
    for g in categories[:SHOWN]:
        keys = [v.strip() if not missing(v) else "(blank)" for v in table.values(g)]
        counts = Counter(keys)
        top, n = counts.most_common(1)[0]
        insights.append(f"{names[g]}: {len(counts):,} different values; the most common is {top} "
                        f"({n:,} rows, {_fmt(100 * n / rows)}%).")
        if main is None:
            continue
        totals: dict = {}
        for k, v in zip(keys, values):
            if v is not None and k != "(blank)":
                totals.setdefault(k, []).append(v)
        if len(totals) > 1:
            averages = {k: mean(v) for k, v in totals.items()}
            high, low = max(averages, key=averages.get), min(averages, key=averages.get)
            insights.append(f"Average {names[main]} by {names[g]}: highest for {high} ({_fmt(averages[high])}), "
                            f"lowest for {low} ({_fmt(averages[low])}).")

    if categories:
        g = categories[0]
        keys = [v.strip() if not missing(v) else "(blank)" for v in table.values(g)]
        counts = Counter(keys).most_common(TOP)
        charts.append(_spec("bar", f"Rows by {names[g]}", names[g], [k for k, _ in counts], "Rows",
                            [n for _, n in counts], name))
        if main is not None:
            totals = Counter()
            seen: dict = {}
            for k, v in zip(keys, values):
                if v is not None:
                    totals[k] += v
                    seen.setdefault(k, []).append(v)
            best = totals.most_common(TOP)
            charts.append(_spec("bar", f"Total {names[main]} by {names[g]}", names[g], [k for k, _ in best],
                                names[main], [round(v, 2) for _, v in best], name))
            charts.append(_spec("bar", f"Average {names[main]} by {names[g]}", names[g], [k for k, _ in best],
                                names[main], [round(mean(seen[k]), 2) for k, _ in best], name))

    if dates:
        d = dates[0]
        unit, periods = _periods(table, d)
        found = sorted({p for p in periods if p})
        if found:
            insights.append(f"{names[d]} runs from {found[0]} to {found[-1]}.")
        if len(found) > 1:
            labels = found[-tables.MAX_POINTS:]
            totals = Counter()
            for p, v in zip(periods, values if main is not None else [1] * rows):
                if p and v is not None:
                    totals[p] += v
            what = f"Total {names[main]}" if main is not None else "Rows"
            series = [round(totals[p], 2) for p in labels]
            charts.append(_spec("line", f"{what} by {unit}", unit.capitalize(), labels, what, series, name))
            way = "higher" if series[-1] > series[0] else "lower" if series[-1] < series[0] else "the same"
            insights.append(f"{what} per {unit}: {_fmt(series[0])} in {labels[0]}, {_fmt(series[-1])} in "
                            f"{labels[-1]} ({way}).")

    if main is not None:
        spread = _histogram([v for v in values if v is not None], names[main], name)
        if spread:
            charts.append(spread)

    correlation = None
    linked = measures[:8]
    if len(linked) > 1:
        columns = [_numbers(table, i) for i in linked]
        grid = [[1.0 if a is b else _pearson(a, b) for b in columns] for a in columns]
        correlation = {"names": [names[i] for i in linked],
                       "values": [[None if x is None else round(x, 2) for x in row] for row in grid]}
        for x in range(len(linked)):
            for y in range(x + 1, len(linked)):
                r = grid[x][y]
                if r is not None and abs(r) >= 0.7:
                    insights.append(f"{names[linked[x]]} and {names[linked[y]]} move "
                                    f"{'together' if r > 0 else 'in opposite directions'} (correlation {_fmt(r)}).")

    stands_out, more = _sheet_findings(table)
    return {"filename": name, "sheets": table.sheets, "sheet": table.sheet, "rows": rows, "truncated": table.truncated,
            "columns": summary, "preview": [[c[:80] for c in r] for r in table.rows[:50]], "insights": insights,
            "stands_out": stands_out, "charts": charts + [c for c in more if c["title"] not in {x["title"] for x in charts}],
            "correlation": correlation,
            "measures": [names[i] for i in measures], "categories": [names[i] for i in categories]}


def _sheet_findings(table: Table) -> tuple:
    """What datasets.py says about a sheet of readings (movement over stages, readings apart), where it applies."""
    keep = [i for i, c in enumerate(table.columns) if c.role != "Ignore"]
    header = [table.columns[i].name for i in keep]
    rows = [["" if missing(r[i]) else " ".join(r[i].split()) for i in keep] for r in table.rows]
    found = datasets._read(tables.Table(header, rows, table.sheet, {"filename": table.filename, "text": ""}))
    if not found:
        return None, []
    result = datasets.overview(found, "")
    text = result.text.replace(" [1]", "")
    start = text.find("**What stands out**")
    return (text[start:] if start >= 0 else None), [{**c, "source": 0} for c in result.charts]
