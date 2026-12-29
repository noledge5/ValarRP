"""Content of a setting: places, routes, quests, starting kits. The data lives in the setting's content.yaml
(decision 249); this module defines and checks its shape.

Valar 1: the names come from the start region Rauhenau (decision 85). Positions, routes, numbers, test character and
quest are test values, not fixed world content. The ID constants below belong to the setting "valar1".
"""

import heapq
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from valar import rules, setting
from valar.models import RouteKind
from valar.rules import MINUTES_PER_DAY, Point
from valar.setting import SETTING

# Coordinates in metres lie within this frame around the map's origin (decision 75).
MAP_LIMIT = 1_000_000
Season = Literal["autumn", "winter", "spring", "summer"]
Coordinate = Annotated[int, Field(ge=-MAP_LIMIT, le=MAP_LIMIT)]

CRYSTAL_SHARD = "crystal_shard"
RATION = rules.RATION  # Wiki-Seite gegenstaende/ration
GUILD_SHARD_ORDER = "guild_shard_order"

BOOMTOWN = "boomtown"
GUILD_HALL = "guild_hall"
TAVERN = "tavern"
CRYSTAL_FIELD = "crystal_field"
VILLAGE = "village"


class QuestDef(BaseModel):
    """A quest to hand in items. The reward comes from here, never from the action."""

    model_config = ConfigDict(frozen=True)

    quest_id: str
    turn_in_location_id: str
    item_id: str
    quantity: int = Field(gt=0)
    reward_pennies: int = Field(gt=0)


class LockDef(BaseModel):
    """A locked or warded way in (decision 256): the move opens a roll on the best of `skills`; a success opens it for
    good."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    skills: tuple[str, ...] = Field(min_length=1)
    difficulty: str
    text: str = Field(min_length=1)  # "the brass padlock on the iron grille"


class TermDef(BaseModel):
    """A term of the school year (decision 266): days counted within the year."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    first: int = Field(ge=1)
    last: int = Field(ge=1)


class YearDef(BaseModel):
    """The school year (decision 266): terms with holidays between; the last `exam_days` of a term turn its classes
    into exams; on the last day of the last term the end-of-year feast awards the Circle Cup. The year repeats."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    days: int = Field(ge=28)
    terms: tuple[TermDef, ...] = Field(min_length=1)
    exam_days: int = Field(default=5, ge=0)
    end_feast: str = "End-of-year feast: the Circle Cup is awarded"
    end_feast_location: str | None = None


class DetentionDef(BaseModel):
    """Detention (decision 265): a loss of at least `points` Circle points is a demerit; `demerits` of them bring a
    detention the next day at `start`, with `npc_id` at `location_id`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    npc_id: str
    location_id: str
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    what: str = Field(min_length=1, max_length=120)
    points: int = Field(default=10, gt=0)
    demerits: int = Field(default=3, gt=0)


class HearingDef(BaseModel):
    """The hearing of a grave deed (decision 343): with `npc_id` at `location_id` at `start` the next day; the defence is
    rolled on the best of `skills`; whoever is expelled is put down at `outside`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    npc_id: str
    location_id: str
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    what: str = Field(min_length=1, max_length=120)
    skills: tuple[str, ...] = Field(min_length=1)
    outside: str
    gate: str  # the place of the grounds anyone may come to
    minutes: int = Field(default=30, gt=0)


class FinalDef(BaseModel):
    """The final examination (decision 392): whoever asks stands before `npc_id` and the teachers at `location_id`, `days` later at `start`.
    They show one thing of their own choice; `pieces` says by which words which skill is meant."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    npc_id: str
    location_id: str
    start: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    what: str = Field(min_length=1, max_length=120)
    pieces: dict[str, tuple[str, ...]] = Field(min_length=1)  # skill -> beginnings of words
    cheats: tuple[str, ...] = ()  # the skills of whoever tries it with a trick
    days: int = Field(default=7, ge=1)
    minutes: int = Field(default=60, gt=0)
    bed_days: int = Field(default=14, ge=0)  # bed and board after the examination


