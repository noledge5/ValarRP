"""The academy's calendar (decision 254): what is on now, what comes next, and where the written cast is.

Pure functions over the content and the clock; no database. Days are game days (1 = arrival), minutes are minutes
after midnight.
"""

import zlib
from dataclasses import dataclass

from valar import rules
from valar.content import CastMember, Content, ScheduleEntry, TermDef

DAY_MINUTES = 24 * 60
# decision 404: the college has a timetable, the character has none. Off: nothing on it is missed, noted or called for, no patrol stops
# anybody after curfew, and nobody asks where they were. On: absences, demerits, detention and the patrol, as before
BINDS = False


def minute_of(clock_time: str) -> int:
    hours, minutes = clock_time.split(":")
    return int(hours) * 60 + int(minutes)


def weekday(content: Content, day: int) -> int:
    """1 to 7 (Monday first)."""
    return (content.first_weekday - 1 + day - 1) % 7 + 1


def weekday_name(content: Content, day: int) -> str:
    return content.weekdays[weekday(content, day) - 1] if content.weekdays else ""


def year_of(content: Content, day: int) -> tuple[int, int]:
    """(school year, day within it), both from 1 (decision 266). Without a year: (1, day)."""
    if content.year is None:
        return 1, day
    year, inside = divmod(day - 1, content.year.days)
    return year + 1, inside + 1


def term_of(content: Content, day: int) -> TermDef | None:
    """The term a day lies in; None in the holidays. Without a year every day is term time."""
    if content.year is None:
        return TermDef(name="term", first=1, last=10**6)
    _, inside = year_of(content, day)
    return next((t for t in content.year.terms if t.first <= inside <= t.last), None)


def exams(content: Content, day: int) -> bool:
    """True in the exam days at a term's end (decision 266)."""
    term = term_of(content, day)
    return content.year is not None and term is not None and year_of(content, day)[1] > term.last - content.year.exam_days


def on_day(content: Content, day: int) -> list[ScheduleEntry]:
    """Everything on the calendar of one game day, by start time. In the holidays no classes; in exam days each class
    is its exam; the last day of the year ends with the feast (decision 266)."""
    today = weekday(content, day)
    entries = [e for e in content.timetable if e.day == day or (today in e.weekdays and day not in e.except_days)]
    if content.year is not None:
        term = term_of(content, day)
        if term is None:
            entries = [e for e in entries if e.kind != "class"]
        elif exams(content, day):
            entries = [e.model_copy(update={"what": f"{e.what} exam", "kind": "exam"}) if e.kind == "class" else e
                       for e in entries]
        if term is not None and year_of(content, day)[1] == content.year.terms[-1].last:
            place = content.year.end_feast_location or next(iter(content.locations))
            entries.append(ScheduleEntry(what=content.year.end_feast, kind="event", start="20:00", end="22:00",
                                         location_id=place, day=day, who="everyone"))
    return sorted(entries, key=lambda e: e.start)


def subject(entry: ScheduleEntry) -> str:
    """The subject of a class or exam (decision 266)."""
    return entry.what.removesuffix(" exam")


def calendar_lines(content: Content, day: int) -> list[str]:
    """The school year for the state (decision 266): year, term and week, exams, holidays."""
    if content.year is None:
        return []
    year, inside = year_of(content, day)
    ordinal = {1: "first", 2: "second", 3: "third", 4: "fourth", 5: "fifth", 6: "sixth", 7: "seventh"}.get(year, f"{year}th")
    lines = [f"School year {year}: the character is a {ordinal}-year"]
    term = term_of(content, day)
    start = day - inside  # the day before the year began
    if term is None:
        upcoming = next((t for t in content.year.terms if t.first > inside), None)
        back = start + upcoming.first if upcoming else start + content.year.days + content.year.terms[0].first
        lines.append(f"Holidays: no classes; most students have gone home. Term begins again on day {back}")
        return lines
    week = (inside - term.first) // 7 + 1
    line = f"{term.name}, week {week}, ends on day {start + term.last}"
    if exams(content, day):
        line += ". Exam days: each class is its exam"
    elif term.last - inside < 14:
        line += f". Exams from day {start + term.last - content.year.exam_days + 1}"
    return lines + [line]


