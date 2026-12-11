"""Figures from tables, worked out by code.

A small model that is asked "what is the difference in loss between coating A and B" refuses, or subtracts wrongly. So
questions about the numbers in a table (differences, totals, averages, highest and lowest, shares, changes, profit,
counts, single values) and requests for charts are answered here: the tables are read out of passages the person is
already allowed to read, the arithmetic is done in Python, and every figure in the reply is one from those passages or
computed from them. Pure functions: no database, no model. None means "not a question these tables can answer" and the
question goes to the model as before."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from .answering import names_project

MAX_SERIES, MAX_POINTS = 8, 40

_MONTHS = ("january february march april may june july august september october november december").split()
_KEY_HEADER = re.compile(r"\b(?:days?|months?|weeks?|years?|dates?|stages?|time|cycles?|quarters?|hours?|period)\b", re.I)
_TOTAL = re.compile(r"^(?:grand |sub[- ]?)?(?:total|sum)\b", re.I)
_NUMBER = re.compile(r"^[₹$€£]?\s*(-?\d[\d,]*(?:\.\d+)?)\s*(?:%|percent|[A-Za-z]{0,6})?$")
_CHART_SERIES = re.compile(r"^Chart(?P<where>[^:]*?),? series [“\"](?P<name>[^”\"]+)[”\"]: (?P<points>.+?)\.?$")
_AXIS = re.compile(r"category axis [“\"]([^”\"]+)[”\"]")

# words that mean the same thing in a question and in a column heading
_SYNONYM = {
    "lost": "loss", "losing": "loss",
    "spend": "cost", "spent": "cost", "spending": "cost", "expenditure": "cost", "expense": "cost", "budget": "cost",
    "amount": "cost", "price": "cost", "funding": "cost", "fund": "cost", "money": "cost",
    "sale": "revenue", "income": "revenue", "earning": "revenue", "turnover": "revenue",
    "percentage": "percent", "pct": "percent",
}
_REVENUE = frozenset({"revenue"})
_COSTS = frozenset({"cost"})
_STOP = frozenset("a an the of in on at to for from by with and or is are was were be what which who how much many did "
                  "does do this that these those it its me give show tell find between than".split())

# "degraded the fastest" asks about a loss column, though it never says "loss"
_DEGRADE = r"\b(?:degrad\w*|deteriorat\w*)\b"


def _degrading(how: str) -> str:
    return rf"|{_DEGRADE}[^?.]*\b(?:{how})\b|\b(?:{how})\b[^?.]*{_DEGRADE}"


_CHART = re.compile(r"\b(?:charts?|graphs?|plots?|plotted|visuali[sz]\w*|histograms?)\b", re.I)
# a request to draw one, not a question about a chart that is already in a file ("what does the chart show?")
_DRAW = re.compile(r"\b(?:make|draw|create|generate|plot|show|give|prepare|display|build|produce|need|want|visuali[sz]\w*)\b|"
                   r"\b(?:bar|line|pie)\s+(?:chart|graph|plot)\b", re.I)
_OPS = (
    ("profit", re.compile(r"\bprofits?\b|\bnet (?:income|earnings)\b|\bsurplus\b|\bdeficit\b", re.I)),
    ("difference", re.compile(r"\b(?:difference|differ\w*|how much (?:more|less|higher|lower|greater|bigger|smaller)|"
                              r"gap between|compare[ds]?|comparison)\b", re.I)),
    ("average", re.compile(r"\b(?:average|mean|avg)\b", re.I)),
    ("share", re.compile(r"\b(?:what|which) (?:percentage|percent|share|proportion|fraction)\b|"
                         r"\b(?:percentage|share|proportion) of (?:the )?total\b", re.I)),
    ("max", re.compile(r"\b(?:highest|most|maximum|max|largest|greatest|biggest|top|peak)\b" +
                       _degrading("fastest|quickest|worst"), re.I)),
    ("min", re.compile(r"\b(?:lowest|least|minimum|smallest|fewest)\b" + _degrading("slowest|slower"), re.I)),
    ("change", re.compile(r"\b(?:increase|decrease|change|changed|growth|grow|grew|drop|dropped|rise|rose|fall|fell)\b", re.I)),
    ("sum", re.compile(r"\b(?:total|sum|altogether|combined|overall|add up|in all)\b", re.I)),
    ("count", re.compile(r"\bhow many\b|\bnumber of\b|\bcount of\b", re.I)),
    # "the loss % of each coating": that column, row by row (tried last: "total of each" is a total)
    ("each", re.compile(r"\b(?:of|for) (?:each|every|all(?: the)?)\b", re.I)),
)

# "the average final adhesion": only the last stage counts, not every reading on the way
_FINAL = re.compile(r"\bfinal\b|\bat the end\b|\b(?:at|after) the last\b|\blast stage\b", re.I)


@dataclass
class Table:
    header: List[str]
    rows: List[List[str]]
    title: str
    passage: dict                       # the first passage it was read from (for the citation)
    from_chart: bool = False
    passages: List[dict] = field(default_factory=list)


@dataclass
class Result:
    text: str
    used: List[dict]                    # the passages the figures came from, in citation order
    charts: List[dict] = field(default_factory=list)


# ------------------------------------------------------------------------------------------------ reading the tables

def number(cell: str) -> Optional[float]:
    found = _NUMBER.match(cell.strip())
    return float(found.group(1).replace(",", "")) if found else None


def _is_header(cells: List[str]) -> bool:
    """Every column of a real heading row has a name. Axis ticks read from a drawn graph ("16.8 | Coating A") do not."""
    return len(cells) >= 2 and all(re.search(r"[A-Za-z]", c) and number(c) is None for c in cells)


def _title(line: str) -> Optional[str]:
    found = re.match(r"^(?:Sheet: |Slide \d+: )(.+)$", line.strip())
    if found:
        return found.group(1)
    s = line.strip()
    return s if s and len(s) <= 70 and " | " not in s and not s.endswith((".", ":", ";")) else None


def extract(passages: Sequence[dict]) -> List[Table]:
    """The tables of these passages. A long table cut into several passages is put together again."""
    found: Dict[tuple, Table] = {}

    def add(header, rows, title, passage, from_chart=False):
        key = (passage.get("document_id") or passage.get("filename"), tuple(header), title, from_chart)
        table = found.get(key)
        if table is None:
            table = found[key] = Table(header, [], title, passage, from_chart, [passage])
        elif passage not in table.passages:
            table.passages.append(passage)
        for row in rows:
            if row not in table.rows:
                table.rows.append(row)

    sheet_of: Dict[str, str] = {}
    for p in passages:
        doc = p.get("document_id") or p.get("filename")
        title, block = sheet_of.get(doc, ""), []

        def close():
            if len(block) >= 2 and _is_header(block[0]):
                width = len(block[0])
                rows = [r + [""] * (width - len(r)) for r in block[1:] if 2 <= len(r) <= width]
                if rows:
                    add(block[0], rows, title, p)
            block.clear()

        for line in p["text"].split("\n"):
            cells = [c.strip() for c in line.split(" | ")]
            if len(cells) >= 2:
                if block and _is_header(cells) and cells == block[0]:
                    continue                                    # the heading row repeated
                block.append(cells)
                continue
            close()
            series = _CHART_SERIES.match(line.strip())
            if series:
                points = [x.rsplit(" = ", 1) for x in series.group("points").split("; ") if " = " in x]
                axis = _AXIS.search(p["text"])
                if points:
                    add([axis.group(1) if axis else "Item", series.group("name")], [[a, b] for a, b in points],
                        series.group("where").strip(" “”\""), p, from_chart=True)
                continue
            named = _title(line)
            if named:
                title = named
                if line.startswith("Sheet: "):
                    sheet_of[doc] = named
        close()
    return list(found.values())


# --------------------------------------------------------------------------------------------- reading the question

def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def _raw(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+(?:\.\d+)?", text.lower().replace("%", " percent ").replace("&", " and "))


def _words(text: str) -> List[str]:
    return [_stem(w) for w in _raw(text)]


def wants_chart(question: str) -> bool:
    return bool(_CHART.search(question)) and bool(_DRAW.search(question))


def operation(question: str) -> Optional[str]:
    if wants_chart(question):
        return "chart"
    return next((name for name, rx in _OPS if rx.search(question)), None)


_KIND_ASKED = re.compile(r"\b(pie|doughnut|donut|bar|line|scatter|box|radar|area|bubble)[ -](?:chart|graph|plot|diagram)s?\b|"
                         r"\b(histogram|scatter ?plot|heat ?map)s?\b", re.I)


def other_kind(question: str, charts: Sequence[dict]) -> str:
    """A line to add when the chart drawn is not the kind that was asked for, so that it is not taken for one."""
    found = _KIND_ASKED.search(question)
    if not found or not charts:
        return ""
    wanted = (found.group(1) or found.group(2)).lower()
    drawn = charts[0]["type"]
    if wanted == drawn:
        return ""
    if wanted in ("pie", "doughnut", "donut"):
        why = "A pie shows shares of one whole, which these figures are not"
    elif wanted in ("bar", "line"):
        why = f"These figures do not suit a {wanted} chart"
    else:
        why = "HRAG draws bar, line and pie charts only"
    return f"\n\n{why}, so this is a {drawn} chart."


def may_apply(question: str) -> bool:
    """Is it worth reading the whole files behind the best passages for this question?"""
    return operation(question) is not None or bool(re.search(r"\b(?:what (?:is|was|are)|how much|value of)\b", question, re.I))


@dataclass
class _Column:
    index: int
    header: str
    unit: str
    name: set
    unit_words: set


def _column(index: int, header: str) -> _Column:
    unit = " ".join(re.findall(r"\(([^)]*)\)", header)).strip()
    if "%" in header:
        unit = "%"
    name = {w for w in _words(re.sub(r"\([^)]*\)", " ", header)) if w not in _STOP}
    return _Column(index, header.strip(), unit, name, set(_words(unit)))


def _numeric(table: Table, i: int) -> bool:
    cells = [r[i] for r in table.rows if r[i]]
    return bool(cells) and sum(number(c) is not None for c in cells) >= 0.6 * len(cells)


def _shape(table: Table) -> Tuple[int, Optional[int], List[_Column]]:
    """(label column, the stage/month column that makes repeated labels apart, the number columns)."""
    numeric = [i for i in range(len(table.header)) if _numeric(table, i)]
    label = next((i for i in range(len(table.header)) if i not in numeric), 0)
    labels = [r[label].lower() for r in table.rows]
    repeated = len(set(labels)) < len(labels)
    key = None
    for i, head in enumerate(table.header):
        if i != label and repeated and (_KEY_HEADER.search(head)
                                        or all(r[i].lower() in _MONTHS or r[i][:3].lower() in
                                               [m[:3] for m in _MONTHS] for r in table.rows if r[i])):
            key = i
            break
    return label, key, [_column(i, table.header[i]) for i in numeric if i not in (label, key)]


def _score_column(col: _Column, asked: set, meant: set) -> float:
    """How well a column's heading fits the question: its own words count most, then words that mean the same."""
    score = 0.0
    for w in col.name:
        if w in asked:
            score += 2.0
        elif _SYNONYM.get(w, w) in meant:
            score += 1.5
    score += sum(1.0 for w in col.unit_words if w in asked and w != "percent")
    if col.unit == "%" and "percent" in asked:
        score += 1.0
    if "loss" in meant and "loss" in col.name:
        score += 1.0                       # "lost the most adhesion" asks about the loss column, not the adhesion one
    return score


