"""Weeks that pass at once (decision 393).

"I study until the holidays", "I work at the harbour for three weeks", "Skip ahead to the exams": the player's own words let
time pass, and the code reckons what it brings: lessons, marks and skills, money, the realms, appointments. It stops where
something needs the player. The storyteller only sums up what the code has settled.

First half: what the words mean (`meant`). Second half: what the time brings (`pass_by`, asked for by `resolve`).
"""

import random
import re
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass

from valar import climate, drift, graduation, hearing, resolve, rules, schedule
from valar.content import Content
from valar.models import (AddFormula, AddMark, AdjustFormula, AdjustSkill, AdvanceTime, EnterLocation, GrantAttributePoints, LetPass,
                          Rest, SetBurn, SetCharge, SetFollows, WeeksPassed)
from valar.said import SPEECH
from valar.ui import u

# --- what may be changed in the engine room ---
MOST = 336  # days that pass at once, at most
CALLED = 25  # percent of the lessons in which the character is called on and has to show what they can do
HARDER = 2  # every so many school years the lessons ask one step more
STUDY, IDLE = 2, -5  # what the effort counts for when they are called on
PRACTICE = 20  # the experience a good week of practice brings to the skill they name

NOTE = "Author's note: "  # as webview.AUTHOR_NOTE writes it (275)
MONTH = 28  # the academy's year has twelve such months
EARLY = 30  # minutes before something that is on today
LEVELS = ("DIFF-03", "DIFF-04", "DIFF-05")  # what a lesson asks, by school year

# --- first half: the words ---

_NUMBERS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
            "eleven": 11, "twelve": 12, "a few": 3, "few": 3, "a couple of": 2, "a couple": 2, "couple of": 2, "couple": 2, "some": 3,
            "several": 4, "many": 6, "another": 1, "half a": 0.5}
_DAYS = {"night": 1, "day": 1, "week": 7, "fortnight": 14, "month": MONTH, "year": 336}


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


_NUMBER = r"(?:\d{1,3}|half\s+an?|(?:a\s+)?(?:few|couple(?:\s+of)?)|" + "|".join(k for k in _NUMBERS if " " not in k and k not in ("few", "couple")) + ")"
_AMOUNT = (rf"(?:about\s+|around\s+|at\s+least\s+)?(?:(?:the|these|this|my)\s+)?(?:(?P<next>next|coming|following)\s+)?(?:(?P<n>{_NUMBER})\s+)?"
           r"(?:(?P<whole>whole|entire|full|more|long|quiet|other)\s+)?(?P<unit>night|day|week|fortnight|month|year)(?P<s>s?)\b"
           r"(?!['’]s?\b|\s+(?:ago|old|from\s+now|away|earlier|before)\b|-)")
_HOLIDAYS = r"(?:(?P<which>summer|winter|spring)\s+)?(?:holidays?|breaks?|vacations?)"
_SEASON = r"(?P<season>spring|summer|autumn|fall|winter)"
_WEEKDAY = r"(?:(?:next|this|coming)\s+)?(?P<weekday>monday|tuesday|wednesday|thursday|friday|saturday|sunday)"
_END = r"(?:(?:the\s+)?(?P<end>end|close|last\s+day)\s+of\s+)"
_START = r"(?:(?:the\s+)?(?:start|beginning|first\s+day)\s+of\s+)"
_TARGET = (rf"(?:(?:right|just|shortly)\s+)?(?:(?:the\s+)?(?:morning|day|eve|evening|hour)\s+of\s+)?(?:{_END}|{_START}|after\s+|before\s+)?(?:(?:the|my|our|this)\s+)?(?:next\s+|coming\s+)?(?:"
           rf"(?P<holidays>{_HOLIDAYS})|(?P<final>final\s+exam\w*|finals)|(?P<exams>(?:end[- ]of[- ]term\s+)?exam\w*(?:\s+(?:days?|week|time|period))?)"
           rf"|(?P<set>appointment|meeting|hearing|detention|duel)|(?P<term>(?:(?:autumn|winter|summer|school)\s+)?term|classes|lessons|school)|(?P<year>(?:school\s+)?year)|{_SEASON}"
           rf"|(?P<weekend>weekend)|(?P<week>week)|(?P<month>month)|{_WEEKDAY}|day\s+(?P<day>\d{{1,4}}))\b"
           r"(?P<over>\s+(?:is|are|has|have)?\s*(?:over|done|ends?|ended|finished|passed|out))?"
           r"(?P<begins>\s+(?:begins?|starts?|resumes?|comes?|arrives?|(?:is|are)\s+(?:here|back|on)))?")
_PERIOD = (rf"(?P<rest>(?:the\s+)?(?:rest|remainder)\s+of\s+)?(?:(?:the|my|this|these)\s+)?(?:whole\s+|entire\s+)?(?:(?P<holidays>{_HOLIDAYS})|(?P<exams>exams?\b(?:\s+\w+)?)"
           rf"|(?P<term>(?:(?:autumn|winter|summer|school)\s+)?term)|(?P<year>(?:school\s+)?year)|{_SEASON}|(?P<week>week)|(?P<month>month))\b(?!['’])")
