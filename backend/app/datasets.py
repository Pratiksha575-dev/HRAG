"""What a large sheet of readings shows, worked out by code.

A sheet of experimental data (many rows: samples, trials, days) is far more than the model can hold, and what is
wanted from it is not its rows but what they add up to. So for such a table every readable row is read here and the
overview is computed: what was measured, how the groups differ, how the figures move over time, which figures move
together, which readings stand apart. Questions about it ("average strength of each material", "which has the highest")
are answered the same way. Nothing here is guessed: each figure is counted or calculated from rows the person may read.
Pure functions: no database, no model. None means "not for this module" and the question goes on as before."""
from __future__ import annotations

import re
from dataclasses import dataclass
from statistics import mean, median, pstdev
from typing import Dict, List, Optional, Sequence, Tuple

from . import tables

MIN_ROWS = 20                 # a shorter table is read as it is (tables.py)
MAX_GROUPS = 12               # a column with more different words than this is a name, not a group
SHOWN_MEASURES = 4

_INSIGHT = re.compile(r"\b(?:insights?|unusual|outliers?|anomal\w+|abnormal\w*|analy[sz]\w+|analysis|interpret\w*|trends?|patterns?|observations?|takeaways?|"
                      r"what (?:does|do) (?:this|it|these|that|they) (?:show|say|tell|indicate|suggest)|"
                      r"what (?:does|do) (?:the|this|these) [\w ]{0,40}?(?:data|readings?|results?|sheet|table|"
                      r"measurements?)[\w ]{0,20}?(?:show|say|tell|indicate|suggest)|stands? out)\b", re.I)
# "which material degraded the most", "what lost the least strength": a question about movement, not about level
_VERB = (r"(?:degrad\w+|deteriorat\w+|chang\w+|affect\w+|lost|los(?:e|es|ing)|drop\w*|fell|fall\w*|decreas\w+|reduc\w+|"
         r"gain\w*|rose|ris(?:e|es|ing)|increas\w+|grew|grow\w*)")
_RANK = r"(?:most|least|more|less|fastest|slowest|biggest|smallest|largest|greatest)"
_CHANGE = re.compile(rf"\b{_VERB}\b[\w ,%]{{0,40}}?\b{_RANK}\b|\b{_RANK}\b[\w ]{{0,20}}?\b{_VERB}\b", re.I)
_DOWN_VERB = re.compile(r"\b(?:lost|los(?:e|es|ing)|drop\w*|fell|fall\w*|decreas\w+|reduc\w+)\b", re.I)
_UP_VERB = re.compile(r"\b(?:gain\w*|rose|ris(?:e|es|ing)|increas\w+|grew|grow\w*)\b", re.I)
_LEAST = re.compile(r"\b(?:least|less|slowest|smallest)\b", re.I)
_ODD = re.compile(r"\b(?:unusual|outliers?|anomal\w+|abnormal\w*|odd (?:readings?|values?|samples?))\b", re.I)
_OVERVIEW = re.compile(r"\b(?:summar\w+|overview|explain|describe|tell (?:me|us) about|what is in)\b", re.I)
_DATA_WORDS = re.compile(r"\b(?:data|dataset|readings?|measurements?|samples?|spread ?sheet|excel|workbook|sheet)\b", re.I)
_OTHER_FILE = re.compile(r"\b(?:note|report|memo|presentation|slides?|deck|paper|minutes|document|letter|notice)\b", re.I)
_ID_HEADER = re.compile(r"\b(?:id|serial|sl|sr|no|number|code|name)\b\.?", re.I)
_GROUP_HEADER = re.compile(r"\b(?:batch|group|panel|lot|run|trial|set|position|level|grade|type|class)\b", re.I)