def active(content: Content, day: int, minute: int) -> list[ScheduleEntry]:
    return [e for e in on_day(content, day) if minute_of(e.start) <= minute < minute_of(e.end)]


def curfew(content: Content, minute: int) -> bool:
    if content.curfew is None:
        return False
    start, end = (minute_of(t) for t in content.curfew)
    return minute >= start or minute < end if start > end else start <= minute < end


@dataclass(frozen=True)
class Agenda:
    weekday: str
    now: tuple[ScheduleEntry, ...]
    next: ScheduleEntry | None
    next_day: int | None  # the day of `next` when it is not today
    curfew: bool


def agenda(content: Content, day: int, minute: int) -> Agenda | None:
    """What is on now and what comes next (looking up to a week ahead). None without a timetable."""
    if not content.timetable:
        return None
    upcoming, upcoming_day = None, None
    for ahead in range(8):
        later = [e for e in on_day(content, day + ahead) if ahead or minute_of(e.start) > minute]
        if later:
            upcoming, upcoming_day = later[0], (day + ahead if ahead else None)
            break
    return Agenda(weekday_name(content, day), tuple(active(content, day, minute)), upcoming, upcoming_day,
                  curfew(content, minute))


YEAR_NAMES = {2: "second-year", 3: "third-year", 4: "fourth-year", 5: "fifth-year"}


GONE = "gone"  # the place of someone who died or vanished; no place of the content (decision 282)


def title_in_year(title: str, year: int) -> str:
    """"first-year, storm-born" in the second year is "second-year, storm-born" (decision 281)."""
    if year <= 1:
        return title
    return title.replace("first-year", YEAR_NAMES.get(year, f"year-{year}"))


def called(content: Content, member: CastMember, day: int, minute: int, *, free: bool = False) -> str | None:
    """Where a class, a meal or an event has a member of the cast at this time. A free afternoon calls nobody away (`free`, decision
    398): there they only like to be."""
    for entry in active(content, day, minute):
        if entry.free and not free:
            continue
        if entry.teacher == member.npc_id:
            return entry.location_id
        # staff eat with everyone too (measured: the prefect "not here" at lunch, decision 258)
        if member.role == "student" or (entry.who == "everyone" and member.role in ("teacher", "staff")):
            return entry.location_id
    return None


def where(content: Content, member: CastMember, day: int, minute: int) -> str:
    """Where a member of the cast is at this time: their class or meal, else free time, else home."""
    if (place := called(content, member, day, minute, free=True)) is not None:
        return place
    if curfew(content, minute) or member.free is None:
        return member.home
    if content.evening is not None and minute >= minute_of(content.evening):  # decision 366: the day's work is done
        # teachers in their own rooms, prefects and most students in the common room; every third evening a student is
        # still where they like to be
        if member.role == "teacher" or member.circle and (
                member.role != "student" or zlib.crc32(f"{member.npc_id}:{day}".encode()) % 3):
            return member.home
    return member.free


def describe(entry: ScheduleEntry, content: Content, names: dict[str, str]) -> str:
    """"08:30–10:00 Formulae with Magister Brandt (Formulae Room)"."""
    teacher = f" with {names.get(entry.teacher, entry.teacher)}" if entry.teacher else ""
    place = content.locations[entry.location_id].name
    taught = [rules.FORMULAS[f].name for f in entry.teaches if f in rules.FORMULAS]  # decision 255
    teaches = f", teaches {', '.join(taught)}" if taught else ""
    return f"{entry.start}–{entry.end} {entry.what}{teacher} ({place}{teaches})"
