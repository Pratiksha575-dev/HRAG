"""Claims a small model gets wrong that the tables of the sources can settle: which way a value went between two columns
("hardness at start" and "hardness after 90 days"), and who has the highest or lowest of a column. A wrong direction
is put right from the two figures; a wrong "highest"/"lowest" cannot be, so the caller leaves the sentence out.
Nothing is touched unless the table shows it plainly."""
import re
from typing import List, Optional, Tuple

from . import tables as _tables

_RULE_LINE = re.compile(r"^\s*\|?[\s:|-]*-{3}[\s:|-]*$")
_MOVED = re.compile(r"\b(increased|rose|grew|went up|decreased|fell|dropped|declined|reduced|remained|stayed)"
                    r"(?:\s+(?:slightly|significantly|only))?\s+(?:to|at)\s+(\d+(?:\.\d+)?)", re.I)
_UP_WORDS = ("increased", "rose", "grew", "went up")
_SAME_WORDS = ("remained", "stayed")
_EXTREME = re.compile(r"\b(?:had|has|showed|shows|kept|keeps|maintained|experienced|recorded|suffered)\s+(?:the\s+)?"
                      r"(lowest|highest|least|smallest|largest|most)\s+([A-Za-z]{3,})", re.I)
_EARLIER = re.compile(r"\b(?:start|initial\w*|first|beginning|(?:30|60|90)[ -]days?)\b", re.I)


def read(sources: List[str]) -> List["_tables.Table"]:
    """The tables written in these texts (a Markdown table's outer bars and rule line are taken off first)."""
    passages = []
    for n, text in enumerate(sources):
        lines = [line.strip().strip("|").strip() for line in text.split("\n") if not _RULE_LINE.match(line)]
        passages.append({"filename": str(n), "text": "\n".join(lines)})
    return _tables.extract(passages)


def _subject(sentence: str, before: int, table) -> Optional[List[str]]:
    """The row of this table named last in the sentence before that place."""
    best, at = None, -1
    low = sentence[:before].lower()
    for row in table.rows:
        label = row[0].strip().lower()
        if len(label) < 3:
            continue
        found = [m.start() for m in re.finditer(rf"(?<![\w-]){re.escape(label)}(?![\w-])", low)]
        if found and found[-1] > at:
            best, at = row, found[-1]
    return best


def _went(sentence: str, match: "re.Match", found: List["_tables.Table"]) -> Optional[int]:
    """1, -1 or 0: how the figure of the claim compares with the earlier column of the same measure, or None."""
    value, ways = float(match.group(2)), set()
    for table in found:
        row = _subject(sentence, match.start(), table)
        if not row:
            continue
        measure = [h.split()[0].lower() if h.split() else "" for h in table.header]
        for i in range(2, min(len(row), len(table.header))):
            if _tables.number(row[i]) != value:
                continue
            first = next((j for j in range(1, i) if measure[j] == measure[i] and _tables.number(row[j]) is not None), None)
            if first is not None:
                start = _tables.number(row[first])
                ways.add((value > start) - (value < start))
    return ways.pop() if len(ways) == 1 else None


def directions(sentence: str, found: List["_tables.Table"]) -> Tuple[str, bool]:
    """The sentence with each "rose to / fell to / remained at <figure>" made to agree with the table, and whether the
    table settled every such claim in it."""
    claims, settled = list(_MOVED.finditer(sentence)), []
    for match in reversed(claims):                              # from the end, so that earlier places do not move
        way = _went(sentence, match, found)
        if way is None:
            continue
        settled.append(match)
        word = match.group(1).lower()
        said = 1 if word in _UP_WORDS else 0 if word in _SAME_WORDS else -1
        if said != way:
            right = {1: "rose to", -1: "fell to", 0: "stayed at"}[way]
            sentence = f"{sentence[:match.start()]}{right} {match.group(2)}{sentence[match.end():]}"
    return sentence, bool(claims) and len(settled) == len(claims)


def wrong_extreme(sentence: str, found: List["_tables.Table"]) -> bool:
    """"Coating A-100 had the lowest adhesion" where every table with an adhesion column shows another one lower."""
    match = _EXTREME.search(sentence)
    if not match or _EARLIER.search(sentence):
        return False
    word, measure = match.group(1).lower(), match.group(2).lower()
    pick = min if word in ("lowest", "least", "smallest") else max
    verdicts = []
    for table in found:
        row = _subject(sentence, match.start(), table)
        labels = [r[0].strip().lower() for r in table.rows]
        if not row or len(set(labels)) != len(labels):         # several readings per item: no single figure to compare
            continue
        for i in range(1, min(len(row), len(table.header))):
            if measure not in table.header[i].lower():
                continue
            values = [v for v in (_tables.number(r[i]) for r in table.rows
                                  if i < len(r) and r[0].strip().lower() not in ("total", "average", "conclusion"))
                      if v is not None]
            mine = _tables.number(row[i])
            if mine is not None and len(values) >= 2:
                verdicts.append(mine != pick(values))
    return bool(verdicts) and all(verdicts)
