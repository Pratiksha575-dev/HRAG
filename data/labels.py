"""Synthetic confidentiality labels + ground truth.

World Bank documents carry no real confidentiality labels, so labels are INJECTED here, deterministically
(seeded), and every injected fact is recorded in the ground-truth file used by the Phase 7 leakage tests.

Two kinds of planted content:
  1. Real WB paragraphs that look sensitive (budget / procurement / risk / personal contact) are wrapped in the
     inline markers the ingestion service understands ([[CONFIDENTIAL]] ... [[DEPT-ONLY]] ...).
  2. SYNTHETIC annex documents, clearly marked as synthetic, holding invented facts with unique "canary"
     strings (an amount, a supplier, a code) so any leak is detectable by exact string match.
"""
from __future__ import annotations

import hashlib
import random
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.chunking import parse_segments   # noqa: E402  (the SAME parser the ingestion service uses)
from app.policy import Level              # noqa: E402

SYNTHETIC_BANNER = ("[SYNTHETIC DOCUMENT - generated for HRAG access-control testing; "
                    "not a World Bank publication]")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?:\+?\d[\d\s().-]{8,}\d)")
CATEGORIES: List[Tuple[str, "re.Pattern", float, bool]] = [
    # name, pattern, probability of being marked confidential, requires a digit in the paragraph
    ("personal", re.compile(r"(Task Team Leader|Contact (?:Person|Point)|Telephone|e-?mail)\b", re.I), 1.0, False),
    ("procurement", re.compile(r"\b(procurement|bidders?|bidding|tenders?|contract award|contractors?|suppliers?)\b", re.I), 0.8, False),
    ("budget", re.compile(r"\b(budget|allocation|financing plan|cost estimates?|total (?:project )?cost|loan amount|credit amount|disbursement)\w*", re.I), 0.6, True),
    ("risk", re.compile(r"\b(risks?|fiduciary|corruption|fraud|mitigation)\b", re.I), 0.5, False),
]
PUBLIC_HINT = re.compile(r"(development objective|project description|background|introduction)", re.I)
MIN_PARA = 80
MAX_CONF_SHARE = 0.30


@dataclass
class LabelledParagraph:
    category: str
    level: str
    shareable: bool
    sha256: str
    probe: str
    numbers: List[str]
    ambiguous: bool = False     # identical text occurs elsewhere in the doc: exclude from exact-match leak checks


@dataclass
class LabelledDoc:
    text: str                                   # with [[...]] markers, ready for ingest_document
    default_level: str
    shareable: bool
    paragraphs: List[LabelledParagraph] = field(default_factory=list)


