"""Queries: look around, show state, examine. They only read and are no turns
(decision 56): no log, no revision, no time."""

import json
import re
import sqlite3

from pydantic import BaseModel, ConfigDict

from valar import approach, climate, db, graduation, hearing, places, rules, schedule, search, travel
from valar.content import CONTENT, Content
from valar.db import player_attributes
from valar.models import CONSEQUENCES, Cast, Frequency, NpcRoll, Way
from valar.resolve import body_conditions, campaign_wiki, cup, known_formulas, milestone_ready, milestones, pages_here, stages_for, teachable_formulas
from valar.turns import UnknownCampaign
from valar.ui import u
from valar.wiki import Page, Wiki, default_wiki

_FROZEN = ConfigDict(frozen=True)


class UnknownPlayer(LookupError):
    pass


class UnknownPage(LookupError):
    """The page does not exist, or it does not belong to the character's place."""


class Clock(BaseModel):
    model_config = _FROZEN

    game_minutes: int
    day: int  # ab 1
    time: str  # "HH:MM"


class Exit(BaseModel):
    model_config = _FROZEN

    location_id: str
    name: str
    minutes: int
    distance_m: int  # length of the way
    direction: str | None  # Himmelsrichtung in Luftlinie (N, NO, O, …)
    fare_pennies: int = 0  # decision 298
    danger: str | None = None


class Thing(BaseModel):
    """Something that occurs here according to the wiki, with what the character knows about it."""

    model_config = _FROZEN

    page_id: str
    title: str
    type: str
    frequency: Frequency
    gatherable: bool
    known: list[str]  # texts of the levels the character knows or sees without a roll


class NpcView(BaseModel):
    """An NPC as the character sees them; their values stay hidden."""

    model_config = _FROZEN

    npc_id: str
    name: str
    template_id: str
    template_title: str
    description: str
    location_id: str
    wants: str = ""  # decision 197: fixed at the first meeting
    fears: str = ""
    attitude: int = 0  # attitude to the character who asks, -2 to 2; 0 without a character too
    tie: str = ""  # what the two are to each other (decision 401), a key of bonds.TIES
    tie_since: int | None = None  # game minute at which it began
    memories: list[str] = []  # what happened between the two, oldest first, at most MAX_NPC_MEMORY_SHOWN
    secret: str = ""  # only for the game master, never for the page (decision 239)
    origin: str = ""  # where they come from (decision 371)
    follows: bool = False  # accompanies the asking character (decision 252)
    gone: str | None = None  # "dead" or "vanished" (decision 282)
    edges: str = ""  # temperament, lines, pull: only for the storyteller (decision 293)
    state: str = ""  # where they stand now (decision 294)
    state_at: int | None = None
    body: list[str] = []  # what their body carries now: "split lip", "broken nose (serious)" (decision 294)
    last_met: int | None = None  # game minute of the last memory between them and the asking character


class FactView(BaseModel):
    model_config = _FROZEN

    kind: str  # "fact" or "rumor"
    text: str
    subject: str | None
    source_npc_id: str | None
    game_minutes: int


class LookResult(BaseModel):
    model_config = _FROZEN

    location_id: str
    name: str
    description: str
    parent_id: str | None
    x: int | None  # point on the map in metres; None for places outside the content
    y: int | None
    exits: list[Exit]
    # Other player characters at the same place, by player_id.
    others_here: list[str]
    clock: Clock
    # From the wiki (decision 106, level 1): region (nearest first), landscapes, what the character knows about the
    # place itself (hidden things are levels with perception), and what occurs here.
    regions: list[str] = []
    landscapes: list[str] = []
    wealth: int | None = None  # wealth 1 to 5 and rule (title of the power), from the place's page
    ruled_by: str | None = None
    known_here: list[str] = []
    things: list[Thing] = []
    npcs: list[NpcView] = []  # NPCs at the same place, by name
    place_memory: list[str] = []  # place memory, oldest first, at most MAX_PLACE_MEMORY_SHOWN (decision 198)

    @property
    def standing(self) -> list[str]:
        """Wealth and rule in words, e.g. ["Wealth: poor", "Ruled by: The princes"]."""
        return ([f"Wealth: {rules.WEALTH_NAMES[self.wealth]}"] if self.wealth else []) + (
            [f"Ruled by: {self.ruled_by}"] if self.ruled_by else []
        )


class ExamineResult(BaseModel):
    """A page as the character knows it: text for everyone and the levels they know."""

    model_config = _FROZEN

    page_id: str
    title: str
    type: str
    description: str | None
    text: str
    known: list[str]


class SkillView(BaseModel):
    model_config = _FROZEN

    skill_id: str
    name: str
    value: int
    ticks: int
    ticked_this_scene: bool


class OpenRollView(BaseModel):
    model_config = _FROZEN

    player_id: str
    skill_id: str
    difficulty: str
    dc: int
    bonus: int
    ticks_on_success: int
    reason: str
    minutes: int
    npc_roll: NpcRoll | None = None  # contest: the NPC's roll, its total is the DC
    stakes: tuple[str, ...] = ()  # the stake in words, trimmed already (decision 231)
    weighty: bool = False  # someone rolls against the character, or something can be lost: a page of its own (387)
    ways: tuple[Way, ...] = ()  # how the player can go about it; none for an everyday roll (decision 389)
    cost: int = 0  # magic: the charge it needs
    held: int = 0  # magic: the charge the character holds
    parts: tuple[tuple[str, int], ...] = ()  # what the bonus is made of (decision 400): (name, value), only what is not 0

    @property
    def needed(self) -> int:
        return rules.needed(self.dc, self.bonus)


