"""How an answer should read: how long it should be, how it should open, and which of the readable passages it
should lean on. Pure functions, no database: they only ever reorder passages the caller is already allowed to read."""
from __future__ import annotations

import re
from typing import List, Optional, Sequence

_DETAIL = re.compile(
    r"\b(?:in (?:more |greater |full |much )?(?:detail|details|depth)|detailed(?:ly)?|elaborate(?: on)?|more details?|"
    r"tell me more|explain (?:more|further|fully|properly)|at length|step by step|"
    r"(?:full|complete|thorough|comprehensive|longer) (?:explanation|picture|account|summary|overview|answer))\b", re.I)
_FILLER = frozenset(
    "please pls kindly can could would will you u explain describe tell give show me us it this that them these those the "
    "a an more in on about of answer same now again with i want need ok okay and also further bit little some "
    "explanation account summary overview picture project topic".split())
# "what is X?" and its like: the words that ask, so that what is left is X
_WHAT_IS = re.compile(r"\b(?:what(?:'s| is| are)|explain|describe|tell (?:me|us) about|overview|summar\w+|introduc\w+)\b",
                      re.I)
_ASKING = frozenset("what s is are was explain describe tell summarise summarize summary introduce introduction overview "
                    "of called named system programme program report document paper file briefly brief whole".split())
# a passage that opens with such a heading says what the paper is about; group 1: a summary of the whole of it
_OPENING_HEADING = re.compile(
    r"\s*(?:\d+(?:\.\d+)*\.?[ \t]+)?(?:((?:executive |project )?(?:summary|overview)|abstract)|"
    r"introduction|purpose|background|about|objectives?)\b[^\n]{0,40}\n", re.I)

# Said last, just before the model writes: the case small models get wrong most. The refusal is a signal that the
# server replaces with a polite reply (chat_service), so the person never reads this wording
CHECK_FIRST = (
    "First check that a source states the very thing the question asks for. If none does, reply only with \"No, I "
    "could not find that in the documents available to you.\" Do not describe related things instead. Otherwise: "
)
BRIEF = (
    "Your first sentence must be a complete sentence that answers the question itself, with the most important fact or "
    "figure in it. Never start with background, aims or a title. If the sources state more that answers the same "
    "question, add up to four short lines that each start with \"- \". Stay under 150 words. When the facts are used "
    "up, stop: no summary and no remarks of your own."
)
DETAILED = (
    "The user wants a detailed explanation. Your first sentence must be a complete sentence that answers the question "
    "itself, never a title. First give everything that answers the question, with exact figures, in short paragraphs "
    "and lines starting with \"- \". Only after that add other facts the sources state about the same subject, such "
    "as how it was done or what went wrong. Detail means more facts from the sources, never longer wording: when the "
    "facts are used up, stop, even if the reply is short. No summary and no remarks of your own."
)
# Risks are a list: told to explain them "in detail", the small model gave two of the four it lists when asked briefly.
# The brief wording lists them all, so for risks only its limits are lifted
EVERY_RISK = BRIEF.replace("add up to four short lines that each start with \"- \". Stay under 150 words.",
                           "add every one of them, each on its own line that starts with \"- \", with the particulars the "
                           "source gives for it.")

# What is being asked for: how to recognise it in the question, and in the passages that hold it
_ASPECTS = (
    ("risks", r"\b(?:risks?|issues?|problems?|challenges?|limitations?|concerns?)\b",
     r"\b(?:risks?|issues?|limitations?|challenges?|concerns?|weaker|delay\w*)\b"),
    ("money", r"\b(?:budget|costs?|funding|funded|fees?|price|spend\w*|expenditure)\b",
     r"\b(?:budget|costs?|funding|fees?|price|INR|crore|lakh)\b"),
    ("results", r"\b(?:results?|findings?|outcomes?|achiev\w+|accura\w+|performance|efficiency)\b",
     r"\b(?:results?|findings?|achiev\w+|measured|accuracy|precision|efficiency|outcomes?)\b"),
    ("about", r"\bwhat (?:is|are)\b.*\babout\b|\btell me about\b|\boverview\b|\bsummar\w+\b", None),
)
_OPENING = {"results": "{subject} reported", "risks": "The main risks noted for {lower} are", "about": "{subject} is"}
_ONLY = {
    "results": "The question asks for results: write about what was measured, achieved or found. Leave out the aim, "
               "the problem it addresses and how it works",
    "risks": "The question asks about risks and problems: list every one the sources report, nothing else, and do not "
             "remark on what is not mentioned",
    "money": "The question asks about money: your first sentence states the amount asked about",
}


# wider than the words the question uses: a source may speak of a risk without calling it one
_RISKY = re.compile(r"\b(?:risk\w*|issues?|problems?|challeng\w+|limitations?|concern\w*|weak\w*|delay\w*|uncertain\w*|"
                    r"shortage\w*|depend\w+|fail\w*|hazard\w*|danger\w*|threat\w*|caution\w*|single supplier|not yet|"
                    r"open points?|needed before|may not|might not|only if|unless)\b", re.I)


