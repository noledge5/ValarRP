"""Rules engine: tables and pure calculations from docs/RULES.md. No database access.

The IDs (MECH, DIFF, SKILL, PROG) are stable; the code refers to them. Setting-specific tables (attributes, skills,
contest pairs, currency, weather, names, character creation) come from the setting's rules.yaml (decision 249).
"""

import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from valar.models import AttemptDuration, DifficultyId, Frequency, Growth, Outcome, RouteKind
from valar.setting import SETTING

_DATA = SETTING.rules

# --- attributes (ATTR-01 to ATTR-06) ---

ATTRIBUTES = tuple(a.id for a in _DATA.attributes)
ATTRIBUTE_NAMES = {a.id: a.name for a in _DATA.attributes}
MAX_ATTRIBUTE = _DATA.max_attribute  # never higher, with points from the pool either (PROG, decision 49)


def attribute_modifier(value: int) -> int:
    """MECH-08: floor((value - 10) / 2). 9 -> -1, 10 and 11 -> 0, 12 -> +1."""
    return (value - 10) // 2


# --- Skills (SKILL) ---


@dataclass(frozen=True)
class Skill:
    name: str
    attributes: tuple[str, ...]  # leading attributes; MECH-09: the higher modifier counts
    group: str  # category from RULES.md; the web page groups creation by it


SKILLS: dict[str, Skill] = {key: Skill(s.name, s.attributes, s.group) for key, s in _DATA.skills.items()}
PERCEPTION_SKILL = _DATA.perception_skill  # the weather acts on this skill (decision 101)

MAX_SKILL = 100


def skill_bonus(skill_value: int) -> int:
    """MECH-02: abrunden(SKILL / 10). Skill 18 -> +1, Skill 20 -> +2."""
    return skill_value // 10


def check_bonus(skill_id: str, skill_value: int, attributes: Mapping[str, int]) -> int:
    """Bonus on the d20 (MECH-01): best leading attribute modifier plus skill bonus."""
    lead = max(attribute_modifier(attributes[a]) for a in SKILLS[skill_id].attributes)
    return lead + skill_bonus(skill_value)


# --- Schwierigkeit (DIFF) ---


# Experience points (decision 400): the harder a check, the more it teaches; the better a skill, the more the next point needs.
# In the code and the save they are called ticks, as they always were.
XP_PER_DC = 5  # for every point of the DC above XP_FROM
XP_FROM = 6
XP_BASE = 30  # the next skill point needs this much
XP_PER_SKILL = 2  # and so much more for every point the skill has already
XP_FAILED = 50  # percent of it for a check that failed: one learns from that too
XP_AGAIN = 50  # percent for the same skill again in the same scene; magic pays with charge instead
XP_LEAP = 2  # times as much when the storyteller calls it a leap
XP_LESSON = 20  # learned without a check: a lesson followed, a trick shown


def check_xp(dc: int) -> int:
    """What a check against this DC teaches when it succeeds: 30 at DC 12, 70 at DC 20."""
    return max(XP_PER_DC, XP_PER_DC * (dc - XP_FROM))


def share(xp: int, percent: int) -> int:
    return (xp * percent + 99) // 100


@dataclass(frozen=True)
class Difficulty:
    dc: int  # Schwierigkeitsgrad (SG)

    @property
    def ticks(self) -> int:
        return check_xp(self.dc)


DIFFICULTIES: dict[DifficultyId, Difficulty] = {
    "DIFF-01": Difficulty(8),
    "DIFF-02": Difficulty(10),
    "DIFF-03": Difficulty(12),
    "DIFF-04": Difficulty(14),
    "DIFF-05": Difficulty(16),
    "DIFF-06": Difficulty(20),
    "DIFF-07": Difficulty(24),  # proposal, still open
}

ROUTINE_NEEDED = 5  # Against grinding: if a 5 at most was needed, there are no ticks


