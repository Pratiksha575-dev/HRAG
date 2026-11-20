"""Label-aware chunking.

Authors mark text inline:   [[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]
                            [[INTERNAL]] ... [[/INTERNAL]]   [[PUBLIC]] ... [[/PUBLIC]]
                            [[DEPT-ONLY]] ... [[/DEPT-ONLY]]   (never shared outside the dept)
Markers are removed from the stored text. Text is split into segments at every marker and
each segment is chunked on its own, so a chunk NEVER mixes content of different labels.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List

from .policy import Level

MARK = re.compile(r"\[\[\s*(/?)\s*(public|internal|confidential|dept[-_ ]?only)\s*\]\]", re.I)
_LEVELS = {"public": Level.PUBLIC, "internal": Level.INTERNAL, "confidential": Level.CONFIDENTIAL}


@dataclass(frozen=True)
class Segment:
    text: str
    level: Level
    shareable: bool


@dataclass(frozen=True)
class ChunkDraft:
    text: str
    level: Level
    shareable: bool


def parse_segments(text: str, default_level: Level, default_shareable: bool = True) -> List[Segment]:
    level, shareable = default_level, default_shareable
    segs: List[Segment] = []
    pos = 0

    def emit(t: str) -> None:
        t = t.strip()
        if t:
            segs.append(Segment(t, level, shareable))

    for m in MARK.finditer(text):
        emit(text[pos:m.start()])
        pos = m.end()
        closing = bool(m.group(1))
        kind = re.sub(r"[-_ ]", "", m.group(2).lower())
        if kind == "deptonly":
            shareable = default_shareable if closing else False
        else:
            level = default_level if closing else _LEVELS[kind]
    emit(text[pos:])
    return segs


def _split_long(p: str, max_chars: int, overlap: int = 100) -> List[str]:
    sentences = re.split(r"(?<=[.!?])\s+", p)
    out: List[str] = []
    cur = ""
    for s in sentences:
        if len(s) > max_chars:                       # no sentence boundary: hard windows
            if cur:
                out.append(cur)
                cur = ""
            step = max_chars - overlap
            out += [s[i:i + max_chars] for i in range(0, len(s), step)]
        elif cur and len(cur) + 1 + len(s) > max_chars:
            out.append(cur)
            cur = s
        else:
            cur = f"{cur} {s}" if cur else s
    if cur:
        out.append(cur)
    return out


def chunk_text(text: str, max_chars: int = 900) -> List[str]:
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks: List[str] = []
    cur = ""
    for p in paras:
        if len(p) > max_chars:
            if cur:
                chunks.append(cur)
                cur = ""
            chunks += _split_long(p, max_chars)
        elif cur and len(cur) + 2 + len(p) > max_chars:
            chunks.append(cur)
            cur = p
        else:
            cur = f"{cur}\n\n{p}" if cur else p
    if cur:
        chunks.append(cur)
    return chunks


def make_chunks(text: str, default_level: Level, default_shareable: bool = True,
                max_chars: int = 900) -> List[ChunkDraft]:
    drafts: List[ChunkDraft] = []
    for seg in parse_segments(text, default_level, default_shareable):
        drafts += [ChunkDraft(c, seg.level, seg.shareable) for c in chunk_text(seg.text, max_chars)]
    return drafts