_LEAPS = (r"(?:(?:skip|fast[- ]?forward|jump)(?:\s+(?:ahead|forward|on|time|us|me|the\s+(?:story|game|time|clock)|straight|directly|right)){0,3}"
          r"|(?:move|go|leap|cut|push|advance)(?:\s+(?:us|me|the\s+(?:story|game|time|clock)|time))?\s+(?:ahead|forward|on)(?:\s+(?:straight|directly|right))?)")

SKIPS_BY = _rx(rf"\b{_LEAPS}\s+(?:by\s+|for\s+)?{_AMOUNT}")
SKIPS_TO = _rx(rf"\b{_LEAPS}\s+(?:to|until|till)\s+{_TARGET}")
SKIPS_REST = _rx(rf"\b{_LEAPS}\s+(?:over\s+|past\s+)?{_PERIOD}")
LETS = _rx(rf"\blet\s+(?:(?:some|the)\s+time\s*,?\s*)?{_AMOUNT}\s+(?:pass|go)\b")
LETS_TO = _rx(rf"\blet\s+(?:the\s+)?(?:time|days|weeks|months)\s+(?:pass|go\s+by|run)\s+(?:until|till|to)\s+{_TARGET}")
LETS_REST = _rx(rf"\blet\s+{_PERIOD}\s+(?:pass|go)\b")
PASSES = _rx(rf"(?:^|[,.;]\s*|\band\s+){_AMOUNT}\s+(?:pass|passes|(?:go|goes|slip|slips|roll|rolls|fly|flies)\s+by)\b")
LATER = _rx(rf"^\W*{_AMOUNT}\s+later\b")
SPENDS = _rx(rf"\bspend\s+(?:{_AMOUNT})")
SPENDS_REST = _rx(rf"\bspend\s+{_PERIOD}")
LASTS = _rx(rf"\b(?:for|over|during|throughout|through|within)\s+{_AMOUNT}")
STAYS = _rx(rf"\b(?:wait|stay|rest|remain)\s+(?:(?!until|till|for)\w+\s+){{0,3}}?{_AMOUNT}")
UNTIL = _rx(rf"\b(?:until|till|’til|'til)\s+{_TARGET}")
THROUGH = _rx(rf"\b(?:for(?=\s+(?:the\s+)?(?:rest|remainder|whole|entire)\b)|over|through|throughout|during)\s+{_PERIOD}")

# what one goes on doing for weeks; a room is rented for weeks too, and that takes a minute
LIVES = _rx(r"\b(?:stay|live|remain|wait|work|stud(?:y|ies)|learn|train|practi[sc]e|revise|cram|rest|recover|sleep|laze|idle|loaf|relax|attend|help|serve"
            r"|fish|hunt|(?:go|carry|get)\s+on\s+with|(?:go|carry)\s+on|continue|keep\s+(?:\w+ing|at\s+it|my\s+head\s+down|to\s+myself|up)|do\s+(?:nothing|my\s+\w+|odd\s+jobs)"
            r"|take\s+it\s+easy|lie\s+low|nurse|guard|follow\s+(?:my|the|our)\s+(?:lessons|classes|timetable)|skip\s+(?:(?:my|the|all)\s+)*(?:lessons|class(?:es)?|school)"
            r"|go\s+to\s+(?:(?:my|all|the|every)\s+)*(?:class(?:es)?|lessons?|school)|research|brew|exercise|drill|focus|concentrate|devote|hang\s+around|camp|sing"
            r"|play|read|write|toil|labou?r|pass\s+the\s+time|hole\s+up|tend|teach|rule|govern|go\s+about|slack|spend|explore|look\s+after|get\s+(?:to\s+know|better|used\s+to|closer)|befriend|save(?:\s+up)?|earn)\b")
DEALS = _rx(r"\b(?:rent|book|hire|pay|buy|purchase|borrow|lend|order|reserve|sign|swear|offer|invite|sentence|ban|pack|get|need|have|has|give|take|enough"
            r"|bring|carry|store|leave|lock|hide|keep|set|put|owe|ask|tell|say|promise|agree|warn|explain|suggest|beg|remember|dream|think|wonder|(?<!get\sto\s)know|hear|plan"
            r"|hope|intend|mean|decide|consider|threaten|travel|sail|walk|ride|march|journey)\b")
_TALKED = _rx(r"\b(?:ask|tell|say|promise|agree|swear|warn|explain|suggest|offer|invite|beg|remember|dream|think|wonder|(?<!get\sto\s)know|hear|plan|hope|intend|consider|threaten"
              r"|decide|if|whether|would(?!\s+like)|could|might|should|unless|when|not|never|don['’]?t|won['’]?t|can['’]?t|cannot)\b")
_PAST = _rx(r"\b(?:have|has|had|was|were|been|did|spent|studied|worked|stayed|waited|lived|[’']ve)\b")
_OTHERS = _rx(r"\b(?:he|she|they|it|who|you)\s+(?:(?:will|can|must|just|only|has\s+to|have\s+to)\s+)?$")
_BREAK = _rx(r"[,:]|\b(?:and|then|but|so)\b")
_TAIL = _rx(r"(?:^|[\s,;.])(?:and\s+)?(?:then|after\s+that|afterwards|after\s+which)\b[\s,]*(?P<tail>[^\s].*)$")