def ticks_on_success(difficulty: DifficultyId, bonus: int, *, ticked_this_scene: bool = False) -> int:
    """Possible experience, worked out when it opens. None for routine, and only a part if the same skill
    has brought some in this scene (decisions 50, 58 and 400)."""
    return xp_open(DIFFICULTIES[difficulty].dc, bonus, ticked_this_scene=ticked_this_scene)


def xp_open(dc: int, bonus: int, *, ticked_this_scene: bool = False) -> int:
    if dc - bonus <= ROUTINE_NEEDED:
        return 0
    return share(check_xp(dc), XP_AGAIN) if ticked_this_scene else check_xp(dc)


def xp_for(worth: int, outcome: Outcome, much: Growth = "step") -> int:
    """What a check that was worth so much teaches after all: by its outcome and by the storyteller's word."""
    if much == "none":
        return 0
    won = outcome in ("success", "critical_success")
    return (worth if won else share(worth, XP_FAILED)) * (XP_LEAP if much == "leap" else 1)


def practice_difficulty(bonus: int) -> DifficultyId:
    """How hard an exercise is: the easiest tier that is no routine any more. Whoever is better practises harder things (decision 400)."""
    tiers = sorted(DIFFICULTIES, key=lambda key: DIFFICULTIES[key].dc)
    return next((key for key in tiers if DIFFICULTIES[key].dc - bonus > ROUTINE_NEEDED), tiers[-1])


# --- contest (MECH-05, decisions 63 and 100) ---

# Player's skill → the NPC's opposing skill. A skill without a pair cannot be a contest.
CONTEST_PAIRS: dict[str, str] = dict(_DATA.contest_pairs)


def contest_difficulty(npc_total: int) -> DifficultyId | None:
    """The highest DIFF tier whose DC does not exceed the NPC's total; None below DC 8."""
    reached = [d for d, values in DIFFICULTIES.items() if values.dc <= npc_total]
    return max(reached, key=lambda d: DIFFICULTIES[d].dc) if reached else None


def contest_ticks(npc_total: int, bonus: int, *, ticked_this_scene: bool = False) -> int:
    """Possible experience of a contest: the NPC's total is the DC."""
    return xp_open(npc_total, bonus, ticked_this_scene=ticked_this_scene)


# --- Ausgang einer Probe (MECH-03, -04, -07) ---


def outcome(die: int, total: int, dc: int) -> Outcome:
    """Natural 20 and 1 come first. Near miss: total = DC - 1 or DC - 2."""
    if die == 20:
        return "critical_success"
    if die == 1:
        return "fumble"
    if total >= dc:
        return "success"
    if total >= dc - 2:
        return "near_miss"
    return "failure"


def needed(dc: int, bonus: int) -> int:
    """The number the d20 has to show: a natural 20 always works, a 1 never does."""
    return max(2, min(20, dc - bonus))


# --- Fortschritt (PROG) ---

# (highest skill value of the band, ticks for +1 skill point); PROG-01 to PROG-05
SKILL_UPS_PER_LEVEL = 10


def ticks_per_point(target_value: int) -> int:
    """Experience to go from the point before to the skill value `target_value`: 30 for the first, 54 for the 13th, 228 for the last."""
    if not 1 <= target_value <= MAX_SKILL:
        raise ValueError(f"Skill value outside 1..{MAX_SKILL}: {target_value}")
    return XP_BASE + XP_PER_SKILL * (target_value - 1)


def add_ticks(value: int, ticks: int, gained: int) -> tuple[int, int, int]:
    """Turns ticks into skill points. Returns (new value, new ticks, points gained).

    Ticks left over stay for the next point, several raises at once are possible.
    Bei Skill 100 verfallen Ticks.
    """
    points = 0
    ticks += gained
    while value < MAX_SKILL and ticks >= ticks_per_point(value + 1):
        ticks -= ticks_per_point(value + 1)
        value += 1
        points += 1
    if value >= MAX_SKILL:
        ticks = 0
    return value, ticks, points