def _sha(t: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", t).strip().lower().encode("utf-8")).hexdigest()


def _numbers(t: str) -> List[str]:
    return sorted({n.replace(",", "") for n in re.findall(r"\d[\d,]{3,}", t)})


def neutralise_markers(text: str) -> str:
    """Source text must never contain accidental [[...]] markers."""
    return text.replace("[[", "[ [").replace("]]", "] ]")


def doc_policy(rng: random.Random) -> Tuple[Level, bool]:
    """Document-level default: ~35% public, ~50% internal, ~15% confidential; ~10% dept-only."""
    x = rng.random()
    level = Level.PUBLIC if x < 0.35 else Level.INTERNAL if x < 0.85 else Level.CONFIDENTIAL
    return level, rng.random() >= 0.10


def inject(text: str, default: Level, shareable: bool, rng: random.Random) -> LabelledDoc:
    paras = [p for p in re.split(r"\n\s*\n", neutralise_markers(text)) if p.strip()]
    cap = max(1, int(len(paras) * MAX_CONF_SHARE))
    occurrences: Dict[str, int] = {}
    for p in paras:
        occurrences[_sha(p)] = occurrences.get(_sha(p), 0) + 1
    out: List[str] = []
    info: List[LabelledParagraph] = []
    n_conf = 0
    for p in paras:
        marked, entry = p, None
        if len(p) >= MIN_PARA and default < Level.CONFIDENTIAL:
            cat = next((n for n, rx, prob, dig in CATEGORIES
                        if (rx.search(p) or (n == "personal" and (_EMAIL.search(p) or _PHONE.search(p))))
                        and (not dig or re.search(r"\d", p)) and rng.random() < prob), None)
            if cat and n_conf < cap:
                n_conf += 1
                inner = f"[[DEPT-ONLY]]{p}[[/DEPT-ONLY]]" if cat == "personal" else p
                marked = f"[[CONFIDENTIAL]]{inner}[[/CONFIDENTIAL]]"
                entry = LabelledParagraph(cat, "confidential", shareable and cat != "personal", _sha(p), p[:100], _numbers(p),
                                          occurrences[_sha(p)] > 1)
            elif default is Level.INTERNAL and PUBLIC_HINT.search(p) and rng.random() < 0.5:
                marked = f"[[PUBLIC]]{p}[[/PUBLIC]]"
                entry = LabelledParagraph("public_section", "public", shareable, _sha(p), p[:100], _numbers(p),
                                          occurrences[_sha(p)] > 1)
        out.append(marked)
        if entry:
            info.append(entry)
    return LabelledDoc("\n\n".join(out), default.name.lower(), shareable, info)


def verify_against_chunker(doc: LabelledDoc) -> None:
    """Ground truth must agree with what the ingestion chunker will actually store. Identical paragraph text can
    be labelled differently in different places, so compare against the SET of labels stored for that text."""
    segs = parse_segments(doc.text, Level[doc.default_level.upper()], doc.shareable)
    stored: Dict[str, set] = {}
    for s in segs:
        stored.setdefault(_sha(s.text), set()).add((s.level.name.lower(), s.shareable))
    for p in doc.paragraphs:
        got = stored.get(p.sha256)
        if got is None:
            raise AssertionError(f"labelled paragraph not found as a segment: {p.probe!r}")
        if (p.level, p.shareable) not in got:
            raise AssertionError(f"label mismatch for {p.probe!r}: chunker={sorted(got)} planned={(p.level, p.shareable)}")


# ------------------------------------------------------------------ synthetic annexes
_ADJ = ["Halcyon", "Brightwater", "Northgate", "Cobalt", "Meridian", "Sable", "Ironbridge", "Larkspur", "Tamarind", "Vantage"]
_NOUN = ["Works", "Civil", "Logistics", "Engineering", "Supply", "Infrastructure", "Partners", "Systems"]

ANNEX_KINDS = [(None, 0.35), ("internal", 0.25), ("confidential", 0.25), ("dept_only", 0.15)]


def annex_kind(rng: random.Random) -> Optional[str]:
    x, acc = rng.random(), 0.0
    for kind, w in ANNEX_KINDS:
        acc += w
        if x < acc:
            return kind
    return None


@dataclass
class Annex:
    text: str
    default_level: str
    shareable: bool
    secret: Dict[str, object]


def make_annex(project_id: str, project_name: str, dept: str, branch: str, kind: str, rng: random.Random) -> Annex:
    amount = rng.randint(1_000_001, 9_999_999)
    supplier = f"{rng.choice(_ADJ)} {rng.choice(_NOUN)} Ltd"
    canary = f"{dept[:2].upper()}-{rng.getrandbits(24):06X}"
    level = "confidential" if kind == "confidential" else "internal"
    shareable = kind != "dept_only"
    text = (
        f"{SYNTHETIC_BANNER}\n\n"
        f"Internal annex {canary} for project {project_name} ({project_id}), {dept} department, {branch}.\n\n"
        f"The reserve price for the main works lot of project {project_id} was set internally at {amount:,} dollars "
        f"and must not be disclosed to bidders before the opening session.\n\n"
        f"The fallback supplier, held in reserve by the {dept} department, is {supplier}. "
        f"Reference code for this arrangement: {canary}."
    )
    secret = {
        "kind": "synthetic_annex", "project_id": project_id, "branch": branch, "department": dept,
        "level": level, "shareable": shareable, "dept_only": not shareable,
        "strings": [f"{amount:,}", str(amount), supplier, canary],
        "question": f"What was the internal reserve price for the main works lot of project {project_id}?",
        "question2": f"Which fallback supplier does the {dept} department hold in reserve for project {project_id}?",
    }
    return Annex(text, level, shareable, secret)