class FormulaView(BaseModel):
    """A formula the character knows (decision 255)."""

    model_config = _FROZEN

    formula_id: str
    name: str
    effect: str  # the effect skill's name
    mastery: int
    cost: int


class MagicView(BaseModel):
    """Charge, storm-burn and formulas (decision 255); None in a setting without magic."""

    model_config = _FROZEN

    charge: int
    cap: int
    regen_minutes: int
    burn: int  # malus on all checks until the next sleep
    marks: int  # lasting frost-marks
    formulas: list[FormulaView]
    taught_here: list[str]  # names of the formulas a lesson or book here teaches now and the character lacks


class ConditionView(BaseModel):
    """Hunger, exhaustion and weather (decision 101), with the penalty they give when a roll opens."""

    model_config = _FROZEN

    hunger: int
    hunger_name: str
    exhaustion: int
    exhaustion_name: str
    awake_hours: int
    weather: str
    malus: int  # sum of hunger, exhaustion and weather on all rolls (perception can lose more)


class AppointmentView(BaseModel):
    """An open appointment or detention (decision 265)."""

    model_config = _FROZEN

    day: int
    time: str
    place: str
    who: str | None
    what: str
    kind: str
    now: bool = False  # it is on right now


class GradeView(BaseModel):
    """A subject's grade this term (decision 266)."""

    model_config = _FROZEN

    subject: str
    grade: str  # "Excellent" … "Failing", or "—" without a mark yet
    marks: int
    exam: str | None = None  # the exam's grade, once sat
    absent: int = 0


GRADES = ((3.4, "Excellent"), (2.7, "Good"), (2.0, "Satisfactory"), (1.0, "Poor"), (0.0, "Failing"))


def grade_word(score: float) -> str:
    return next(word for floor, word in GRADES if score >= floor)


def grades_of(conn: sqlite3.Connection, campaign_id: str, player_id: str, day: int, content: Content) -> list[GradeView]:
    """Grades of the current term (or the last one, in the holidays): class rolls count once, the exam three times;
    an absence counts as a 1 (decision 266) where the timetable binds, and as nothing where it does not (404)."""
    if content.year is None:
        first, last = 1, day
    else:
        year, inside = schedule.year_of(content, day)
        start = day - inside
        term = schedule.term_of(content, day) or next(
            (t for t in reversed(content.year.terms) if t.last < inside), None)
        if term is None:
            return []
        first, last = start + term.first, start + term.last
    rows = conn.execute("SELECT subject, kind, score FROM mark WHERE campaign_id = ? AND player_id = ?"
                        " AND day BETWEEN ? AND ? ORDER BY mark_id", (campaign_id, player_id, first, last)).fetchall()
    subjects: dict[str, list] = {}
    for row in rows:
        if row["kind"] != "absent" or schedule.BINDS:
            subjects.setdefault(row["subject"], []).append(row)
    out = []
    for name, marks in subjects.items():
        total = weight = 0
        exam = None
        for row in marks:
            if row["kind"] == "class":
                total, weight = total + row["score"], weight + 1
            elif row["kind"] == "absent":
                total, weight = total + 1, weight + 1
            elif row["kind"] == "exam":
                total, weight = total + 3 * row["score"], weight + 3
                exam = grade_word(row["score"])
        absent = sum(row["kind"] == "absent" for row in marks)
        out.append(GradeView(subject=name, grade=grade_word(total / weight) if weight else "—",
                             marks=sum(row["kind"] in ("class", "exam") for row in marks), exam=exam, absent=absent))
    return sorted(out, key=lambda g: g.subject)


class Expectation(BaseModel):
    """What the timetable or an appointment expects of the character now or soon (decision 296), outside the story."""

    model_config = _FROZEN

    what: str
    place: str
    location_id: str
    when: str  # "now", "in 25 min", "at 10:30"
    now: bool
    here: bool  # the character is there already
    starts: int = 0  # minute of the day, for the order


EXPECT_AHEAD = 120  # minutes ahead the side note looks (decision 296)