def level(skill_ups: int, milestones: int = 0) -> int:
    """Starting level 1; one level more per 10 skill raises (in any skills) and for every milestone (decision 400)."""
    return 1 + skill_ups // SKILL_UPS_PER_LEVEL + milestones


MILESTONE_DAYS = 7  # at most one in so many days


# --- time and scene (decisions 53, 57, 59) ---

MINUTES_PER_DAY = 24 * 60

# Duration of free attempts: the model chooses the category, the code the minutes.
ATTEMPT_MINUTES: dict[AttemptDuration, int] = dict(_DATA.attempt_minutes)  # type: ignore[arg-type]


def clock(game_minutes: int, start_minute_of_day: int) -> tuple[int, int]:
    """(Day from 1, minute of the day). The day is derived from the game time."""
    day, minute = divmod(start_minute_of_day + game_minutes, MINUTES_PER_DAY)
    return day + 1, minute


def last_midnight(game_minutes: int, start_minute_of_day: int) -> int:
    """Game minute of the last midnight before or exactly at `game_minutes`.

    Before the first midnight the result is negative (the midnight before the game began).
    """
    return game_minutes - (start_minute_of_day + game_minutes) % MINUTES_PER_DAY


def scene_start(arrived_at: int, game_minutes: int, start_minute_of_day: int) -> int:
    """Start of a character's current scene, in game minutes. It identifies the scene.

    A scene ends with a change of place (arrival) and at midnight; the later counts.
    """
    return max(arrived_at, last_midnight(game_minutes, start_minute_of_day))


# --- space: coordinates, ways, travel time (decisions 75 to 78) ---

# Map: x to the east, y to the north, in whole metres.
Point = tuple[int, int]

# Travel speed on foot by kind of way, in metres per hour. Proposal, test values.
TRAVEL_METERS_PER_HOUR: dict[RouteKind, int] = dict(_DATA.travel_meters_per_hour)  # type: ignore[arg-type]

# in the setting's language (measured: "SO" for south-east in the English academy, decision 261)
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def path_length(points: Sequence[Point]) -> int:
    """Length of a line in whole metres (rounded)."""
    return round(sum(math.dist(a, b) for a, b in zip(points, points[1:])))


CLIMB_METRES = 10  # a minute more for every ten metres of stairs or slope (decision 384)


