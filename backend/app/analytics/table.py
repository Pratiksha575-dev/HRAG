"""A CSV or XLSX file as a table, and what each column is: its type and its role."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional

from .. import office

ROW_LIMIT = 100_000
COLUMN_LIMIT = 200
TYPES = ("Integer", "Decimal", "Date", "DateTime", "Text")
ROLES = ("Measure", "Category", "Date", "ID", "Text", "Ignore")
_MISSING = {"", "na", "n/a", "null", "none", "nil", "nan", "-", "--", "?", "#n/a", "missing", "#null!"}
_NUMBER = re.compile(r"^\(?[-+]?\s*[₹$€£]?\s*[-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?(?:[eE][-+]?\d+)?\s*%?\)?$")
_ID_NAME = re.compile(r"(?:^id$|^id[_ ]|[_ .]id$|key$|code$|[_ ]no$|[a-z]I[Dd]$)")
_DATE_FORMS = ("%Y-%m-%d", "%Y/%m/%d", "%d-%b-%Y", "%d %b %Y", "%d-%B-%Y", "%d %B %Y", "%b %d, %Y", "%d-%b-%y")


class Unreadable(ValueError):
    """The message is shown to the person."""


@dataclass
class Column:
    name: str
    type: str = "Text"
    role: str = "Text"


@dataclass
class Table:
    filename: str
    columns: List[Column]
    rows: List[List[str]]                  # every row has one cell per column, as read
    sheets: List[str] = field(default_factory=list)
    sheet: str = ""
    truncated: bool = False
    day_first: bool = True

    def values(self, i: int) -> List[str]:
        return [r[i] for r in self.rows]


def missing(cell: str) -> bool:
    return cell.strip().lower() in _MISSING


def number(cell: str) -> Optional[float]:
    text = cell.strip()
    if not _NUMBER.match(text):
        return None
    negative = text.startswith("(") and text.endswith(")")
    value = float(re.sub(r"[^\d.eE+-]", "", text))
    return -value if negative else value


def when(cell: str, day_first: bool = True) -> Optional[datetime]:
    text = cell.strip()
    if not 6 <= len(text) <= 30 or not any(c.isdigit() for c in text):
        return None
    m = re.match(r"^(\d{4}-\d\d-\d\d|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}|[^:]+?)(?:[ T](\d{1,2}):(\d\d)(?::(\d\d))?(?:\.\d+)?Z?)?$", text)
    if not m:
        return None
    day, clock = m.group(1), [int(x or 0) for x in m.groups()[1:]]
    parts = re.match(r"^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2}|\d{4})$", day)
    try:
        if parts:
            a, b, year = (int(x) for x in parts.groups())
            d, month = (a, b) if day_first else (b, a)
            date = datetime(year + 2000 if year < 100 else year, month, d)
        else:
            date = next((x for x in (_try(day, f) for f in _DATE_FORMS) if x), None)
        return date.replace(hour=clock[0], minute=clock[1], second=clock[2]) if date else None
    except ValueError:
        return None


def bad(value: str, kind: str, day_first: bool) -> bool:
    """A filled cell that does not match its column's type."""
    if kind in ("Integer", "Decimal"):
        x = number(value)
        return x is None or (kind == "Integer" and x != int(x))
    if kind in ("Date", "DateTime"):
        return when(value, day_first) is None
    return False


def _try(text: str, form: str) -> Optional[datetime]:
    try:
        return datetime.strptime(text, form)
    except ValueError:
        return None


def _day_first(rows: List[List[str]]) -> bool:
    """Day before month, unless the file shows otherwise (a second part above 12)."""
    for row in rows[:2000]:
        for cell in row:
            m = re.match(r"^\s*(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}", cell)
            if m:
                if int(m.group(1)) > 12:
                    return True
                if int(m.group(2)) > 12:
                    return False
    return True


def _csv_rows(data: bytes, limit: int) -> tuple:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    if "\x00" in text:
        raise Unreadable("This does not look like a CSV file")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t|", key=lambda d: len(next(csv.reader([first], delimiter=d), [])))
    rows: List[List[str]] = []
    csv.field_size_limit(1_000_000)
    try:
        for row in csv.reader(io.StringIO(text, newline=""), delimiter=delimiter):
            if any(c.strip() for c in row):
                if len(rows) > limit:
                    return rows, True
                rows.append(row)
    except csv.Error as e:
        raise Unreadable(f"The CSV file could not be read: {e}")
    return rows, False


