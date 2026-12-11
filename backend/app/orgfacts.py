"""Questions about the organisation itself ("how many projects are there?", "who owns CDTRS?") and about using HRAG
("how do I upload a document?"), answered by the server: the chat model only reads what is inside documents.

Pure functions, no database and no model. The caller supplies a View holding only what the person can already see on
their own screens (Explorer, Administration), so nothing here can tell them more than the screens do. One addition: the
published face of the organisation (`directory`: its units by name, what each does, which cluster and town) is the same
for everyone, and is filled only when the organisation has written descriptions for its units. It never holds heads,
departments, people, counts or files.

Recognition is deliberately narrow: the WHOLE message has to be such a question, and any unit, department or project it
names has to be one in the View. Anything else ("what is the budget of CDTRS?", "who owns the patent?") returns None
and goes through the normal, access-checked search."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Mapping, Optional, Sequence

from . import answering, listing, smalltalk

SHOWN = 40                                     # a longer list is summarised


@dataclass(frozen=True)
class Ask:
    kind: str                                  # howto | count | list | owner | partners | team | lead | head
    #                                            about | which_cluster | where | topic   (a unit of the directory)
    noun: str = ""                             # what is counted or listed, or the how-to topic
    subject: str = ""                          # the project, department or unit named, as typed


@dataclass
class View:
    role: str                                  # hq | director | hod | employee
    units: Sequence[dict]                      # the visible tree, as GET /org/explore gives it
    projects: Sequence[dict]                   # the visible projects, as GET /projects gives them
    dept_names: Mapping[str, str]              # dept id -> "Unit / Department" (for owners and partners)
    own_unit: Optional[str]
    own_dept: Optional[str]
    members: Callable[[str], Optional[list]]   # project id -> its team, None if the person may not see it
    directory: Sequence[dict] = ()             # every unit: id, name, kind, code, parent_id, town, about


# ------------------------------------------------------------------ recognising
_NOUNS = {
    "project": r"projects?|programmes?|programs?",
    "department": r"departments?|depts?|divisions?",
    "laboratory": r"laborator(?:y|ies)|labs?",
    "cluster": r"(?:research )?clusters?",
    "unit": r"units?",
    "people": r"people|persons?|staff(?: members?)?|employees|users|accounts|scientists|members",
    "document": r"documents?|docs?|files?",
}
_NOUN = "(?:" + "|".join(f"(?P<{k}>{v})" for k, v in _NOUNS.items()) + r")(?![a-z0-9])"
_COUNT = re.compile(r"(?:how many|(?:what is the |what s the )?(?:total )?(?:number|count) of|count(?: of)?(?: the)?|total) "
                    r"(?:total |all )?(?:the )?" + _NOUN + r"(?P<rest>.*)")
_LIST = re.compile(r"(?:list|show|display|name|give|see|view|get)(?: me| us)?(?: a list of| the list of| list of)?"
                   r"(?: all)?(?: of)?(?: the| our| my)?(?: all)? " + _NOUN + r"(?P<rest>.*)")
_WHICH = re.compile(r"(?:what|which)(?: are)?(?: all)?(?: the| our| my)?(?: all)? " + _NOUN
                    + r"(?P<rest>(?: (?:are|is|do|does|can|exist|we|i|in|under|of|come|comes|fall|falls|belong|belongs)"
                    + r"\b.*)?)")
# what may follow the noun without narrowing the question
_EVERYTHING = re.compile(
    r"(?: (?:are|is|be) there| do (?:we|you) have| (?:we|you) have| are available| available| exist| in total| total|"
    r" altogether| overall| currently| right now| now| at present| (?:that )?(?:i|we) can (?:see|access|view|read)|"
    r" can (?:i|we) (?:see|access|view|read)| (?:accessible|visible) (?:to )?(?:me|us)| (?:to )?me| here|"
    r" (?:in|within|of|at|across|under)(?: the| this| our)?(?: whole| entire)? "
    r"(?:organi[sz]ation|institute|institution|company|system|hrag)| stored| (?:are )?present| registered)")
_PLACED = re.compile(r"(?: are| is)?(?: there)? (?:in|under|of|at|within|come under|comes under|fall under|belong to)"
                     r"(?: the)? (?P<x>.+?)|"
                     r" (?:does|do) (?:the )?(?P<y>.+?) have")

_TEAM_WORDS = r"(?:members?|team members?|team|people|persons?|staff)"
_UNITS = r"(?:labs?|laborator\w+|clusters?|units?)"
_PATTERNS = (
    ("topic", r"(?:which|what)(?: drdo)? " + _UNITS + r"(?: (?:is|are))? (?:works?|working|deals?|dealing|does research|"
              r"do research|researching|focus(?:es|ed|ing)?) (?:on|with) (?P<x>.+)"),
    ("topic", r"(?:which|what)(?: drdo)? " + _UNITS + r" (?:develops?|makes?|designs?|studies|study|handles?|researches|"
              r"builds?|tests?) (?P<x>.+)"),
    ("which_cluster", r"(?:(?:in|under) )?(?:which|what) cluster (?:is|does) (?P<x>.+?)(?: (?:in|under|a part of|part of|"
                      r"belong to|belong|fall under|come under))?"),
    ("which_cluster", r"(?P<x>.+?) (?:is in|is under|belongs to|comes under|falls under|is part of) (?:which|what) cluster"),
    ("which_cluster", r"(?:what is )?(?:the )?cluster (?:of|for) (?P<x>.+)"),
    ("where", r"where is (?P<x>.+?)(?: (?:located|situated|based))?"),
    ("where", r"(?:which|what) (?:city|town|place) is (?P<x>.+?) (?:in|located in|based in)"),
    ("where", r"(?:what is )?(?:the )?(?:location|city) of (?P<x>.+)"),
    ("partners", r"(?:who|which (?:departments?|labs?|laborator\w+)|what departments?)(?: all)? (?:is|are) "
                 r"(?:the )?(?:partners?|partner departments?|collaborators?) (?:of|on|in|for) (?P<x>.+)"),
    ("partners", r"(?:which (?:departments?|labs?)|what departments?|how many departments?)(?: all)?(?: (?:is|are))? "
                 r"(?:working on|works on|work on|involved in|part of|collaborating on|collaborates on|partnering on|"
                 r"co working on) (?P<x>.+)"),
    ("partners", r"who(?: all)?(?: (?:is|are))? (?:collaborating on|collaborates on|partnering on|co working on) "
                 r"(?P<x>.+)"),
    ("partners", r"(?:list |show |what are )?(?:the )?partners?(?: departments?)? (?:of|on|for) (?P<x>.+)"),
    ("owner", r"(?:who|which (?:department|lab|laboratory|unit)|what department)(?: is it that)? "
              r"(?:owns|is the owner of|runs|is running|is in charge of|is responsible for) (?P<x>.+)"),
    ("owner", r"(?:who|which (?:department|lab|laboratory)) is (?P<x>.+?) (?:owned|run) by"),
    ("owner", r"(?:who is |what is )?(?:the )?owner(?: department)? of (?P<x>.+)"),
    ("team", r"(?:who(?: all)?|how many " + _TEAM_WORDS + r")(?: (?:is|are))? "
             r"(?:working on|works on|work on|part of|involved in|in|on) (?P<x>.+)"),
    ("team", r"(?:who (?:are|is)|list|show(?: me)?|what is) (?:the )?" + _TEAM_WORDS + r" (?:of|in|on|for) (?P<x>.+)"),
    ("lead", r"who (?:leads|is leading) (?P<x>.+)"),
    ("lead", r"who is (?:the )?(?:pi|principal investigator|project lead(?:er)?|lead(?:er)?) (?:of|for|on) (?P<x>.+)"),
    ("head", r"who (?:heads|is heading) (?P<x>.+)"),
    ("head", r"who is (?:the )?(?:head|hod|director|chief|department head|lab(?:oratory)? director) (?:of|for) (?P<x>.+)"),
    ("head", r"who is (?P<x>my (?:hod|head|director|department head|lab(?:oratory)? director))"),
    ("head", r"who is (?:the )?(?P<x>director general)"),
)
_COMPILED = [(kind, re.compile(rx)) for kind, rx in _PATTERNS]
# tried after counts and lists, since "what is ..." would otherwise take "what is the number of labs"
_ABOUT = [re.compile(rx) for rx in (
    r"what (?:does|do) (?P<x>.+?) (?:do|work on|stand for|research|develop)",
    r"what (?:work|research) (?:does|is done by) (?P<x>.+?)(?: do)?",
    r"what (?:work |research )?is done (?:at|in) (?P<x>.+)",
    r"(?:what is |what are )?(?:the )?(?:full form|work|role|function|mandate|areas of work|research areas?) of (?P<x>.+)",
    r"(?:(?:give|share|show)(?: me)? )?(?:some )?(?:information|info|details?) (?:about|on|of|regarding) (?P<x>.+)",
    r"(?:(?:what do you know|describe) )?(?:more )?about (?P<x>.+)",
    r"describe (?P<x>.+)",
    r"what is (?P<x>.+)",
)]

_HOW = r"how (?:do|can|should|would) (?:i|we|you|one)|how to"
_THING = r"(?:documents?|files?|papers?|reports?|pdfs?|information|content|data)"
_HOWTO = (
    ("upload", rf"(?:{_HOW}) (?:upload|add|put|submit)(?: a| an| the| my| new| some)?(?: new)?(?: {_THING})?"
               r"(?: here| (?:to|in|into) (?:hrag|the system|this|my department))?"),
    ("request", rf"(?:{_HOW}) (?:request|ask for|get|apply for) access(?: (?:to|for) (?:a|an|the|this|that)?"
                rf"(?: ?restricted)?(?: ?(?:{_THING}|project))?)?"),
    ("share", rf"(?:{_HOW}) (?:share|give access to|grant access to|grant)(?: a| the| my| our)?(?: {_THING}| access)?"
              r"(?: (?:with|to) .{1,60})?"),
    ("levels", r"(?:what are|explain|list|tell me about|what do)(?: all)?(?: the)? "
               r"(?:privacy|access|security|sensitivity|classification) levels?(?: mean)?"
               r"|what (?:does|do|is) (?:a |the )?(?:confidential|institute wide|department restricted|dept only|"
               r"department only|public|internal)(?: (?:level|mean|means|document|content))?"),
    ("password", rf"(?:{_HOW}) (?:change|reset|update)(?: my| the| a)? password|i (?:have )?forgot(?:ten)?(?: my)? password"),
    ("account", rf"(?:{_HOW}) (?:create|add|make|get|open|request)(?: a| an)?(?: new)? "
                r"(?:account|user|employee|person|staff member)s?"),
    ("download", rf"(?:{_HOW}) (?:download|view|open|read)(?: a| the| my| this)? (?:{_THING}|source)"),
    ("cowork", rf"(?:{_HOW}) (?:co ?work|collaborate|invite (?:a|another) department|add (?:a )?partner(?: department)?)"
               r"(?: (?:with|on|to) .{1,60})?"),
    ("hrag", r"what is hrag|what does hrag (?:do|mean|stand for)|tell me about hrag|explain hrag"),
)
_HOWTO_COMPILED = [(topic, re.compile(rx)) for topic, rx in _HOWTO]

_POLITE = re.compile(r"^(?:(?:please|pls|kindly|ok|okay|so|and|now|also|can you|could you|would you|will you|"
                     r"i want to know|i would like to know|do you know|can i know|may i know|tell me|let me know) )+")


# no unit is called anything with these words: such a question is about what is inside the documents
_OF_CONTENTS = re.compile(r"\b(?:budget|cost|projects?|programmes?|results?|reports?|documents?|files?|about)\b")


def _plain(message: str) -> str:
    text = smalltalk.without_greeting(message).lower().replace("’", "'").replace("'s ", " is ")
    q = " ".join(re.sub(r"[^a-z0-9]+", " ", text).split())
    q = _POLITE.sub("", q)
    return re.sub(r"(?: (?:please|pls|kindly))+$", "", q)


def detect(message: str) -> Optional[Ask]:
    """What is being asked, or None. A named subject is checked later, against what the person can see."""
    if len(message) > 160:
        return None
    q = _plain(message)
    for topic, rx in _HOWTO_COMPILED:
        if rx.fullmatch(q):
            return Ask("howto", topic)
    for kind, rx in _COMPILED:
        found = rx.fullmatch(q)
        if found:
            noun = "cluster" if kind == "topic" and re.search(r"\bclusters?\b", q) else ""
            return Ask(kind, noun, found.group("x").strip())
    for kind, rx in (("count", _COUNT), ("list", _LIST), ("list", _WHICH)):
        found = rx.fullmatch(q)
        if not found:
            continue
        noun = next(n for n in _NOUNS if found.group(n))
        rest, before = found.group("rest"), None
        while rest != before:                  # drop every phrase that only says "all of them"
            before, rest = rest, _EVERYTHING.sub("", rest)
        if not rest.strip():
            return Ask(kind, noun)
        placed = _PLACED.fullmatch(rest)
        if placed:
            return Ask(kind, noun, (placed.group("x") or placed.group("y")).strip())
        return None                            # "list the projects that use lidar": about contents
    for rx in _ABOUT:
        found = rx.fullmatch(q)
        if found and not _OF_CONTENTS.search(found.group("x")):
            return Ask("about", subject=found.group("x").strip())
    return None


# ------------------------------------------------------------------ matching names
def _compact(name: str) -> str:
    return listing._compact(name)


def _departments(view: View) -> List[dict]:
    return [{**d, "unit": u["name"], "unit_id": str(u["id"])} for u in view.units for d in u["departments"]]


def _find_project(view: View, typed: str) -> Optional[dict]:
    """The one visible project called this: by name, reference code, or the words its name starts with."""
    words = [w for w in typed.split() if w not in ("the", "project", "programme", "program")]
    wanted = "".join(words)
    if len(wanted) < 3:
        return None
    exact, starts = [], []
    for p in view.projects:
        name = p["name"]
        core = re.sub(r"\b(?:project|programme|program)\b", " ", name, flags=re.I)
        forms = {_compact(name), _compact(core), _compact(core.split("(")[0])}
        forms |= {_compact(x) for x in re.findall(r"\(([^)]+)\)", name)} | {_compact(p.get("external_id") or "")}
        if wanted in forms:
            exact.append(p)
        else:
            named = listing._words(core)
            if any("".join(named[:i]) == wanted for i in range(1, len(named))):
                starts.append(p)
    found = exact or starts
    return found[0] if len(found) == 1 else None


def _find_places(view: View, typed: str) -> tuple:
    """(units, departments) called this. "my department" and "my lab" are the person's own."""
    words = [w for w in typed.split() if w != "the"]
    if words and words[0] in ("my", "our"):
        rest = " ".join(words[1:])
        if rest in ("department", "dept", "division", "team", "hod", "head", "department head"):
            return [], [d for d in _departments(view) if str(d["id"]) == str(view.own_dept)]
        if rest in ("lab", "laboratory", "unit", "cluster", "director", "lab director", "laboratory director"):
            return [u for u in view.units if str(u["id"]) == str(view.own_unit)], []
        return [], []
    wants_dept = bool(words) and words[-1] in ("department", "dept", "division")
    wants_unit = bool(words) and words[-1] in ("lab", "laboratory", "cluster", "unit")
    core = words[:-1] if wants_dept or wants_unit else words
    typed_forms = {"".join(words), "".join(core)} - {""}
    units = [] if wants_dept else [
        u for u in view.units
        if typed_forms & (listing._forms(u["name"]) | ({_compact(u["code"])} if u.get("code") else set()))]
    depts = [] if wants_unit else [d for d in _departments(view) if typed_forms & listing._forms(d["name"])]
    if not units and not depts and len(words) > 1:           # "ml department of cai": narrow by the unit
        for i in range(1, len(words) - 1):
            if words[i] in ("of", "in", "at"):
                above, _ = _find_places(view, " ".join(words[i + 1:]))
                inside = {x for u in above for x in _below(view.units, u)}
                _, mine = _find_places(view, " ".join(words[:i]))
                return [], [d for d in mine if d["unit_id"] in inside]
    return units, depts