class OfferDef(BaseModel):
    """A power that looks for graduates (decision 392): what it offers, what it asks, and what draws its eye to somebody."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=60)  # "the League"
    place: str = Field(min_length=1, max_length=80)
    post: str = Field(min_length=1, max_length=240)
    fine: str = Field(min_length=1, max_length=240)  # for whoever passed with distinction
    asks: str = Field(min_length=1, max_length=240)
    circle: str = ""
    families: tuple[str, ...] = ()  # families it has old ties with
    claims: dict[str, int] = {}  # families whose place it paid for, and how much (Pfennig)
    friends: tuple[str, ...] = ()  # whose word counts there
    subjects: tuple[str, ...] = ()
    school: bool = False  # the academy itself: good marks in everything count
    wary: bool = False  # a bad name weighs twice
    warlike: bool = False  # looks for people when it is at war


class LawDef(BaseModel):
    """The law of a town (decision 298): its watch, and the cell it locks people in (a place inside the town)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    watch: str = Field(min_length=1)  # "the Kesselhaven watch"
    cell: str = Field(min_length=1)


class PatrolDef(BaseModel):
    """The curfew patrol (decision 256): a move during curfew that does not end in the character's common room opens a
    roll on `skill`; a failure is caught: Circle points lost and back to the common room."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    skill: str
    difficulty: str
    points: int = Field(gt=0)
    by: str = Field(min_length=1)  # who catches, for the story


class LocationDef(BaseModel):
    """A place with its point on the map (x to the east, y to the north, in metres).

    A place within another names it as `parent_id` (decision 11) and has a point of its own.
    `wiki` names the page in the world wiki that region and landscape come from (decision 93);
    without it the parent's page counts.
    """

    model_config = ConfigDict(frozen=True)

    location_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    x: Coordinate
    y: Coordinate
    parent_id: str | None = None
    indoors: bool = False  # indoors nothing grows or lives that could be gathered (decision 216)
    wiki: str | None = None
    lock: LockDef | None = None  # decision 256
    grown: bool = False  # imagined in play, off its written place `parent_id` (decision 289, places.py)
    # decision 361: a place of its own out in the world that came up in play; `like`: the written place whose region is
    # also its own; `land`: the landscapes (pages of the wiki) its description speaks of
    founded: bool = False
    like: str | None = None
    land: tuple[str, ...] = ()
    region: str | None = None  # decision 382: pages of the wiki, by its point on the continent
    realm: str | None = None
    kind: str | None = None  # what a town of the continent is (continent.py)
    law: LawDef | None = None  # decision 298: a town whose watch keeps the law
    secret: bool = False  # decision 345: on the map only after the character saw the way there

    @property
    def point(self) -> Point:
        return (self.x, self.y)


class Route(BaseModel):
    """A connection between two places, equally long both ways (decisions 55 and 76).

    The way leads from `a` over the points between to `b`. The code works out the travel time from
    length and kind of way; `minutes` sets it where the sum does not fit (ferry, pass).
    """

    model_config = ConfigDict(frozen=True)

    a: str
    b: str
    kind: RouteKind = "road"
    waypoints: tuple[tuple[Coordinate, Coordinate], ...] = ()
    minutes: int | None = Field(default=None, gt=0)
    up: int = Field(default=0, ge=0)  # metres of stairs and slopes on the way, which take their time too (decision 384)
    # decision 298: what crossing costs (the ferry) and what may happen on the way (told to the storyteller)
    fare_pennies: int = Field(default=0, ge=0)
    danger: str | None = Field(default=None, max_length=120)
    # decision 382: a way over the continent's roads, worked out by continent.py: its parts (kind of way, metres), and the
    # places it leads through with their distance from `a`
    legs: tuple[tuple[RouteKind, int], ...] = ()
    through: tuple[tuple[str, int], ...] = ()


class PlayerTemplate(BaseModel):
    """A fixed test character for a new campaign (step 1d), beside character creation (1i)."""

    model_config = ConfigDict(frozen=True)

    player_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    location_id: str
    money_pennies: int = Field(ge=0)
    attributes: dict[str, int] = {}
    skills: dict[str, int] = {}
    items: dict[str, int] = {}
    active_quests: tuple[str, ...] = ()


class StartKit(BaseModel):
    """Starting kit to choose at character creation (decision 33): money and items.
    Until there is a price list, this is a test list in the content."""

    model_config = ConfigDict(frozen=True)

    kit_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    money_pennies: int = Field(ge=0)
    items: dict[str, Annotated[int, Field(gt=0)]] = {}
    description: str = ""  # one sentence for the choice at creation


ClockTime = Annotated[str, Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]


class CircleDef(BaseModel):
    """One of the academy's Circles (decision 241): one per effect, with a tower and a common room."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    circle_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    effect: str = Field(min_length=1)
    common_room: str  # location_id
    colours: str = ""
    reputation: str = ""