@dataclass
class Dataset:
    table: tables.Table
    rows: List[List[str]]
    name_col: Optional[int]          # what a single reading is called
    groups: List[int]                # columns that sort the readings into a few kinds
    stage: Optional[int]             # days, months, cycles: what the readings are taken along
    measures: List[int]

    def head(self, i: int) -> str:
        return self.table.header[i].strip()

    def short(self, i: int) -> str:
        return re.sub(r"\s*\([^)]*\)", "", self.head(i)).strip() or self.head(i)

    def unit(self, i: int) -> str:
        return tables._column(i, self.table.header[i]).unit


def _value(row: List[str], i: int) -> Optional[float]:
    return tables.number(row[i]) if row[i] else None


def _read(table: tables.Table) -> Optional[Dataset]:
    rows = [r for r in table.rows if not any(tables._TOTAL.match(c) for c in r[:2])]
    if table.from_chart or len(rows) < MIN_ROWS:
        return None
    name_col, groups, stage, measures = None, [], None, []
    for i, header in enumerate(table.header):
        filled = [r[i] for r in rows if r[i]]
        distinct = len(set(filled))
        if distinct < 2:
            continue
        numeric = tables._numeric(table, i)
        few = distinct <= MAX_GROUPS and distinct * 2 <= len(filled)
        if numeric and stage is None and distinct <= 40 and distinct * 2 <= len(filled) and tables._KEY_HEADER.search(header):
            stage = i
        elif few and (not numeric or _GROUP_HEADER.search(header)):
            groups.append(i)
        elif numeric and not (_ID_HEADER.search(header) and distinct == len(filled)):
            measures.append(i)
        elif name_col is None and distinct >= 0.9 * len(filled):
            name_col = i
    if not measures or not (groups or stage is not None or len(measures) > 1):
        return None
    return Dataset(table, rows, name_col, groups, stage, measures)


def find(passages: Sequence[dict]) -> List[Dataset]:
    return [d for d in (_read(t) for t in tables.extract(passages)) if d]


def is_mostly(found: Sequence[Dataset], text: str) -> bool:
    """The rows of these sheets are the bulk of the file (not a table inside a report that says much else)."""
    return sum(len(" | ".join(r)) for d in found for r in d.rows) * 2 > len(text)


def may_apply(question: str) -> bool:
    return bool(_INSIGHT.search(question) or _OVERVIEW.search(question) or _CHANGE.search(question)) \
        or tables.may_apply(question)


# --------------------------------------------------------------------------------------------- reading the question

def _asked(question: str) -> set:
    return set(tables._words(question))


def _named_measures(d: Dataset, question: str) -> List[int]:
    """The columns the question names, the best fit first."""
    asked = _asked(question) - tables._STOP          # the "A" of "Shore A" is not the "a" of "draw a chart"
    meant = {tables._SYNONYM.get(w, w) for w in asked}
    scored = [(tables._score_column(tables._column(i, d.head(i)), asked, meant), i) for i in d.measures]
    best = max((s for s, _ in scored), default=0)
    return [i for s, i in sorted(scored, key=lambda x: -x[0]) if s and s >= best - 1.0]


def _named_values(d: Dataset, question: str) -> Dict[int, List[str]]:
    """{group column: the kinds of it the question names}, "Viton" or "batch B2"."""
    text = f" {' '.join(tables._words(question))} "
    out: Dict[int, List[str]] = {}
    for g in d.groups:
        for value in dict.fromkeys(r[g] for r in d.rows if r[g]):
            words = " ".join(tables._words(value))
            if words and f" {words} " in text:
                out.setdefault(g, []).append(value)
    return out


def _named_groups(d: Dataset, question: str) -> List[int]:
    asked = _asked(question)
    return [g for g in d.groups if set(tables._words(d.short(g))) & asked]


def _meant(d: Dataset, question: str, first: Optional[str], chosen: bool) -> float:
    """How surely the question is about this sheet and not about a report that happens to hold the same words."""
    p = d.table.passage
    stem = set(tables._words(p.get("filename", "").rsplit(".", 1)[0].replace("_", " "))) - tables._STOP
    asked = _asked(question)
    score = 0.0
    if chosen:
        score += 3
    if p.get("document_id") == first:
        score += 2
    if _DATA_WORDS.search(question):
        score += 1
    score += min(len(stem & asked), 2)
    score += 2 * bool(_named_measures(d, question)) + bool(_named_values(d, question)) + bool(_named_groups(d, question))
    return score


