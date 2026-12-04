"""Label-aware chunking.

Authors mark text inline:   [[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]
                            [[INTERNAL]] or [[DEPARTMENT]]     [[LAB]] or [[LABORATORY]]
                            [[CLUSTER]]                        [[PUBLIC]] or [[INSTITUTE]]
                            [[DEPARTMENT-RESTRICTED]] (or [[DEPT-ONLY]])   never shared outside the department
Markers are removed from the stored text. Text is split into segments at every marker and
each segment is chunked on its own, so a chunk NEVER mixes content of different labels.

A passage must read correctly on its own: it ends at the end of a paragraph, sentence, list item or table row (only a
single sentence longer than a whole passage is cut, between words); a heading goes with the text under it and is
repeated when its section runs into further passages; a split table repeats its column names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePath
from typing import List, Optional, Tuple

from .policy import Level

MARK = re.compile(r"\[\[\s*(/?)\s*(public|institute|cluster|laboratory|lab|internal|department[-_ ]?restricted|"
                  r"department|confidential|dept[-_ ]?only)\s*\]\]", re.I)
_LEVELS = {"public": Level.PUBLIC, "institute": Level.PUBLIC, "cluster": Level.CLUSTER, "lab": Level.LAB,
           "laboratory": Level.LAB, "internal": Level.INTERNAL, "department": Level.INTERNAL,
           "confidential": Level.CONFIDENTIAL}
_RESTRICTED = {"deptonly", "departmentrestricted"}


@dataclass(frozen=True)
class Segment:
    text: str
    level: Level
    shareable: bool
    closed: bool = False                # a blank line ended it, so a heading at its end is a paragraph of its own


@dataclass(frozen=True)
class ChunkDraft:
    text: str
    level: Level
    shareable: bool


def parse_segments(text: str, default_level: Level, default_shareable: bool = True) -> List[Segment]:
    """Split into label-homogeneous segments.

    Markers nest as a stack and are FAIL-SAFE: inside one or more open level markers the highest
    open level wins (a nested [[PUBLIC]] cannot downgrade an enclosing [[CONFIDENTIAL]]); with none
    open the document default applies, which a top-level marker may raise or lower. A closing marker
    pops the most recent open marker of its kind; a stray closing marker is ignored. Closing an
    inner marker restores the OUTER label. Unclosed
    markers run to the end of the text. Any open [[DEPT-ONLY]] makes the segment non-shareable.
    """
    levels: List[Level] = []
    deptonly = 0
    segs: List[Segment] = []
    pos = 0

    def emit(t: str) -> None:
        closed = re.search(r"\n[ \t]*\n\s*$", t) is not None
        t = t.strip()
        if t:
            segs.append(Segment(t, max(levels) if levels else default_level,
                                default_shareable and deptonly == 0, closed))

    for m in MARK.finditer(text):
        emit(text[pos:m.start()])
        pos = m.end()
        closing = bool(m.group(1))
        kind = re.sub(r"[-_ ]", "", m.group(2).lower())
        if kind in _RESTRICTED:
            deptonly = max(0, deptonly - 1) if closing else deptonly + 1
        elif not closing:
            levels.append(_LEVELS[kind])
        else:
            for i in range(len(levels) - 1, -1, -1):
                if levels[i] is _LEVELS[kind]:
                    del levels[i]
                    break
    emit(text[pos:])
    return segs


# a full stop that does not end a sentence: titles and short forms, an initial, or a line that is only a list number
_NO_STOP = re.compile(r"(?:\b(?:Dr|Prof|Mr|Mrs|Ms|Shri|Smt|St|Sr|Jr|No|Nos|vs|Fig|Figs|Eq|Rs|approx|e\.g|i\.e|cf|viz|incl)"
                      r"|\b[A-Z])\.$|^\W*\d{1,3}\.$")
_LIST_ITEM = re.compile(r"^(?:[-*•]|\(?\d{1,3}[.)])\s")
_LEADS_ON = re.compile(r"(?:,|-|\b(?:the|a|an|of|and|or|to|by|with|in|for|on|at|from))$")


def _sentences(line: str) -> List[str]:
    out: List[str] = []
    for part in re.split(r"(?<=[.!?])\s+", line):
        if out and _NO_STOP.search(out[-1]):
            out[-1] = f"{out[-1]} {part}"
        else:
            out.append(part)
    return out


def _is_row(line: str) -> bool:
    return " | " in line


def _runs_on(prev: str, line: str, prose: bool) -> bool:
    """True when `line` only continues the sentence on `prev` (text files wrap lines in the middle of sentences)."""
    if _is_row(prev) or _is_row(line) or _LIST_ITEM.match(line):
        return False
    if _NO_STOP.search(prev):
        return True
    if prev.endswith((".", "!", "?", ":")):
        return False
    if _LEADS_ON.search(prev) or (line[:1].islower() and (prose or len(prev) >= 60)):
        return True
    return prose and len(prev) >= 60


def _lines(block: str) -> List[str]:
    """The lines of a block with wrapped sentences put back together; records, list items and rows stay on their own."""
    prose = re.search(r"[.!?](?:\s|$)", block) is not None
    out: List[str] = []
    for line in (x.strip() for x in block.split("\n")):
        if not line:
            continue
        if out and _runs_on(out[-1], line, prose):
            out[-1] = f"{out[-1]} {line}"
        else:
            out.append(line)
    return out


def _word_windows(s: str, size: int, overlap: int = 100) -> List[str]:
    """For one sentence (or row) longer than a whole passage: cut between words, each piece repeating the last few."""
    overlap = min(overlap, size // 3)
    out: List[str] = []
    cur = ""
    for word in s.split(" "):
        while len(word) > size:                                  # not even a word boundary to use
            if cur:
                out.append(cur)
                cur = ""
            out.append(word[:size])
            word = word[size - overlap:]
        if cur and len(cur) + 1 + len(word) > size:
            out.append(cur)
            tail = cur[-overlap:].partition(" ")[2]
            cur = tail if len(tail) + 1 + len(word) <= size else ""
        cur = f"{cur} {word}" if cur else word
    if cur:
        out.append(cur)
    return out


def _split_table(lines: List[str], size: int) -> List[str]:
    """A long table cut between rows, every piece under the column names (a first row holding no figures)."""
    first = next((x for x in lines if _is_row(x)), "")
    head = "" if any(c.isdigit() for c in first) else first
    out: List[str] = []
    cur: List[str] = []
    for line in lines:
        if cur and len("\n".join([*cur, line])) > size:
            out.append("\n".join(cur))
            cur = [head] if head and line != head and len(head) + 1 + len(line) <= size else []
        if len(line) > size:
            out += _word_windows(line, size)
        else:
            cur.append(line)
    if cur:
        out.append("\n".join(cur))
    return out


def _split_long(p: str, max_chars: int) -> List[str]:
    raw = [x for x in p.split("\n") if x.strip()]
    if len(raw) > 1 and 5 * sum(map(_is_row, raw)) >= 3 * len(raw):
        return _split_table(raw, max_chars)
    atoms: List[Tuple[str, str]] = []                             # (what joins it to the text before, text)
    for line in _lines(p):
        for i, sentence in enumerate(_sentences(line)):
            pieces = _word_windows(sentence, max_chars) if len(sentence) > max_chars else [sentence]
            atoms += [("\n" if i == 0 and k == 0 else " ", x) for k, x in enumerate(pieces)]
    out: List[str] = []
    cur = ""
    for join, atom in atoms:
        if cur and len(cur) + 1 + len(atom) > max_chars:
            out.append(cur)
            cur = atom
        else:
            cur = f"{cur}{join}{atom}" if cur else atom
    if cur:
        out.append(cur)
    return out


def _is_heading(p: str) -> bool:
    return (len(p) <= 80 and "\n" not in p and " | " not in p and not p.startswith(("-", "•", "*"))
            and p[-1] not in ".!?,;" and not p[0].islower() and any(c.isalpha() for c in p))


def _without_heading(chunk: str) -> Tuple[str, str]:
    """(chunk, the heading lines it ends with). Cut off from its heading "Targets", a list of targets reads like a list
    of results, so a heading is never left behind at the end of a passage."""
    paras = chunk.split("\n\n")
    cut = len(paras)
    while cut and _is_heading(paras[cut - 1]):
        cut -= 1
    heading = "\n\n".join(paras[cut:])
    if len(heading) > 160:                       # many short lines in a row are a list, not headings
        return chunk, ""
    return "\n\n".join(paras[:cut]), heading


def _paragraphs(text: str) -> List[str]:
    """Blank-line separated paragraphs; table rows that arrive one per paragraph are put back into one table."""
    out: List[str] = []
    for p in (x.strip() for x in re.split(r"\n\s*\n", text)):
        if not p:
            continue
        if out:
            above, below = out[-1].split("\n"), p.split("\n")
            if all(map(_is_row, above + below)) and above[-1].count(" | ") == below[0].count(" | "):
                out[-1] = f"{out[-1]}\n{p}"
                continue
        out.append(p)
    return out


def _chunk(text: str, max_chars: int, section: str = "", closed: bool = True) -> Tuple[List[str], Optional[str]]:
    """(passages, the last heading met in this text). `section` is the heading already in force where the text starts."""
    paras = _paragraphs(text)
    chunks: List[str] = []
    cur = ""
    found: Optional[str] = None
    for i, p in enumerate(paras):
        heading = _is_heading(p)
        long = len(p) > max_chars
        if cur and not long and len(cur) + 2 + len(p) <= max_chars:
            cur = f"{cur}\n\n{p}"
        else:
            done, lead = _without_heading(cur) if cur else ("", "")
            if done:
                chunks.append(done)
            if not lead and not heading:
                lead = section                                    # this passage starts in the middle of a section
            if long:
                pieces = _split_long(p, max_chars - (len(section) + 2 if section else 0))
                chunks += [f"{h}\n\n{x}" if h else x for h, x in zip([lead] + [section] * len(pieces), pieces)]
                cur = ""
            else:
                cur = f"{lead}\n\n{p}" if lead else p
        if heading and (closed or i < len(paras) - 1):
            section = found = p
    if cur:
        chunks.append(cur)
    return chunks, found


def chunk_text(text: str, max_chars: int = 900) -> List[str]:
    return _chunk(text, max_chars)[0]


def make_chunks(text: str, default_level: Level, default_shareable: bool = True,
                max_chars: int = 900) -> List[ChunkDraft]:
    drafts: List[ChunkDraft] = []
    section: Optional[Tuple[str, Level, bool]] = None             # latest heading, with the label of where it stood
    for seg in parse_segments(text, default_level, default_shareable):
        # a heading may follow its section into a more restricted part, never into a more open one
        carried = ""
        if section and section[1] <= seg.level and (section[2] or not seg.shareable):
            carried = section[0]
        pieces, found = _chunk(seg.text, max_chars, carried, seg.closed)
        drafts += [ChunkDraft(c, seg.level, seg.shareable) for c in pieces]
        if found:
            section = (found, seg.level, seg.shareable)
    return drafts


def embedding_text(text: str, filename: str, project_name: Optional[str] = None) -> str:
    """What is turned into a vector: the passage under the names of its project and file, so that a passage from the
    middle of a report is still found by a question that names them. Both names are already shown to anyone who may read
    the passage. The stored passage itself is unchanged."""
    names = " - ".join(x for x in (project_name, PurePath(filename).stem.replace("_", " ")) if x)
    return f"{names}\n\n{text}"