def _below(units: Sequence[dict], unit: dict) -> set:
    """Ids of the unit and every unit under it, among those given."""
    ids = {str(unit["id"])}
    while True:
        more = {str(u["id"]) for u in units if str(u["parent_id"]) in ids} - ids
        if not more:
            return ids
        ids |= more


_BACK = frozenset({"it", "this", "that", "this project", "that project", "the project", "same project"})


def _subject_project(view: View, typed: str, history: Sequence[str]) -> Optional[dict]:
    if typed in _BACK:                         # "who is working on it?": the project the conversation was on
        for earlier in reversed(history):
            named = [p for p in view.projects if answering.names_project(earlier, p["name"])]
            if named:
                return named[0] if len(named) == 1 else None
        return None
    return _find_project(view, typed)


# ------------------------------------------------------------------ units of the published directory
def _key(text: str) -> str:
    return "".join(w for w in listing._words(text) if w not in ("and", "the"))


def _unit_names(unit: dict) -> set:
    name = unit["name"]
    forms = {_key(name), _key(name.split(",")[0]), _key(re.sub(r"\([^)]*\)", " ", name)), _key(unit.get("code") or "")}
    return forms - {""}


def _starts(unit: dict, wanted: str) -> bool:
    words = [w for w in listing._words(unit["name"]) if w not in ("and", "the")]
    return len(wanted) >= 4 and any("".join(words[:i]) == wanted for i in range(1, len(words)))