# ------------------------------------------------------------------------------------------------------- arithmetic

def _fmt(value: float) -> str:
    return tables.fmt(round(value, 2))


def _with_unit(value: float, unit: str) -> str:
    return tables._with_unit(round(value, 2), unit)


def _mean_of(rows: Sequence[List[str]], i: int) -> Optional[float]:
    values = [v for v in (_value(r, i) for r in rows) if v is not None]
    return mean(values) if values else None


def _split(rows: Sequence[List[str]], i: int) -> Dict[str, List[List[str]]]:
    out: Dict[str, List[List[str]]] = {}
    for r in rows:
        if r[i]:
            out.setdefault(r[i], []).append(r)
    return out


def _ordered_stages(d: Dataset) -> List[str]:
    return sorted({r[d.stage] for r in d.rows if tables.number(r[d.stage]) is not None}, key=tables.number)


def _effect(d: Dataset, m: int) -> float:
    """How much a figure differs between the kinds, or along the stages, compared with how it scatters."""
    values = [v for v in (_value(r, m) for r in d.rows) if v is not None]
    spread = pstdev(values) if len(values) > 1 else 0
    if not spread:
        return 0.0
    gaps = [0.0]
    for g in d.groups[:2]:
        means = [x for x in (_mean_of(rows, m) for rows in _split(d.rows, g).values()) if x is not None]
        if len(means) > 1:
            gaps.append((max(means) - min(means)) / spread)
    if d.stage is not None:
        by = _split(d.rows, d.stage)
        stages = _ordered_stages(d)
        a, b = _mean_of(by[stages[0]], m), _mean_of(by[stages[-1]], m)
        if a is not None and b is not None:
            gaps.append(abs(b - a) / spread)
    return max(gaps)


def _correlation(rows: Sequence[List[str]], a: int, b: int) -> Optional[float]:
    pairs = [(x, y) for x, y in ((_value(r, a), _value(r, b)) for r in rows) if x is not None and y is not None]
    if len(pairs) < MIN_ROWS:
        return None
    xs, ys = [x for x, _ in pairs], [y for _, y in pairs]
    sx, sy = pstdev(xs), pstdev(ys)
    if not sx or not sy:
        return None
    mx, my = mean(xs), mean(ys)
    return sum((x - mx) * (y - my) for x, y in pairs) / (len(pairs) * sx * sy)


def _linked(d: Dataset, named: List[int]) -> List[str]:
    """Pairs of figures that move together. Worked out inside each kind (each material, say): over all kinds at once
    the difference between the kinds can look like a link, even with the opposite sign."""
    kinds = _split(d.rows, d.groups[0]) if d.groups else {"": d.rows}
    found = []
    for i, a in enumerate(d.measures):
        for b in d.measures[i + 1:]:
            if named and a not in named and b not in named:
                continue
            each = {k: _correlation(rows, a, b) for k, rows in kinds.items()}
            for up in (True, False):
                strong = {k: r for k, r in each.items() if r is not None and abs(r) >= 0.7 and (r > 0) == up}
                if not strong:
                    continue
                how = "rise and fall together" if up else "move in opposite directions"
                where = "" if "" in strong else " for " + _and(list(strong))
                sizes = ", ".join(f"{r:.2f}" for r in strong.values())
                found.append((max(abs(r) for r in strong.values()),
                              f"- {d.short(a)} and {d.short(b).lower()} {how}{where} (correlation {sizes})"))
    return [text for _, text in sorted(found, key=lambda x: -x[0])[:3]]


def _where(d: Dataset, row: List[str]) -> str:
    parts = [row[g] if not _GROUP_HEADER.search(d.head(g)) else f"{d.short(g).lower()} {row[g]}" for g in d.groups[:2]]
    if d.stage is not None:
        unit = d.unit(d.stage)
        parts.append(f"{row[d.stage]} {unit}" if unit else f"{d.short(d.stage).lower()} {row[d.stage]}")
    return ", ".join(x for x in parts if x)


