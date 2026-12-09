"""Turn uploaded files into plain text, in the order a person reads them: paragraphs separated by blank lines, table
rows as "a | b | c" lines kept where the table stands.

The order matters for access control as well as meaning: labels are written inline, so text that moved would leave
the [[...]] markers meant for it."""
from __future__ import annotations

import csv
import io
import re
from pathlib import PurePath
from statistics import median
from typing import List, NamedTuple, Optional

TEXT_EXT = {".txt", ".md", ".csv", ".log"}
OFFICE_EXT = {".xlsx", ".xlsm", ".pptx", ".pptm"}
SUPPORTED = TEXT_EXT | {".pdf", ".docx"} | OFFICE_EXT


class UnsupportedFile(ValueError):
    pass


class Reading(NamedTuple):
    text: str
    pictures: int          # pictures inside the file that the vision model described (they are part of the text)


def read_document(filename: str, data: bytes, pictures: bool = False) -> Reading:
    """The text of a file in reading order. With `pictures`, images inside workbooks and decks are described by the
    vision model, which takes time: only an upload asks for it, never a preview or a check."""
    ext = PurePath(filename).suffix.lower()
    if ext in (".xlsx", ".xlsm"):
        from .office import read_xlsx
        return Reading(*read_xlsx(data, pictures))
    if ext in (".pptx", ".pptm"):
        from .office import read_pptx
        return Reading(*read_pptx(data, pictures))
    if ext == ".csv":
        return Reading(_csv_text(data.decode("utf-8-sig", errors="replace")), 0)
    if ext in TEXT_EXT:
        return Reading(data.decode("utf-8-sig", errors="replace"), 0)
    if ext == ".pdf":
        from pypdf import PdfReader
        text = ""
        for page in PdfReader(io.BytesIO(data)).pages:
            text = _join_pages(text, _pdf_page_text(page))
        return Reading(text, 0)
    if ext == ".docx":
        return Reading(_docx_text(data), 0)
    raise UnsupportedFile(f"Unsupported file type '{ext}'. Allowed: {', '.join(sorted(SUPPORTED))}")


def extract_text(filename: str, data: bytes) -> str:
    return read_document(filename, data).text


def _csv_text(text: str) -> str:
    """A spreadsheet export is a table: one "a | b | c" line per row, the column names first."""
    first = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=first.count)
    try:
        rows = [[" ".join(c.split()) for c in row] for row in csv.reader(io.StringIO(text), delimiter=delimiter)]
    except csv.Error:
        return text
    return "\n".join(" | ".join(row) for row in rows if any(row))


def _docx_text(data: bytes) -> str:
    """Paragraphs and tables in the order they stand in the document."""
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    d = docx.Document(io.BytesIO(data))
    parts = []
    for element in d.element.body.iterchildren():
        kind = element.tag.rsplit("}", 1)[-1]
        if kind == "p":
            parts.append(Paragraph(element, d).text)
        elif kind == "tbl":
            rows = []
            for row in Table(element, d).rows:
                cells, previous = [], None
                for cell in row.cells:
                    if cell._tc is not previous:                  # a merged cell is listed once per column
                        cells.append(" ".join(cell.text.split()))
                    previous = cell._tc
                rows.append(" | ".join(cells))
            parts.append("\n".join(rows))
    return "\n\n".join(parts)


# ---------------------------------------------------------------------------------------------------------- PDF

# running page numbers: "Page 2/9", also when it has run into the text before it ("ConfidentialPage 1/1")
_PAGE_FOOTER = re.compile(r".*(?:\bpage|(?-i:Page))\s+\d+\s*(?:/|of)\s*\d+\s*$", re.I)
_SEGMENT = re.compile(r"\S+(?:\s{1,2}\S+)*")                      # text separated from its neighbours by 3+ spaces


def _join_pages(before: str, after: str) -> str:
    """A sentence, list or paragraph that runs over a page break is put back together."""
    if not before or not after:
        return before or after
    last, first = before.rsplit("\n", 1)[-1], after.split("\n", 1)[0]
    if " | " not in last + first and not last.endswith((".", "!", "?", ":")) and not first.startswith("- ") \
            and (first[:1].islower() or len(last) >= 150):
        return f"{before} {after}"
    if last.startswith("- ") and first.startswith("- "):
        return f"{before}\n{after}"
    return f"{before}\n\n{after}"


def _squash(s: str) -> str:
    return "".join(s.split())


def _pdf_page_text(page) -> str:
    """Layout-aware text of one page: paragraph breaks and table rows survive, wrapped lines are re-joined, columns are
    read one after the other, running page-number footers are dropped. Falls back to plain extraction if layout mode
    fails."""
    try:
        raw = page.extract_text(extraction_mode="layout") or ""
    except Exception:
        raw = page.extract_text() or ""
    lines = [l.rstrip() for l in raw.split("\n")]
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and _PAGE_FOOTER.match(lines[-1].strip()):
        lines.pop()
    lines = _unfold_columns(lines, page)

    blocks, cur = [], []
    for line in lines + [""]:
        found = list(_SEGMENT.finditer(line))
        if found:       # one entry per line: where it starts, its cells, where each cell starts
            cur.append({"indent": found[0].start(), "cells": [m.group() for m in found],
                        "starts": [m.start() for m in found]})
        elif cur:
            blocks.append(cur)
            cur = []

    printed: Optional[set] = None
    out = []
    for block in blocks:
        if sum(len(x["cells"]) > 1 for x in block) > 1:
            printed = _printed(page) if printed is None else printed
            _separate_fused_cells(block, printed)
        rows = _join_wrapped(block)
        structured = any(" | " in r or r.startswith("- ") for r in rows)
        out.append("\n".join(rows) if structured else " ".join(rows))
    return "\n\n".join(out)