_THAT_UNIT = frozenset({"it", "this lab", "that lab", "this laboratory", "that laboratory", "this cluster",
                        "that cluster", "this unit", "that unit"})


def _unit_named(view: View, typed: str, history: Sequence[str] = ()) -> Optional[dict]:
    """The one unit called this: its name, its short form, or ("naval cluster") the words its name starts with."""
    units = list(view.directory or view.units)
    if typed in _THAT_UNIT:                    # "where is it?": the unit last asked about
        for earlier in reversed(history):
            ask = detect(earlier)
            named = _unit_named(view, ask.subject) if ask and ask.subject and ask.subject not in _THAT_UNIT else None
            if named:
                return named
        return None
    words = [w for w in typed.split() if w != "the"]
    if words[:1] in (["my"], ["our"]):
        own, _ = _find_places(view, typed)
        return next((u for u in units if str(u["id"]) == str(own[0]["id"])), None) if len(own) == 1 else None
    wanted = _key(typed)
    if len(wanted) < 2:
        return None
    found = [u for u in units if wanted in _unit_names(u)]
    if not found and words and words[-1] in ("cluster", "lab", "laboratory"):
        kind = "cluster" if words[-1] == "cluster" else "laboratory"
        core = _key(" ".join(words[:-1]))
        found = [u for u in units if u["kind"] == kind and (core in _unit_names(u) or _starts(u, core))]
    return found[0] if len(found) == 1 else None