def _call(d: Dataset, row: List[str]) -> str:
    name = row[d.name_col] if d.name_col is not None else f"Row {d.rows.index(row) + 1}"
    where = _where(d, row)
    return f"{name} ({where})" if where else name


def _apart(d: Dataset) -> List[Tuple[float, int, List[str], float]]:
    """Readings far from the others taken in the same conditions: (how far, column, row, what is usual)."""
    keys = ([d.groups[0]] if d.groups else []) + ([d.stage] if d.stage is not None else [])
    cells: Dict[tuple, List[List[str]]] = {}
    for r in d.rows:
        cells.setdefault(tuple(r[k] for k in keys), []).append(r)
    found = []
    for rows in cells.values():
        for m in d.measures:
            values = [v for v in (_value(r, m) for r in rows) if v is not None]
            if len(values) < 8:
                continue
            middle = median(values)
            scatter = 1.4826 * median(abs(v - middle) for v in values)
            if not scatter:
                continue
            for r in rows:
                v = _value(r, m)
                # far by the scatter AND by a tenth of the figure: a steady condition that wobbles is not "odd"
                if v is not None and abs(v - middle) / scatter > 5 and abs(v - middle) >= 0.1 * abs(middle):
                    found.append((abs(v - middle) / scatter, m, r, middle))
    return sorted(found, key=lambda x: -x[0])


def _and(names: Sequence[str]) -> str:
    return tables._and(list(names))


def _filename(d: Dataset) -> str:
    return d.table.passage.get("filename", "the file")


def _chart(d: Dataset, m: int, rows: List[List[str]], group: Optional[int]) -> Optional[dict]:
    """Averages of one figure: along the stages with a line for each kind, or a bar for each kind."""
    unit = d.unit(m)
    if d.stage is not None and len(_split(rows, d.stage)) > 1:
        labels = [x for x in _ordered_stages(d) if x in _split(rows, d.stage)][:tables.MAX_POINTS]
        kinds = _split(rows, group) if group is not None else {d.short(m): rows}
        series = []
        for name, own in list(kinds.items())[:tables.MAX_SERIES]:
            by = _split(own, d.stage)
            series.append({"name": name, "values": [None if x not in by or _mean_of(by[x], m) is None
                                                    else round(_mean_of(by[x], m), 2) for x in labels]})
        kind, x_name, title = "line", d.head(d.stage), f"Average {d.head(m)} against {d.head(d.stage)}"
    elif group is not None:
        kinds = _split(rows, group)
        labels = list(kinds)[:tables.MAX_POINTS]
        series = [{"name": d.head(m), "values": [round(_mean_of(kinds[k], m) or 0, 2) for k in labels]}]
        kind, x_name, title = "bar", d.head(group), f"Average {d.head(m)} by {d.head(group)}"
    else:
        return None
    return {"type": kind, "title": title, "x": x_name, "unit": unit, "labels": labels, "series": series,
            "source": 1, "filename": _filename(d)}


# --------------------------------------------------------------------------------------------------------- answers