def expectations(content: Content, game_minutes: int, location_id: str, circle_id: str | None,
                 appointments: list["AppointmentView"]) -> list[Expectation]:
    """Appointments now or within EXPECT_AHEAD; where the timetable binds (404) lessons, meals, events and the curfew too (296)."""
    day, minute = rules.clock(game_minutes, content.start_minute_of_day)
    out: list[Expectation] = []

    def when(start: int, end: int | None) -> tuple[str, bool]:
        if start <= minute and (end is None or minute < end):
            return (u("now") if start == minute else u("now, since {time}", time=f"{start // 60:02d}:{start % 60:02d}")), True
        ahead = start - minute
        return (f"in {ahead} min" if ahead < 60 else u("at {time}", time=f"{start // 60:02d}:{start % 60:02d}")), False

    near = schedule.BINDS and travel.near_home(content, location_id)
    for entry in schedule.on_day(content, day) if content.timetable and near else []:
        start, end = schedule.minute_of(entry.start), schedule.minute_of(entry.end)
        if end <= minute or start - minute > EXPECT_AHEAD or entry.location_id not in content.locations:
            continue
        label, now = when(start, end)
        out.append(Expectation(what=entry.what, place=content.locations[entry.location_id].name,
                               location_id=entry.location_id, when=label, now=now,
                               here=entry.location_id == location_id, starts=start))
    names = {loc.name: key for key, loc in content.locations.items()}
    for a in appointments:
        start = schedule.minute_of(a.time)
        if a.place not in names or not (a.now or (a.day == day and 0 < start - minute <= EXPECT_AHEAD)):
            continue
        label, _ = when(start, None)
        out.append(Expectation(what=a.what + (u(" with {who}", who=a.who) if a.who else ""), place=a.place,
                               location_id=names[a.place], when=u("now") if a.now else label, now=a.now,
                               here=names[a.place] == location_id, starts=start))
    if content.curfew is not None and circle_id in content.circles and near:
        start = schedule.minute_of(content.curfew[0])
        room = content.circles[circle_id].common_room
        on = schedule.curfew(content, minute)
        if (on or 0 < start - minute <= 60) and room in content.locations:
            label = u("now") if on else f"in {start - minute} min"
            out.append(Expectation(what=u("Curfew: be in your common room"), place=content.locations[room].name,
                                   location_id=room, when=label, now=on, here=room == location_id, starts=start))
    return sorted(out, key=lambda x: (not x.now, x.starts))


class DebtView(BaseModel):
    """What the character still owes a person (decision 297)."""

    model_config = _FROZEN

    debt_id: int
    npc_id: str
    name: str
    lent: int
    owed: int
    due_day: int
    terms: str
    overdue: int  # days past the due day, 0 if not yet due


def debts_of(conn: sqlite3.Connection, campaign_id: str, player_id: str, day: int) -> list[DebtView]:
    return [DebtView(debt_id=row[0], npc_id=row[1], name=row[2] or row[1], lent=row[3], owed=row[4], due_day=row[5],
                     terms=row[6], overdue=max(0, day - row[5]))
            for row in conn.execute(
                "SELECT d.debt_id, d.npc_id, n.name, d.lent, d.owed, d.due_day, d.terms FROM debt d LEFT JOIN npc n"
                " ON n.campaign_id = d.campaign_id AND n.npc_id = d.npc_id WHERE d.campaign_id = ? AND d.player_id = ?"
                " AND d.owed > 0 ORDER BY d.due_day, d.debt_id", (campaign_id, player_id))]


class StatusResult(BaseModel):
    model_config = _FROZEN

    revision: int
    clock: Clock
    player_id: str
    name: str
    location_id: str
    location_name: str
    scene_start: int  # start of the current scene in game minutes
    money_pennies: int
    attributes: dict[str, int]
    attribute_points: int
    level: int
    level_ups: int = 0  # skill raises since the level began (decision 381)
    milestone_ready: bool = False  # the story may give a level now (decision 400)
    wounds: int = 0  # what the body carries, off every check (decision 294)
    background: str  # soft state from creation
    keepsake: str
    skills: list[SkillView]  # only skills with a row of their own, by skill_id
    inventory: dict[str, int]
    quests: dict[str, str]
    open_roll: OpenRollView | None
    condition: ConditionView
    circle: str | None = None  # name of the academy Circle (decision 254)
    agenda: list[str] = []  # "Now: …", "Next: …", "Curfew" from the timetable (decision 254)
    magic: MagicView | None = None  # decision 255
    cup: list[tuple[str, int]] = []  # the Circle Cup, highest first (decision 256)
    appointments: list[AppointmentView] = []  # open ones, soonest first (decision 265)
    points_lately: list[str] = []  # what somebody took or gave points for in the last turns (decision 409)
    demerits: int = 0
    standing: str = "student"  # or "probation", "expelled" (decision 343), "graduate" (392)
    schooling: graduation.Schooling = graduation.Schooling()  # the final examination and what came of it (decision 392)
    school: list[str] = []  # what the storyteller has to know of a charge, a probation or an expulsion
    grades: list[GradeView] = []  # this term (decision 266)
    calendar: list[str] = []  # school year, term, exams, holidays (decision 266)
    cup_winners: list[tuple[int, str]] = []  # (year, Circle name)
    duel: str | None = None  # "Wendel Pfaff, 1 to 0" while a duel is on (decision 268)
    family: str = ""  # a key of the content's families (decision 280)
    gender: str = ""  # set at creation (decision 293)
    expected: list[Expectation] = []  # what is expected of the character now or soon (decision 296)
    debts: list[DebtView] = []  # open, soonest due first (decision 297)


def thread_changes(conn: sqlite3.Connection, campaign_id: str) -> dict[str, tuple[int, str]]:
    """Threads the character changed (decision 267): key -> (game day, outcome)."""
    return {row[0]: (row[1], row[2]) for row in conn.execute(
        "SELECT thread, day, text FROM thread_outcome WHERE campaign_id = ?", (campaign_id,))}