def _expand_pairs(text: str) -> str:
    """"coatings A and B" names coating A and coating B."""
    def both(m):
        return f"{m.group(1)} {m.group(2)} and {m.group(1)} {m.group(3)}"
    return re.sub(r"\b([a-z]{3,}?)s? ([a-z]|\d{1,3}) (?:and|vs|versus|or|to|with|from) (?:\1s? )?([a-z]|\d{1,3})\b",
                  both, text)


def _asked_text(question: str) -> str:
    return " " + _expand_pairs(" ".join(_stem(w) for w in _raw(question.replace(",", " and ")))) + " "


def _aliases(label: str, head: str) -> List[str]:
    words = _words(label)
    if not words:
        return []
    if len(words) == 1 and len(words[0]) <= 2:                      # a row called "A" is asked for as "specimen A"
        return [f"{w} {words[0]}" for w in _words(head)]
    found = [" ".join(words)]
    if len(words) >= 3 and words[-1].isdigit():
        found.append(" ".join(words[:-1]))                          # "Coating A-100" asked for as "coating A"
    if len(words) >= 2 and words[-1].isdigit() and len(words[-2]) <= 2:
        found += [" ".join(words[-2:]), words[-2] + words[-1]]
    return found


def _entities(table: Table, label: int, asked: str) -> List[str]:
    """The rows the question names, in the order it names them."""
    hits = []
    for row in table.rows:
        name = row[label]
        if not name or _TOTAL.match(name) or any(name == h for _, h in hits):
            continue
        at = [asked.find(f" {a} ") for a in _aliases(name, table.header[label])]
        at = [x for x in at if x >= 0]
        content = [w for w in _words(name) if w not in _STOP and len(w) > 2]
        if not at and len(content) >= 2 and all(f" {w} " in asked for w in content):
            at = [asked.find(f" {content[0]} ")]
        if at:
            hits.append((min(at), name))
    return [name for _, name in sorted(hits, key=lambda h: h[0])]


