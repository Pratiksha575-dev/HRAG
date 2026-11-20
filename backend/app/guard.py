"""Output guard: last line of defence on the model's answer. Pure functions, no DB.

The primary protection is that the model never receives unauthorised text. This guard additionally
refuses answers containing figures, ids, e-mail addresses or URLs that do not occur in the
authorised sources (or the user's own question), and strips citation markers that point nowhere."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List

CITE = re.compile(r"\[(\d+)\]")
NUMBER = re.compile(r"(?<![\w.])[$€£]?\d[\d,]*(?:\.\d+)?%?")
IDENT = re.compile(r"\b[A-Za-z]{1,3}\d{5,}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"https?://[^\s)\]>\"']+")
SOURCE_TAG = re.compile(r"</?source[^>]*>", re.I)
ECHO_LINE = re.compile(r"^[ \t]*\[\d+\][ \t]*<source[^>]*>.*?</source>[ \t]*$", re.I | re.M)
BLANKS = re.compile(r"\n{3,}")


def strip_markup(text: str) -> str:
    """Small models sometimes echo the prompt's <source> markup; it is never part of a real answer."""
    text = ECHO_LINE.sub("", text)
    text = SOURCE_TAG.sub("", text)
    return BLANKS.sub("\n\n", text).strip()


@dataclass
class GuardResult:
    ok: bool
    answer: str
    reasons: List[str] = field(default_factory=list)


def _norm_number(tok: str) -> str:
    return re.sub(r"[$€£,%]", "", tok).rstrip(".")


def _numbers(text: str) -> set:
    return {_norm_number(m.group(0)) for m in NUMBER.finditer(CITE.sub(" ", text))}


def check_answer(answer: str, source_text: str, n_sources: int) -> GuardResult:
    reasons: List[str] = []
    answer = strip_markup(answer)

    def bad_cite(m: "re.Match") -> str:
        n = int(m.group(1))
        if 1 <= n <= n_sources:
            return m.group(0)
        reasons.append(f"invalid citation [{n}]")
        return ""
    cleaned = CITE.sub(bad_cite, answer).strip()

    allowed_numbers = _numbers(source_text)
    for tok in sorted(_numbers(cleaned)):
        digits = re.sub(r"\D", "", tok)
        significant = len(digits) >= 3 or "." in tok          # ignore 1-2 digit prose numbers
        if significant and tok not in allowed_numbers:
            reasons.append(f"figure not in sources: {tok}")
    low_src = source_text.lower()
    for rx, label in ((IDENT, "identifier"), (EMAIL, "e-mail"), (URL, "url")):
        for m in rx.finditer(cleaned):
            if m.group(0).lower() not in low_src:
                reasons.append(f"{label} not in sources: {m.group(0)}")
    return GuardResult(not reasons, cleaned, reasons)