def overview(d: Dataset, question: str) -> tables.Result:
    cite = "[1]"
    columns = len(d.table.header)
    sheet = f", sheet {d.table.title}" if d.table.title else ""
    lines = [f"What {_filename(d)}{sheet} shows: {len(d.rows):,} readings in {columns} columns {cite}."]
    group = d.groups[0] if d.groups else None
    for g in d.groups[:3]:
        kinds = _split(d.rows, g)
        lines.append(f"- {d.short(g)}: " + ", ".join(f"{k} ({len(v)})" for k, v in kinds.items()) + f" {cite}")
    stages = _ordered_stages(d) if d.stage is not None else []
    if stages:
        unit = d.unit(d.stage)
        lines.append(f"- {d.short(d.stage)}: {', '.join(stages)}{' ' + unit if unit else ''} {cite}")
    named = _named_measures(d, question)
    ranked = sorted(named or d.measures, key=lambda m: -_effect(d, m))
    notable = ranked if named else [m for m in ranked if _effect(d, m) >= 0.5][:SHOWN_MEASURES]
    if notable:
        lines += ["", "**What stands out**"]
    for m in notable:
        unit = d.unit(m)
        parts = []
        if len(stages) > 1:
            by = _split(d.rows, d.stage)
            a, b = _mean_of(by[stages[0]], m), _mean_of(by[stages[-1]], m)
            if a is not None and b is not None:
                way = "rose" if b > a else "fell" if b < a else "stayed"
                at = d.unit(d.stage) or d.short(d.stage).lower()
                parts.append(f"{way} on average from {_with_unit(a, unit)} to {_with_unit(b, unit)} between "
                             f"{stages[0]} and {stages[-1]} {at}")
            if group is not None:
                moves = []
                for name, rows in _split(d.rows, group).items():
                    own = _split(rows, d.stage)
                    if stages[0] in own and stages[-1] in own:
                        x, y = _mean_of(own[stages[0]], m), _mean_of(own[stages[-1]], m)
                        if x is not None and y is not None:
                            moves.append((abs(y - x), name, x, y))
                if len(moves) > 1:
                    most, least = max(moves), min(moves)
                    parts.append(f"{most[1]} changed most ({_fmt(most[2])} to {_fmt(most[3])}), "
                                 f"{least[1]} least ({_fmt(least[2])} to {_fmt(least[3])})")
        elif group is not None:
            means = {k: _mean_of(v, m) for k, v in _split(d.rows, group).items()}
            means = {k: v for k, v in means.items() if v is not None}
            if len(means) > 1:
                high, low = max(means, key=means.get), min(means, key=means.get)
                parts.append(f"highest for {high} ({_with_unit(means[high], unit)} on average), lowest for {low} "
                             f"({_with_unit(means[low], unit)})")
        else:
            values = [v for v in (_value(r, m) for r in d.rows) if v is not None]
            parts.append(f"average {_with_unit(mean(values), unit)}, from {_with_unit(min(values), unit)} to "
                         f"{_with_unit(max(values), unit)}")
        if parts:
            lines.append(f"- {d.short(m)}: " + "; ".join(parts) + f" {cite}")
    linked = _linked(d, named)
    if linked:
        lines += ["", "**Figures that move together**"] + [f"{x} {cite}" for x in linked]
    odd = [x for x in _apart(d) if not named or x[1] in named][:3]
    if odd:
        lines += ["", "**Readings to check**"]
        for _, m, row, usual in odd:
            lines.append(f"- {_call(d, row)}: {d.short(m).lower()} {_with_unit(_value(row, m), d.unit(m))}, where "
                         f"similar readings are about {_with_unit(usual, d.unit(m))} {cite}")
    gaps = [(sum(1 for r in d.rows if not r[m]), m) for m in d.measures]
    gaps = [f"{n} in {d.short(m).lower()}" for n, m in gaps if n]
    if gaps:
        lines += ["", f"Blank readings: {', '.join(gaps)} {cite}."]
    quiet = [d.short(m).lower() for m in d.measures if m not in notable and _effect(d, m) < 0.5]
    if quiet and not named:
        lines += ["", f"Much the same throughout: {_and(quiet)}."]
    lines += ["", "These are patterns in the figures; they do not by themselves show the cause."]
    charts = [c for c in (_chart(d, m, d.rows, group) for m in notable[:2]) if c]
    return tables.Result("\n".join(lines), [d.table.passage], charts)