def _printed(page) -> set:
    """The separately placed pieces of text on a page (a table cell, or one line of a cell)."""
    pieces: set = set()

    def visit(text, cm, tm, font, size):
        if text.strip():
            pieces.add(text.strip())

    try:
        page.extract_text(visitor_text=visit)
    except Exception:                                             # only a refinement: do without it
        return set()
    return pieces


def _separate_fused_cells(block: list, printed: set) -> None:
    """A cell that nearly fills its column can run into the next one in layout mode ("212 KB212 KB"). The page places
    the two separately, so where a row shows too few cells and one of them is exactly two printed pieces, part them."""
    columns = max(len(x["cells"]) for x in block)
    for line in block:
        cells, k = list(line["cells"]), 0
        while len(cells) < columns and k < len(cells):
            whole = cells[k]
            if whole not in printed:
                parts = next(([a, whole[len(a):].strip()] for a in sorted(printed, key=len, reverse=True)
                              if len(a) < len(whole) and whole.startswith(a) and whole[len(a):].strip() in printed), None)
                if parts:
                    cells[k:k + 1] = parts
            k += 1
        line["cells"] = cells


def _join_wrapped(block: list) -> List[str]:
    """The lines of one block as text, with a table cell or list item that wrapped onto further lines made whole."""
    done: list = []
    i = 0
    while i < len(block):
        line = block[i]
        above = done[-1] if done else None
        if above and len(line["cells"]) == 1:
            text = line["cells"][0]
            if len(above["cells"]) > 1:
                column = next((k for k, s in enumerate(above["starts"][:len(above["cells"])])
                               if abs(s - line["indent"]) <= 2), None)
                follows = next((x for x in block[i + 1:]
                                if len(x["cells"]) > 1 or abs(x["indent"] - line["indent"]) > 2), None)
                if column is not None and len(text) <= 60 and not text.endswith(".") \
                        and not re.match(r"\d+\.\s", text) and (follows is None or len(follows["cells"]) > 1):
                    above["cells"][column] += f" {text}"
                    i += 1
                    continue
            elif above["cells"][0].startswith("- ") and not text.startswith("- ") and line["indent"] >= above["indent"] \
                    and (text[:1].islower() or not above["cells"][0].endswith((".", "!", "?"))):
                above["cells"][0] += f" {text}"
                i += 1
                continue
        done.append(dict(line, cells=list(line["cells"])))
        i += 1
    return [" | ".join(x["cells"]) for x in done]


def _unfold_columns(lines: List[str], page) -> List[str]:
    """A page set in two columns comes out of layout mode with both on one line, which would splice unrelated
    sentences together. Where two columns of running text stand side by side, give the left one, then the right one.
    A table looks similar but is written to the page row by row, whereas columns are written one after the other; that
    difference, read from the plain extraction, tells them apart."""
    parts = [[(m.start(), m.group()) for m in _SEGMENT.finditer(l)] for l in lines]
    edges = [p[1][0] for p in parts if len(p) == 2 and p[1][0] >= 25]
    if len(edges) < 2:
        return lines
    edge = max(set(edges), key=lambda e: sum(abs(x - e) <= 2 for x in edges))

    def sides(p):
        if not p:
            return "", ""
        if len(p) == 2 and abs(p[1][0] - edge) <= 2:
            return p[0][1], p[1][1]
        if len(p) == 1 and abs(p[0][0] - edge) <= 2:
            return "", p[0][1]
        if len(p) == 1 and p[0][0] + len(p[0][1]) < edge:
            return p[0][1], ""
        return None                                               # runs across the page

    written: Optional[str] = None

    def columns(run) -> Optional[List[str]]:
        """The run read column by column, or None when it is not two columns of text."""
        nonlocal written
        left, right = [a for _, (a, _b) in run if a], [b for _, (_a, b) in run if b]
        if sum(bool(a and b) for _, (a, b) in run) < 2 or median(map(len, left)) < 25 or median(map(len, right)) < 25:
            return None
        written = _squash(page.extract_text() or "") if written is None else written
        for side in (left, right):
            if sum(_squash(a + b) in written for a, b in zip(side, side[1:])) < 0.7 * (len(side) - 1):
                return None
        out = []
        for k in (0, 1):
            out += [s[k] for _, s in run if s[k] or not any(s)] + [""]
        return out

    out: List[str] = []
    run: list = []
    for line, p in list(zip(lines, parts)) + [(None, None)]:
        s = None if p is None else sides(p)
        if s is not None:
            run.append((line, s))
            continue
        if run:
            out += columns(run) or [l for l, _ in run]
            run = []
        if line is not None:
            out.append(line)
    return out
