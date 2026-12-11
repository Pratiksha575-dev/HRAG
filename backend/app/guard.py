"""Output guard: last line of defence on the model's answer. Pure functions, no DB.

The primary protection is that the model never receives unauthorised text. This guard additionally
refuses answers containing figures, ids, e-mail addresses or URLs that do not occur in the
authorised sources (or the user's own question), and strips citation markers that point nowhere."""
from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from typing import List

from . import claims

CITE = re.compile(r"\[(\d+)\]")
NUMBER = re.compile(r"(?<![\w.])[$€£]?\d[\d,]*(?:\.\d+)?%?")
IDENT = re.compile(r"\b[A-Za-z]{1,3}\d{5,}\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
URL = re.compile(r"https?://[^\s)\]>\"']+")
SOURCE_TAG = re.compile(r"</?source[^>]*>", re.I)
SOURCES_LINE = re.compile(r"^[ \t]*SOURCES:?[ \t]*$", re.M)          # the prompt's own heading, echoed by the model
ECHO_LINE = re.compile(r"^[ \t]*\[\d+\][ \t]*<source[^>]*>.*?</source>[ \t]*$", re.I | re.M)
BLANKS = re.compile(r"\n{3,}")
RUN_ON_BULLET = re.compile(r"(?<=[.!?:\"\]])[ \t]+[-•][ \t]+(?=[A-Z])")      # "…target. - The next point" on one line
# a line holding only "[1]", or "[1] some_file.pdf": the sources are listed under the answer anyway
CITE_ONLY_LINE = re.compile(r"^[ \t]*(?:[-*•][ \t]*)?(?:\[\d+\][ \t,.:]*(?:\S+\.(?:pdf|docx|txt|md|csv|log))?[ \t,.]*)+$",
                            re.M | re.I)
_CANNOT_FIND = re.compile(r"(?:could not|couldn't|cannot|can't|unable to) find|"
                          r"\bi (?:have|found) no (?:\w+ )?information|\bi (?:do not|don't) have (?:any )?information|"
                          r"^there is no (?:information|mention|details?) (?:on|about|regarding|of)|"
                          r"(?:sources?|documents?)(?: provided)? (?:do|does) not (?:contain|mention|provide|include)", re.I)
_CONTRAST = re.compile(r"\b(?:but|however|although|though|except|instead)\b", re.I)
_NOT_THERE = re.compile(r"^no[.!]?$|\b(?:is|are) not (?:mentioned|stated|specified|provided|available|given|included) in "
                        r"(?:the |these |any )?(?:available |provided )?(?:documents?|sources?)|"
                        r"\b(?:no|not any) information (?:about|on|regarding)\b", re.I)
# "No programming language is specified", "The report does not mention ...": a line saying the sources are silent
_DENIAL = re.compile(r"^no\b[^.]*\b(?:is|are|was|were) (?:\w+ )?(?:mentioned|specified|stated)\b|"
                     r"^no (?:\w+ )?(?:information|details?) (?:is|are) (?:\w+ )?(?:available|provided|given|found)\b|"
                     r"^(?:the )?(?:\w+ ){0,2}(?:documents?|sources?|reports?|briefs?) (?:does|do) not (?:\w+ )?"
                     r"(?:mention|specify|provide|state|include|give|say)\b", re.I)
_NAME = re.compile(r"\b[A-Z][a-z]+[A-Z][A-Za-z]*\b|\b[A-Z][a-z]{3,}\b")          # "PyTorch" as well as "Python"
# cause and effect is where a small model joins two true facts into a false statement
_CAUSE = re.compile(r"\b(?:result(?:s|ed|ing)? in|lead(?:s|ing)? to|led to|caus(?:es|ed|ing)|due to|because|"
                    r"as a result|thanks to|therefore|thereby|which (?:means|meant))\b", re.I)
# claiming how something turned out against a target: a small model reads "keep the cost below X" as "the cost exceeds X"
_OUTCOME = re.compile(r"\b(?:exceed\w*|surpass\w*|overshoot\w*|overshot|f(?:ell|alls?|alling) short|"
                      r"(?:meets?|met|miss(?:es|ed|ing)?) (?:the |its |their )?(?:[\w-]+ ){0,2}(?:targets?|goals?|deadlines?)|"
                      r"(?:ahead of|behind) schedule|(?:over|under) budget)\b", re.I)
# "the cost is above INR 9 lakh", written from "keep the cost below INR 9 lakh": the word of comparison must be stated
_COMPARED = re.compile(r"\b(?:is|are|was|were|stands?|stood|remain(?:s|ed)?) (?:well |just )?(above|below|over|under|"
                       r"more than|less than|higher than|lower than)\b", re.I)
# "No farmers have bought the kit": that something is absent or never happened is a claim like any other
_ABSENCE = re.compile(r"^(?:no (?!longer\b)\w|none of\b)", re.I)
_NEGATIVE = re.compile(r"\b(?:no|not|none|never|without|nil|zero)\b", re.I)
EMPTY_POINT = re.compile(r"^[ \t]*[-*•][ \t]*(?:\n|\Z)", re.M)
_VERDICT = re.compile(r"\b(?:notabl[ey]|noteworthy|impressive|remarkabl[ey]|promising|significant(?:ly)?|"
                      r"high level of|varying degrees|well within)\b", re.I)
_NOTHING_FURTHER = re.compile(r"^no (?:further|other|additional|more) (?:details?|information)\b", re.I)
_NOTHING_MORE = re.compile(r"\bnot\b.*\b(?:further details?|next steps?|related to (?:this|it|that))\b|"
                           r"\b(?:further details?|next steps?)\b.*\bnot\b|" + _NOTHING_FURTHER.pattern, re.I)
_COMMON = frozenset("the and that this with for from was were are has have had its their which also into than then "
                    "been being will would can could may might about over under per all any more most other such "
                    "result results resulted resulting lead leads leading led cause causes caused causing due because "
                    "therefore thereby thanks means meant".split())
_POINTING = frozenset("it its this that the a an".split())          # they do not make a repeated point new
_NO_NEWS = frozenset("it its this that the an is are was were of for percent specific exact time period".split())   # nor these ("a" can name a row)
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")
# the words of "No information on X is available in the documents" that are not X
_DENIAL_WORDS = frozenset(
    "no not any none information details detail further specific exact about on regarding of is are was were be been "
    "available provided given found mentioned stated specified included the a an in these this that those it its "
    "documents document sources source reports report does do did mention specify provide state include give say could "
    "couldn find cannot can unable i m have has there contain contains me you your for to".split())
_LASTING = frozenset("life long duration length period".split())             # answered by "... lasted 31 days"
_DURATION = re.compile(r"\d[\d,.]*[ -]?(?:seconds?|minutes?|hours?|days?|weeks?|months?|years?)\b", re.I)
TRIMMED_NOTE = "(Please note: I have left out a figure that I could not find written in your documents.)"
APOLOGY = re.compile(r"^(?:i(?: a|['’])m )?(?:very |really )?sorry\b[,.!]?\s*(?:but\s+)?", re.I)


# a reply that goes on to say something must not open with the curt "No," of the model's refusal signal
CURT_NO = re.compile(r"^\s*no, (?=i (?:could not|couldn't) find)", re.I)


def strip_markup(text: str) -> str:
    """Small models sometimes echo the prompt's <source> markup; it is never part of a real answer."""
    text = ECHO_LINE.sub("", text)
    text = SOURCES_LINE.sub("", text)
    text = SOURCE_TAG.sub("", text)
    text = html.unescape(text)                      # the sources are shown to the model escaped ("->" is "-&gt;"); it copies that
    text = SOURCE_TAG.sub("", text)                 # an escaped tag the model wrote must not turn into a real one
    text = CITE_ONLY_LINE.sub("", text)
    text = RUN_ON_BULLET.sub("\n- ", text)
    text = EMPTY_POINT.sub("", text)
    return CURT_NO.sub("", BLANKS.sub("\n\n", _without_repeats(text)).strip())


def _without_repeats(text: str) -> str:
    """Drop a long line the model has already written word for word, a point that only says again, in the same words,
    part of an earlier line ("It is a desktop application that ..." right under that very sentence), and a point that
    is just an earlier sentence once more, however short."""
    seen, said, whole, kept, bags = set(), [], set(), [], []
    for line in text.split("\n"):
        key = " ".join(CITE.sub(" ", line).lower().split()).strip(" -*•.")
        if len(key) > 60 and key in seen:
            continue
        words = [w for w in re.findall(r"[a-z0-9]+(?:\.\d+)?", key) if w not in _POINTING]
        run = f" {' '.join(words)} "
        point = re.match(r"\s*[-*•]\s", line)
        if point and ((len(words) >= 6 and any(run in earlier for earlier in said)) or (len(words) >= 3 and run in whole)):
            continue
        bag = {w for w in re.findall(r"[a-z0-9]+(?:\.\d+)?", key) if w not in _NO_NEWS}
        if point and len(bag) >= 3 and any(bag <= earlier for earlier in bags):
            continue
        bags.append(bag)
        if not point:
            for sentence in SENTENCE_END.split(line):
                own = re.findall(r"[a-z0-9]+(?:\.\d+)?", CITE.sub(" ", sentence).lower())
                whole.add(f" {' '.join(w for w in own if w not in _POINTING)} ")
        seen.add(key)
        said.append(run)
        kept.append(line)
    return "\n".join(kept)


def _denials(lines: List[str]) -> int:
    """How many sentences say the sources are silent about something the reply has not just told. Not counted: a remark
    that there is nothing further, and a line denying what an earlier sentence told together with a figure (a small
    model gives the price asked for and then "no information on the price is available")."""
    count, told = 0, []
    for sentence in (s for line in lines for s in SENTENCE_END.split(line)):
        bare = sentence.strip(" -*•\t")
        if _DENIAL.search(bare):
            count += not (_NOTHING_FURTHER.search(bare) or _contradicts(bare, told))
        elif any(_significant(tok) for tok in _numbers(bare)):
            told.append(bare)
    return count


def is_non_answer(text: str) -> bool:
    """True when the reply opens by saying the sources do not have the answer and then offers nothing: no "but ..."
    and no figures in whatever follows (small models like to pad such a reply with several lines). Also true when two
    or more lines say the sources are silent, whatever the reply claimed first: a small model will assert an answer
    and then admit, line after line, that there is none."""
    lines = [x for x in (CITE.sub("", line).strip(" -*•\t.\"") for line in strip_markup(text or "").split("\n")) if x]
    # a polite opening ("I'm sorry, but ...") is not the content, and its "but" is not a contrast
    lines = [x for x in (APOLOGY.sub("", line) for line in lines) if x]
    if not lines:
        return False
    if _denials(lines) >= 2:
        return True
    first = lines[0]
    # "No farmers have bought the kit." followed by "No information is available about that": the second line is true
    if (_ABSENCE.search(first) and any(_DENIAL.search(x) or _CANNOT_FIND.search(x) for x in lines[1:])
            and not any(re.search(r"\d", x) for x in lines)):
        return True
    # "The report does not mention delays; the pilot finished on time" goes on to say something, so it is an answer
    says_no = bool(_CANNOT_FIND.search(first)) or (
        bool(_NOT_THERE.search(first) or _DENIAL.search(first)) and ";" not in first and not re.search(r"\d", first))
    return says_no and not _CONTRAST.search(first) and not any(_CONTRAST.match(x) or re.search(r"\d", x)
                                                              for x in lines[1:])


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
    unverified = {tok for tok in _numbers(cleaned) if _significant(tok) and tok not in allowed_numbers}
    reasons += [f"figure not in sources: {tok}" for tok in sorted(unverified)]
    low_src = source_text.lower()
    for rx, label in ((IDENT, "identifier"), (EMAIL, "e-mail"), (URL, "url")):
        for m in rx.finditer(cleaned):
            if m.group(0).lower() not in low_src:
                reasons.append(f"{label} not in sources: {m.group(0)}")
    if unverified and len(reasons) == len(unverified):        # figures are the only problem: can the rest stand?
        rest = _without(cleaned, unverified)
        if rest:
            rest, dropped = _supported(rest, source_text)
            if rest:
                return GuardResult(True, f"{rest}\n\n{TRIMMED_NOTE}", reasons + dropped)
    if reasons:
        return GuardResult(False, cleaned, reasons)
    kept, dropped = _supported(cleaned, source_text)
    if cleaned and not kept:
        return GuardResult(False, cleaned, dropped)
    return GuardResult(True, kept, dropped)


# "**Money**", "Results:", "## Next steps": a heading line of an explanation
_HEADING = re.compile(r"^\s*(?:#{1,4}\s+.+|\*\*[^*]+\*\*:?|[A-Z][A-Za-z ,&]{2,40}[:?]?)\s*$")
_EMPTY_PART = re.compile(r"\b(?:no (?:\w+ ){0,3}(?:information|details?|mention|data) (?:is|are|was|were )?|"
                         r"(?:is|are|was|were) not (?:provided|mentioned|stated|given|specified|discussed)|"
                         r"(?:does|do) not (?:\w+ )?(?:provide|mention|state|give|specify|discuss|contain))", re.I)


# small models often write the part's name as a point ("- Results")
_NAMED_PART = re.compile(r"^\s*(?:[-*•]\s+)?(what was done|results|money|risks(?: and open points)?|next steps|in common|"
                         r"differences)\s*[?:]?\s*$", re.I)


def _without_empty_parts(lines: List[str]) -> List[str]:
    """Headings with nothing left under them go."""
    out: List[str] = []
    waiting = None
    for line in lines:
        named = _NAMED_PART.match(line)
        if named:
            line = f"**{named.group(1)[0].upper()}{named.group(1)[1:]}**"
        if _HEADING.match(line) and not re.match(r"\s*[-*•]\s", line):
            waiting = line
            continue
        if line.strip() and waiting is not None:
            out += [""] + [waiting] if out else [waiting]
            waiting = None
        out.append(line)
    return out


# what a small model adds of its own when asked for its own words: conclusions, and which way a figure went
_OWN_CONCLUSION = re.compile(r"\b(?:suggest(?:s|ing)?|indicat(?:es|ing)|impl(?:ies|ying)|highlight(?:s|ed)? the importance|"
                             r"comprehensive understanding|critical (?:component|role|part)|part of a larger)\b", re.I)
_UP = re.compile(r"\b(?:increas\w+|rose|rises?|rising|grew|grows?|growing|improv\w+|gain(?:ed|s)?)\b", re.I)
_DOWN = re.compile(r"\b(?:decreas\w+|fell|falls?|falling|drop(?:ped|s|ping)?|declin\w+|reduc\w+|lost|deteriorat\w+)\b",
                   re.I)
_FROM_TO = re.compile(r"\bfrom\s+(\d+(?:\.\d+)?)\D{0,20}?\bto\s+(\d+(?:\.\d+)?)", re.I)


_ANY_SUBJECT = {"time", "day", "days", "stage", "mater", "value", "resul", "study", "trial", "test", "each", "every",
                "speci", "sampl", "coati", "perfo"}


def _unfounded(sentence: str, sources: List[str], settled: bool = False) -> str:
    """Why a sentence of a summary says more than the files do, or ""."""
    if _wrong_way(sentence):
        return "figures compared the wrong way round"
    found = _OWN_CONCLUSION.search(sentence)
    if found and not any(found.group(0).lower() in s.lower() for s in sources):
        return "a conclusion of its own"
    if settled:                                      # a table has already shown which way each figure went
        return ""
    for way, up in ((_UP, True), (_DOWN, False)):
        if not way.search(sentence):
            continue
        pair = _FROM_TO.search(sentence)
        if pair:                                     # the figures themselves show which way it went
            if (float(pair.group(2)) > float(pair.group(1))) != up:
                return "a change the wrong way round"
            continue
        about = _words(sentence) - _ANY_SUBJECT          # "over time" is no evidence about hardness
        if not any(way.search(s) and about & _words(s) for s in sources):
            return "a change the files do not state"
    return ""


def check_summary(answer: str, source_text: str, n_sources: int) -> GuardResult:
    """For an explanation or summary, which is meant to be in the model's own words: citations must point somewhere,
    and a sentence holding a figure, id, e-mail or URL that the passages do not hold is left out. (The word-for-word
    checks of check_answer would delete most of an honest paraphrase.) So is a conclusion of the model's own, or an
    "increased"/"decreased" that no passage states and no figures in the sentence show. So are the lines a small model writes to say that
    a part has nothing in it, with the heading over them."""
    reasons: List[str] = []

    def bad_cite(m: "re.Match") -> str:
        if 1 <= int(m.group(1)) <= n_sources:
            return m.group(0)
        reasons.append(f"invalid citation [{m.group(1)}]")
        return ""
    cleaned = CITE.sub(bad_cite, strip_markup(answer)).strip()
    allowed, low = _numbers(source_text), source_text.lower()
    said = SENTENCE_END.split(source_text.replace("\n", " "))
    found = claims.read([source_text])
    out = []
    for line in cleaned.split("\n"):
        good = []
        for sentence in SENTENCE_END.split(line):
            sentence, settled = claims.directions(sentence, found)
            # stricter than for a short answer: any figure of two digits or more has to be in the passages
            wrong = [t for t in _numbers(sentence) if (len(re.sub(r"\D", "", t)) >= 2 or "." in t) and t not in allowed]
            wrong += [m.group(0) for rx in (IDENT, EMAIL, URL) for m in rx.finditer(sentence)
                      if m.group(0).lower() not in low]
            if wrong:
                reasons.append("not in the sources: " + ", ".join(sorted(wrong)))
            elif _EMPTY_PART.search(sentence) and not re.search(r"\d", sentence):
                continue
            elif claims.wrong_extreme(sentence, found):
                reasons.append("not the highest or lowest in the files")
            elif _unfounded(sentence, said, settled):
                reasons.append(_unfounded(sentence, said, settled))
            else:
                good.append(sentence)
        if good or not line.strip():
            out.append(" ".join(good))
    kept = BLANKS.sub("\n\n", "\n".join(_without_empty_parts(out))).strip()
    return GuardResult(bool(kept), kept or cleaned, reasons)


def _words(text: str) -> set:
    found = re.findall(r"[a-z0-9]+", CITE.sub(" ", text).lower())
    return {w[:5] for w in found if (len(w) > 2 or w.isdigit()) and w not in _COMMON}


def _contradicts(sentence: str, said: list) -> bool:
    """"The battery lasted 31 days. ... No information on the battery life is available": a line saying the documents
    are silent about something an earlier sentence of the same reply has just told. Every word of what is said to be
    missing must be in one such sentence, so "no information on the battery cost" stays."""
    bare = CITE.sub(" ", sentence).strip(" -*•\t\"")
    if not (_DENIAL.search(bare) or _NOT_THERE.search(bare) or _CANNOT_FIND.search(bare)):
        return False
    if re.search(r"\d", bare) or ";" in bare or _CONTRAST.search(bare) or not said:
        return False
    missing = [w for w in re.findall(r"[a-z]+", bare.lower()) if len(w) > 2 and w not in _DENIAL_WORDS]
    for earlier in said:
        has, timed = _words(earlier), _DURATION.search(earlier)
        if all(w[:5] in has or (timed and w in _LASTING) for w in missing):
            return True                                    # nothing named at all ("no information is available") too
    return False


# "510 C, which was also above 540 C": two figures of one unit in one sentence, compared the wrong way round
_AGAINST = re.compile(r"(?<![\w.-])(\d+(?:\.\d+)?)\s*([A-Za-z%]+)\b[^\d]{0,30}?"
                      r"\b(above|below|higher than|lower than|more than|less than)\s+(\d+(?:\.\d+)?)\s*([A-Za-z%]+)")


def _wrong_way(sentence: str) -> bool:
    for first, unit, word, second, other in _AGAINST.findall(sentence):
        if unit == other and float(first) != float(second) and \
                (float(first) > float(second)) != (word in ("above", "higher than", "more than")):
            return True
    return False


def _supported(text: str, source_text: str):
    """The answer without the sentences it cannot stand behind, and why each went. These go: one using a name the
    sources never mention; a cause or effect that no single source sentence states; a target said to be exceeded, met
    or missed, or something said to be above or below, where no single source sentence says so; a statement that there
    is or was none of something, likewise; praise or a verdict in words the sources never use (the opening sentence is
    left); and remarks that there are no further details. This catches those patterns only; it cannot tell that a
    sentence misreads its source in other ways. A line saying the documents are silent about what the reply has just
    told goes too."""
    sentences = [x for line in source_text.split("\n") for x in SENTENCE_END.split(line) if x.strip()]
    stated = [_words(x) for x in sentences]
    low = source_text.lower()
    found = claims.read([source_text])
    out, dropped, first, told = [], [], True, []
    for line in text.split("\n"):
        good = []
        for sentence in SENTENCE_END.split(line):
            if not sentence.strip():
                continue
            sentence = claims.directions(sentence, found)[0]
            why = "not the highest or lowest in the files" if claims.wrong_extreme(sentence, found) else None
            # a capitalised word inside a sentence that no source (nor the question) contains: an invented name
            inside = CITE.sub(" ", sentence).strip(" -*•\t").split(" ", 1)
            if not why and any(m.group(0).lower() not in low
                               for m in _NAME.finditer(inside[1] if len(inside) > 1 else "")):
                why = "name not in the sources"
            if not why and _CAUSE.search(sentence):
                mine = _words(sentence)
                if mine and max((len(mine & s) / len(mine) for s in stated), default=0.0) < 0.7:
                    why = "cause or effect not stated in the sources"
            outcome = _OUTCOME.search(sentence)
            if not why and outcome:
                mine, verb = _words(sentence), outcome.group(0).lower()[:4]
                if not any(verb in x.lower() and len(mine & w) / len(mine) >= 0.6 for x, w in zip(sentences, stated)):
                    why = "outcome not stated in the sources"
            compared = _COMPARED.search(sentence)
            if not why and _wrong_way(sentence):
                why = "figures compared the wrong way round"
            if not why and compared:
                mine, word = _words(sentence), compared.group(1).lower()
                if not any(word in x.lower() and len(mine & w) / len(mine) >= 0.6 for x, w in zip(sentences, stated)):
                    why = "comparison not stated in the sources"
            bare = CITE.sub(" ", sentence).strip(" -*•\t\"")
            if not why and _ABSENCE.search(bare) and not (_DENIAL.search(bare) or _CANNOT_FIND.search(bare)
                                                          or _NOT_THERE.search(bare)):
                mine = _words(sentence)
                if mine and not any(_NEGATIVE.search(x) and len(mine & w) / len(mine) >= 0.7
                                    for x, w in zip(sentences, stated)):
                    why = "absence not stated in the sources"
            if not why and not first:
                if any(m.group(0).lower() not in low for m in _VERDICT.finditer(sentence)):
                    why = "opinion not in the sources"
                elif _NOTHING_MORE.search(sentence):
                    why = "remark about missing details"
                elif _contradicts(sentence, told):
                    why = "says an answer just given is missing"
            if why:
                dropped.append(why)
            else:
                good.append(sentence)
                if not (_DENIAL.search(bare) or _NOT_THERE.search(bare) or _CANNOT_FIND.search(bare)):
                    told.append(bare)
            first = False
        if good:
            lead = re.match(r"\s*[-*•]\s+", line)
            joined = " ".join(good)
            out.append(lead.group(0) + joined if lead and not re.match(r"\s*[-*•]\s+", joined) else joined)
        elif not line.strip():
            out.append(line)
    text, tail = _without_silences(BLANKS.sub("\n\n", "\n".join(out)).strip())
    return text, dropped + tail


def _without_silences(text: str):
    """An answer followed by two or more lines saying what the documents do not say ("the exact dates are not
    specified", "the duration is not mentioned"): those lines go. One such remark stays, as it may answer part of the
    question."""
    def silent(x: str) -> bool:
        bare = CITE.sub(" ", x).strip(" -*•\t")
        if re.search(r"\d", bare) or _CONTRAST.search(bare):
            return False
        return bool(_DENIAL.search(bare) or _NOT_THERE.search(bare) or _EMPTY_PART.search(bare))
    lines = [SENTENCE_END.split(line) for line in text.split("\n")]
    flat = [x for parts in lines for x in parts if x.strip()]
    if not flat or silent(flat[0]) or sum(map(silent, flat)) < 2:
        return text, []
    out = []
    for parts in lines:
        good = [x for x in parts if not silent(x)]
        if "".join(good).strip():
            out.append(" ".join(good))
        elif not "".join(parts).strip():
            out.append("")
    return BLANKS.sub("\n\n", "\n".join(out)).strip(), ["remarks about what the files do not say"] * sum(map(silent, flat))


def _significant(tok: str) -> bool:
    return len(re.sub(r"\D", "", tok)) >= 3 or "." in tok         # ignore 1-2 digit prose numbers


def _without(text: str, bad: set) -> str:
    """The answer minus every sentence holding an unverified figure, or "" (then the whole draft is withheld) if less
    would remain than is removed, or only as much while the opening sentence, the answer itself, is among the removed."""
    kept_lines, kept, dropped = [], 0, 0
    opening = next((s for line in text.split("\n") for s in SENTENCE_END.split(line) if s.strip()), "")
    opens_well = not (_numbers(opening) & bad)
    for line in text.split("\n"):
        parts = SENTENCE_END.split(line)
        good = [s for s in parts if not (_numbers(s) & bad)]
        kept += sum(1 for s in good if s.strip())
        dropped += len(parts) - len(good)
        if good or not line.strip():
            kept_lines.append(" ".join(good))
    rest = BLANKS.sub("\n\n", "\n".join(kept_lines)).strip()
    return rest if kept >= 2 and (kept > dropped or (opens_well and kept == dropped)) else ""