def unusual(d: Dataset) -> tables.Result:
    """Only the readings that stand apart, for a question about exactly that."""
    odd = _apart(d)[:6]
    if odd:
        lines = [f"Readings in {_filename(d)} that stand apart from similar ones [1]:"]
        lines += [f"- {_call(d, row)}: {d.short(m).lower()} {_with_unit(_value(row, m), d.unit(m))}, where similar readings "
                  f"are about {_with_unit(usual, d.unit(m))} [1]" for _, m, row, usual in odd]
    else:
        lines = [f"No reading in {_filename(d)} stands far apart from the others taken in the same conditions [1]."]
    gaps = [(sum(1 for r in d.rows if not r[m]), m) for m in d.measures]
    gaps = [f"{n} in {d.short(m).lower()}" for n, m in gaps if n]
    if gaps:
        lines += ["", f"Blank readings: {', '.join(gaps)} [1]."]
    return tables.Result("\n".join(lines), [d.table.passage])


def _changed(d: Dataset, question: str) -> Optional[tables.Result]:
    """Which kind moved the most (or least) between the first and last stage, figure by figure."""
    if d.stage is None or not d.groups:
        return None
    by = _named_groups(d, question)
    values = _named_values(d, question)
    group = by[0] if by else next(iter(values), d.groups[0])
    kinds = _split(d.rows, group)
    if len(values.get(group, [])) > 1:
        kinds = {k: v for k, v in kinds.items() if k in values[group]}
    named = _named_measures(d, question)
    measures = named[:1] or [m for m in d.measures if _effect(d, m) >= 0.5][:SHOWN_MEASURES]
    stages = tables._stages(question)
    here = _ordered_stages(d)
    chosen = [x for x in here if any(tables._stage_matches(x, s) for s in stages)]
    first, last = (chosen[0], chosen[-1]) if len(chosen) > 1 else (here[0], here[-1])
    way = -1 if _DOWN_VERB.search(question) else 1 if _UP_VERB.search(question) else 0
    least = bool(_LEAST.search(question))
    at = d.unit(d.stage) or d.short(d.stage).lower()
    found = []                                        # (figure, kind that moved most or least, every kind's movement)
    for m in measures:
        moves = {}
        for name, rows in kinds.items():
            own = _split(rows, d.stage)
            a, b = (_mean_of(own[x], m) if x in own else None for x in (first, last))
            if a is not None and b is not None:
                moves[name] = (a, b)
        if len(moves) < 2:
            continue
        size = {k: (b - a) * way if way else abs(b - a) for k, (a, b) in moves.items()}
        if way and max(size.values()) <= 0:
            continue                                  # none of them went that way
        found.append((m, (min if least else max)(size, key=size.get), moves))
    if not found:
        return None

    def moved(m: int, a: float, b: float) -> str:
        unit = d.unit(m)
        how = "up" if b > a else "down" if b < a else "no change,"
        return f"{_fmt(a)} to {_with_unit(b, unit)} ({how} {tables._apart(round(abs(b - a), 2), unit)})"

    word = "least" if least else "most"
    span = f"between {first} and {last} {at}"
    if len(found) == 1:
        m, winner, moves = found[0]
        lines = [f"{winner} changed the {word} in {d.short(m).lower()} {span} [1].", ""]
        lines += [f"- {k}: {moved(m, a, b)} [1]" for k, (a, b) in moves.items()]
    else:
        wins = [w for _, w, _ in found]
        top = max(wins, key=wins.count)
        count = wins.count(top)
        if count == len(found):
            head = f"{top} changed the {word} {span}, on every figure compared [1]."
        elif count * 2 > len(found):
            head = f"{top} changed the {word} {span}, on {count} of {len(found)} figures [1]."
        else:
            head = f"No single {d.short(group).lower()} changed the {word} on most figures {span} [1]."
        lines = [head, ""] + [f"- {d.short(m)}: {w}, {moved(m, *moves[w])} [1]" for m, w, moves in found]
    lines += ["", "These are averages; whether a rise or a fall is harmful depends on the property."]
    return tables.Result("\n".join(lines), [d.table.passage])