def mentions_risks(sources: Sequence[dict], readable: Sequence[dict]) -> bool:
    """Do the chosen passages, or any other readable passage of the same projects, speak of a risk?"""
    projects = {x.get("project_name") for x in sources if x.get("project_name")}
    others = [x for x in readable if x.get("project_name") in projects]
    return any(_RISKY.search(x["text"]) for x in [*sources, *others])


def aspect(question: str) -> Optional[str]:
    return next((name for name, asked, _ in _ASPECTS if re.search(asked, question, re.I)), None)


def subject(question: str, passages: Sequence[dict]) -> Optional[str]:
    """The one project an answer is about: the one the question names, else the only one among the passages. Taken
    from readable passages only."""
    names = list(dict.fromkeys(p["project_name"] for p in passages if p.get("project_name")))
    named = [n for n in names if names_project(question, n)]
    if len(named) == 1:
        return named[0]
    if not named and len(names) == 1 and all(p.get("project_name") for p in passages):
        return names[0]
    return None


def as_subject(name: str) -> str:
    """"the Grid Load Forecasting project", "the KIN-7 Kinase Inhibitor Programme"."""
    if not re.search(r"\b(?:project|programme|program|study|trial|pilot)$", name, re.I):
        name += " project"
    return "the " + name


def instructions(question: str, passages: Sequence[dict], detail: bool = False) -> str:
    """How to reply to this question. `question` is the one being answered (the earlier one, for "explain in detail")."""
    kind, name = aspect(question), subject(question, passages)
    listing = detail and kind == "risks"
    text = CHECK_FIRST + (EVERY_RISK if listing else DETAILED if detail else BRIEF)
    if kind in _ONLY:
        text += " " + _ONLY[kind] + (" until that is covered." if detail and not listing else ".")
    # "how accurate is it?" is answered best in its own words; the fixed opening is for questions about "the results".
    # Asked what a project is about "in detail", the small model finished the opening words and stopped: one sentence
    if name and kind in _OPENING and not (detail and kind == "about") and (
            kind != "results" or re.search(r"\b(?:results?|findings?|outcomes?|achiev\w+)\b", question, re.I)):
        lower = as_subject(name)
        opening = _OPENING[kind].format(subject="T" + lower[1:], lower=lower)
        text += (f" Begin your reply with the words \"{opening}\" and finish that sentence with the answer. If the "
                 "sources do not contain it, reply only with the sentence from rule 3.")
    return text


def spell_out_tables(text: str) -> str:
    """Table rows reach us as "a | b | c" lines. A small model confuses the columns (a target for a measured value),
    so each row is given its column names: "Energy density: Target 140; Measured 146". Only a table whose heading row
    is in the same passage and holds no figures is rewritten; anything else is passed on as it is."""
    out, heading = [], None
    for line in text.split("\n"):
        cells = [c.strip() for c in line.split(" | ")]
        if len(cells) < 2:
            heading = None
            out.append(line)
        elif heading is None:
            heading = cells if not any(ch.isdigit() for ch in line) else []
            out.append(line)
        elif len(cells) == len(heading):
            if out and out[-1].split(" | ")[0].strip() == heading[0] and " | " in out[-1]:
                out.pop()                                   # the heading row has done its work
            out.append(f"{cells[0]}: " + "; ".join(f"{h} {v}" for h, v in zip(heading[1:], cells[1:])) + ".")
        else:
            out.append(line)
    return "\n".join(out)


def wants_detail(question: str) -> bool:
    return _DETAIL.search(question) is not None


# the other words of "What risks are noted?" or "and how much was the budget?", which name no subject
_FOLLOWING = _FILLER | _ASKING | frozenset(
    "and any be been did do does faced for found had has have how identified key listed main mentioned much noted "
    "recorded reported so stated there total were which with its their".split())


_PRONOUN = re.compile(r"(it|its|they|them|their|theirs|that|this|those|these|he|she|his|her|there|same|former|latter)", re.I)
_CONTINUES = re.compile(r"^\s*(and|also|but|so|then|what about|how about|why|how come|what else)", re.I)
_PLAIN = frozenset("""a an the of in on at to for from by with and or is are was were be been do does did what which who whom how when
where why can could would should will shall may might me my you your we our i about any some tell give show list say said
please kindly there have has had not no yes""".split())


def is_follow_up(question: str) -> bool:
    """Does this question lean on the one before it? A short one ("and the risks?"), one that starts "and ..." or "what
    about ...", or one that points back ("it", "that", "those"). A full question that names its own subject is searched on
    its own: gluing the previous question onto it pulled the search to the old subject ("which coating had the highest
    adhesion" + "what is the total budget" lost the budget sheet)."""
    q = question.strip()
    if _PRONOUN.search(q) or _CONTINUES.search(q):
        return True
    return len([w for w in re.findall(r"[a-z0-9]+", q.lower()) if w not in _PLAIN]) < 3