def _stages(question: str) -> List[str]:
    """"after 120 days", "at stage 60", "between day 30 and day 120" -> the stage values meant."""
    q = question.lower()
    units = r"(?:days?|hours?|weeks?|months?|years?|cycles?)"
    found = re.findall(rf"\b(\d+(?:\.\d+)?)[ -]?{units}\b", q)
    found += re.findall(rf"\b(?:stage|day|week|month|year|cycle)\s+(\d+)\b", q)
    pair = re.search(rf"\b(\d+) (?:and|to) (\d+)[ -]?{units}\b", q)
    if pair:
        found += [pair.group(1), pair.group(2)]
    found += [m for m in _MONTHS if re.search(rf"\b{m}\b", q) and (m != "may" or re.search(r"\b(?:in|for|of) may\b", q))]
    return list(dict.fromkeys(found))


def _stage_matches(cell: str, stage: str) -> bool:
    cell = cell.strip().lower()
    if stage in _MONTHS:
        return cell.startswith(stage[:3])
    value = number(cell)
    return value is not None and value == float(stage)


# ------------------------------------------------------------------------------------------------------ the answers

def fmt(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}"
    return f"{value:,.3f}".rstrip("0").rstrip(".")


def _with_unit(value: float, unit: str) -> str:
    return f"{fmt(value)}%" if unit == "%" else f"{fmt(value)} {unit}".strip()