STUDIES = _rx(r"\b(?:stud(?:y|ying|ies)|learn\w*|train\w*|practi[sc]\w+|revis\w+|cram\w*|drill\w*|exercis\w+|work(?:ing)?\s+(?:hard|on\s+my|at\s+my\s+\w+|(?:through\s+|in\s+)?(?:the|my)\s+(?:primers?|books?|formulas?|notes|library|stacks))|focus\w*|concentrat\w+|devot\w+|improv\w+"
              r"|(?:get|getting|become)\s+better|homework|diligent\w*|read(?:ing)?)\b")
IDLES = _rx(r"\b(?:laz\w+|idl\w+|loaf\w*|slack\w*|do(?:ing)?\s+nothing|tak(?:e|ing)\s+it\s+easy|hang(?:ing)?\s+(?:around|out)|party\w*|as\s+little\s+as)\b")
CUTS = _rx(r"\b(?:skip|skipping|cut|cutting|miss|missing|ignore|ignoring|avoid|avoiding|without|no|not\s+(?:go|going)\s+to|never\s+(?:go|going)\s+to)\s+"
           r"(?:(?:my|the|all|every|any|attending|going\s+to|of)\s+)*(?:lessons?|class(?:es)?|school)\b")
THROUGH_ALL = _rx(r"\b(?:whatever\s+(?:happens|comes)|no\s+matter\s+what|(?:do\s*n['’]?t|do\s+not|never|without)\s+stop\w*|ignor\w+\s+(?:everything|all|every|any|my\s+appointments?|the\s+\w+)"
                  r"|let\s+(?:nothing|no\s+one|nobody)\s+(?:stop|disturb)|miss\s+(?:everything|my\s+appointments?))\b")
SCHOOL = _rx(r"\b(?:lessons?|class(?:es)?|school|college|studies|study|academy)\b")
HERE = _rx(r"\b(?:here|inn|tavern|town|village|harbou?r|farm|camp|where\s+I\s+am|road)\b")


@dataclass(frozen=True)
class Wish:
    """What the player's words want of the time."""

    until: int  # the day on whose morning it ends
    effort: str = "usual"  # "study", "usual" or "idle"
    attends: bool = True
    skill: str | None = None  # what they practise, when they say it
    through: bool = False  # whatever comes meanwhile
    tail: str = ""  # what they do afterwards


def meant(text: str, content: Content, day: int, dates: Mapping[str, int] | None = None) -> Wish | None:
    """The time the player's own words let pass, or None: the turn is one like any other. Rather once too seldom than weeks
    gone that nobody wanted: a room rented for a week, a promise to stay for a month and three weeks already spent pass nothing.
    `dates`: the days that are set for the character, "final" (the final examination) and "set" (what is next, 394)."""
    if content.year is None or not content.timetable:
        return None
    said = text.removeprefix(NOTE).lstrip("/ ")
    plain = SPEECH.sub(" ", said)
    for piece in re.finditer(r"[^.!?;\n]+[.!?;\n]*", plain):
        sentence = piece[0]
        found = _named(sentence, content, day, dates or {})
        if found is None:
            continue
        until, end = found
        if until <= day:
            return None
        after = _TAIL.search(plain[piece.start() + end:].strip())
        tail = after["tail"].strip() if after else ""
        own = plain[:len(plain) - len(tail)] if tail else plain
        return Wish(until=until, effort="study" if STUDIES.search(own) else "idle" if IDLES.search(own) or CUTS.search(own) else "usual",
                    attends=CUTS.search(own) is None, skill=_skill(own, content) if STUDIES.search(own) else None,
                    through=THROUGH_ALL.search(own) is not None, tail=tail[:300])
    return None


def _skill(said: str, content: Content) -> str | None:
    """What they practise: a subject by its name, a skill by its own, else as the examiners understand it (392)."""
    plain = said.casefold()
    found = [(plain.find(name.casefold()), skill_id) for name, skill_id in (
        *((entry.what, entry.skill) for entry in content.timetable if entry.skill), *((skill.name, key) for key, skill in rules.SKILLS.items()))
        if re.search(rf"\b{re.escape(name.casefold())}\b", plain)]
    return min(found)[1] if found else graduation.meant(said, content) if content.final else None


