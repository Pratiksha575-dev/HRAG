"""Light, deterministic cleaning of noisy OCR-ish World Bank text, plus an English-only filter."""
from __future__ import annotations

import re

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ESC = re.compile(r"\\([.\-_()*#+!&:;,])")          # OCR/markdown escapes like "I\. Basic Information"
_STOP = {"the", "of", "and", "to", "in", "a", "is", "for", "that", "on", "with", "as", "by", "this", "be",
         "are", "will", "project", "from", "an"}


def fix_mojibake(s: str) -> str:
    """UTF-8 text that was decoded as cp1252/latin-1 (the 'ï»¿' BOM, 'Ã©' ...). Best effort."""
    s = s.replace("ï»¿", "").replace("\ufeff", "")
    if any(m in s for m in ("Ã", "Â", "â€")):          # typical UTF-8-read-as-cp1252 lead bytes
        try:
            return s.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return s


def clean_text(s: str) -> str:
    s = fix_mojibake(s).replace("\r\n", "\n").replace("\r", "\n")
    s = _CTRL.sub(" ", s)
    s = _ESC.sub(r"\1", s)
    s = re.sub(r"[ \t\u00a0]+", " ", s)
    s = re.sub(r" ?\n ?", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def english_score(s: str, sample: int = 20000) -> float:
    """Share of common English function words among the tokens of a text sample (0..1)."""
    toks = re.findall(r"[A-Za-z]+", s[:sample].lower())
    letters = sum(c.isalpha() and c.isascii() for c in s[:sample])
    if len(toks) < 30 or letters < 0.5 * min(len(s), sample):
        return 0.0
    return sum(t in _STOP for t in toks) / len(toks)


def is_english(s: str, threshold: float = 0.20) -> bool:
    return english_score(s) >= threshold