def _apart(value: float, unit: str) -> str:
    """A difference between two percentages is in percentage points."""
    return f"{fmt(value)} percentage points" if unit == "%" else _with_unit(value, unit)


def _short(header: str, question: str = "") -> str:
    name = re.sub(r"\s*\([^)]*\)", "", header).strip().lower() or header.lower()
    if name in ("amount", "value", "figure"):
        said = re.search(r"\b(budget|cost|expenditure|funding|revenue|sales|income|price)s?\b", question, re.I)
        if said:
            return said.group(1).lower()
    return name


@dataclass
class _View:
    """One table as it bears on one question."""
    table: Table
    label: int
    key: Optional[int]
    columns: List[_Column]
    column: Optional[_Column]
    entities: List[str]
    score: float

    def rows(self, stages: List[str], name: Optional[str] = None) -> List[List[str]]:
        rows = self.data()
        if name is not None:
            rows = [r for r in rows if r[self.label] == name]
        if stages and self.key is not None:
            rows = [r for r in rows if any(_stage_matches(r[self.key], s) for s in stages)]
        elif stages and _KEY_HEADER.search(self.table.header[self.label]):
            rows = [r for r in rows if any(_stage_matches(r[self.label], s) for s in stages)]
        return rows

    def data(self) -> List[List[str]]:
        """The rows that hold figures: no total row, no remark written under the table."""
        return [r for r in self.table.rows if not _TOTAL.match(r[self.label])
                and any(number(r[c.index]) is not None for c in self.columns)]

    def last(self, rows: List[List[str]]) -> List[List[str]]:
        """With one row per stage, the figure "for coating A" is the one at its last stage."""
        if self.key is None:
            return rows
        out: Dict[str, List[str]] = {}
        for r in rows:
            out[r[self.label]] = r
        return list(out.values())

    def at(self, row: List[str]) -> str:
        if self.key is None:
            return ""
        head, cell = self.table.header[self.key], row[self.key]
        unit = re.search(r"\(([^)]*)\)", head)
        if unit:
            return f" (at {cell} {unit.group(1)})"                    # "Stage (days)": "at 120 days"
        return f" (in {cell})" if number(cell) is None else f" (at {_short(head)} {cell})"


_OVER_TIME = re.compile(r"\b(?:over time|against time|with time|time|stages?|trend|days?|months?|weekly|monthly|"
                        r"yearly|line (?:chart|graph|plot))\b", re.I)


def _without_names(words: List[str], names: set) -> List[str]:
    for name in names:
        own = [w for w in _words(re.sub(r"\([^)]*\)", " ", name))]
        n = len(own)
        for i in range(len(words) - n, -1, -1):
            if n and words[i:i + n] == own:
                del words[i:i + n]
    return words


def _views(tables: List[Table], question: str, stages: List[str]) -> List[_View]:
    names = {t.passage["project_name"] for t in tables if t.passage.get("project_name")}
    asked = set(_without_names(_words(question), names))
    over_time = bool(_OVER_TIME.search(question)) or operation(question) in ("average", "change")
    meant = {_SYNONYM.get(w, w) for w in asked}
    degrading = bool(re.search(_DEGRADE, question, re.I))
    if degrading:
        meant.add("loss")
    text = _asked_text(question)
    views = []
    for t in tables:
        label, key, columns = _shape(t)
        if not columns:
            continue
        scored = sorted(columns, key=lambda c: -_score_column(c, asked, meant))
        best = scored[0]
        match = _score_column(best, asked, meant)
        about = set(_words(t.title + " " + t.passage.get("filename", "").rsplit(".", 1)[0].replace("_", " ")))
        topic = {w for w in about if w not in _STOP and (w in asked or _SYNONYM.get(w, w) in meant)}
        column = best if match > 0 else (columns[0] if len(columns) == 1 and topic else None)
        if degrading and column is not None and "loss" not in column.name and not column.name & asked:
            column = None                   # the highest of some other figure would say the opposite
        entities = _entities(t, label, text)
        # "all coatings": a table whose rows are called what the question talks about
        rows_named = {w for r in t.rows for w in _words(r[label]) if len(w) > 3} & asked
        score = match * 2 + 3 * min(len(entities), 3) + 0.5 * len(topic) + 2 * bool(rows_named)
        if stages or (over_time and match > 0):
            score += 3 if key is not None else -1
        elif key is None:
            score += 1                                  # a summary table answers a question that names no stage
        if t.from_chart:
            score -= 1.5
        views.append(_View(t, label, key, columns, column, entities, score))
    return sorted(views, key=lambda v: -v.score)