def _named(sentence: str, content: Content, day: int, dates: Mapping[str, int]) -> tuple[int, int] | None:
    """The day a sentence lets time pass to, and where in it the words for that end."""
    def _to(match: re.Match, content: Content, day: int) -> int | None:
        mine = "final" if match["final"] or match["exams"] and re.search(r"\bmy\b|examination", match[0], re.IGNORECASE) else "set" if match["set"] else ""
        return dates[mine] + bool(match["over"]) if mine in dates else _day_of(match, content, day)

    asks = sentence.rstrip().endswith("?")
    for pattern, reckon in ((SKIPS_BY, _after), (SKIPS_TO, _to), (LETS_TO, _to), (LETS_REST, _all), (LETS, _after), (SKIPS_REST, _over)):
        # said outright: "Can we skip to the holidays?" too, but no other clause that only speaks of it
        if (match := pattern.search(sentence)) and not re.search(r"\b(?:not|never|don['’]?t|if|whether|ask|tell|says?)\b", sentence[:match.start()], re.IGNORECASE):
            if (until := reckon(match, content, day)) is not None:
                return until, match.end()
    if asks:
        return None
    for pattern, reckon in ((PASSES, _after), (LATER, _after)):
        if (match := pattern.search(sentence)) and (until := reckon(match, content, day)) is not None:
            return until, match.end()
    found = []  # "for the next three weeks until the exams": what comes first
    for pattern, reckon in ((SPENDS, _after), (SPENDS_REST, _over), (UNTIL, _to), (LASTS, _after), (THROUGH, _over), (STAYS, _after)):
        for match in pattern.finditer(sentence):
            until = reckon(match, content, day)
            if until is None or pattern not in (UNTIL, THROUGH, SPENDS_REST) and until - day < 2:  # a day is a day: the turn has its own ways (320, 355)
                continue
            if _goes_on(sentence, match, itself=pattern in (SPENDS, SPENDS_REST, STAYS)):
                found.append((until, match.end()))
    return min(found, default=None)


def _goes_on(sentence: str, match: re.Match, *, itself: bool) -> bool:
    """Whether the time belongs to something the character goes on doing, not to a deal, a promise or a memory."""
    before = sentence[:match.start()]
    clause = before[max((cut.end() for cut in _BREAK.finditer(before)), default=0):]
    if _PAST.search(clause) or _TALKED.search(clause) or _OTHERS.search(clause):
        return False
    if itself:
        return True
    does = [(found.start(), found.end(), kind) for kind, pattern in (("lives", LIVES), ("deals", DEALS)) for found in pattern.finditer(before)]
    if does:
        start, _, kind = max(does, key=lambda one: (one[0], one[1]))
        own = before[max((cut.end() for cut in _BREAK.finditer(before[:start])), default=0):start]
        return kind == "lives" and not (_PAST.search(own) or _TALKED.search(own) or _OTHERS.search(own))
    if before.strip(" ,-–"):  # "I try to befriend Lene over the next few weeks"
        return bool(match.groupdict().get("next"))
    behind = sentence[match.end():]  # "For the next three weeks I study"
    does = [(found.start(), found.end(), kind) for kind, pattern in (("lives", LIVES), ("deals", DEALS)) for found in pattern.finditer(behind)]
    if not does or _PAST.search(behind[:min(does)[0]]) or _OTHERS.search(behind[:min(does)[0]]):
        return bool(match.groupdict().get("next")) and not does and not _PAST.search(behind)
    return min(does, key=lambda one: (one[0], -one[1]))[2] == "lives"


def _after(match: re.Match, content: Content, day: int) -> int | None:
    """"three weeks", "the next few days", "half a year", "a whole term"."""
    word = re.sub(r"\s+", " ", match["n"].casefold()) if match["n"] else ""
    if word:
        many = float(word) if word.isdigit() else _NUMBERS.get(word.replace("half an", "half a"), 1)
    elif match["s"]:
        many = 3  # "for weeks"
    elif match["next"] or match["whole"]:
        many = 1
    else:
        return None if match["unit"].casefold() in ("day", "night") else day + _DAYS[match["unit"].casefold()]
    return day + max(1, round(many * _DAYS[match["unit"].casefold()]))


def _day_of(match: re.Match, content: Content, day: int) -> int | None:
    """The day of "the holidays", "the end of term", "next spring", "Monday", "day 90"."""
    over = bool(match["over"] or match["end"] or re.match(r"\W*\w+\s+(?:right\s+|just\s+|shortly\s+)?after\b", match[0], re.IGNORECASE))
    if match["day"]:
        return int(match["day"])
    if match["weekday"]:
        names = [name.casefold() for name in content.weekdays]
        if (wanted := match["weekday"].casefold()) not in names:
            return None
        return next(d for d in range(day + 1, day + 8) if schedule.weekday(content, d) == names.index(wanted) + 1)
    if match["weekend"]:
        return next(d for d in range(day + 1, day + 8) if schedule.weekday(content, d) == (1 if over else 6))
    if match["week"]:
        return next(d for d in range(day + 1, day + 8) if schedule.weekday(content, d) == 1)
    if match["month"]:
        return day + MONTH - (schedule.year_of(content, day)[1] - 1) % MONTH
    if match["holidays"]:
        return _back(content, day if schedule.term_of(content, day) is None else _free(content, day, match["which"])) if over else _free(content, day, match["which"])
    if match["final"] or match["set"]:
        return None  # no day is set: nothing to wait for
    if match["exams"]:
        first = _first(day, lambda d: schedule.exams(content, d) and not schedule.exams(content, d - 1), content)
        return _free(content, day, None) if over else first
    if match["term"]:
        return _free(content, day, None) if over else _back(content, day)
    if match["year"]:
        if over:
            return _first(day, lambda d: schedule.year_of(content, d)[1] == content.year.terms[-1].last + 1, content)
        return _first(day, lambda d: schedule.year_of(content, d)[1] == 1, content)
    if match["season"]:
        season = "autumn" if match["season"].casefold() == "fall" else match["season"].casefold()
        if over:
            return _first(day, lambda d: climate.season(content, d - 1) == season != climate.season(content, d), content)
        return _first(day, lambda d: climate.season(content, d) == season != climate.season(content, d - 1), content)
    return None


