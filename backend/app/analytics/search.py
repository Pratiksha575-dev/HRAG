"""Rows that meet up to three conditions (all of them, or any), and/or hold a word in any column."""
from __future__ import annotations

from datetime import datetime
from typing import List, Sequence

from .table import Table, Unreadable, missing, number, when

CONDITIONS = 3
OPERATORS = ("contains", "equals", "not equals", "starts with", "ends with", ">", ">=", "<", "<=", "between",
             "is blank", "not blank")
_ORDERED = (">", ">=", "<", "<=", "between")


def _test(table: Table, condition: dict):
    """A function that says whether a row meets one condition. Numbers compare as numbers, dates as dates."""
    names = [c.name for c in table.columns]
    name, op = condition.get("column"), condition.get("op")
    value, second = str(condition.get("value", "")).strip(), str(condition.get("value2", "")).strip()
    if name not in names or op not in OPERATORS:
        raise Unreadable("Choose a column and a comparison for every condition")
    i = names.index(name)
    kind = table.columns[i].type
    if op in ("is blank", "not blank"):
        return lambda r: missing(r[i]) == (op == "is blank")
    if not value or (op == "between" and not second):
        raise Unreadable(f"'{name} {op}' needs {'two values' if op == 'between' else 'a value'}")
    dated = kind in ("Date", "DateTime")
    if op in _ORDERED and kind == "Text":
        raise Unreadable(f"'{op}' works on number and date columns; '{name}' is text")

    def read(text: str):
        if dated:
            found = when(text, table.day_first)
            return found.date() if found else None          # "equals 5 January" means the whole day
        return number(text)

    if op in _ORDERED or (op in ("equals", "not equals") and (dated or number(value) is not None)):
        low = read(value)
        high = read(second) if op == "between" else None
        if op in _ORDERED and (low is None or (op == "between" and high is None)):
            raise Unreadable(f"'{value if low is None else second}' is not a {'date' if dated else 'number'}")
        if low is not None:
            compare = {"equals": lambda x: x == low, "not equals": lambda x: x != low, ">": lambda x: x > low,
                       ">=": lambda x: x >= low, "<": lambda x: x < low, "<=": lambda x: x <= low,
                       "between": lambda x: min(low, high) <= x <= max(low, high)}[op]

            def ordered(r):
                x = read(r[i])
                return op == "not equals" if x is None else compare(x)
            return ordered
    wanted = value.casefold()
    match = {"contains": lambda s: wanted in s, "equals": lambda s: s == wanted, "not equals": lambda s: s != wanted,
             "starts with": lambda s: s.startswith(wanted), "ends with": lambda s: s.endswith(wanted)}[op]
    return lambda r: match(" ".join(r[i].split()).casefold())


def search(table: Table, conditions: Sequence[dict] = (), any_one: bool = False, text: str = "") -> List[List[str]]:
    if len(conditions) > CONDITIONS or any(not isinstance(c, dict) for c in conditions):
        raise Unreadable(f"Use at most {CONDITIONS} conditions")
    tests = [_test(table, c) for c in conditions]
    combine = any if any_one else all
    word = text.strip().casefold()
    return [r for r in table.rows
            if (not tests or combine(t(r) for t in tests)) and (not word or any(word in c.casefold() for c in r))]