def _restrict_to_project(question: str, views: List[_View]) -> List[_View]:
    named = [v for v in views if v.table.passage.get("project_name")
             and names_project(question, v.table.passage["project_name"])]
    return named or views


class _Cite:
    def __init__(self):
        self.used: List[dict] = []

    def __call__(self, table: Table) -> str:
        for p in table.passages:
            if p not in self.used:
                self.used.append(p)
        return f"[{self.used.index(table.passage) + 1}]"


def _source_line(view: _View) -> str:
    sheet = f", {view.table.title}" if view.table.title else ""
    return f"Worked out from the figures in {view.table.passage.get('filename', 'the file')}{sheet}."


def _listing(view: _View, rows: List[List[str]], column: _Column, cite: str) -> List[str]:
    return [f"- {r[view.label]}{view.at(r)}: {_with_unit(number(r[column.index]), column.unit)} {cite}"
            for r in rows[:12]]


def _values(view: _View, column: _Column, rows: List[List[str]]) -> List[Tuple[List[str], float]]:
    return [(r, number(r[column.index])) for r in rows if number(r[column.index]) is not None]


def _difference(view: _View, stages: List[str], cite: _Cite) -> Optional[List[str]]:
    col = view.column
    if col is None:
        return None
    names = view.entities
    if len(names) >= 2:
        picked = []
        for name in names[:4]:
            got = _values(view, col, view.last(view.rows(stages, name)))
            if not got:
                return None
            picked.append((name, got[-1][0], got[-1][1]))
        c = cite(view.table)
        high, low = max(picked, key=lambda x: x[2]), min(picked, key=lambda x: x[2])
        if high[2] == low[2]:
            head = f"There is no difference in {_short(col.header)} between {high[0]} and {low[0]}: both are {_with_unit(high[2], col.unit)} {c}."
        else:
            head = (f"The difference in {_short(col.header)} between {high[0]} and {low[0]} is "
                    f"{_apart(high[2] - low[2], col.unit)}: {high[0]} is higher {c}.")
        return [head] + [f"- {n}{view.at(r)}: {_with_unit(v, col.unit)} {c}" for n, r, v in picked]
    if len(names) == 1:                                           # how it changed between two stages
        got = _values(view, col, view.rows(stages, names[0]))
        if view.key is not None and len(got) >= 2:
            (first, a), (final, b) = got[0], got[-1]
            c = cite(view.table)
            way = "rose" if b > a else "fell" if b < a else "did not change"
            by = "" if a == b else f" by {_apart(abs(b - a), col.unit)}"
            return [f"For {names[0]}, {_short(col.header)} {way}{by}, from {_with_unit(a, col.unit)}{view.at(first)} to "
                    f"{_with_unit(b, col.unit)}{view.at(final)} {c}."]
    return None


def _two_columns(view: _View, question: str, stages: List[str], cite: _Cite) -> Optional[List[str]]:
    """"Difference between budget and actual": two number columns the question names."""
    asked = set(_words(question))
    named = [c for c in view.columns if c.name and c.name <= asked]
    if len(named) != 2:
        return None
    a, b = named
    names = view.entities
    rows = [r for n in names for r in view.last(view.rows(stages, n))] if names else view.rows(stages)
    pairs = [(r, number(r[a.index]), number(r[b.index])) for r in rows]
    pairs = [x for x in pairs if x[1] is not None and x[2] is not None]
    if not pairs:
        return None
    c = cite(view.table)
    ta, tb = sum(x[1] for x in pairs), sum(x[2] for x in pairs)
    unit = a.unit or b.unit
    head = (f"{a.header} comes to {_with_unit(ta, a.unit)} and {b.header} to {_with_unit(tb, b.unit)}, a difference of "
            f"{_apart(abs(ta - tb), unit)} {c}.")
    return [head] + [f"- {r[view.label]}{view.at(r)}: {fmt(x)} against {fmt(y)}, difference {fmt(abs(x - y))} {c}"
                     for r, x, y in pairs[:12]]


def _total_of(view: _View, stages: List[str]) -> Optional[Tuple[float, int, Optional[float]]]:
    """(sum of the rows, how many, the figure the file itself gives as the total)."""
    got = _values(view, view.column, view.last(view.rows(stages)))
    stated = next((number(r[view.column.index]) for r in view.table.rows if _TOTAL.match(r[view.label])), None)
    if not got and stated is None:
        return None
    return sum(v for _, v in got), len(got), stated