class PriceDef(BaseModel):
    """What an everyday thing costs (decision 342), in the smallest coin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    what: str = Field(min_length=1)
    pennies: int = Field(gt=0)
    food: bool = False  # grows dear after a bad harvest (386)
    bed_at: tuple[str, ...] = ()  # the places where this is a bed for the night (344)
    daily: bool = False  # what a day of living costs: reckoned over weeks that pass at once (decision 393)
    # decision 360: what no pay may pass: a day's work buys at least this, an hour's work never earns more than that
    bound: Literal["day_least", "hour_most"] | None = None


class CastMember(BaseModel):
    """A person the author wrote (decision 254): created with the campaign, moved by the timetable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    npc_id: str = Field(pattern=r"^[a-z0-9_]+$")
    name: str = Field(min_length=1)
    template: str = Field(min_length=1)  # wiki page of the NPC template
    role: Literal["teacher", "student", "staff", "townsfolk"]  # townsfolk: not of the school, always at home (342)
    title: str = ""  # "teaches Formulae, head of Ironwind"
    description: str = Field(min_length=1, max_length=300)
    wants: str = ""
    fears: str = ""
    secret: str = Field(default="", max_length=200)
    # decision 293: the edges of a person, what the sheet says besides flavour, wishes and fears
    temperament: str = Field(default="", max_length=200)  # how they meet what is done to them
    lines: str = Field(default="", max_length=200)  # what they will not stand for, and what they do anyway
    pull: str = Field(default="", max_length=200)  # what draws them to someone and what puts them off
    pronouns: Literal["she", "he", "they"] = "they"
    origin: str = Field(default="", max_length=80)  # decision 371: the town or land they come from
    circle: str | None = None
    home: str  # location_id: where they are at night and when nothing else is on
    free: str | None = None  # location_id in free time by day; default: home
    attributes: dict[str, int] = {}
    skills: dict[str, int] = {}
    money_pennies: int = Field(default=0, ge=0)


def edges_text(gender: str = "", temperament: str = "", lines: str = "", pull: str = "") -> str:
    """A person's edges as one line for the storyteller (decision 293): "Gender: … Temperament: … Lines: … Pull: …"."""
    parts = (("Gender", gender), ("Temperament", temperament), ("Lines", lines), ("Pull", pull))
    return " ".join(f"{label}: {text.strip().rstrip('.')}." for label, text in parts if text and text.strip())[:600]


class ScheduleEntry(BaseModel):
    """Something on the calendar: a class, a meal, an event. `weekdays` repeats it (1 to 7), `day` is one game day.
    `who`: students go to it; the teacher goes to their own class; "everyone" brings teachers too (meals, feasts)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    what: str = Field(min_length=1)
    kind: Literal["class", "meal", "event", "exam"] = "class"  # exam: made by the code in exam week (decision 266)
    free: bool = False  # nobody has to be there: who is in a talk stays, and who came along stays along (398)
    start: ClockTime
    end: ClockTime
    location_id: str
    weekdays: tuple[Annotated[int, Field(ge=1, le=7)], ...] = ()
    day: int | None = Field(default=None, ge=1)
    except_days: tuple[int, ...] = ()  # game days a repeating entry skips (the feast replaces supper)
    teacher: str | None = None  # npc_id
    who: Literal["students", "everyone"] = "students"
    teaches: tuple[str, ...] = ()  # formula ids this lesson teaches (decision 255)
    skill: str | None = None  # what whoever is called on here has to show, where weeks pass at once (decision 393)

    @model_validator(mode="after")
    def _check(self) -> "ScheduleEntry":
        if bool(self.weekdays) == (self.day is not None):
            raise ValueError(f"{self.what}: either weekdays or day")
        if self.end <= self.start:
            raise ValueError(f"{self.what}: end before start")
        return self


class FamilyDef(BaseModel):
    """A family a new student can come from (decision 280): soft state the storyteller and the cast go by."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    description: str = Field(min_length=1, max_length=300)
    allowance_pennies: int = Field(default=0, ge=0)  # sent from home at the start of each week (decision 297)