SOON = 14  # "over the holidays" is said of holidays that are on, or that begin within so many days


def _all(match: re.Match, content: Content, day: int) -> int | None:
    """"I let the winter go by": to its end, however far off it still is."""
    return _over(match, content, day, content.year.days)


def _over(match: re.Match, content: Content, day: int, soon: int = SOON) -> int | None:
    """The end of what is on: "the rest of the term", "over the holidays", "through the winter"."""
    if match["holidays"]:
        begins = day if schedule.term_of(content, day) is None else _free(content, day, match["which"])
        return _back(content, begins) if begins - day <= soon else None
    if match["exams"]:
        first = day if schedule.exams(content, day) else _first(day, lambda d: schedule.exams(content, d), content)
        return _free(content, day, None) if first is not None and first - day <= soon else None
    if match["term"]:
        begins = day if schedule.term_of(content, day) is not None else _back(content, day)
        return _free(content, begins, None) if begins - day <= soon else None
    if match["year"]:
        return _first(day, lambda d: schedule.year_of(content, d)[1] == content.year.terms[-1].last + 1, content)
    if match["season"]:
        season = "autumn" if match["season"].casefold() == "fall" else match["season"].casefold()
        begins = day if climate.season(content, day) == season else _first(day, lambda d: climate.season(content, d) == season, content)
        return _first(begins, lambda d: climate.season(content, d) != season, content) if begins is not None and begins - day <= soon else None
    if match["week"]:
        return next(d for d in range(day + 1, day + 8) if schedule.weekday(content, d) == 1)
    return day + MONTH - (schedule.year_of(content, day)[1] - 1) % MONTH


def _first(day: int, fits, content: Content) -> int | None:
    return next((d for d in range(day + 1, day + 2 * content.year.days + 1) if fits(d)), None)


def _free(content: Content, day: int, which: str | None) -> int:
    """The first day of the next holidays, or of those a season names: "the summer holidays" are the last of the school year."""
    begins = lambda d: schedule.term_of(content, d) is None and schedule.term_of(content, d - 1) is not None  # noqa: E731
    if which:
        gaps = [term.last + 1 for term in content.year.terms]
        inside = {"winter": gaps[0], "spring": gaps[min(1, len(gaps) - 1)], "summer": gaps[-1]}[which.casefold()]
        return _first(day, lambda d: schedule.year_of(content, d)[1] == inside, content)
    return _first(day, begins, content)


def _back(content: Content, day: int) -> int:
    """The first day of the next term."""
    return _first(day, lambda d: schedule.term_of(content, d) is not None and schedule.term_of(content, d - 1) is None, content)


# --- second half: what the time brings ---


@dataclass(frozen=True)
class Halt:
    """What needs the player: the day it does, and in words why."""

    day: int
    why: str
    start: int | None = None  # the minute of the day, for something that is on today


