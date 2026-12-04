"""General-knowledge answers: only when NOTHING in the organisation's documents matches (readable or restricted) and
the question is plainly a general one. The model gets no documents and nothing about the organisation, and the reply is
shown as general knowledge, not as something from the institute's records. HRAG_GENERAL_KNOWLEDGE=false turns it off."""
from __future__ import annotations

import re
from typing import List, Mapping

from .guard import CITE, is_non_answer, strip_markup

DECLINE = "NOT_GENERAL"
PROMPT = (
    "You answer general knowledge questions briefly and plainly, in at most five sentences.\n"
    "You know nothing about the user's organisation. If the question is about a particular organisation, its people, "
    f"projects, money, results or documents, or you are not reasonably sure, reply with exactly {DECLINE}.\n"
    "Never invent names, figures or references. Do not add citations."
)

_OPENING = re.compile(
    r"^(?:please |can you |could you )?(?:what(?:'s| is| are| does)\b|define\b|explain\b|how (?:does|do|is|are|can)\b|"
    r"why (?:is|are|does|do|can)\b|(?:what is the )?difference between\b|meaning of\b|who (?:invented|discovered)\b)")
# anything that smells of the organisation's own affairs is never answered from general knowledge
_OWN_AFFAIRS = re.compile(
    r"\b(?:our|ours|we|us|my|mine|your|this|these|here|projects?|budgets?|costs?|salar\w+|grants?|institute|organi[sz]ation|"
    r"departments?|divisions?|laborator\w+|lab|clusters?|centres?|centers?|director|head|staff|reports?|documents?|"
    r"policy|policies|confidential|vendors?|suppliers?|tenders?|patents?|contracts?|funding|investigator|team|progress|"
    r"status|milestones?|deadlines?|results?|trials?|prices?|fees?)\b")


def is_general(question: str, labels: Mapping[str, str]) -> bool:
    q = " ".join(question.lower().replace("’", "'").split())
    if len(q) > 200 or re.search(r"\d{3,}", q) or not _OPENING.match(q) or _OWN_AFFAIRS.search(q):
        return False
    names = [labels.get("org_short_name", ""), labels.get("org_name", "")]
    return not any(n and re.search(rf"\b{re.escape(n.lower())}\b", q) for n in names)


def refers_back(question: str) -> bool:
    """"How does it work?" leans on the previous question; "What is a perovskite?" stands alone."""
    return re.search(r"\b(?:it|its|they|them|their|he|she|his|her)\b", question.lower()) is not None


def messages(question: str) -> List[dict]:
    return [{"role": "system", "content": PROMPT}, {"role": "user", "content": question}]


def clean(draft: str) -> str:
    """The reply to show, or "" if the model declined."""
    if not draft or DECLINE in draft.upper() or is_non_answer(draft):
        return ""
    return CITE.sub("", strip_markup(draft)).strip()
