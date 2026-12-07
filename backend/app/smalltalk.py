"""Everyday talk (greetings, thanks, "what can you do", "what can I see") answered at once, without searching
documents or calling the model. Pure functions: the caller supplies names and titles.

Matching is deliberately narrow: the WHOLE message has to be small talk. "Hi, what is the budget?" is a question, and
goes through the normal, access-checked pipeline."""
from __future__ import annotations

import re
from typing import Mapping, Optional

BOT_NAME = "VYOMA"               # the assistant; HRAG is the name of the whole application

_ADDRESS = r"(?: (?:there|team|all|everyone|vyoma|bot|assistant|sir|madam|ma'am))?"
_PATTERNS = (
    ("access", r"(?:what (?:can|may) i (?:see|access|read|view)|what am i (?:allowed|permitted) to (?:see|read|know|access)|"
               r"what (?:is|are) my (?:access|permissions?|rights|role)|my (?:access|permissions)|who am i|what is my access level)"),
    ("help", r"(?:help|help me|i need help|can you help(?: me)?|what can you do|what do you do|how can you help(?: me)?|"
             r"how do i use (?:this|you|it)|what can i ask(?: you)?|how does this work)"),
    ("who", r"(?:who are you|what are you|who is vyoma|what is vyoma|(?:what is|what's|whats) your name|your name|"
            r"what does (?:vyoma|your name) mean)"),
    ("how", r"(?:how are you(?: doing)?(?: today)?|how r u|how's it going|how is it going|what's up|whats up)"),
    ("thanks", r"(?:thanks|thank you|thank u|thanx|thx|ty|many thanks|thanks a lot|much appreciated|appreciate it)"
               r"(?: (?:so much|very much|a lot|for (?:the|your) help))?"),
    ("bye", r"(?:bye|bye bye|goodbye|good bye|see you|see ya|good night|take care|have a (?:good|nice) (?:day|one|evening))"),
    ("greet", r"(?:h+i+|hel+o+|he+y+|namaste|greetings|good (?:morning|afternoon|evening|day))" + _ADDRESS),
    ("ack", r"(?:ok|okay|k|got it|understood|great|cool|nice|perfect|alright|all right|fine|good|awesome|super|noted)"),
)
_COMPILED = [(name, re.compile(rx + r"\Z")) for name, rx in _PATTERNS]
_LEADING_GREETING = re.compile(r"^\s*(?:h+i+|hel+o+|he+y+|namaste|good (?:morning|afternoon|evening))" + _ADDRESS
                               + r"\s*[,!.:-]+\s*", re.I)
# strongest first: "hello, thanks, what can you do" is answered as help
_PRIORITY = ("access", "help", "who", "how", "bye", "thanks", "greet", "ack")


def _clean(text: str) -> str:
    text = text.lower().replace("’", "'")
    return " ".join(re.sub(r"[^a-z' ]+", " ", text).split())


def detect(message: str) -> Optional[str]:
    """The kind of small talk, or None if the message has anything else in it."""
    if len(message) > 90 or re.search(r"\d", message):
        return None
    found = []
    for piece in re.split(r"[,.!?;:\n]+|\band\b", message):
        part = _clean(piece)
        if not part:
            continue
        kind = next((name for name, rx in _COMPILED if rx.match(part)), None)
        if kind is None:
            return None
        found.append(kind)
    return min(found, key=_PRIORITY.index) if found else None


def without_greeting(message: str) -> str:
    """"Hello, what is X?" -> "what is X?" (so the greeting does not blur the search)."""
    rest = _LEADING_GREETING.sub("", message, count=1).strip()
    return rest if len(rest) >= 3 else message


def first_name(full_name: Optional[str], username: str) -> str:
    if not full_name:
        return username
    words = full_name.split()
    if words[0].rstrip(".").lower() in ("dr", "mr", "mrs", "ms", "prof", "shri", "smt"):
        # "Dr. Meera Rao" is addressed as "Dr. Rao"
        return f"{words[0]} {words[-1]}" if len(words) > 1 else full_name
    return words[0]


def access_summary(role: str, p: Mapping[str, str], unit: Optional[str], dept: Optional[str]) -> str:
    shared = "anything shared with you through a grant or a joint project"
    wider = (f"Beyond that you can read {p['level_public']} content, {p['level_cluster']} and {p['level_lab']} content "
             f"meant for your part of the organisation, and {shared}.")
    if role == "hq":
        return f"As {p['role_hq']} you can read everything in {p['org_name']}."
    if role == "director":
        return f"You can read everything in every {p['unit_department'].lower()} under {unit}. {wider}"
    if role == "hod":
        return f"You can read everything in {dept}, including {p['level_confidential']} content. {wider}"
    return (f"In {dept} you can read content up to {p['level_internal']} level; {p['level_confidential']} content only "
            f"for projects you lead or are cleared for. {wider}")


def reply(kind: str, *, name: str, role: str, profile: Mapping[str, str], unit: Optional[str],
          dept: Optional[str]) -> str:
    org = profile["org_short_name"]
    if kind == "greet":
        return (f"Hello {name}, I'm {BOT_NAME}. I can answer questions from the {org} documents you are allowed to read, "
                "and show the sources. What would you like to know?")
    if kind == "who":
        return (f"I'm {BOT_NAME}, the assistant in HRAG. The name means the open sky: one wide space where knowledge "
                f"from across {org} comes together. I answer only from what you are allowed to read, and show my sources.")
    if kind == "how":
        return f"I'm working well, thank you for asking, {name}. What can I look up for you?"
    if kind == "thanks":
        return "You're welcome. Ask me anything else whenever you like."
    if kind == "bye":
        return f"Goodbye, {name}. Your conversations stay private to your account."
    if kind == "ack":
        return "Alright. Tell me what you would like to look up next."
    if kind == "access":
        return access_summary(role, profile, unit, dept) + \
            " If something is restricted, I will say so and you can request access."
    return (f"I'm {BOT_NAME}. I answer questions using the {org} documents you are allowed to read.\n\n"
            "- Ask in plain language, for example about a project's results, budget, risks or timeline.\n"
            "- Ask about the organisation, for example \"list all projects\" or \"who heads my department?\".\n"
            "- Every answer cites its sources; click one to open the passage.\n"
            "- If the information exists but you may not see it, I say it is restricted and you can request access.\n"
            "- Ask \"what can I see?\" to check your access.")