def halts(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, first: int, minute: int, last: int) -> list[Halt]:
    """What is known beforehand and falls into this time."""
    found = []
    for row in conn.execute("SELECT day, start, what, location_id FROM appointment WHERE campaign_id = ? AND player_id = ? AND status = 'open'",
                            (campaign_id, player_id)):
        if first <= row["day"] <= last and (row["day"] > first or row["start"] >= minute):
            place = content.locations[row["location_id"]].name if row["location_id"] in content.locations else ""
            found.append(Halt(row["day"], u("{what}: today at {time}, {place}", what=row["what"], time=f"{row['start'] // 60:02d}:{row['start'] % 60:02d}",
                                            place=place), row["start"]))
    letters = conn.execute("SELECT name, day, until_day FROM offer WHERE campaign_id = ? AND player_id = ? AND status = 'open' ORDER BY day",
                           (campaign_id, player_id)).fetchall()
    for row in letters:
        found.append(Halt(row["day"], u("a letter from {name}", name=row["name"])))
        if row["until_day"] and row["day"] < row["until_day"]:
            found.append(Halt(row["until_day"], u("the last day to answer {name}", name=row["name"])))
    player = conn.execute("SELECT circle, location_id FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    if content.circles and player["circle"] is None and not content.away(player["location_id"]) and hearing.enrolled(conn, campaign_id, player_id):
        # the Trial is played, not skipped (254, 289); without a Circle there is no bed at the college to wait in
        trial = next((entry for entry in schedule.on_day(content, first) if entry.day and entry.kind == "event" and entry.who == "everyone"
                      and schedule.minute_of(entry.end) > minute), None)
        found.append(Halt(first, u("{what}: today at {time}, {place}", what=trial.what, time=trial.start, place=content.locations[trial.location_id].name),
                          schedule.minute_of(trial.start)) if trial is not None else Halt(
            first, u("you have no Circle yet, and so no bed of your own at the college"), minute))
    now = graduation.schooling(conn, campaign_id, player_id, content, first)
    if now.bed_until and now.service is None and not content.away(player["location_id"]):  # who lives and works elsewhere has left it (394)
        found.append(Halt(now.bed_until, u("the last day of your bed and board at the college")))
    found += [Halt(row["due_day"], u("the day your debt to {name} is due", name=row["name"])) for row in conn.execute(
        "SELECT d.due_day, n.name FROM debt d JOIN npc n ON n.campaign_id = d.campaign_id AND n.npc_id = d.npc_id"
        " WHERE d.campaign_id = ? AND d.player_id = ? AND d.owed > 0 AND d.pressed = 0", (campaign_id, player_id))]
    return [halt for halt in found if first < halt.day <= last or halt.day == first and halt.start is not None]


def _broken_into(conn: sqlite3.Connection, campaign_id: str, name: str, content: Content, location_id: str, days: list) -> Halt | None:
    """The first day on which something begins that a ruler has to answer, or a war where the character is."""
    here = drift.home(drift.realm_at(content, location_id))
    world = drift.load(conn, campaign_id)
    for change in days:
        if words := drift.word_to_the_ruler(conn, campaign_id, name, change.world):
            return Halt(change.day, " ".join(words))
        for happening in change.world.happenings if change.world else ():
            if happening.kind == "war" and happening.ended is None and here in (happening.realm, happening.other):
                return Halt(change.day, drift.told(world, drift.Happening(**happening.model_dump())))
    return None


def _wakes(content: Content) -> int:
    wake = rules.WAKE_MINUTE_OF_DAY
    return schedule.minute_of(content.curfew[1]) if content.curfew is not None and schedule.curfew(content, wake) else wake


def pass_by(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: LetPass, content: Content):
    """The effects of the time that passes. Whatever a midnight brings the resolver adds as for every turn."""
    player = conn.execute("SELECT name, location_id, circle, burn FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    if player is None:
        return resolve.Rejected("unknown_player", "There is no such character.")
    key = (conn, campaign_id, player_id)
    if hearing.in_session(*key, content) or graduation.in_session(*key, content) or conn.execute(
            "SELECT 1 FROM duel WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone():
        return resolve.Rejected("no_time_now", u("Something is on that needs you now."))
    now = resolve._game_minutes(conn, campaign_id)
    first, minute = rules.clock(now, content.start_minute_of_day)
    if action.until_day <= first:
        return resolve.Rejected("no_time_now", u("That day is past."))
    last, why = min(action.until_day, first + MOST), ""
    if last < action.until_day:
        why = u("as much as can pass at once")
    if not action.through and (known := halts(*key, content, first, minute, last)):
        halt = min(known, key=lambda one: (one.day, one.start or 0))
        if halt.day == first:  # something today still: they are ready for it, and no night passes
            early = halt.start - EARLY - minute
            if early <= 0:
                return resolve.Rejected("no_time_now", halt.why)
            return resolve.Accepted([AdvanceTime(minutes=early), WeeksPassed(since=first, day=first, asked=action.until_day, why=halt.why)])
        last, why = halt.day, halt.why
    until = lambda d: (d - 1) * rules.MINUTES_PER_DAY + _wakes(content) - content.start_minute_of_day - now  # noqa: E731
    if not action.through:
        days = resolve._day_changes(*key, content, [AdvanceTime(minutes=until(last))])
        if (halt := _broken_into(conn, campaign_id, player["name"], content, player["location_id"], days)) is not None and halt.day < last:
            last, why = halt.day, halt.why
    minutes = until(last)
    effects: list = [AdvanceTime(minutes=minutes), Rest(debt=0, awake_since=now + minutes)]
    effects += [SetFollows(npc_id=row["npc_id"], follows=False) for row in conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND follows = ? ORDER BY npc_id", (campaign_id, player_id))]
    if rules.MAGIC is not None:
        effects.append(SetCharge(charge=rules.charge_cap(resolve.player_attributes(conn, campaign_id, player_id)), at=now + minutes))
        if player["burn"]:
            effects.append(SetBurn(malus=0, label="the burn has passed"))
    away, bed = content.away(player["location_id"]), None
    if not away and player["circle"] in content.circles:
        now_ = graduation.schooling(*key, content, last)
        bed = content.circles[player["circle"]].common_room if hearing.enrolled(*key) or now_.bed_until else None
        if bed is not None and bed != player["location_id"]:
            effects.append(EnterLocation(location_id=bed, arrived_at=now + minutes))
    school = _school(*key, action, content, first, minute, last) if not away and hearing.enrolled(*key) else _School()
    _practice(*key, action, content, first, last, school)
    effects += school.effects(*key)
    return resolve.Accepted([*effects, WeeksPassed(
        since=first, day=last, asked=action.until_day, why=why, lessons=school.attended, called=school.called, cut=school.cut,
        better=tuple(rules.SKILLS[skill].name for skill in sorted(school.better(*key), key=lambda skill: skill != action.skill)))])


class _School:
    """What the lessons and the evenings bring, gathered over the days."""

    def __init__(self) -> None:
        self.marks: list[AddMark] = []
        self.ticks: dict[str, int] = {}
        self.formulas: list[str] = []
        self.mastery: dict[str, int] = {}
        self.attended = self.called = self.cut = 0

    def better(self, conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[str]:
        return [effect.skill_id for effect in self._skills(conn, campaign_id, player_id) if effect.points]

    def _skills(self, conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[AdjustSkill]:
        out = []
        for skill_id, gained in sorted(self.ticks.items(), key=lambda one: -one[1]):
            row = conn.execute("SELECT value, ticks FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
                               (campaign_id, player_id, skill_id)).fetchone()
            value, ticks = (row["value"], row["ticks"]) if row else (0, 0)
            _, new, points = rules.add_ticks(value, ticks, gained)
            if points or new != ticks:
                out.append(AdjustSkill(skill_id=skill_id, points=points, ticks=new - ticks))
        return out

    def effects(self, conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list:
        skills = self._skills(conn, campaign_id, player_id)
        out = [*self.marks, *skills, *(AddFormula(formula_id=key, mastery=rules.MAGIC.learned_mastery) for key in self.formulas)]
        known = resolve.known_formulas(conn, campaign_id, player_id)
        for key, gained in self.mastery.items():
            if key in known:
                _, new, points = rules.add_ticks(known[key]["mastery"], known[key]["ticks"], gained)
                out.append(AdjustFormula(formula_id=key, points=points, ticks=new - known[key]["ticks"]))
        ups = conn.execute("SELECT COALESCE(SUM(ups), 0) FROM player_skill WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
        if levels := rules.level(ups + sum(effect.points for effect in skills)) - rules.level(ups):
            out.append(GrantAttributePoints(points=levels))
        return out


def _seed(conn: sqlite3.Connection, campaign_id: str) -> int:
    return conn.execute("SELECT seed FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]


def _bonus(conn: sqlite3.Connection, campaign_id: str, player_id: str, skill_id: str) -> int:
    return resolve.player_bonus(conn, campaign_id, {"player_id": player_id}, skill_id)


def _school(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: LetPass, content: Content, first: int, minute: int,
            last: int) -> _School:
    """The lessons and examinations of this time. Now and then the character is called on: a d20 as in a lesson that is played,
    with the same marks and the same gain (266). Whoever is called on and knows it learns the formula of that lesson."""
    school = _School()
    dice = random.Random(f"valar:{_seed(conn, campaign_id)}:weeks:{player_id}:{first}")
    known = set(resolve.known_formulas(conn, campaign_id, player_id))
    effort = {"study": STUDY, "idle": IDLE}.get(action.effort, 0)
    asked = CALLED + (CALLED // 2 if action.effort == "study" else 0)
    for day in range(first, last):  # the last day has only begun
        for entry in schedule.on_day(content, day):
            if entry.kind not in ("class", "exam") or day == first and schedule.minute_of(entry.start) <= minute:
                continue
            if not action.attends:
                school.cut += 1  # the marks for that are given as for every lesson missed
                continue
            school.attended += 1
            exam, name = entry.kind == "exam", schedule.subject(entry)
            if not exam and dice.randrange(100) >= asked:
                school.marks.append(AddMark(subject=name, day=day, kind="present"))
                continue
            level = LEVELS[min(len(LEVELS) - 1, (schedule.year_of(content, day)[0] - 1) // HARDER)]
            bonus = _bonus(conn, campaign_id, player_id, entry.skill) if entry.skill else 0
            die = dice.randint(1, 20)
            result = rules.outcome(die, die + bonus + effort, rules.DIFFICULTIES[level].dc)
            school.called += 1
            school.marks.append(AddMark(subject=name, day=day, kind=entry.kind, score=resolve.SCORES[result]))
            if result not in resolve.SUCCEEDED or entry.skill is None:
                continue
            gained = rules.ticks_on_success(level, bonus)
            school.ticks[entry.skill] = school.ticks.get(entry.skill, 0) + gained
            new = next((key for key in entry.teaches if key in rules.FORMULAS and key not in known), None)
            if new is not None:
                school.formulas.append(new)
                known.add(new)
            else:
                for key in entry.teaches:
                    school.mastery[key] = school.mastery.get(key, 0) + gained
    return school


def _practice(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: LetPass, content: Content, first: int, last: int,
              school: _School) -> None:
    """The evenings on what the player named, at school or anywhere else: a d20 for every week of them."""
    if action.skill is None or action.skill not in rules.SKILLS:
        return
    dice = random.Random(f"valar:{_seed(conn, campaign_id)}:practice:{player_id}:{first}")
    bonus = _bonus(conn, campaign_id, player_id, action.skill)
    formula = graduation._mastered(conn, campaign_id, player_id, action.skill)
    for day in range(first, last):
        if (day - first) % 7 != 6 and day != last - 1 or day - first < 2:  # a week, or what is left of one
            continue
        level = LEVELS[min(len(LEVELS) - 1, (schedule.year_of(content, day)[0] - 1) // HARDER)]
        die = dice.randint(1, 20)
        if rules.outcome(die, die + bonus + STUDY, rules.DIFFICULTIES[level].dc) in resolve.SUCCEEDED:
            school.ticks[action.skill] = school.ticks.get(action.skill, 0) + PRACTICE
            if formula is not None:
                school.mastery[formula] = school.mastery.get(formula, 0) + PRACTICE


# --- what is told of it ---

_WORDS = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine", 10: "ten", 11: "eleven", 12: "twelve"}


def span(days: int) -> str:
    """"three weeks", "nearly three months", "five days", as one says it."""
    def many(number: int, unit: str) -> str:
        return f"{_WORDS.get(number, number)} {unit}{'' if number == 1 else 's'}"
    if days < 14 and days % 7:
        return many(days, "day")
    if days >= 336:
        return many(round(days / 336), "year")
    if days % 7 == 0 and days <= 12 * 7:
        return many(days // 7, "week")
    if days >= 3 * MONTH:
        return "about " + many(round(days / MONTH), "month")
    return "about " + many(round(days / 7), "week")


def passed(effects) -> WeeksPassed | None:
    return next((effect for effect in effects if effect.type == "weeks_passed"), None)


def report(effects, content: Content, player_id: str) -> list[str]:
    """What the time has brought, for the player and for whoever tells it. No numbers of a roll, no hidden values (296)."""
    from valar.queries import grade_word

    time = passed(effects)
    if time is None:
        return []
    if time.day == time.since:
        return [u("It stops here: {why}.", why=time.why.rstrip("."))]
    lines = [u("{span} pass: from day {since} to day {day}.", span=(words := span(time.day - time.since))[0].upper() + words[1:],
               since=time.since, day=time.day) if time.day - time.since > 1 else u("A day passes: it is day {day}.", day=time.day)]
    marks = [effect for effect in effects if effect.type == "add_mark"]
    for kind, line in (("class", u("In the lessons: {marks}.")), ("exam", u("Exams: {marks}."))):
        scores: dict[str, list[int]] = {}
        for mark in marks:
            if mark.kind == kind:
                scores.setdefault(mark.subject, []).append(mark.score)
        if scores:
            lines.append(line.format(marks=_graded({subject: sum(found) / len(found) for subject, found in scores.items()}, grade_word)))
    missed = sum(mark.kind == "absent" for mark in marks)
    if missed:
        lines.append(u("Lessons missed: {count}.", count=missed))
    if learned := [rules.FORMULAS[effect.formula_id].name for effect in effects if effect.type == "add_formula" and effect.formula_id in rules.FORMULAS]:
        lines.append(u("New formulas learned: {names}.", names=_listed(learned)))
    if time.better:
        lines.append(u("Better now at {names}.", names=_listed(time.better[:4])))
    days = [effect for effect in effects if effect.type == "day_change"]
    if money := sum(mine.allowance for change in days for mine in change.players if mine.player_id == player_id):
        lines.append(u("Money from home: {money}.", money=rules.format_money(money)))
    for change in days:
        if change.cup_winner in content.circles:
            lines.append(u("The Circle Cup of the school year goes to {circle}.", circle=content.circles[change.cup_winner].name))
    if content.year is not None and (year := schedule.year_of(content, time.day)[0]) > schedule.year_of(content, time.since)[0]:
        lines.append(u("A new school year has begun: the {year}.", year={2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth"}.get(year, f"{year}th")))
    return lines


def _listed(names) -> str:
    if any(" and " in name for name in names):  # "Lifeflow and Healing, Wardcraft"
        return ", ".join(names)
    return " and ".join([", ".join(names[:-1])] * (len(names) > 1) + [names[-1]])


def _graded(scores: dict[str, float], word) -> str:
    """"good in Wardcraft and Storm Lore, poor in Brewing, the rest satisfactory"."""
    groups: dict[str, list[str]] = {}
    for subject, score in sorted(scores.items(), key=lambda one: (-one[1], one[0])):
        groups.setdefault(word(score), []).append(subject)
    most = max(groups, key=lambda grade: len(groups[grade]))
    rest = most if len(groups) > 1 and len(groups[most]) > 3 else None
    parts = [u("{grade} in {subjects}", grade=u(grade).casefold(), subjects=_listed(subjects)) for grade, subjects in groups.items() if grade != rest]
    return "; ".join(parts + ([u("the rest {grade}", grade=u(rest).casefold())] if rest else []))


def meanwhile(effects, content: Content) -> list[str]:
    """What stood on the calendar in this time, for the storyteller."""
    time = passed(effects)
    if time is None or time.day == time.since or content.year is None:
        return []
    lines, days = [], range(time.since + 1, time.day)
    lines += dict.fromkeys(f"Day {day}: {entry.what}" for day in days for entry in schedule.on_day(content, day) if entry.kind == "event" and entry.day)
    free = [day for day in days if schedule.term_of(content, day) is None]
    if free and len(free) == len(days):
        lines.append("It was holiday time: no lessons, most students at home")
    else:
        starts = [day for day in free if day - 1 not in free]
        lines += [f"Holidays from day {day}" for day in starts]
        lines += [f"Exams from day {day}" for day in days if schedule.exams(content, day) and not schedule.exams(content, day - 1)]
    return lines[:8]