def _without_titles(rows: List[List[str]]) -> List[List[str]]:
    """A title or note above a table is one filled cell in the first column, with a fuller row soon after it."""
    start = 0
    while (start < len(rows) - 1 and rows[start][:1] and rows[start][0].strip() and not any(c.strip() for c in rows[start][1:])
           and any(sum(1 for c in r if c.strip()) >= 2 for r in rows[start + 1:start + 6])):
        start += 1
    return rows[start:]


def read(filename: str, data: bytes, sheet: Optional[str] = None, limit: int = ROW_LIMIT) -> Table:
    """The first row is the heading row; title lines above it are skipped."""
    ending = filename.lower().rsplit(".", 1)[-1]
    sheets: List[str] = []
    name = ""
    if ending in ("xlsx", "xlsm"):
        try:
            sheets, name, rows, cut = office.sheet_rows(data, sheet, limit + 1)
        except Exception as e:  # noqa: BLE001 - a damaged or password-protected workbook
            raise Unreadable(f"The workbook could not be read ({type(e).__name__}). Save it again as .xlsx without a password.")
        if len(rows) > limit + 1:
            rows = rows[:limit + 1]
    elif ending in ("csv", "tsv", "txt"):
        rows, cut = _csv_rows(data, limit)
    else:
        raise Unreadable("Choose a CSV or XLSX file (save an old .xls file as .xlsx)")
    if not rows:
        raise Unreadable("The file is empty")
    rows = _without_titles(rows)
    header, body = rows[0], rows[1:]
    width = max(len(r) for r in rows)
    while width and not any(len(r) >= width and r[width - 1].strip() for r in rows):
        width -= 1
    if width > COLUMN_LIMIT:
        raise Unreadable(f"The file has {width} columns; the limit is {COLUMN_LIMIT}")
    if not body or not width:
        raise Unreadable("The file has a heading row but no data rows")
    names: List[str] = []
    used = set()
    for i in range(width):
        base = " ".join((header[i] if i < len(header) else "").split()) or f"Column {i + 1}"
        new, k = base, 1
        while new.lower() in used:
            k += 1
            new = f"{base} ({k})"
        used.add(new.lower())
        names.append(new)
    body = [(r + [""] * width)[:width] for r in body]
    table = Table(filename, [Column(n) for n in names], body, sheets, name, cut, _day_first(body))
    for i, column in enumerate(table.columns):
        column.type, column.role = _detect(column.name, table.values(i), table.day_first)
    return table


def _detect(name: str, values: List[str], day_first: bool) -> tuple:
    filled = [v.strip() for v in values if not missing(v)]
    if not filled:
        return "Text", "Ignore"
    counts = Counter(filled)
    distinct, total = len(counts), len(filled)
    numbers = {v: number(v) for v in counts}
    dates = {v: when(v, day_first) for v in counts if numbers[v] is None}
    ratio = distinct / total
    sample = len(values)
    if sum(n for v, n in counts.items() if numbers[v] is not None) >= 0.97 * total:
        whole = all(x is None or x == int(x) for x in numbers.values())
        if distinct <= 1:
            return ("Integer" if whole else "Decimal"), "Ignore"
        if not whole:
            return "Decimal", "Measure"
        if _ID_NAME.search(name) or _ID_NAME.search(name.lower()):
            return "Integer", "ID" if ratio > 0.5 and sample >= 30 else "Category"
        if distinct <= 20 and ratio <= 0.5:
            return "Integer", "Category"
        return "Integer", "ID" if ratio > 0.98 and sample >= 100 and _is_sequence(numbers) else "Measure"
    if sum(n for v, n in counts.items() if dates.get(v)) >= 0.97 * total:
        timed = any(d and (d.hour or d.minute or d.second) for d in dates.values())
        return ("DateTime" if timed else "Date"), "Date"
    if distinct <= 50 or (ratio <= 0.05 and distinct <= 500):
        return "Text", "Category"
    return "Text", "ID" if ratio > 0.9 and sample >= 30 else "Text"


def _is_sequence(numbers: Dict[str, Optional[float]]) -> bool:
    """Serial numbers rise by about one at a time; amounts that merely all differ do not."""
    found = [x for x in numbers.values() if x is not None]
    return max(found) - min(found) <= 2 * len(found)


def override(table: Table, changes: dict) -> None:
    """The person's own choice of type and role: {column name: {"type": ..., "role": ...}}."""
    for column in table.columns:
        wanted = changes.get(column.name)
        if isinstance(wanted, dict):
            if wanted.get("type") in TYPES:
                column.type = wanted["type"]
            if wanted.get("role") in ROLES:
                column.role = wanted["role"]