def _aggregate(op: str, view: _View, question: str, stages: List[str], cite: _Cite) -> Optional[List[str]]:
    col, names = view.column, view.entities
    if col is None:
        return None
    rows = ([r for n in names for r in view.rows(stages, n)] if names else view.rows(stages))
    got = _values(view, col, rows)
    if not got:
        return None
    what = _short(col.header, question)
    at_end = view.key is not None and not stages and bool(_FINAL.search(question))
    if op == "average" and at_end:
        got = _values(view, col, view.last(rows))
        what = what if what.startswith("final") else f"final {what}"
    if op == "each":
        asked = set(_words(question))
        if not col.name & (asked | {_SYNONYM.get(w, w) for w in asked}):
            return None                     # the column itself must be named: never "the warranty of each" as a loss
        if not stages:
            got = _values(view, col, view.last(rows))
        if len(got) < 2:
            return None
        c = cite(view.table)
        end = " at the last stage" if view.key is not None and not stages else ""
        return [f"The {what} of each {_short(view.table.header[view.label])}{end} {c}:"] + \
            _listing(view, [r for r, _ in got], col, c)
    if op == "sum":
        if names:
            got = _values(view, col, view.last(rows))
            c = cite(view.table)
            return [f"The total {what} of {_and(names)} is {_with_unit(sum(v for _, v in got), col.unit)} {c}."] + \
                _listing(view, [r for r, _ in got], col, c)
        total = _total_of(view, stages)
        if total is None:
            return None
        added, count, stated = total
        c = cite(view.table)
        shown = [r for r, _ in _values(view, col, view.last(view.rows(stages)))]
        if stated is not None:
            lines = [f"The total {what} is {_with_unit(stated, col.unit)} {c}."]
            if count and abs(stated - added) > 0.005:
                lines.append(f"Note: the rows listed add up to {_with_unit(added, col.unit)}, not to the total written in the file.")
        else:
            lines = [f"The total {what} is {_with_unit(added, col.unit)}, the sum of {count} rows {c}."]
        return lines + _listing(view, shown, col, c)
    if op == "average":
        mean = sum(v for _, v in got) / len(got)
        c = cite(view.table)
        of = f" of {_and(names)}" if names else ""
        count = "1 figure" if len(got) == 1 else f"{len(got)} figures"
        return [f"The average {what}{of} is {_with_unit(round(mean, 3), col.unit)}, over {count} {c}."] + \
            _listing(view, [r for r, _ in got], col, c)
    if op in ("max", "min"):
        if not stages and view.key is not None and not re.search(r"\bat any\b|\bever\b", question, re.I):
            got = _values(view, col, view.last(rows))
        best = (max if op == "max" else min)(v for _, v in got)
        winners = [r for r, v in got if v == best]
        if len(got) < 2:
            return None
        c = cite(view.table)
        word = "highest" if op == "max" else "lowest"
        who = _and([r[view.label] + view.at(r) for r in winners])
        verb = "have" if len(winners) > 1 else "has"
        ordered = sorted(got, key=lambda x: -x[1] if op == "max" else x[1])
        return [f"{who} {verb} the {word} {what}: {_with_unit(best, col.unit)} {c}."] + \
            _listing(view, [r for r, _ in ordered], col, c)
    if op == "share":
        total = _total_of(view, stages)
        if not names or total is None:
            return None
        whole = total[2] if total[2] is not None else total[0]
        mine = _values(view, col, view.last([r for n in names for r in view.rows(stages, n)]))
        if not mine or not whole:
            return None
        part = sum(v for _, v in mine)
        c = cite(view.table)
        return [f"{_and(names)} is {fmt(round(100 * part / whole, 1))}% of the total {what}: "
                f"{_with_unit(part, col.unit)} out of {_with_unit(whole, col.unit)} {c}."]
    if op == "change":
        if view.key is not None:
            lines = []
            for name in names or list(dict.fromkeys(r[view.label] for r in rows)):
                series = _values(view, col, view.rows(stages, name))
                if len(series) < 2:
                    continue
                (first, a), (final, b) = series[0], series[-1]
                way = "rose" if b > a else "fell" if b < a else "did not change"
                lines.append(f"- {name}: {way} from {_with_unit(a, col.unit)}{view.at(first)} to "
                             f"{_with_unit(b, col.unit)}{view.at(final)}, a change of {_apart(abs(b - a), col.unit)}")
            if lines:
                c = cite(view.table)
                return [f"How {what} changed, from the first stage to the last {c}:"] + [f"{x} {c}" for x in lines[:12]]
        return None
    return None


def _lookup(view: _View, question: str, stages: List[str], cite: _Cite) -> Optional[List[str]]:
    col, names = view.column, view.entities
    if col is None or not names:
        return None
    got = [x for n in names for x in _values(view, col, view.rows(stages, n))]
    if not got:
        return None
    c = cite(view.table)
    what = _short(col.header, question)
    if len(got) == 1:
        row, value = got[0]
        return [f"The {what} of {row[view.label]}{view.at(row)} is {_with_unit(value, col.unit)} {c}."]
    return [f"The {what} of {_and(names)}, as recorded {c}:"] + _listing(view, [r for r, _ in got], col, c)


def _and(names: Sequence[str]) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _month_order(cell: str) -> int:
    return next((i for i, m in enumerate(_MONTHS) if cell.strip().lower().startswith(m[:3])), -1)


