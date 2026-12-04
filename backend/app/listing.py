""""List the documents shared with me": a question about WHICH files have come the person's way, answered by the
server itself. The chat model only reads what is inside documents, so it cannot answer this.

Pure functions. The caller supplies the rows of viewer.shared_documents(), which holds only documents the person can
open right now, so nothing here can name a file they may not read. Names typed in the question are matched against
those rows only.

Recognition is deliberately narrow: "what does the shared pricing paper say about fees?" is a question about contents
and goes through the normal, access-checked pipeline."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Mapping, Optional, Sequence

from . import answering, smalltalk

SHOWN = 30                                     # a long list is cut off; the Documents screen has all of it

_NOUN = re.compile(r"\b(?:documents?|docs?|files?|papers?|reports?|pdfs?)\b")
_SHARE = re.compile(r"\b(?:shared?|shares|sharing|received|given|gave|granted|sent)\b")
_OPENER = re.compile(
    r"(?:(?:please|pls|kindly|ok|okay|so|and|now|can you|could you|would you|will you|i want to|i would like to) )*"
    r"(?:list|show|display|give|name|see|view|get|fetch|what|which|who|any|are|is|do|did|does|have|has|how many|tell|"
    r"can i|may i|documents?|docs?|files?|papers?|reports?|pdfs?|shared|all|my|the)\b")
# words that make it a question about what documents SAY
_CONTENT = re.compile(
    r"\b(?:say|says|said|mention\w*|contain\w*|state[sd]?|discuss\w*|describe\w*|explain\w*|summar\w+|why|how (?!many)|"
    r"when|where|according)\b")
_OUTGOING = re.compile(
    r"\b(?:(?:we|i) (?:have |had |ever )?(?:shared?|gave|given|granted|sent)|(?:shared?|sent|given|granted) by (?:us|me|my|our)|"
    r"(?:did|have|has|do) (?:we|i|my \w+|our \w+) (?:\w+ )?(?:shared?|give|given|gave|grant|granted|sent|send))\b")
_FILLER = frozenset(
    "a about access all already also an and another any anyone are as at available be been being by can could currently "
    "department departments dept did display do docs document documents does far fetch file files for from gave get give "
    "given granted has have having how i in is it kindly lab laboratory latest list many may me my name names new now of "
    "ok okay on one ones other others our paper papers pdf pdfs please pls project projects read received recently report "
    "reports s see sent share shared shares sharing show so some somebody someone tell team that the their them there "
    "these they those till to total under unit us view was we were what whats which who will with would you your cluster "
    "details wise related relating everything anything".split())
_KINDS = frozenset("department dept division section group unit centre center laboratory lab cluster".split())
_SOURCE = (re.compile(r"\b(?:by|from)\b(.*?)(?=\b(?:for|in|under|on|to|with|about|regarding)\b|$)"),
           re.compile(r"\b(?:did|has|have|does)\b(.*?)\b(?:share|shared|shares|give|given|gave|send|sent|grant|granted)\b"))


@dataclass
class Listing:
    text: str
    shown: List[dict]                          # the rows named in the text, in the order of their [n]


def _words(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _plain(message: str) -> str:
    return " ".join(_words(smalltalk.without_greeting(message).replace("'", " ")))


def detect(message: str) -> Optional[str]:
    """"shared" (what has been shared with me), "outgoing" (what we shared with others) or None (not this kind)."""
    if len(message) > 220:
        return None
    q = _plain(message)
    if not (_NOUN.search(q) and _SHARE.search(q) and _OPENER.match(q)):
        return None
    if _CONTENT.search(q) or answering.aspect(q) not in (None, "about"):
        return None
    return "outgoing" if _OUTGOING.search(q) else "shared"


def _grams(words: Sequence[str]) -> set:
    """Runs of up to six words written together, so "fuel cell" and "fuelcell" are the same."""
    return {"".join(words[i:j]) for i in range(len(words)) for j in range(i + 1, min(i + 7, len(words) + 1))}


def _compact(name: str) -> str:
    return "".join(_words(name))


def _initials(name: str) -> str:
    words = [w for w in _words(name) if w not in ("and", "of", "the", "for")]
    return "".join(w[0] for w in words) if len(words) > 1 else ""


def _forms(name: str) -> set:
    """What people type for a unit or department: "Fuel Cell Department" is also "fuel cell" and "fuelcell", "Deep
    Learning Department" is also "dl". Never an everyday word such as "it"."""
    core = " ".join(w for w in _words(name) if w not in _KINDS) or name
    short = {i for i in (_initials(name), _initials(core)) if i and i not in _FILLER}
    return {_compact(name), _compact(core)} | short


def _called(name: str, grams: set) -> bool:
    return not grams.isdisjoint(_forms(name))