def _called_as(unit: dict) -> str:
    code = unit.get("code")
    return f"{unit['name']} ({code})" if code and f"({code})" not in unit["name"] else unit["name"]


def _cluster_of(units: Sequence[dict], unit: dict) -> Optional[dict]:
    by_id = {str(u["id"]): u for u in units}
    seen = set()
    while unit and str(unit["id"]) not in seen:
        seen.add(str(unit["id"]))
        unit = by_id.get(str(unit.get("parent_id")))
        if unit and unit["kind"] == "cluster":
            return unit
    return None


# words that say nothing about the subject, and the everyday names of a few subjects
_NOT_TOPIC = frozenset("the a an and of for in on research technology technologies system systems defence drdo".split())
_SAME_AS = {"ai": "artificial intelligence", "uav": "unmanned", "uavs": "unmanned", "drone": "unmanned",
            "drones": "unmanned", "tank": "armoured", "tanks": "armoured"}


def _on_topic(view: View, typed: str) -> List[dict]:
    """Units whose name or published description has every word of the subject."""
    words = [x for w in typed.split() if w not in _NOT_TOPIC for x in _SAME_AS.get(w, w).split()]
    stems = [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words]
    if not stems:
        return []
    found = []
    for unit in view.directory or view.units:
        text = " ".join(listing._words(f"{unit['name']} {unit.get('about') or ''}"))
        if unit.get("about") and all(re.search(r"\b" + s + (r"\b" if len(s) <= 3 else ""), text) for s in stems):
            found.append(unit)
    return found