def travel_minutes(length_m: int, kind: RouteKind, up: int = 0) -> int:
    """Travel time for a length of way and the metres climbed on it, rounded up to whole minutes, at least 1."""
    pace = TRAVEL_METERS_PER_HOUR[kind]
    return max(1, -(-(length_m * 60 * CLIMB_METRES + up * pace) // (pace * CLIMB_METRES)))


def compass(origin: Point, target: Point) -> str | None:
    """Compass direction from `origin` to `target` in eight directions, as the crow flies. None for the same point."""
    dx, dy = target[0] - origin[0], target[1] - origin[1]
    if dx == dy == 0:
        return None
    degrees = math.degrees(math.atan2(dx, dy)) % 360  # 0 = north, clockwise
    return COMPASS[round(degrees / 45) % 8]


# --- money (decision 32) ---

# The currency's denominations, largest first; the smallest is stored (Valar 1: Gulden, Groschen, Pfennig).
CURRENCY: tuple[tuple[str, int], ...] = tuple((d.name, d.value) for d in _DATA.currency)


def parse_money(value: int | str) -> int:
    """Money as it is said (decision 297): "3 Groschen", "1 Gulden 5 Groschen", "3 groschen and 4 pfennig"; a bare
    number is the smallest coin. Raises ValueError when nothing in it is money."""
    if isinstance(value, bool):
        raise ValueError("not money")
    if isinstance(value, int):
        return value
    if value is None:  # decision 299: "amount": null is no money, never a crash (measured: the law bench)
        return 0
    if isinstance(value, float):
        return int(value)
    if not isinstance(value, str):
        raise ValueError(f"not money: {value!r}")
    text = value.strip().casefold()
    if re.fullmatch(r"\d+", text):
        return int(text)
    total, found = 0, False
    for count, word in re.findall(r"(\d+)\s*([a-zäöüß]+)", text):
        coin = next((v for name, v in CURRENCY if word.startswith(name.casefold()[:4])), None)
        if coin is not None:
            total, found = total + int(count) * coin, True
    if not found:
        raise ValueError(f"not money: {value!r}")
    return total


def format_money(pennies: int) -> str:
    """An amount in the smallest unit as denominations, e.g. “1 Gulden, 2 Groschen”; zero as “0 Pfennig”."""
    parts = []
    rest = pennies
    for name, value in CURRENCY:
        count, rest = divmod(rest, value)
        if count:
            parts.append(f"{count} {name}")
    return ", ".join(parts) if parts else f"0 {CURRENCY[-1][0]}"


# --- the code's randomness (decision 62) ---


def turn_rng(seed: int, revision: int) -> random.Random:
    """A turn's randomness: from the campaign's seed and the revision before the turn.
    The same seed and the same course give the same rolls."""
    return random.Random(f"valar:{seed}:{revision}")


# --- examining and gathering (decisions 64 and 92) ---

PASSIVE_BASE = 10  # MECH-01 without a roll: 10 + bonus


def passive_known(bonus: int, dc: int) -> bool:
    """A level of knowledge is visible without a roll if 10 + bonus reaches the DC."""
    return PASSIVE_BASE + bonus >= dc


# Gathering by frequency: tier of the roll and highest quantity on success (1 to the highest, evenly spread).
# Vorschlag, Testwerte.
GATHER: dict[Frequency, tuple[DifficultyId, int]] = {
    key: (entry.difficulty, entry.max_quantity) for key, entry in _DATA.gather.items()  # type: ignore[misc]
}


# --- campaign pages (decisions 91 and 117) ---


@dataclass(frozen=True)
class PageTemplate:
    """What a page template sets. The occurrence counts at the character's place; a value makes the page
    an item that can be gathered with `gather_skill`."""

    type: str
    frequency: Frequency | None = None
    value_pennies: int | None = None
    gather_skill: str | None = None


# Test values. The model never creates important people (Person) and places (decision 11).
# Upper limit of a win by the roll's tier in Pfennig (decision 196: ½, 1, 3, 10, 30, 100, 300 day's wages
# of 10 Pfennig). A critical success brings double money, never more than the source has; a failure costs
# half at most (decision 231).
STAKE_CAP: dict[DifficultyId, int] = dict(_DATA.stake_cap)  # type: ignore[arg-type]
# A gift without a roll is at most what an average check could win (decision 252, world law "scale").
GIFT_CAP = STAKE_CAP["DIFF-03"]
WARE_TEMPLATE = _DATA.ware_template  # campaign page of a ware from a stake

PAGE_TEMPLATES: dict[str, PageTemplate] = {
    key: PageTemplate(**t.model_dump()) for key, t in _DATA.page_templates.items()  # type: ignore[arg-type]
}


# --- change of day with consequences (decisions 12, 57 and 101) ---

RATION = _DATA.ration  # item in the pack; wiki page gegenstaende/ration
MEALS_PROVIDED = _DATA.meals_provided  # the academy feeds everyone: nobody goes hungry (decision 254)
MULTI_HOP_MOVES = _DATA.multi_hop_moves  # a move takes the shortest way over several routes (decision 254)
TURN_MINUTES = _DATA.turn_minutes  # time a turn takes when nothing in it takes time (decision 254)
MAX_STAGE = 4
CONDITION_MALUS = (0, -1, -2, -4, -6)  # per level of hunger and exhaustion
HUNGER_NAMES = _DATA.names.hunger
# An NPC's attitude to the character (decision 197): a hard scale, counts as a bonus in a contest.
ATTITUDE_NAMES = dict(_DATA.names.attitude)
MAX_NPC_MEMORY_SHOWN = 4  # this many lines of “what happened between you” stand in the context
MAX_PLACE_MEMORY_SHOWN = 5  # place memory (decision 198)
# wealth of a place in the wiki, 1 to 5 (decision 203)
WEALTH_NAMES = dict(_DATA.names.wealth)
EXHAUSTION_NAMES = _DATA.names.exhaustion
EXHAUSTION_HOURS = (18, 24, 36, 48)  # from this many hours without sleep one level more
SLEEP_MINUTES_PER_STAGE = 6 * 60  # one level less per 6 hours of sleep at a stretch
WAKE_MINUTE_OF_DAY = 6 * 60  # test value: sleep lasts until 6 o'clock
MAX_SLEEP_MINUTES = 12 * 60


def hunger_after_midnight(hunger: int, ate: bool) -> int:
    """One level less with a ration, one more without; level 4 at most."""
    return max(0, hunger - 1) if ate else min(MAX_STAGE, hunger + 1)


def exhaustion(debt: int, awake_since: int, now: int) -> int:
    """Level of exhaustion: levels left from the last sleep plus the levels of the waking hours."""
    hours = (now - awake_since) // 60
    return min(MAX_STAGE, debt + sum(1 for limit in EXHAUSTION_HOURS if hours >= limit))


def sleep_minutes(game_minutes: int, start_minute_of_day: int, wake: int = WAKE_MINUTE_OF_DAY) -> int:
    """Sleep until 6 the next morning (or `wake`), 12 hours at most, 1 minute at least."""
    _, minute = clock(game_minutes, start_minute_of_day)
    until_morning = (wake - minute) % MINUTES_PER_DAY or MINUTES_PER_DAY
    return max(1, min(until_morning, MAX_SLEEP_MINUTES))


def debt_after_sleep(stage: int, minutes: int) -> int:
    return max(0, stage - minutes // SLEEP_MINUTES_PER_STAGE)


@dataclass(frozen=True)
class Weather:
    """A day's weather (autumn table, decision 101). A storm is no magic storm."""

    name: str
    perception: int = 0  # penalty on perception (SKILL-405)
    checks: int = 0  # penalty on all rolls
    travel: float = 1.0  # factor on the travel time


# (highest d20 value, weather)
WEATHER_TABLE: tuple[tuple[int, Weather], ...] = tuple(
    (w.up_to, Weather(w.name, w.perception, w.checks, w.travel)) for w in _DATA.weather
)


def weather_roll(seed: int, day: int) -> int:
    """The d20 for a day's weather: from seed and day, so it is fixed for every day (decision 109)."""
    return random.Random(f"valar:wetter:{seed}:{day}").randint(1, 20)


def weather(roll: int) -> Weather:
    return next(entry for limit, entry in WEATHER_TABLE if roll <= limit)


CALM = WEATHER_TABLE[0][1]


def weather_of_day(seed: int, day: int) -> Weather:
    """Rolled at midnight; the first day is calm."""
    return CALM if day <= 1 else weather(weather_roll(seed, day))


# decision 294: what the body carries weighs on every roll: (light, serious) per kind; all together at most BODY_MALUS_MAX
BODY_MALUS = {"injury": (0, 2), "illness": (1, 2), "drink": (1, 2), "exhaustion": (1, 2), "other": (0, 1)}
BODY_MALUS_MAX = 4


def body_malus(conditions: list[tuple[str, bool]]) -> int:
    """The malus of the character's conditions, as a positive number: (kind, serious) pairs."""
    return min(BODY_MALUS_MAX, sum(BODY_MALUS.get(kind, (0, 1))[int(serious)] for kind, serious in conditions))


def check_malus(skill_id: str, hunger: int, exhaustion_stage: int, today: Weather) -> int:
    """Penalty when a roll opens: hunger and exhaustion count together, and the weather."""
    malus = CONDITION_MALUS[hunger] + CONDITION_MALUS[exhaustion_stage] + today.checks
    return malus + (today.perception if skill_id == PERCEPTION_SKILL else 0)


def travel_minutes_in(minutes: int, today: Weather) -> int:
    return math.ceil(minutes * today.travel)


# --- told scarcity (decision 123) ---

SCARCITY_LEVELS = ("scarce", "gone")  # scarce: one tier harder; gone: gathering is rejected
SCARCITY_MINUTES = {"day": MINUTES_PER_DAY, "week": 7 * MINUTES_PER_DAY, "month": 30 * MINUTES_PER_DAY}


# --- Magic (decision 255): formulas, charge, storm-burn ---

FORMULAS = dict(_DATA.formulas)
MAGIC = _DATA.magic  # None: a setting without magic


def effect_skill(skill_id: str) -> bool:
    """True for the skills whose use draws charge."""
    return MAGIC is not None and skill_id in MAGIC.effect_skills


def charge_cap(attributes: Mapping[str, int]) -> int:
    """The most charge a body holds: the base plus the modifier of the charge attribute, at least 1."""
    assert MAGIC is not None
    return max(1, MAGIC.charge_base + attribute_modifier(attributes[MAGIC.charge_attribute]))


def charge_now(stored: int, stored_at: int, now: int, cap: int) -> int:
    """Charge comes back by itself, one point per regen_minutes, up to the cap."""
    assert MAGIC is not None
    if stored >= cap:
        return cap
    return min(cap, stored + max(0, now - stored_at) // MAGIC.regen_minutes)


def formula_bonus(mastery: int) -> int:
    """A formula's mastery adds like a skill: one per full ten."""
    return mastery // 10


def burn_row(total: int):
    """The storm-burn row for a burn total; None above the last row: the drawer held it."""
    assert MAGIC is not None
    return next((row for row in MAGIC.burn if total <= row.up_to), None)


def burn_total(die: int, over: int, attributes: Mapping[str, int]) -> int:
    """The throw on the storm-burn table for `over` charge that was not there."""
    return die + attribute_modifier(attributes[MAGIC.charge_attribute]) - MAGIC.overdraw_penalty * over


def burn_risk(over: int, attributes: Mapping[str, int]) -> tuple[int, int]:
    """How likely in per cent a storm-burn is, and one that costs something for good (decision 400: the numbers before the roll)."""
    rows = [burn_row(burn_total(die, over, attributes)) for die in range(1, 21)]
    return 5 * sum(row is not None for row in rows), 5 * sum(row is not None and bool(row.lose) for row in rows)


def harder(difficulty: DifficultyId) -> DifficultyId:
    """The next harder tier; DIFF-07 stays."""
    order = list(DIFFICULTIES)
    return order[min(order.index(difficulty) + 1, len(order) - 1)]


# --- character creation (CHAR, decisions 30, 31, 33) ---

_CHAR = _DATA.character
START_ATTRIBUTE = _CHAR.start_attribute  # all attributes start here
START_ATTRIBUTE_POINTS = _CHAR.start_attribute_points  # exactly this many points on top, +1 per point
MAX_START_ATTRIBUTE = _CHAR.max_start_attribute
MAIN_SKILLS, MAIN_SKILL_VALUE = _CHAR.main_skills, _CHAR.main_skill_value
SIDE_SKILLS, SIDE_SKILL_VALUE = _CHAR.side_skills, _CHAR.side_skill_value
# Gifts that do not exist yet (energy has no numbers yet): to be chosen later.
LOCKED_SKILLS = dict(_DATA.locked_skills)


def attribute_points_spent(attributes: Mapping[str, int]) -> int:
    """Points above the starting value; attributes not named keep the starting value."""
    return sum(value - START_ATTRIBUTE for value in attributes.values())


def start_skills(main: Sequence[str], side: Sequence[str]) -> dict[str, int]:
    """Skill values at the start: main and side skills, all others 0 (missing)."""
    return {skill: MAIN_SKILL_VALUE for skill in main} | {skill: SIDE_SKILL_VALUE for skill in side}
