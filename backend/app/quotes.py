"""When the model says it could not find something that the passages do mention, show the lines themselves.

Small models refuse questions whose answer is on the page. Pushing them to try again invites invention, so nothing is
written here: the matching lines are copied word for word from passages the person may read. It happens only when EVERY
key word of the question appears in those passages; one that appears nowhere ("warranty", "colour") means the
documents do not speak of it, and the plain "could not find" stays."""
from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

from .answering import names_project

MAX_LINES = 4

_STOP = frozenset(
    "a an and any are as at about be been being but by can could did do does done for from had has have how i in into is "
    "it its may me much many my of on or our please shall should show so tell than that the their them then there these "
    "they this those to us was we were what when where which who whom whose why will with would you your say says said "
    "mention mentioned note noted give given list detail details project projects study trial report reports document "
    "documents file files information kind type used use main".split())
_SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _stem(word: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if len(word) > len(end) + 2 and word.endswith(end):
            return word[:-len(end)]
    return word


def _words(text: str) -> set:
    return {_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower())}


def _lines(text: str) -> List[str]:
    out = []
    for line in text.split("\n"):
        if " | " in line:                                   # table rows are read by tables.py, not quoted
            continue
        for part in _SENTENCE.split(line.strip().lstrip("-•*").strip()):
            if 3 <= len(part.split()) <= 60:
                out.append(part.strip())
    return out


def key_words(question: str, sources: Sequence[dict]) -> set:
    """What the question is about, without everyday words and without the names of the projects and files meant."""
    asked = question.lower()
    names = set()
    for s in sources:
        project = s.get("project_name")
        if project and names_project(question, project):
            names |= _words(re.sub(r"\([^)]*\)", " ", project))
        stem = s["filename"].rsplit(".", 1)[0].lower()
        asked = asked.replace(stem, " ")
    found = {_stem(w) for w in re.findall(r"[a-z0-9]+", asked) if w not in _STOP and len(w) > 2}
    return found - names


def find(question: str, sources: Sequence[dict]) -> Optional[Tuple[str, List[dict]]]:
    """(answer made of quoted lines with citations, the sources they come from), or None."""
    keys = key_words(question, sources)
    if not keys:
        return None
    candidates, seen, present = [], set(), set()
    for order, source in enumerate(sources):
        for place, line in enumerate(_lines(source["text"])):
            hits = _words(line) & keys
            present |= hits
            same = " ".join(sorted(_words(line)))
            if hits and same not in seen:
                seen.add(same)
                candidates.append((-len(hits), order, place, line))
    if present != keys:
        return None
    # the lines with the most of the key words, then only what adds a key word or something not already quoted
    best, covered, quoted = [], set(), []
    top = -min(c[0] for c in candidates)
    for rank, order, place, line in sorted(candidates):
        words = _words(line)
        if (-rank == top or (words & keys) - covered) and not any(words <= other for other in quoted):
            best.append((rank, order, place, line))
            covered |= words & keys
            quoted.append(words)
        if len(best) == MAX_LINES:
            break
    used: List[dict] = []
    out = ["Here is what your documents say about this, quoted as written:"]
    for _, order, _, line in best:
        if sources[order] not in used:
            used.append(sources[order])
        out.append(f"- {line} [{used.index(sources[order]) + 1}]")
    return "\n".join(out), used