def _unit_fact(ask: Ask, view: View, labels: Mapping[str, str], history: Sequence[str]) -> Optional[str]:
    units = list(view.directory or view.units)
    if ask.kind == "topic":
        if _subject_project(view, ask.subject, history):
            return _project_fact(Ask("partners", subject=ask.subject), view, labels, history)
        found = _on_topic(view, ask.subject)
        wanted = "cluster" if ask.noun == "cluster" else "laboratory"
        found = [u for u in found if u["kind"] == wanted] or found
        if not found:
            return None                        # not in any published description: the documents may say
        lines = []
        for u in found[:SHOWN]:
            above = _cluster_of(units, u)
            place = f", {above['name']}" if above else ""
            lines.append(f"- **{_called_as(u)}**{place}" + (f": {u['about']}" if len(found) <= 4 else ""))
        return "\n".join([f"From the published descriptions, on {ask.subject}:", ""] + lines)

    unit = _unit_named(view, ask.subject, history)
    if unit is None:
        described = _department_fact(ask, view, labels)
        if described:
            return described
        whole = {_key(labels["org_name"]), _key(labels.get("org_short_name") or "")}
        if ask.kind != "about" or not view.directory or _key(ask.subject) not in whole:
            return None
        clusters = sorted(u["name"] for u in units if u["kind"] == "cluster")
        labs = sum(u["kind"] == "laboratory" for u in units)
        return "\n".join([f"{labels['org_name']} has {_plural(len(clusters), labels['unit_cluster'])} and "
                          f"{_plural(labs, labels['unit_laboratory'])}.", ""] + _bullets(clusters))

    name = _called_as(unit)
    above = _cluster_of(units, unit)
    if ask.kind == "which_cluster":
        if unit["kind"] == "cluster":
            return f"{name} is itself a {labels['unit_cluster'].lower()}."
        return f"{name} belongs to the {_called_as(above)}." if above else None
    if ask.kind == "where":
        if not unit.get("town"):
            return None
        verb = "has its headquarters in" if unit["kind"] == "cluster" else "is in"
        return f"{name} {verb} {unit['town']}."
    if not unit.get("about"):
        return None                            # nothing published about it: leave it to the document search
    kind = labels.get(f"unit_{unit['kind']}", "unit").lower()
    place = f" in the {above['name']}" if above else f" of {labels['org_name']}"
    parts = [f"**{name}** is a {kind}{place}.", "", unit["about"]]
    if unit["kind"] == "cluster":
        inside = _below(units, unit)
        labs = sorted(_called_as(u) for u in units if str(u["id"]) in inside and u["kind"] == "laboratory")
        if labs:
            parts += ["", f"Its {_plural(len(labs), labels['unit_laboratory'])}:", ""] + _bullets(labs)
    return "\n".join(parts)


