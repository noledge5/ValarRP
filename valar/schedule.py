"""The academy's calendar (decision 254): what is on now, what comes next, and where the written cast is.

Pure functions over the content and the clock; no database. Days are game days (1 = arrival), minutes are minutes
after midnight.
"""

from dataclasses import dataclass

from valar import rules
from valar.content import CastMember, Content, ScheduleEntry

DAY_MINUTES = 24 * 60


def minute_of(clock_time: str) -> int:
    hours, minutes = clock_time.split(":")
    return int(hours) * 60 + int(minutes)


def weekday(content: Content, day: int) -> int:
    """1 to 7 (Monday first)."""
    return (content.first_weekday - 1 + day - 1) % 7 + 1


def weekday_name(content: Content, day: int) -> str:
    return content.weekdays[weekday(content, day) - 1] if content.weekdays else ""


def on_day(content: Content, day: int) -> list[ScheduleEntry]:
    """Everything on the calendar of one game day, by start time."""
    today = weekday(content, day)
    entries = [e for e in content.timetable if e.day == day or (today in e.weekdays and day not in e.except_days)]
    return sorted(entries, key=lambda e: e.start)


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


def where(content: Content, member: CastMember, day: int, minute: int) -> str:
    """Where a member of the cast is at this time: their class or meal, else free time, else home."""
    for entry in active(content, day, minute):
        if entry.teacher == member.npc_id:
            return entry.location_id
        # staff eat with everyone too (measured: the prefect "not here" at lunch, decision 258)
        if member.role == "student" or (entry.who == "everyone" and member.role in ("teacher", "staff")):
            return entry.location_id
    if curfew(content, minute) or member.free is None:
        return member.home
    return member.free


def describe(entry: ScheduleEntry, content: Content, names: dict[str, str]) -> str:
    """"08:30–10:00 Formulae with Magister Brandt (Formulae Room)"."""
    teacher = f" with {names.get(entry.teacher, entry.teacher)}" if entry.teacher else ""
    place = content.locations[entry.location_id].name
    taught = [rules.FORMULAS[f].name for f in entry.teaches if f in rules.FORMULAS]  # decision 255
    teaches = f", teaches {', '.join(taught)}" if taught else ""
    return f"{entry.start}–{entry.end} {entry.what}{teacher} ({place}{teaches})"