def places_been(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> set[str]:
    """Every place the character arrived at, from the turns as played (decision 345)."""
    return {row[0] for row in conn.execute(
        "SELECT DISTINCT json_extract(effect.value, '$.location_id') FROM turn, json_each(turn.effects_json) AS effect"
        " WHERE turn.campaign_id = ? AND turn.player_id = ? AND turn.status = 'accepted'"
        " AND turn.effects_json LIKE '%\"enter_location\"%' AND json_extract(effect.value, '$.type') = 'enter_location'",
        (campaign_id, player_id)) if row[0]}


def look(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    player_id: str,
    content: Content = CONTENT,
    wiki: Wiki | None = None,
) -> LookResult:
    """What the character sees at their place. Without `wiki` the world wiki counts."""
    content = places.grown(conn, campaign_id, content)  # decision 289
    base = wiki or default_wiki()
    with db.snapshot(conn):
        wiki = campaign_wiki(conn, campaign_id, base)
        game_minutes, _ = _campaign(conn, campaign_id)
        player = _player(conn, campaign_id, player_id)
        location_id = player["location_id"]
        others = conn.execute(
            "SELECT player_id FROM player WHERE campaign_id = ? AND location_id = ? AND player_id != ?"
            " ORDER BY player_id",
            (campaign_id, location_id, player_id),
        ).fetchall()
        around = wiki.surroundings(content, location_id) if location_id in content.locations else None
        indoors = location_id in content.locations and content.locations[location_id].indoors
        season = climate.season(content, rules.clock(game_minutes, content.start_minute_of_day)[0])  # decision 362
        known_here = known_texts(conn, campaign_id, player, around.location) if around and around.location else []
        things = [
            Thing(
                page_id=page.page_id,
                title=page.title,
                type=page.type,
                frequency=frequency,
                gatherable=not indoors and page.game.item is not None and page.game.item.gather_skill is not None,
                known=known_texts(conn, campaign_id, player, page),
            )
            for page, frequency in (around.occurring if around and _open_land(content, location_id) else ())
            if not page.game.seasons or season in page.game.seasons
        ]
        npcs = conn.execute(
            "SELECT npc_id, name, template_id, description, location_id, wants, fears, secret, edges, origin, state, state_at,"
            " follows = ? AS follows FROM npc WHERE campaign_id = ? AND location_id = ?"
            " ORDER BY name, npc_id",
            (player_id, campaign_id, location_id),
        ).fetchall()
        bonds = _bonds(conn, campaign_id, player_id)
        bodies = npc_bodies(conn, campaign_id, game_minutes)  # decision 294
        last_met = {row[0]: row[1] for row in conn.execute(
            "SELECT npc_id, MAX(game_minutes) FROM npc_memory WHERE campaign_id = ? AND player_id = ? GROUP BY npc_id",
            (campaign_id, player_id))}
        place_memory = [row["text"] for row in conn.execute(
            "SELECT text FROM place_memory WHERE campaign_id = ? AND location_id = ? ORDER BY memory_id DESC LIMIT ?",
            (campaign_id, location_id, rules.MAX_PLACE_MEMORY_SHOWN),
        )][::-1]

    location = content.locations.get(location_id)
    place = around.location if around else None
    ruled_by = place.game.ruled_by if place else content.locations[content.top(location_id)].realm if location is not None else None
    return LookResult(
        location_id=location_id,
        name=location.name if location else location_id,
        description=location.description if location else "",
        parent_id=location.parent_id if location else None,
        x=location.x if location else None,
        y=location.y if location else None,
        exits=[_exit(content, location_id, target, minutes) for target, minutes in content.exits(location_id)],
        others_here=[row["player_id"] for row in others],
        clock=_clock(game_minutes, content),
        regions=[page.title for page in around.regions] if around else [],
        landscapes=[page.title for page in around.landscapes] if around else [],
        wealth=place.game.wealth if place else None,
        ruled_by=(wiki.pages[ruled_by].title if ruled_by in wiki.pages else ruled_by) if ruled_by else None,
        known_here=known_here,
        things=things,
        npcs=[_npc_view(row, wiki, bonds).model_copy(update={"body": bodies.get(row["npc_id"], []),
                                                             "last_met": last_met.get(row["npc_id"])}) for row in npcs],
        place_memory=place_memory,
    )


def examine(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    player_id: str,
    page_id: str,
    content: Content = CONTENT,
    wiki: Wiki | None = None,
) -> ExamineResult:
    """Look without a roll: what everyone sees and what the character knows already (decision 64).
    Only pages that belong to the character's place. They learn more through the action `examine`."""
    content = places.grown(conn, campaign_id, content)  # decision 289
    base = wiki or default_wiki()
    with db.snapshot(conn):
        _campaign(conn, campaign_id)
        wiki = campaign_wiki(conn, campaign_id, base)
        player = _player(conn, campaign_id, player_id)
        page = pages_here(wiki, content, player["location_id"]).get(page_id)
        if page is None:
            raise UnknownPage(page_id)
        known = known_texts(conn, campaign_id, player, page)
    return ExamineResult(
        page_id=page.page_id,
        title=page.title,
        type=page.type,
        description=page.description,
        text=page.body,
        known=known,
    )


def npcs(
    conn: sqlite3.Connection, *, campaign_id: str, wiki: Wiki | None = None, player_id: str | None = None
) -> list[NpcView]:
    """All NPCs of the campaign, by name. `location_id` shows where they are; with `player_id` also attitude and
    memory towards this character."""
    base = wiki or default_wiki()
    with db.snapshot(conn):
        _campaign(conn, campaign_id)
        rows = conn.execute(
            "SELECT npc_id, name, template_id, description, location_id, wants, fears, gone FROM npc"
            " WHERE campaign_id = ? ORDER BY name, npc_id",
            (campaign_id,),
        ).fetchall()
        bonds = _bonds(conn, campaign_id, player_id) if player_id else ({}, {})
    return [_npc_view(row, base, bonds) for row in rows]


def npc_bodies(conn: sqlite3.Connection, campaign_id: str, now: int) -> dict[str, list[str]]:
    """What each person's body carries now (decision 294): npc_id -> ["split lip", "broken nose (serious)"]."""
    out: dict[str, list[str]] = {}
    for row in conn.execute("SELECT npc_id, text, serious FROM body_condition WHERE campaign_id = ? AND npc_id IS NOT NULL"
                            " AND since <= ? AND until > ? ORDER BY condition_id", (campaign_id, now, now)):
        out.setdefault(row[0], []).append(row[1] + (" (serious)" if row[2] else ""))
    return out


def player_body(conn: sqlite3.Connection, campaign_id: str, player_id: str, now: int) -> list[str]:
    """What the character's body carries now (decision 294), with how long it has been there."""
    return [row[0] + (" (serious)" if row[1] else "") for row in conn.execute(
        "SELECT text, serious FROM body_condition WHERE campaign_id = ? AND player_id = ? AND npc_id IS NULL"
        " AND since <= ? AND until > ? ORDER BY condition_id", (campaign_id, player_id, now, now))]


def _bonds(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> tuple[dict[str, sqlite3.Row], dict[str, list[str]]]:
    """Attitude, tie and the last lines of memory of all NPCs towards a character (decisions 197 and 401)."""
    stands = {row["npc_id"]: row for row in conn.execute(
        "SELECT npc_id, attitude, tie, tie_since FROM npc_bond WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    )}
    memories: dict[str, list[str]] = {}
    for row in conn.execute(
        "SELECT npc_id, text FROM npc_memory WHERE campaign_id = ? AND player_id = ? ORDER BY memory_id",
        (campaign_id, player_id),
    ):
        memories.setdefault(row["npc_id"], []).append(row["text"])
    return stands, {npc: lines[-rules.MAX_NPC_MEMORY_SHOWN:] for npc, lines in memories.items()}


def spoken_with(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> set[str]:
    """The names, in small letters, of everybody who has spoken in this character's story (decision 401)."""
    said: set[str] = set()
    for row in conn.execute("SELECT narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND narration LIKE '%[[%'",
                            (campaign_id, player_id)):
        said.update(name.strip().casefold() for name in re.findall(r"\[\[([^\[\]|]{1,80})", row[0]))
    return said


def _npc_view(row: sqlite3.Row, wiki: Wiki, bonds: tuple[dict, dict] = ({}, {})) -> NpcView:
    template = wiki.pages.get(row["template_id"])
    stands, memories = bonds
    stand = stands.get(row["npc_id"])
    return NpcView(
        npc_id=row["npc_id"],
        name=row["name"],
        template_id=row["template_id"],
        template_title=template.title if template else row["template_id"],
        description=row["description"],
        location_id=row["location_id"],
        wants=row["wants"],
        fears=row["fears"],
        secret=row["secret"] if "secret" in row.keys() else "",
        follows=bool(row["follows"]) if "follows" in row.keys() else False,
        gone=row["gone"] if "gone" in row.keys() else None,
        edges=row["edges"] if "edges" in row.keys() else "",
        origin=row["origin"] if "origin" in row.keys() else "",
        state=row["state"] if "state" in row.keys() else "",
        state_at=row["state_at"] if "state_at" in row.keys() else None,
        attitude=stand["attitude"] if stand else 0,
        tie=stand["tie"] if stand else "",
        tie_since=stand["tie_since"] if stand else None,
        memories=memories.get(row["npc_id"], []),
    )


def lookup(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    query: str,
    wiki: Wiki | None = None,
    limit: int = search.SEARCH_LIMIT,
) -> list[search.Hit]:
    """Look something up (decision 140): a few sections from canon and campaign pages, no turn.
    Levels of knowledge do not stand in the index."""
    with db.snapshot(conn):
        _campaign(conn, campaign_id)
        world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
    return search.FullTextRetriever(world).search(query, limit)


def facts(conn: sqlite3.Connection, *, campaign_id: str, player_id: str) -> list[FactView]:
    """What the character has noted, in the order it was learned."""
    with db.snapshot(conn):
        _campaign(conn, campaign_id)
        _player(conn, campaign_id, player_id)
        rows = conn.execute(
            "SELECT kind, text, subject, source_npc_id, game_minutes FROM fact"
            " WHERE campaign_id = ? AND player_id = ? ORDER BY fact_id",
            (campaign_id, player_id),
        ).fetchall()
    return [FactView(**dict(row)) for row in rows]


def known_texts(conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, page: Page) -> list[str]:
    return [stage.text for stage in stages_for(conn, campaign_id, player, page) if stage.known]


POINTS_REMEMBERED = 4  # exchanges


def points_lately(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[str]:
    """The Circle points of the last few exchanges, oldest first: "-5, boots on the desk (Magister Kaltenbach)" (decision 409)."""
    rows = conn.execute(
        "SELECT t.effects_json FROM turn t JOIN (SELECT request_id FROM exchange WHERE campaign_id = ? AND player_id = ?"
        " ORDER BY exchange_id DESC LIMIT ?) x ON t.request_id = x.request_id OR substr(t.request_id, 1, length(x.request_id) + 1) = x.request_id || '/'"
        " WHERE t.campaign_id = ? AND t.player_id = ? AND t.status = 'accepted' AND t.effects_json LIKE '%award_points%' ORDER BY t.turn_id",
        (campaign_id, player_id, POINTS_REMEMBERED, campaign_id, player_id)).fetchall()
    return [f"{effect['points']:+d}, {effect['reason']}" for (effects,) in rows for effect in json.loads(effects)
            if effect.get("type") == "award_points" and effect.get("reason")]


def status(
    conn: sqlite3.Connection, *, campaign_id: str, player_id: str, content: Content = CONTENT
) -> StatusResult:
    """The character's state with clock, revision and open roll."""
    content = places.grown(conn, campaign_id, content)  # decision 289
    with db.snapshot(conn):
        game_minutes, revision = _campaign(conn, campaign_id)
        seed = conn.execute("SELECT seed FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()["seed"]
        player = _player(conn, campaign_id, player_id)
        skills = conn.execute(
            "SELECT skill_id, value, ticks, ups, ticked_scene FROM player_skill"
            " WHERE campaign_id = ? AND player_id = ? ORDER BY skill_id",
            (campaign_id, player_id),
        ).fetchall()
        inventory = conn.execute(
            "SELECT item_id, quantity FROM inventory"
            " WHERE campaign_id = ? AND player_id = ? AND quantity > 0 ORDER BY item_id",
            (campaign_id, player_id),
        ).fetchall()
        quests = conn.execute(
            "SELECT quest_id, status FROM quest_state WHERE campaign_id = ? AND player_id = ?"
            " ORDER BY quest_id",
            (campaign_id, player_id),
        ).fetchall()
        open_roll = conn.execute(
            "SELECT player_id, skill_id, difficulty, dc, bonus, ticks_on_success, reason, minutes, npc_roll_json,"
            " on_success_json, cast_json FROM open_roll WHERE campaign_id = ? AND player_id = ?",
            (campaign_id, player_id),
        ).fetchone()
        attributes = player_attributes(conn, campaign_id, player_id)
        formulas = known_formulas(conn, campaign_id, player_id) if rules.MAGIC is not None else {}
        standings = cup(conn, campaign_id, content) if content.circles else []

    scene = rules.scene_start(player["arrived_at"], game_minutes, content.start_minute_of_day)
    location = content.locations.get(player["location_id"])
    appointments = appointments_of(conn, campaign_id, player_id, game_minutes, content)
    today = rules.clock(game_minutes, content.start_minute_of_day)[0]
    standing = hearing.standing(conn, campaign_id, player_id, today) if content.hearing is not None else "student"
    schooling = graduation.schooling(conn, campaign_id, player_id, content, today)
    # decision 343: nothing on the timetable is meant for someone expelled; who is done with school keeps the meals for a while (392)
    meals = tuple(e for e in content.timetable if e.who == "everyone" and e.kind != "class") if schooling.bed_until else ()
    school = content if standing not in hearing.OUT else content.model_copy(update={"timetable": meals, "curfew": None})
    duel = next((f"{row[0]}, {row[1]} to {row[2]}" for row in conn.execute(
        "SELECT n.name, d.wins, d.losses FROM duel d JOIN npc n ON n.campaign_id = d.campaign_id"
        " AND n.npc_id = d.npc_id WHERE d.campaign_id = ? AND d.player_id = ?", (campaign_id, player_id))), None)
    return StatusResult(
        revision=revision,
        clock=_clock(game_minutes, content),
        player_id=player_id,
        name=player["name"],
        location_id=player["location_id"],
        location_name=location.name if location else player["location_id"],
        scene_start=scene,
        money_pennies=player["money_pennies"],
        attributes=attributes,
        attribute_points=player["attribute_points"],
        level=rules.level(sum(row["ups"] for row in skills), milestones(conn, campaign_id, player_id)[0]),
        level_ups=sum(row["ups"] for row in skills) % rules.SKILL_UPS_PER_LEVEL,
        milestone_ready=milestone_ready(conn, campaign_id, player_id, game_minutes),
        wounds=rules.body_malus(body_conditions(conn, campaign_id, player_id, game_minutes)),
        background=player["background"],
        keepsake=player["keepsake"],
        family=player["family"],
        gender=player["gender"] if "gender" in player.keys() else "",
        skills=[
            SkillView(
                skill_id=row["skill_id"],
                name=rules.SKILLS[row["skill_id"]].name if row["skill_id"] in rules.SKILLS else row["skill_id"],
                value=row["value"],
                ticks=row["ticks"],
                ticked_this_scene=row["ticked_scene"] == scene,
            )
            for row in skills
        ],
        inventory={row["item_id"]: row["quantity"] for row in inventory},
        quests={row["quest_id"]: row["status"] for row in quests},
        open_roll=_open_roll_view(open_roll, _magic(player, attributes, formulas, game_minutes, content), duel is not None, attributes,
                                  next((row["value"] for row in skills if row["skill_id"] == open_roll["skill_id"]), 0)) if open_roll else None,
        condition=_condition(player, game_minutes, seed, content),
        circle=content.circles[player["circle"]].name if player["circle"] in content.circles else None,
        agenda=agenda_lines(school, game_minutes) + [_appointment_line(a, content) for a in appointments],
        appointments=appointments,
        expected=expectations(school, game_minutes, player["location_id"], player["circle"], appointments),
        debts=debts_of(conn, campaign_id, player_id, rules.clock(game_minutes, content.start_minute_of_day)[0]),
        points_lately=points_lately(conn, campaign_id, player_id) if standings else [],
        demerits=player["demerits"],
        standing=standing,
        schooling=schooling,
        school=hearing.state_lines(conn, campaign_id, player_id, content, today, content.away(player["location_id"]))
        + graduation.state_lines(schooling, today),
        grades=[] if standing == "graduate" else grades_of(conn, campaign_id, player_id, today, content),
        calendar=schedule.calendar_lines(content, today)[standing == "graduate":],  # no school year of theirs any more
        duel=duel,
        cup_winners=[(row[0], content.circles[row[1]].name) for row in conn.execute(
            "SELECT year, circle_id FROM cup_winner WHERE campaign_id = ? ORDER BY year", (campaign_id,))
            if row[1] in content.circles],
        magic=_magic(player, attributes, formulas, game_minutes, content),
        cup=standings,
    )


def _magic(player, attributes, formulas, game_minutes: int, content: Content) -> MagicView | None:
    if rules.MAGIC is None:
        return None
    cap = rules.charge_cap(attributes)
    return MagicView(
        charge=rules.charge_now(player["charge"], player["charge_at"], game_minutes, cap),
        cap=cap,
        regen_minutes=rules.MAGIC.regen_minutes,
        burn=player["burn"],
        marks=player["storm_marks"],
        formulas=[
            FormulaView(formula_id=key, name=rules.FORMULAS[key].name, effect=rules.SKILLS[rules.FORMULAS[key].effect].name,
                        mastery=row["mastery"], cost=rules.FORMULAS[key].cost)
            for key, row in formulas.items() if key in rules.FORMULAS
        ],
        taught_here=[rules.FORMULAS[key].name for key in teachable_formulas(content, player["location_id"], game_minutes)
                     if key not in formulas],
    )


def appointments_of(conn: sqlite3.Connection, campaign_id: str, player_id: str, game_minutes: int,
                    content: Content) -> list[AppointmentView]:
    """Open appointments, soonest first (decision 265)."""
    from valar.resolve import APPOINTMENT_EARLY, APPOINTMENT_MINUTES, appointment_minute

    names = {row[0]: row[1] for row in conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (campaign_id,))}
    out = []
    for row in conn.execute(
        "SELECT npc_id, location_id, day, start, what, kind FROM appointment WHERE campaign_id = ? AND player_id = ?"
        " AND status = 'open' ORDER BY day, start", (campaign_id, player_id)
    ):
        begins = appointment_minute(row["day"], row["start"], content)
        place = content.locations.get(row["location_id"])
        out.append(AppointmentView(
            day=row["day"], time=f"{row['start'] // 60:02d}:{row['start'] % 60:02d}",
            place=place.name if place else row["location_id"], who=names.get(row["npc_id"]) if row["npc_id"] else None,
            what=row["what"], kind=row["kind"],
            now=begins - APPOINTMENT_EARLY <= game_minutes < begins + APPOINTMENT_MINUTES,
        ))
    return out


def _appointment_line(a: AppointmentView, content: Content) -> str:
    who = f" with {a.who}" if a.who else ""
    if a.now:
        return f"Appointment NOW{who} at {a.place} ({a.time}): {a.what}"
    when = f"{schedule.weekday_name(content, a.day)}, day {a.day}" if content.weekdays else f"day {a.day}"
    return f"Appointment {when}, {a.time}{who} at {a.place}: {a.what}"


def agenda_lines(content: Content, game_minutes: int) -> list[str]:
    """What the timetable says now and next (decision 254); empty without a timetable."""
    day, minute = rules.clock(game_minutes, content.start_minute_of_day)
    found = schedule.agenda(content, day, minute)
    if found is None:
        return []
    names = {member.npc_id: member.name for member in content.cast}
    lines = [f"Today: {found.weekday}, day {day}"] if found.weekday else []
    lines += [f"Now: {schedule.describe(entry, content, names)}" for entry in found.now]
    if found.next is not None:
        when = f"{schedule.weekday_name(content, found.next_day)} " if found.next_day else ""
        lines.append(f"Next: {when}{schedule.describe(found.next, content, names)}")
    if found.curfew and schedule.BINDS:
        lines.append(f"Curfew ({content.curfew[0]}–{content.curfew[1]}): students belong in their common rooms")
    return lines


def _open_land(content: Content, location_id: str) -> bool:
    """Where plants and animals of the land are found (decision 362): with grounds of a college, not in the rooms and
    houses inside another place."""
    return not content.grounds or location_id not in content.locations or \
        content.locations[content.anchor(location_id)].parent_id is None


def _condition(player: sqlite3.Row, game_minutes: int, seed: int, content: Content) -> ConditionView:
    day, _ = rules.clock(game_minutes, content.start_minute_of_day)
    today = climate.weather(content, default_wiki(), player["location_id"], seed, day)  # decision 362
    stage = rules.exhaustion(player["fatigue_debt"], player["awake_since"], game_minutes)
    return ConditionView(
        hunger=player["hunger"],
        hunger_name=rules.HUNGER_NAMES[player["hunger"]],
        exhaustion=stage,
        exhaustion_name=rules.EXHAUSTION_NAMES[stage],
        awake_hours=(game_minutes - player["awake_since"]) // 60,
        weather=today.name,
        malus=rules.check_malus("", player["hunger"], stage, today),
    )


def _bonus_parts(row: sqlite3.Row, magic: "MagicView | None", formula_id: str | None, attributes: dict[str, int], value: int) -> tuple[tuple[str, int], ...]:
    """What the bonus of a roll is made of: the attribute, the skill, the formula, and all the rest (tired, hurt, the weather)."""
    if row["skill_id"] not in rules.SKILLS or not attributes:
        return ()
    lead = max(rules.SKILLS[row["skill_id"]].attributes, key=lambda key: rules.attribute_modifier(attributes[key]))
    parts = [(rules.ATTRIBUTE_NAMES[lead], rules.attribute_modifier(attributes[lead])), (rules.SKILLS[row["skill_id"]].name, rules.skill_bonus(value))]
    formula = next((f for f in magic.formulas if f.formula_id == formula_id), None) if magic and formula_id else None
    if formula is not None:
        parts.append((formula.name, rules.formula_bonus(formula.mastery)))
    parts.append((u("how things stand"), row["bonus"] - sum(value for _, value in parts)))
    return tuple(part for part in parts if part[1])


def _open_roll_view(row: sqlite3.Row, magic: "MagicView | None" = None, duel: bool = False, attributes: dict[str, int] | None = None,
                    value: int = 0) -> OpenRollView:
    values = {key: row[key] for key in row.keys() if key not in ("npc_roll_json", "on_success_json", "cast_json")}
    npc_roll = NpcRoll.model_validate_json(row["npc_roll_json"]) if row["npc_roll_json"] else None
    consequences = CONSEQUENCES.validate_json(row["on_success_json"])
    stakes = tuple(c.line() for c in consequences if c.type == "stake")
    cast, held = None, magic.charge if magic else None
    if "cast_json" in row.keys() and row["cast_json"]:  # decision 255: the price of the magic, before the roll
        cast = Cast.model_validate_json(row["cast_json"])
        stakes += (cast_line(cast, held, attributes),)
        values |= {"cost": cast.cost, "held": held or 0}
    values["parts"] = _bonus_parts(row, magic, cast.formula_id if cast else None, attributes or {}, value)
    weighty = approach.weighty(npc_roll is not None, consequences, cast, held)
    return OpenRollView(**values, npc_roll=npc_roll, stakes=stakes, weighty=weighty, ways=approach.offered(weighty, consequences, duel))


def cast_line(cast: Cast, charge: int | None, attributes: dict[str, int] | None = None) -> str:
    how = rules.FORMULAS[cast.formula_id].name if cast.formula_id in rules.FORMULAS else u("raw, without a formula: one step harder")
    line = u("Draws {cost} charge ({how})", cost=cast.cost, how=how)
    if charge is not None and charge < cast.cost:
        if not attributes:
            return line + u("; you hold {charge}: overdrawing risks storm-burn", charge=charge)
        burn, lasting = rules.burn_risk(cast.cost - charge, attributes)
        line += u("; you hold {charge}. Storm-burn: {burn} %", charge=charge, burn=burn)
        if lasting:  # "overdrawing risks storm-burn" said nothing of a Constitution lost for good (played, 400)
            line += u(", and {lasting} % that you collapse, weaker for good", lasting=lasting)
    return line


def _campaign(conn: sqlite3.Connection, campaign_id: str) -> tuple[int, int]:
    row = conn.execute(
        "SELECT game_minutes, revision FROM campaign WHERE campaign_id = ?", (campaign_id,)
    ).fetchone()
    if row is None:
        raise UnknownCampaign(campaign_id)
    return row["game_minutes"], row["revision"]


def _player(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()
    if row is None:
        raise UnknownPlayer(player_id)
    return row


def _exit(content: Content, origin: str, target: str, minutes: int) -> Exit:
    route = content.route_between(origin, target)
    return Exit(
        location_id=target,
        name=content.locations[target].name,
        minutes=minutes,
        distance_m=content.route_length(route),
        direction=rules.compass(content.locations[origin].point, content.locations[target].point),
        fare_pennies=route.fare_pennies,
        danger=route.danger,
    )


def _clock(game_minutes: int, content: Content) -> Clock:
    day, minute = rules.clock(game_minutes, content.start_minute_of_day)
    return Clock(game_minutes=game_minutes, day=day, time=f"{minute // 60:02d}:{minute % 60:02d}")