def _departments(rows: Sequence[dict], grams: set) -> Dict[str, str]:
    """dept id -> display name, for the departments the question names: by department, else by unit."""
    shown = {str(r["dept_id"]): r["department"] for r in rows}
    parts = {i: n.rsplit(" / ", 1) for i, n in shown.items()}
    by_dept = {i: shown[i] for i, p in parts.items() if _called(p[-1], grams)}
    return by_dept or {i: shown[i] for i, p in parts.items() if len(p) > 1 and _called(p[0], grams)}


def _without(words: List[str], names: Sequence[str]) -> List[str]:
    """The words with one mention of each department taken out, so "fuel cell" naming a department is not also read as
    naming a project that has those words."""
    words = list(words)
    for name in names:
        forms = _forms(name.rsplit(" / ", 1)[-1])
        runs = [(j - i, i, j) for i in range(len(words)) for j in range(i + 1, min(i + 7, len(words) + 1))
                if "".join(words[i:j]) in forms]
        if runs:
            _, i, j = max(runs)
            del words[i:j]
    return words


def _projects(rows: Sequence[dict], words: Sequence[str]) -> Dict[str, str]:
    question, grams = " ".join(words), _grams(words)
    found = {str(r["project_id"]): r["project"] for r in rows if r["project_id"]}
    return {i: n for i, n in found.items() if answering.names_project(question, n) or _compact(n) in grams}


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") else word


def reply(message: str, kind: str, rows: Sequence[dict], *, own_department: str, labels: Mapping[str, str],
          is_hq: bool) -> Optional[Listing]:
    """The answer, or None when the words left over suggest the question is about something else after all."""
    unit = labels["unit_department"].lower()
    if kind == "outgoing":
        return Listing("I can list the documents shared with you. To see what your side has shared with others, open "
                       "Requests & grants and look under Grants.", [])
    if is_hq:
        return Listing(f"As {labels['role_hq']} you can already read every {unit}'s documents, so nothing needs to be "
                       f"shared with you. Open Documents and choose a {unit} to list its files.", [])
    q = _plain(message)
    words = q.split()
    departments = _departments(rows, _grams(words))
    projects = _projects(rows, _without(words, list(departments.values())))
    known = set()
    for name in [*departments.values(), *projects.values(), own_department]:
        known |= {_stem(w) for w in _words(name)} | {_compact(name)}
    for name in [*departments.values(), own_department]:
        for part in name.rsplit(" / ", 1):
            known |= _forms(part)

    def unexplained(phrase: str) -> List[str]:
        return [w for w in phrase.split() if w not in _FILLER and _stem(w) not in known]

    # "shared by X" where X is not (wholly) anyone who has shared something: say so rather than list someone else's files
    for pattern in _SOURCE:
        found = pattern.search(q)
        if found and unexplained(found.group(1)):
            source = " ".join(w for w in found.group(1).split() if w not in _FILLER)
            return Listing(f"I found nothing shared with you by \"{source}\". Ask \"list the documents shared with "
                           "me\" to see everything that has been.", [])
    left = unexplained(q)
    if left and not ((departments or projects) and len(left) <= 3):
        return None                            # e.g. "which shared files talk of vibration?": about contents

    chosen = [r for r in rows
              if (not departments or str(r["dept_id"]) in departments)
              and (not projects or str(r["project_id"]) in projects)]
    scope = ""
    if departments:
        scope += " by " + ", ".join(sorted(departments.values()))
    if projects:
        scope += " for " + ", ".join(answering.as_subject(n) for n in sorted(projects.values()))
    if not chosen:
        return Listing(f"Nothing from another {unit} is shared with you{scope} at the moment. Files appear here when "
                       "their owners grant you access or share them on a joint project.", [])

    shown = chosen[:SHOWN]
    groups: Dict[str, List[dict]] = {}
    for r in shown:
        groups.setdefault(r["project"] or "Not part of a project", []).append(r)
    ordered = sorted(groups.items(), key=lambda g: (g[0] == "Not part of a project", g[0].lower()))
    one = len(chosen) == 1
    lines = [f"{len(chosen)} document{'' if one else 's'} {'is' if one else 'are'} shared with you{scope}. "
             f"{'Click its' if one else 'Click a'} number to open it."]
    numbered: List[dict] = []
    for project, files in ordered:
        lines += ["", f"**{project}**"]
        for r in files:
            numbered.append(r)
            lines.append(f"- {r['filename']}, from {r['department']} ({labels['level_' + r['level']]}) [{len(numbered)}]")
    if len(chosen) > len(shown):
        lines += ["", f"These are the {len(shown)} newest. The Documents screen lists all of them, project by project."]
    return Listing("\n".join(lines), numbered)