def _profit(question: str, views: List[_View], stages: List[str], cite: _Cite) -> Optional[List[str]]:
    """Revenue minus cost, from a Profit column, from revenue and cost columns, or say that the file has only one side."""
    costs_only = None
    for view in views:
        kinds = {c.index: {_SYNONYM.get(w, w) for w in c.name} for c in view.columns}
        profit = next((c for c in view.columns if c.name & {"profit", "surplus"}), None)
        revenue = [c for c in view.columns if kinds[c.index] & _REVENUE]
        cost = [c for c in view.columns if kinds[c.index] & _COSTS and c not in revenue]
        month_col = next((i for i, h in enumerate(view.table.header) if "month" in h.lower()), None)
        if profit is None and not (revenue and cost):
            if cost and not revenue:
                costs_only = costs_only or view
            continue
        rows = [r for r in view.table.rows if not _TOTAL.match(r[view.label])]
        when = ""
        wanted = [s for s in stages if s in _MONTHS]
        if month_col is not None:
            if wanted:
                rows = [r for r in rows if _month_order(r[month_col]) == _MONTHS.index(wanted[0])]
                when = f" for {rows[0][month_col]}" if rows else ""
            elif re.search(r"\b(?:this|current|latest|last|previous) month\b", question, re.I) and rows:
                order = sorted({r[month_col] for r in rows}, key=_month_order)
                back = 2 if re.search(r"\b(?:last|previous) month\b", question, re.I) and len(order) > 1 else 1
                chosen = order[-back]
                rows = [r for r in rows if r[month_col] == chosen]
                when = f" for {chosen}, the {'month before the latest' if back == 2 else 'latest month'} in the file"
        if not rows:
            continue
        c = cite(view.table)
        if profit is not None:
            total = sum(number(r[profit.index]) or 0 for r in rows)
            return [f"The overall profit{when} is {_with_unit(total, profit.unit)} {c}."] + \
                _listing(view, [r for r in rows if number(r[profit.index]) is not None], profit, c)
        earned = sum(number(r[x.index]) or 0 for r in rows for x in revenue)
        spent = sum(number(r[x.index]) or 0 for r in rows for x in cost)
        unit = revenue[0].unit or cost[0].unit
        result = earned - spent
        return [f"The overall {'profit' if result >= 0 else 'loss'}{when} is {_with_unit(abs(result), unit)} {c}.",
                f"- {_and([x.header for x in revenue])}: {_with_unit(earned, unit)} {c}",
                f"- {_and([x.header for x in cost])}: {_with_unit(spent, unit)} {c}",
                f"- Calculation: {fmt(earned)} - {fmt(spent)} = {fmt(result)}"]
    if costs_only is not None:
        c = cite(costs_only.table)
        return [f"A profit cannot be worked out: {costs_only.table.passage.get('filename', 'the file')} records costs only, "
                f"with no revenue or income {c}."]
    return None


def _between_files(op: str, question: str, views: List[_View], stages: List[str], cite: _Cite) -> Optional[List[str]]:
    """The same figure from two projects' files: "difference in total budget between the two trials"."""
    per: Dict[str, _View] = {}
    heading = None
    for v in views:
        project = v.table.passage.get("project_name")
        if v.column is None or not project or not names_project(question, project) or project in per:
            continue
        if heading is None:
            heading = (v.column.name, v.column.unit)
        if (v.column.name, v.column.unit) == heading:
            per[project] = v
    if len(per) < 2:
        return None
    figures = []
    for project, v in per.items():
        total = _total_of(v, stages)
        if total is None:
            return None
        added, count, stated = total
        value = (added / count if count else 0) if op == "average" else (stated if stated is not None else added)
        figures.append((project, v, value))
    unit = figures[0][1].column.unit
    what = _short(figures[0][1].column.header, question)
    high, low = max(figures, key=lambda x: x[2]), min(figures, key=lambda x: x[2])
    kind = "average" if op == "average" else "total"
    marks = {project: cite(v.table) for project, v, _ in figures}
    return [f"The {kind} {what} of {high[0]} is higher than that of {low[0]} by {_apart(high[2] - low[2], unit)} "
            f"{marks[high[0]]}."] + \
        [f"- {project}: {_with_unit(round(value, 3), v.column.unit)} ({v.table.passage.get('filename')}) {marks[project]}"
         for project, v, value in figures]


# ---------------------------------------------------------------------------------------------------------- charts