def leans_on_previous(question: str) -> bool:
    """True for a question about the results, risks or money of something it does not name: it is about whatever the
    conversation was on."""
    asked = [found for name, found, _ in _ASPECTS if name != "about" and re.search(found, question, re.I)]
    if not asked:
        return False
    rest = _DETAIL.sub(" ", question.lower())
    for found in asked:
        rest = re.sub(found, " ", rest, flags=re.I)
    return all(w in _FOLLOWING for w in re.findall(r"[a-z]+", rest))


def about_project(question: str, name: str) -> str:
    """"What risks are noted?" -> "What risks are noted in the MotorSense Vibration Sensor project?\""""
    return f"{_DETAIL.sub('', question).strip(' ?.!,')} in {as_subject(name)}?"


def only_asks_for_detail(question: str) -> bool:
    """"Explain that in detail" names no subject of its own: it is about the previous question."""
    if not wants_detail(question):
        return False
    rest = re.findall(r"[a-z]+", _DETAIL.sub(" ", question).lower())
    return all(w in _FILLER for w in rest)


def in_detail(question: str) -> str:
    """The earlier question, asked again for a detailed answer."""
    question = question.strip()
    return question + ("" if question.endswith((".", "?", "!")) else ".") + " Explain in detail."


def _asked_name(question: str) -> List[str]:
    """For "what is X?", "explain X", "tell me about X": the words of X. Otherwise nothing."""
    if aspect(question) not in (None, "about") or not _WHAT_IS.search(question):
        return []
    return [w for w in re.findall(r"[a-z0-9]+", _DETAIL.sub(" ", question).lower()) if w not in _FILLER | _ASKING]


def asks_what_it_is(question: str) -> bool:
    """True for a question that may ask what something is as a whole (X is short: a name, not a sentence)."""
    return 0 < len(_asked_name(question)) <= 6


def _introduces(passage: dict) -> int:
    """0 for a passage under a summary or overview heading, 1 for an introduction, 2 for any other."""
    found = _OPENING_HEADING.match(passage["text"])
    return 2 if not found else 0 if found.group(1) else 1


def _is_named(words: List[str], passage: dict) -> bool:
    own = set(_flat((passage.get("project_name") or "") + " " + passage["filename"].rsplit(".", 1)[0]).split())
    return set(words) <= own


def _flat(text: str) -> str:
    return " " + " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split()) + " "


def _distinctive(name: str) -> List[str]:
    """The parts of a project name that identify it by themselves: AgriSwarm, TandemX, KIN-7, PEPTIDA, Agri-PV."""
    found = []
    for token in name.split():
        for part in {token, *token.split("-")}:
            if len(part) >= 4 and (any(c.isupper() for c in part[1:]) or any(c.isdigit() for c in part)):
                found.append(part)
    return found


def names_project(question: str, name: str) -> bool:
    q = _flat(question)
    plain = re.sub(r"\([^)]*\)", " ", name).strip()           # "Anti-fouling coating trial (test)" is asked for without the "(test)"
    if _flat(name) in q or (plain and _flat(plain) in q) or any(_flat(p) in q for p in _distinctive(name)):
        return True
    words = _flat(name).split()
    return any(len(a) > 2 and len(b) > 2 and f" {a} {b} " in q for a, b in zip(words, words[1:]))


def projects_asked(question: str, passages: Sequence[dict], chosen: Sequence[dict]) -> set:
    """The project names an answer is about: those the question names, else the single one behind the chosen passages."""
    named = {p["project_name"] for p in passages if p.get("project_name") and names_project(question, p["project_name"])}
    if named:
        return named
    one = subject(question, chosen)
    return {one} if one else set()


def focus(question: str, passages: Sequence[dict], limit: int) -> List[dict]:
    """The passages to put in front of the model, best first. If the question names a project, only that project's
    passages (and papers outside any project that mention it) are used. Another project's paper that merely refers to
    it stays out: a small model credits that project's aims and figures to the one asked about. If the question asks
    for results, risks or money, passages that speak of those come first, because a small model follows the first source.
    If it asks what a project or paper is, that paper's summary and introduction come first.
    Each passage: {"text", "filename", "project_name" or None, ...}."""
    chosen = list(passages)
    named = {p["project_name"] for p in passages if p.get("project_name") and names_project(question, p["project_name"])}
    if named:
        chosen = [p for p in passages
                  if p.get("project_name") in named
                  or (not p.get("project_name") and any(names_project(p["text"] + " " + p["filename"], n) for n in named))]
    holds = next((found for name, _, found in _ASPECTS if name == aspect(question)), None)
    if holds:
        chosen.sort(key=lambda p: not re.search(holds, p["text"], re.I))        # stable: otherwise best match first
    words = _asked_name(question)
    if words and asks_what_it_is(question):
        chosen.sort(key=lambda p: _introduces(p) if _is_named(words, p) else 2)
    return chosen[:limit]