def _department_fact(ask: Ask, view: View, labels: Mapping[str, str]) -> Optional[str]:
    """"Tell me about the coatings department": its description, only for a department this person sees on screen."""
    if ask.kind != "about" or not {"department", "dept", "division"} & set(ask.subject.split()):
        return None
    _, departments = _find_places(view, ask.subject)
    if len(departments) != 1 or not departments[0].get("about"):
        return None
    found = departments[0]
    kind = labels["unit_department"].lower()
    return "\n".join([f"**{found['name']}** is a {kind} of {found['unit']}.", "", found["about"]])


def _published_units(ask: Ask, view: View, labels: Mapping[str, str]) -> Optional[str]:
    """"How many laboratories are there?", "list the labs under the naval cluster": the same answer for everyone."""
    scope, where = list(view.directory), f"in {labels['org_name']}"
    if ask.subject:
        top = _unit_named(view, ask.subject)
        if top is None:
            return None
        inside = _below(scope, top)
        scope = [u for u in scope if str(u["id"]) in inside and str(u["id"]) != str(top["id"])]
        where = f"under the {top['name']}"
    kinds = ("laboratory", "cluster") if ask.noun == "unit" else (ask.noun,)
    word = "unit" if ask.noun == "unit" else labels[f"unit_{ask.noun}"]
    names = sorted(_called_as(u) for u in scope if u["kind"] in kinds)
    if not names:
        return f"There is no {word.lower()} {where}."
    head = f"There {'is' if len(names) == 1 else 'are'} {_plural(len(names), word)} {where}."
    if ask.kind == "count":
        return head
    # a list a person asked for is given in full (an organisation has a few dozen units, not thousands)
    return "\n".join([head, ""] + [f"- {n}" for n in names])


# ------------------------------------------------------------------ replying
def _where(view: View, labels: Mapping[str, str]) -> str:
    if view.role == "hq":
        return f"in {labels['org_name']}"
    if view.role == "director":
        mine = next((u["name"] for u in view.units if str(u["id"]) == str(view.own_unit)), "your part")
        return f"under {mine}"
    mine = next((d["name"] for d in _departments(view) if str(d["id"]) == str(view.own_dept)), "your department")
    return f"in your part of the organisation ({mine})"


def _plural(n: int, word: str) -> str:
    word = word.lower()
    if n != 1:
        word = word[:-1] + "ies" if word.endswith("y") else "people" if word == "person" else word + "s"
    return f"{n} {word}"


def _bullets(items: Sequence[str]) -> List[str]:
    lines = [f"- {x}" for x in items[:SHOWN]]
    if len(items) > SHOWN:
        lines.append(f"- and {len(items) - SHOWN} more; the Explorer screen shows all of them")
    return lines