class ThreadDef(BaseModel):
    """A questline (decisions 262 and 282): a secret with its backstory, no quest marker, no timeline, no ending. Its
    traces lie at its places, with its people, and in talk of it (`words`); the truth is given to the storyteller only
    once the character has noted two traces. Nothing happens by the calendar; what changes, the character changes, and
    `stakes` say what a failure can cost."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1)
    truth: str = Field(min_length=1, max_length=700)
    places: tuple[str, ...] = ()
    people: tuple[str, ...] = ()
    traces: tuple[str, ...] = Field(min_length=1)
    words: tuple[str, ...] = ()  # talk of these brings the questline into the scene (decision 282)
    stakes: str = Field(default="", max_length=400)  # what a failure can cost: hurt, death, someone lost (282)
    year: int = Field(default=1, ge=1)  # the school year from which the secret exists (decisions 281, 282)


_WAYS: dict[tuple[int, int], tuple] = {}  # the ways out of every place, for the last few contents (Content._kept)


class Content(BaseModel):
    model_config = ConfigDict(frozen=True)

    quests: dict[str, QuestDef]
    # Duration of every action in game minutes; the code sets it, not the model.
    action_minutes: dict[str, int]
    locations: dict[str, LocationDef]
    routes: tuple[Route, ...]
    # Time of day at game minute 0, in minutes after midnight (decision 57).
    start_minute_of_day: int = Field(ge=0, lt=MINUTES_PER_DAY)
    start_player: PlayerTemplate
    # Character creation (1i): where new characters start and the kits to choose from.
    start_location_id: str | None = None
    start_kits: dict[str, StartKit] = {}
    # Display names for IDs without a wiki page (test items, quests); the IDs stay for old saves.
    titles: dict[str, str] = {}
    # Wiki page for an ID that is no valid page ID (decision 95), e.g. because of an underscore.
    pages: dict[str, str] = {}
    # The academy (decision 254): Circles, the written cast, the calendar. Empty in settings without a school.
    circles: dict[str, CircleDef] = {}
    cast: tuple[CastMember, ...] = ()
    timetable: tuple[ScheduleEntry, ...] = ()
    weekdays: tuple[str, ...] = ()  # names, Monday first; empty: no weekdays
    first_weekday: int = Field(default=1, ge=1, le=7)  # weekday of game day 1
    curfew: tuple[ClockTime, ClockTime] | None = None  # from, until (over midnight)
    evening: ClockTime | None = None  # decision 366: from here to the curfew students are in their common room
    patrol: PatrolDef | None = None  # decision 256
    detention: DetentionDef | None = None  # decision 265
    hearing: HearingDef | None = None  # decision 343
    final: FinalDef | None = None  # decision 392
    offers: dict[str, OfferDef] = {}  # by the power's page in the world
    year: YearDef | None = None  # decision 266
    threads: dict[str, ThreadDef] = {}  # decision 262
    families: dict[str, FamilyDef] = {}  # decision 280
    # decision 284: a person met in play becomes cast by their template: the timetable moves them like the written ones
    template_roles: dict[str, Literal["teacher", "student", "staff"]] = {}
    prices: tuple[PriceDef, ...] = ()  # decision 342: what everyday things cost
    wages: tuple[PriceDef, ...] = ()  # decision 360: what a day's work brings, as examples for the game master
    # decision 298: the written places that are the college; a night spent outside them is a night away
    grounds: tuple[str, ...] = ()
    realm: dict[Season, Annotated[str, Field(max_length=300)]] = {}  # decision 364; no longer told since the world drifts (386), kept so that an older file of the author's still loads

    def page_id(self, item_id: str) -> str:
        """The page ID under which the wiki describes an ID of the content."""
        return self.pages.get(item_id, item_id)

    @model_validator(mode="after")
    def _check_references(self) -> "Content":
        for key, location in self.locations.items():
            if key != location.location_id:
                raise ValueError(f"Key {key!r} does not fit {location.location_id!r}")
            seen = {key}
            parent = location.parent_id
            while parent is not None:
                if parent not in self.locations:
                    raise ValueError(f"Unknown place {parent!r} above {key!r}")
                if parent in seen:
                    raise ValueError(f"Circle in the places within {key!r}")
                seen.add(parent)
                parent = self.locations[parent].parent_id

        pairs: set[frozenset[str]] = set()
        for route in self.routes:
            if route.a == route.b:
                raise ValueError(f"Connection of {route.a!r} to itself")
            for end in (route.a, route.b):
                if end not in self.locations:
                    raise ValueError(f"Connection to an unknown place {end!r}")
            pair = frozenset((route.a, route.b))
            if pair in pairs:
                raise ValueError(f"Double connection {route.a!r} – {route.b!r}")
            pairs.add(pair)

        for location in self.locations.values():
            if location.parent_id and frozenset((location.location_id, location.parent_id)) not in pairs:
                raise ValueError(f"Place {location.location_id!r} has no connection to the place it lies in")

        for key, quest in self.quests.items():
            if key != quest.quest_id:
                raise ValueError(f"Key {key!r} does not fit {quest.quest_id!r}")
            if quest.turn_in_location_id not in self.locations:
                raise ValueError(f"Quest {key!r} at an unknown place {quest.turn_in_location_id!r}")

        start = self.start_player
        if start.location_id not in self.locations:
            raise ValueError(f"Test character at an unknown place {start.location_id!r}")
        unknown = set(start.active_quests) - set(self.quests)
        if unknown:
            raise ValueError(f"Test character with unknown quests {sorted(unknown)}")
        if any(quantity <= 0 for quantity in start.items.values()):
            raise ValueError("Test character with a quantity ≤ 0")

        if self.start_location_id is not None and self.start_location_id not in self.locations:
            raise ValueError(f"Starting place {self.start_location_id!r} unknown")
        self._check_school()
        for key, kit in self.start_kits.items():
            if key != kit.kit_id:
                raise ValueError(f"Key {key!r} does not fit {kit.kit_id!r}")
        return self

    def _check_school(self) -> None:
        for key, circle in self.circles.items():
            if key != circle.circle_id:
                raise ValueError(f"circle key {key!r} does not match {circle.circle_id!r}")
            if circle.common_room not in self.locations:
                raise ValueError(f"circle {key!r}: unknown common room {circle.common_room!r}")
        ids = [member.npc_id for member in self.cast]
        if len(set(ids)) != len(ids):
            raise ValueError("cast: duplicate npc_id")
        for member in self.cast:
            for where in (member.home, member.free):
                if where is not None and where not in self.locations:
                    raise ValueError(f"cast {member.npc_id}: unknown place {where!r}")
            if member.circle is not None and member.circle not in self.circles:
                raise ValueError(f"cast {member.npc_id}: unknown circle {member.circle!r}")
        for key, thread in self.threads.items():
            for where in thread.places:
                if where not in self.locations:
                    raise ValueError(f"thread {key}: unknown place {where!r}")
            for who in thread.people:
                if who not in ids:
                    raise ValueError(f"thread {key}: unknown person {who!r}")
        for entry in self.timetable:
            if entry.location_id not in self.locations:
                raise ValueError(f"timetable {entry.what}: unknown place {entry.location_id!r}")
            if entry.teacher is not None and entry.teacher not in ids:
                raise ValueError(f"timetable {entry.what}: unknown teacher {entry.teacher!r}")
            if entry.skill is not None and entry.skill not in rules.SKILLS:
                raise ValueError(f"timetable {entry.what}: unknown skill {entry.skill!r}")
            for formula_id in entry.teaches:
                if formula_id not in rules.FORMULAS:
                    raise ValueError(f"timetable {entry.what}: unknown formula {formula_id!r}")
        for formula_id, formula in rules.FORMULAS.items():
            for where in formula.books:
                if where not in self.locations:
                    raise ValueError(f"formula {formula_id}: unknown book place {where!r}")
        if rules.MAGIC is not None and rules.MAGIC.collapse_location not in (None, *self.locations):
            raise ValueError(f"magic: unknown collapse location {rules.MAGIC.collapse_location!r}")
        for location in self.locations.values():
            if location.lock is not None:
                if set(location.lock.skills) - set(rules.SKILLS) or location.lock.difficulty not in rules.DIFFICULTIES:
                    raise ValueError(f"lock of {location.location_id}: unknown skill or difficulty")
        for location in self.locations.values():  # decision 298
            if location.law is not None and location.law.cell not in self.locations:
                raise ValueError(f"law of {location.location_id}: unknown cell {location.law.cell!r}")
        if set(self.grounds) - set(self.locations):
            raise ValueError("grounds: unknown place")
        if self.patrol is not None and (self.patrol.skill not in rules.SKILLS
                                        or self.patrol.difficulty not in rules.DIFFICULTIES):
            raise ValueError("patrol: unknown skill or difficulty")
        if self.detention is not None and (self.detention.location_id not in self.locations
                                           or self.detention.npc_id not in {m.npc_id for m in self.cast}):
            raise ValueError("detention: unknown place or person")
        if self.hearing is not None and (
                {self.hearing.location_id, self.hearing.outside, self.hearing.gate} - set(self.locations)
                or self.hearing.npc_id not in {m.npc_id for m in self.cast} or set(self.hearing.skills) - set(rules.SKILLS)):
            raise ValueError("hearing: unknown place, person or skill")
        people = {m.npc_id for m in self.cast}
        if self.final is not None and (self.final.location_id not in self.locations or self.final.npc_id not in people
                                       or {*self.final.pieces, *self.final.cheats} - set(rules.SKILLS)):
            raise ValueError("final: unknown place, person or skill")
        for key, offer in self.offers.items():
            if set(offer.friends) - people or {*offer.families, *offer.claims} - set(self.families) or (
                    offer.circle and offer.circle not in self.circles):
                raise ValueError(f"offers: {key} names somebody or something unknown")
        if self.year is not None:
            last = 0
            for term in self.year.terms:
                if not last < term.first <= term.last <= self.year.days:
                    raise ValueError(f"year: term {term.name} out of order")
                last = term.last
            if self.year.end_feast_location is not None and self.year.end_feast_location not in self.locations:
                raise ValueError("year: unknown place of the end-of-year feast")
        if self.weekdays and len(self.weekdays) != 7:
            raise ValueError("weekdays: seven names or none")

    def route_points(self, route: Route) -> list[Point]:
        """The way as a line: point of `a`, points between, point of `b`."""
        return [self.locations[route.a].point, *route.waypoints, self.locations[route.b].point]

    def route_length(self, route: Route) -> int:
        """Length of the way in metres."""
        if route.legs:
            return sum(metres for _, metres in route.legs)
        return rules.path_length(self.route_points(route))

    def route_time(self, route: Route) -> int:
        """Travel time in game minutes: set, or worked out from length and kind of way."""
        if route.minutes is not None:
            return route.minutes
        if route.legs:
            return sum(rules.travel_minutes(metres, kind) for kind, metres in route.legs)
        return rules.travel_minutes(self.route_length(route), route.kind, route.up)

    def route_between(self, origin: str, destination: str) -> Route | None:
        """The direct connection of two places, the quickest one if there are several (road and path, 382), or None."""
        pair = frozenset((origin, destination))
        return min((r for r in self.routes if frozenset((r.a, r.b)) == pair), key=self.route_time, default=None)

    def route_minutes(self, origin: str, destination: str) -> int | None:
        """Travel time between two places, or None if they are not connected."""
        route = self.route_between(origin, destination)
        return None if route is None else self.route_time(route)

    def _neighbours(self) -> dict[str, list[tuple[str, Route, int]]]:
        """Every place's ways out, worked out once for this set of routes (a map of thousands of places, decision 369).
        A copy with other routes or places (places grown in play) works out its own."""
        return self._kept()[2]

    def _kept(self) -> tuple:
        mine = (id(self.routes), id(self.locations))
        kept = _WAYS.get(mine)  # it holds both, so no other object can have taken their ids
        if kept is None:
            ways: dict[str, list[tuple[str, Route, int]]] = {}
            for route in self.routes:
                minutes = self.route_time(route)
                ways.setdefault(route.a, []).append((route.b, route, minutes))
                ways.setdefault(route.b, []).append((route.a, route, minutes))
            kept = (self.routes, self.locations, ways, {})
            while len(_WAYS) >= 8:
                _WAYS.pop(next(iter(_WAYS)))
            _WAYS[mine] = kept
        return kept

    def distances(self, origin: str) -> dict[str, int]:
        """Minutes on foot from here to every place that can be reached."""
        _, _, ways, known = self._kept()
        if origin not in known:
            if len(known) >= 64:
                known.clear()
            best, todo = {origin: 0}, [(0, origin)]
            while todo:
                minutes, here = heapq.heappop(todo)
                if minutes > best[here]:
                    continue
                for neighbour, _, step in ways.get(here, ()):
                    if minutes + step < best.get(neighbour, 1 << 60):
                        best[neighbour] = minutes + step
                        heapq.heappush(todo, (minutes + step, neighbour))
            known[origin] = best
        return known[origin]

    def path_minutes(self, origin: str, destination: str) -> int | None:
        """Shortest walking time over any number of routes, or None if unreachable (decision 254)."""
        return self.distances(origin).get(destination)

    def quickest(self, origin: str, destination: str, takes=None) -> tuple[int, list[Route]] | None:
        """Minutes and routes of the quickest way. `takes`: what a route takes by another way of travelling, None where
        there is no way through (decision 376)."""
        ways = self._neighbours()
        best: dict[str, int] = {origin: 0}
        came: dict[str, tuple[str, Route]] = {}
        todo = [(0, origin)]
        while todo:
            minutes, here = heapq.heappop(todo)
            if here == destination:
                routes = []
                while here != origin:
                    here, route = came[here]
                    routes.append(route)
                return minutes, routes[::-1]
            if minutes > best[here]:
                continue
            for neighbour, route, step in ways.get(here, ()):
                step = step if takes is None else takes(route)
                if step is not None and minutes + step < best.get(neighbour, 1 << 60):
                    best[neighbour] = minutes + step
                    came[neighbour] = (here, route)
                    heapq.heappush(todo, (minutes + step, neighbour))
        return None

    def path(self, origin: str, destination: str) -> list[Route] | None:
        """The routes of the quickest way (decision 298), [] when already there, None when unreachable."""
        found = self.quickest(origin, destination)
        return None if found is None else found[1]

    def fare(self, origin: str, destination: str) -> int:
        """What the way costs to cross (decision 298): the ferry and the like, on the direct route or the quickest way."""
        direct = self.route_between(origin, destination)
        routes = [direct] if direct is not None else (self.path(origin, destination) or [])
        return sum(route.fare_pennies for route in routes)

    def top(self, location_id: str) -> str:
        """The place on the big map a place lies in (a town for its inn, the castle for its library)."""
        seen = set()
        while location_id in self.locations and self.locations[location_id].parent_id and location_id not in seen:
            seen.add(location_id)
            location_id = self.locations[location_id].parent_id
        return location_id

    def law_at(self, location_id: str) -> "LawDef | None":
        """The law that holds where the character is (decision 298): the watch of the town around them, or None."""
        seen = set()
        while location_id in self.locations and location_id not in seen:
            seen.add(location_id)
            location = self.locations[location_id]
            if location.law is not None:
                return location.law
            location_id = location.parent_id or ""
        return None

    def away(self, location_id: str) -> bool:
        """Outside the college (decision 298); False in a setting without grounds."""
        return bool(self.grounds) and self.top(location_id) not in self.grounds

    def anchor(self, location_id: str) -> str:
        """The written place a place grown in play hangs off (decision 289); a written place is its own anchor."""
        location = self.locations.get(location_id)
        while location is not None and location.grown and location.parent_id in self.locations:
            location_id = location.parent_id
            location = self.locations[location_id]
        return location_id

    def exits(self, origin: str) -> list[tuple[str, int]]:
        """All places that can be reached from `origin`, each once, with travel time, in the order of the content."""
        quickest: dict[str, int] = {}
        for neighbour, _, minutes in self._neighbours().get(origin, ()):
            quickest[neighbour] = min(minutes, quickest.get(neighbour, minutes))
        return list(quickest.items())


def _content() -> Content:
    """The setting's content; the author's own content.yaml (decision 301) that does not fit is set aside for this
    start, the built-in one is used and the engine room names why."""
    try:
        return Content.model_validate(SETTING.content)
    except ValidationError as error:
        if "content.yaml" not in setting.OWN_LOADED:
            raise
        setting.OWN_LOADED.pop("content.yaml")
        setting.OWN_PROBLEMS["content.yaml"] = str(error)[:2000]
        return Content.model_validate(yaml.safe_load(setting.builtin_data("content.yaml")))


CONTENT = _content()