def _filtered(d: Dataset, values: Dict[int, List[str]], stages: List[str]) -> Tuple[List[List[str]], str]:
    rows = d.rows
    said = []
    for g, chosen in values.items():
        rows = [r for r in rows if r[g] in chosen]
        said.append(_and(chosen))
    if stages and d.stage is not None:
        rows = [r for r in rows if any(tables._stage_matches(r[d.stage], s) for s in stages)]
        unit = d.unit(d.stage)
        said.append(f"at {_and(stages)} {unit}".strip())
    return rows, " ".join(said)


def _draw(d: Dataset, question: str, rows: List[List[str]], named: List[int], by: List[int],
          values: Dict[int, List[str]], used: List[dict]) -> Optional[tables.Result]:
    """A chart of a large sheet, of the kind asked for where the figures allow it."""
    pie = bool(re.search(r"\bpie\b|\bdo(?:ugh)?nut\b", question, re.I))
    group = by[0] if by else next((g for g, chosen in values.items() if len(chosen) > 1), None)
    if group is None and d.groups:
        group = d.groups[0]
    if pie and not named and group is not None:          # shares of a whole: how many readings each kind has
        kinds = _split(rows, group)
        labels = list(kinds)[:tables.MAX_POINTS]
        chart = {"type": "pie", "title": f"Share of readings by {d.head(group)}", "x": d.head(group), "unit": "",
                 "labels": labels, "series": [{"name": "Readings", "values": [len(kinds[k]) for k in labels]}],
                 "source": 1, "filename": _filename(d)}
    else:
        chart = _chart(d, named[0] if named else max(d.measures, key=lambda m: _effect(d, m)), rows, group)
        # averages are not shares of a whole, so a pie asked of them is drawn as bars
        if chart and (pie or re.search(r"\bbar\b", question, re.I)):
            chart["type"] = "bar"
    if chart is None:
        return None
    return tables.Result(f"Here is the chart drawn from the figures in your documents:\n- {chart['title']}, from "
                         f"{_filename(d)} [1]", used, [chart])