def _count_or_list(ask: Ask, view: View, labels: Mapping[str, str]) -> Optional[str]:
    if ask.noun in ("laboratory", "cluster", "unit") and view.directory:
        return _published_units(ask, view, labels)
    units, depts, projects = list(view.units), _departments(view), list(view.projects)
    where = _where(view, labels)
    if ask.subject:
        found_units, found_depts = _find_places(view, ask.subject)
        if len(found_units) == 1:
            inside = _below(view.units, found_units[0])
            units = [u for u in units if str(u["id"]) in inside and u is not found_units[0]]
            depts = [d for d in depts if d["unit_id"] in inside]
            where = f"under {found_units[0]['name']}"
        elif len(found_depts) == 1:
            units, depts = [], found_depts
            where = f"in {found_depts[0]['name']} ({found_depts[0]['unit']})"
        else:
            return None                        # not a place this person sees: leave it to the document search
        ids = {str(d["id"]) for d in depts}
        projects = [p for p in projects
                    if ids & {str(p["owner_dept_id"]), *(str(x) for x in p["participant_dept_ids"])}]

    if ask.noun == "project":
        n = len(projects)
        if not n:
            return f"There are no projects {where} that you can see."
        head = f"There {'is' if n == 1 else 'are'} {_plural(n, 'project')} {where}."
        if ask.kind == "count":
            return head + (" Ask \"list all projects\" to see their names." if n > 1 else "")
        return "\n".join([head, ""] + _bullets(
            [f"**{p['name']}**, {view.dept_names.get(str(p['owner_dept_id']), 'unknown owner')}" for p in projects]))

    if ask.noun in ("department", "laboratory", "cluster", "unit"):
        if ask.noun == "department":
            word, names = labels["unit_department"], [f"{d['name']} ({d['unit']})" for d in depts]
        else:
            kinds = ("laboratory", "cluster") if ask.noun == "unit" else (ask.noun,)
            word = "unit" if ask.noun == "unit" else labels[f"unit_{ask.noun}"]
            names = [u["name"] for u in units if u["kind"] in kinds]
        n = len(names)
        if not n:
            return f"There is no {word.lower()} {where} that you can see."
        head = f"There {'is' if n == 1 else 'are'} {_plural(n, word)} {where}."
        if ask.kind == "count":
            return head
        if ask.noun == "department" and n > SHOWN:              # too long to read: give the number per unit
            per: Dict[str, int] = {}
            for d in depts:
                per[d["unit"]] = per.get(d["unit"], 0) + 1
            return "\n".join([head + " Per unit:", ""] + [f"- {u}: {c}" for u, c in sorted(per.items())])
        return "\n".join([head, ""] + _bullets(sorted(names)))

    if ask.noun == "people":
        if ask.kind == "list":
            if view.role == "employee":
                return ("I can't list people for you. The Explorer screen shows who heads your "
                        f"{labels['unit_department'].lower()} and how many people are in it.")
            return "Open Administration > People to see and search the accounts you manage."
        n = sum(d["people"] for d in depts)
        return (f"{_plural(n, 'person')} {'belongs' if n == 1 else 'belong'} to the "
                f"{labels['unit_department'].lower()}{'' if len(depts) == 1 else 's'} {where}. Accounts that are not in "
                f"a {labels['unit_department'].lower()}, such as directors, are not counted.")

    if ask.noun == "document":
        if ask.kind == "list":
            return None                        # "list the documents ..." stays with the shared-files list and search
        counted = [d["documents"] for d in depts if d["documents"] is not None]
        if not counted:
            return "I can't count documents for you. The Documents screen lists the files you can open, project by project."
        n = sum(counted)
        return (f"There {'is' if n == 1 else 'are'} {_plural(n, 'document')} in the "
                f"{labels['unit_department'].lower()}s you manage {'' if view.role == 'hq' else where}".rstrip() + ".")
    return None


def _heads_of(place: dict, word: str) -> str:
    heads = place.get("heads") or []
    if not heads:
        return f"No head is recorded for {place['name']}."
    return f"{place['name']} is headed by {' and '.join(heads)}{word}."


def _head(ask: Ask, view: View, labels: Mapping[str, str]) -> Optional[str]:
    typed = ask.subject
    if typed == "director general":
        top = next((u for u in view.units if u["kind"] == "headquarters" and not u["parent_id"]), None)
        if not top or not top.get("heads"):
            return None
        return f"The {labels['role_hq']} is {' and '.join(top['heads'])}."
    units, depts = _find_places(view, typed)
    found = depts + units
    if not found:
        return None
    if len(found) > 5:
        return None
    return "\n".join(_heads_of(x, f" ({x['unit']})" if "unit" in x else "") for x in found)


def _project_fact(ask: Ask, view: View, labels: Mapping[str, str], history: Sequence[str]) -> Optional[str]:
    project = _subject_project(view, ask.subject, history)
    if project is None:
        if ask.kind in ("team", "lead"):       # "who is in my department?", "who leads the ML department?"
            units, depts = _find_places(view, ask.subject)
            if len(depts) == 1 and not units:
                d = depts[0]
                head = f"is headed by {' and '.join(d['heads'])}" if d.get("heads") else "has no head recorded"
                return (f"{d['name']} ({d['unit']}) {head} and has {_plural(d['people'], 'person')}.")
            if ask.kind == "lead" and len(units) == 1 and not depts:
                return _heads_of(units[0], "")
        return None
    title = answering.as_subject(project["name"])
    owner = view.dept_names.get(str(project["owner_dept_id"]), "an unknown department")
    partners = sorted(view.dept_names.get(str(x), "unknown") for x in project["participant_dept_ids"])
    if ask.kind == "owner":
        text = f"{title[0].upper() + title[1:]} is owned by {owner}."
        return text + (f" Partners: {', '.join(partners)}." if partners else "")
    if ask.kind == "partners":
        if not partners:
            return f"{title[0].upper() + title[1:]} has no partner departments. It is owned by {owner}."
        return "\n".join([f"{title[0].upper() + title[1:]} is owned by {owner} and has "
                          f"{_plural(len(partners), 'partner')}:", ""] + _bullets(partners))
    team = view.members(str(project["id"]))
    if team is None:
        return f"The team of {title} is shown only to its departments, its members and their management."
    names = [(m.get("full_name") or m.get("username"), m) for m in team]
    if ask.kind == "lead":
        leads = [n for n, m in names if m["role"] == "pi"]
        if not leads:
            return f"No {labels['role_pi']} is recorded for {title}. It is owned by {owner}."
        return f"{title[0].upper() + title[1:]} is led by {' and '.join(leads)} ({labels['role_pi']})."
    departments = f"Owner: {owner}." + (f" Partners: {', '.join(partners)}." if partners else "")
    if not names:
        return f"No team members are recorded for {title}. {departments}"
    names.sort(key=lambda x: (x[1]["role"] != "pi", x[0]))
    return "\n".join([f"The team of {title} has {_plural(len(names), 'person')}:", ""] + _bullets(
        [n + (f" ({labels['role_pi']})" if m["role"] == "pi" else "") for n, m in names]) + ["", departments])