def _chart(view: _View, question: str, stages: List[str], source: int) -> Optional[dict]:
    asked = set(_words(question))
    meant = {_SYNONYM.get(w, w) for w in asked}
    t = view.table
    scores = {c.index: _score_column(c, asked, meant) for c in view.columns}
    named = [c for c in view.columns if scores[c.index] > 0]
    if named:
        top = max(scores.values())
        columns = [c for c in named if scores[c.index] >= top - 1.0]
    else:
        columns = [c for c in view.columns if c.unit == view.columns[0].unit]
    columns = columns[:MAX_SERIES]
    rows = view.rows(stages) if stages else view.data()
    if view.entities:
        rows = [r for r in rows if r[view.label] in view.entities]
    if not rows:
        return None
    pie = bool(re.search(r"\bpie\b", question, re.I))
    if view.key is not None and not pie and len(dict.fromkeys(r[view.key] for r in rows)) > 1:
        col = columns[0]
        labels = list(dict.fromkeys(r[view.key] for r in rows))[:MAX_POINTS]
        series = []
        for name in list(dict.fromkeys(r[view.label] for r in rows))[:MAX_SERIES]:
            by = {r[view.key]: number(r[col.index]) for r in rows if r[view.label] == name}
            series.append({"name": name, "values": [by.get(x) for x in labels]})
        kind, x_name, title, unit = "line", t.header[view.key], f"{col.header} against {t.header[view.key]}", col.unit
        if re.search(r"\bbar\b", question, re.I):
            kind = "bar"
    else:
        rows = view.last(rows)[:MAX_POINTS]
        labels = [r[view.label] for r in rows]
        series = [{"name": c.header, "values": [number(r[c.index]) for r in rows]} for c in columns]
        x_name, unit = t.header[view.label], columns[0].unit
        title = f"{_and([c.header for c in columns])} by {x_name}"
        kind = "line" if re.search(r"\bline\b", question, re.I) or _KEY_HEADER.search(x_name) else "bar"
        if pie:
            series, title = series[:1], f"Share of {columns[0].header} by {x_name}"
            if any(v is None or v < 0 for v in series[0]["values"]):
                return None
            kind = "pie"
    if not any(v is not None for s in series for v in s["values"]):
        return None
    return {"type": kind, "title": title, "x": x_name, "unit": unit, "labels": labels, "series": series,
            "source": source, "filename": t.passage.get("filename", "")}


def _charts(question: str, views: List[_View], stages: List[str], cite: _Cite) -> Optional[Result]:
    several = bool(re.search(r"\b(?:charts|graphs|plots)\b", question, re.I))
    real = [v for v in views if not v.table.from_chart] or views
    charts, done = [], set()
    for view in real:
        if len(charts) >= (3 if several else 1):
            break
        if not several and charts:
            break
        mark = int(cite(view.table)[1:-1])
        chart = _chart(view, question, stages, mark)
        if chart is None or (chart["title"], tuple(chart["labels"])) in done:
            continue
        done.add((chart["title"], tuple(chart["labels"])))
        charts.append(chart)
    if not charts:
        return None
    used = [cite.used[c["source"] - 1] for c in charts]
    unique = []
    for p in used:
        if p not in unique:
            unique.append(p)
    for c, p in zip(charts, used):
        c["source"] = unique.index(p) + 1
    lines = [f"Here {'is the chart' if len(charts) == 1 else 'are the charts'} drawn from the figures in your documents:"]
    lines += [f"- {c['title']}, from {c['filename']} [{c['source']}]" for c in charts]
    return Result("\n".join(lines), unique, charts)


# ----------------------------------------------------------------------------------------------------------- entry

def answer(question: str, passages: Sequence[dict]) -> Optional[Result]:
    op = operation(question)
    if op is None and not may_apply(question):
        return None
    tables = extract(passages)
    if not tables:
        return None
    stages = _stages(question)
    views = _restrict_to_project(question, _views(tables, question, stages))
    if not views:
        return None
    cite = _Cite()
    if op == "chart":
        return _charts(question, views, stages, cite)
    # a question that names neither a column nor a row of any table is not a question about the tables
    relevant = [v for v in views if v.column is not None]
    if op == "profit":
        lines = _profit(question, views, stages, cite)
        return Result("\n".join(lines), cite.used) if lines else None
    if not relevant:
        return None
    if op == "count":
        view = next((v for v in views if set(_words(v.table.header[v.label])) & set(_words(question))), None)
        if view is None:
            return None
        names = list(dict.fromkeys(r[view.label] for r in view.table.rows
                                   if r[view.label] and not _TOTAL.match(r[view.label])))
        c = cite(view.table)
        return Result("\n".join([f"There are {len(names)} entries under {view.table.header[view.label]} {c}."]
                                + [f"- {n} {c}" for n in names[:20]]), cite.used)
    best = relevant[0]
    lines = None
    if op in ("difference", "sum", "average"):
        lines = _between_files(op, question, relevant, stages, cite)
    for view in relevant[:4]:
        if lines:
            break
        if view.score < best.score - 3:
            break
        if op == "difference":
            lines = _two_columns(view, question, stages, cite) or _difference(view, stages, cite)
        elif op is None:
            lines = _lookup(view, question, stages, cite)
        else:
            lines = _aggregate(op, view, question, stages, cite)
        if lines:
            best = view
    if not lines:
        return None
    return Result("\n".join(lines + [_source_line(best)]), cite.used)