def _question(d: Dataset, question: str, op: str) -> Optional[tables.Result]:
    """"Average strength of each material", "which material has the highest hardness at 120 days", "chart of ..."."""
    cite = "[1]"
    named = _named_measures(d, question)
    stages = tables._stages(question) if d.stage is not None else []
    values = _named_values(d, question)
    by = _named_groups(d, question)
    # a reading called by name is tables.py's business
    if d.name_col is not None:
        text = f" {' '.join(tables._words(question))} "
        if any(r[d.name_col] and f" {' '.join(tables._words(r[d.name_col]))} " in text for r in d.rows):
            return None
    rows, said = _filtered(d, values if op != "difference" else {}, stages)
    if not rows:
        return None
    used = [d.table.passage]
    if op == "count" and (re.search(r"\b(?:readings?|samples?|rows?|records?|tests?|specimens?)\b", question, re.I) or by):
        if by:
            kinds = _split(rows, by[0])
            return tables.Result("\n".join([f"There are {len(rows):,} readings{' for ' + said if said else ''} {cite}:"]
                                           + [f"- {k}: {len(v):,} {cite}" for k, v in kinds.items()]), used)
        return tables.Result(f"There are {len(rows):,} readings{' for ' + said if said else ''} {cite}.", used)
    if op == "chart":
        return _draw(d, question, rows, named, by, values, used)
    if not named:
        return None
    m = named[0]
    unit = d.unit(m)
    what = d.short(m).lower()
    group = by[0] if by else next((g for g, chosen in values.items() if len(chosen) > 1), None)
    along = d.stage is not None and bool(re.search(r"\bover time\b|\b(?:each|every|per) (?:stage|day|month|week|cycle)\b|"
                                                   r"\bagainst\b|\bwith exposure\b|\btrend\b", question, re.I))
    suffix = f" for {said}" if said and not said.startswith("at ") else f" {said}" if said else ""
    if op == "difference":
        two = next(((g, chosen) for g, chosen in values.items() if len(chosen) > 1), None)
        if not two:
            return None
        g, chosen = two
        means = {k: _mean_of(_split(rows, g).get(k, []), m) for k in chosen[:4]}
        if any(v is None for v in means.values()):
            return None
        high, low = max(means, key=means.get), min(means, key=means.get)
        return tables.Result("\n".join(
            [f"On average{suffix}, the difference in {what} between {high} and {low} is "
             f"{tables._apart(round(means[high] - means[low], 2), unit)}: {high} is higher {cite}."]
            + [f"- {k}: {_with_unit(v, unit)} {cite}" for k, v in means.items()]), used)
    if op in ("average", "each"):
        if group is None and along:
            group = d.stage
        if group is not None:
            means = [(k, _mean_of(v, m), len(v)) for k, v in _split(rows, group).items()]
            return tables.Result("\n".join(
                [f"Average {what} by {d.short(group).lower()}{suffix} {cite}:"]
                + [f"- {k}: {_with_unit(v, unit)} over {n} readings {cite}" for k, v, n in means if v is not None]), used)
        average = _mean_of(rows, m)
        if average is None:
            return None
        count = sum(1 for r in rows if _value(r, m) is not None)
        return tables.Result(f"The average {what}{suffix} is {_with_unit(average, unit)}, over {count:,} readings {cite}.",
                             used)
    if op in ("max", "min"):
        pick = max if op == "max" else min
        word = "highest" if op == "max" else "lowest"
        if group is not None and not values.get(group):
            means = {k: _mean_of(v, m) for k, v in _split(rows, group).items()}
            means = {k: v for k, v in means.items() if v is not None}
            best = pick(means, key=means.get)
            order = sorted(means.items(), key=lambda x: -x[1] if op == "max" else x[1])
            return tables.Result("\n".join(
                [f"{best} has the {word} average {what}{suffix}: {_with_unit(means[best], unit)} {cite}."]
                + [f"- {k}: {_with_unit(v, unit)} {cite}" for k, v in order]), used)
        have = [(_value(r, m), r) for r in rows if _value(r, m) is not None]
        if not have:
            return None
        best = pick(v for v, _ in have)
        winners = [r for v, r in have if v == best]
        return tables.Result(f"The {word} {what} recorded{suffix} is {_with_unit(best, unit)}: "
                             f"{_and([_call(d, r) for r in winners[:3]])} {cite}.", used)
    return None


def answer(question: str, passages: Sequence[dict], *, first: Optional[str] = None,
           chosen: bool = False) -> Optional[tables.Result]:
    """first: the file whose passage matched the question best; chosen: the person picked the files to ask about."""
    found = find(passages)
    if not found:
        return None
    # "... in the seal ageing note" is about that file, where there is another file it could be
    others = {p.get("document_id") for p in passages} - {d.table.passage.get("document_id") for d in found}
    if others and _OTHER_FILE.search(question) and not _DATA_WORDS.search(question):
        return None
    ranked = sorted(found, key=lambda d: (-_meant(d, question, first, chosen), -len(d.rows)))
    d = ranked[0]
    surely = _meant(d, question, first, chosen)
    op = tables.operation(question)
    if op != "chart" and _CHANGE.search(question) and surely >= 1:     # naming what it compares is enough here
        result = _changed(d, question)
        if result is not None:
            return result
    if op != "chart" and _ODD.search(question):
        return unusual(d) if surely >= 2 else None
    if op != "chart" and _INSIGHT.search(question):
        return overview(d, question) if surely >= 2 else None
    if op is None and _OVERVIEW.search(question):
        # "summarise the project" means its reports as well: the sheet alone only when the sheet is what is pointed at
        stem = set(tables._words(_filename(d).rsplit(".", 1)[0].replace("_", " "))) - tables._STOP
        files = {x.get("document_id") for x in passages}
        only = files == {x.table.passage.get("document_id") for x in found}
        pointed = _DATA_WORDS.search(question) or len(stem & _asked(question)) >= 2 or (only and surely >= 2)
        return overview(d, question) if pointed else None
    if op is None or surely < 2:
        return None
    return _question(d, question, op)