def how_to(topic: str, role: str, p: Mapping[str, str]) -> str:
    unit = p["unit_department"].lower()
    manager = role != "employee"
    if topic == "upload":
        return ("Open **Documents**, choose your files (PDF, Word, text, Markdown, CSV or log; one or many), choose the "
                "privacy level and, if it belongs to one, the project, then press Upload. To protect single paragraphs: "
                "if you choose one text file, a labelling box appears (select the text, click a label); in a PDF or Word "
                "file, write [[CONFIDENTIAL]] before the paragraph and [[/CONFIDENTIAL]] after it before uploading.")
    if topic == "request":
        return ("When a reply says the information is restricted, press **Request access** under it. The head of the "
                f"owning {unit} decides. Follow it under **Requests & grants**, My requests.")
    if topic == "share":
        if manager:
            return ("Open **Requests & grants**, Grants, and create a grant: choose who receives it, up to which level, "
                    "optionally one project and an expiry date. You can revoke it at any time, effective at once.")
        return (f"Only a {p['role_hod']} or management can share a {unit}'s documents. Ask yours; they do it under "
                "Requests & grants.")
    if topic == "levels":
        return "\n".join([
            "The privacy levels, from most open to most closed:", "",
            f"- **{p['level_public']}**: the whole organisation.",
            f"- **{p['level_cluster']}**: people in the same {p['unit_cluster'].lower()}.",
            f"- **{p['level_lab']}**: people in the same {p['unit_laboratory'].lower()}.",
            f"- **{p['level_internal']}**: the owning {unit}.",
            f"- **{p['level_confidential']}**: heads and management, the {p['role_pi']} and cleared members of the "
            "project, and people given clearance.", "",
            f"**{p['flag_restricted']}** content is never shared outside the {unit}, even through a grant."])
    if topic == "password":
        return ("Press the key icon at the bottom of the menu to change your password. If you have forgotten it, ask "
                f"{p['unit_headquarters']} to set a new one.")
    if topic == "account":
        if role == "hq":
            return "Open **Administration**, People, and press New account."
        if manager:
            return (f"Open **Administration**, People, and press Ask for an account. {p['unit_headquarters']} creates "
                    "accounts after approving the request.")
        return f"Accounts are created by {p['unit_headquarters']}. Ask your {p['role_hod']} to request one."
    if topic == "download":
        return ("Click a numbered source under an answer, or a file on the **Documents** screen, to read it. Download "
                "is offered on the Documents screen only if you may read every part of the file and it is not view-only.")
    if topic == "cowork":
        if manager and role != "hq":
            return ("Open **Requests & grants**, Co-working. Invite a department to one of your projects, or ask to join "
                    "a project that is open to co-working. It starts when both sides agree.")
        if role == "hq":
            return ("A project's owner invites another department, or that department asks to join. Partners can also "
                    "be set under Administration, Projects.")
        return f"Co-working is arranged between {unit} heads. Ask your {p['role_hod']}."
    return (f"HRAG is {p['org_short_name']}'s question-answering application. Ask in plain language and it answers from "
            f"the documents you are allowed to read, with the sources. Each {unit} keeps its own documents and decides "
            "what is shared. It runs on your own computers, without the internet.")


def reply(ask: Ask, view: View, labels: Mapping[str, str], history: Sequence[str] = ()) -> Optional[str]:
    """The answer, or None when it names nothing this person can see (the question then goes to the document search)."""
    if ask.kind == "howto":
        return how_to(ask.noun, view.role, labels)
    if ask.kind in ("about", "which_cluster", "where", "topic"):
        return _unit_fact(ask, view, labels, history)
    if ask.kind in ("count", "list"):
        # "how many people are in CDTRS?" is about a project's team, not a department
        if ask.noun == "people" and ask.subject:
            places = _find_places(view, ask.subject)
            if not any(places):
                return _project_fact(Ask("team", subject=ask.subject), view, labels, history)
        return _count_or_list(ask, view, labels)
    if ask.kind == "head":
        return _head(ask, view, labels)
    return _project_fact(ask, view, labels, history)
