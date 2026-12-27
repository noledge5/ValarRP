"""The drifting world (decisions 374 and 386): the realms have conditions that move a little every game week.

The direction is chance, weighted by season, by where a condition stands and by the others. Something happens only when a
condition has gone far enough: bread grows dear, a road is closed, war is declared; rulers age and die. No model is asked.
This module only reckons; `resolve` puts the week into the change of day and `apply` writes it.

What the character does moves them too (decision 388): the storyteller says what was done and for whom, and `deed` reckons how far
it goes, by the roll that was won for it. What comes of it follows from the same thresholds as everything else.

A character who rules a realm moves it by decree (decision 391): the storyteller says whom a decree helps and who pays for it, `decree`
reckons how far it goes. What stands until it is taken back weighs on every week.
"""

from __future__ import annotations

import math
import random
import re
import sqlite3
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from functools import lru_cache

from valar import continent, setting
from valar.content import Content
from valar.models import Decree, DeedNow, HappeningNow, MoveRealm, RulerNow, StandingNow, WorldDrift
from valar.ui import u
from valar.wiki import default_wiki

EVERY_DAYS = 7  # a step so often; 0: the world stands still
STEP = 6  # the largest step of a condition at a time
BAD = 24  # from here down something happens; it ends BACK points higher
WORSE = 11  # from here down the worse: famine, closed roads
BACK = 12
WAR, TRUCE = 15, 34  # between two realms: war from here down, over from here up
PACT = 88  # an alliance from here up
USUAL = 58  # where a condition starts that nobody wrote down
APART = 9  # so far a new game may begin from what is written down, so that no two begin alike
CONDITIONS = ("harvest", "order", "treasury", "hold")
NEWS_DAYS = 28  # so long people speak of what has happened
NEWS_KM = 40  # what news travels in a day
NEWS_SHOWN = 3
DEEDS_SHOWN = 2  # what the character did there, in a realm's entry and among the news
DEAR, FAMINE = 200, 400  # what food costs then, in percent
ENDS = ("death", "fallen", "left")  # how a rule ends
MOMENTS = ("peace", "won", *ENDS)  # over as soon as they have happened
WORST = ("war", "famine", "closed", "quarrel", "unrest", "dear", "robbers", "empty", "pact")
COVERS = {"famine": "dear", "closed": "robbers"}  # the worse is told, not both
# decision 388: how far one deed of the character moves a condition
DEED_SMALL = 2  # without a roll: a kindness, a word in the right ear
DEED_LOST = 5  # a failed attempt makes things worse by so much
DEED_AFAR = 3  # by letter or rumour, away from the realm
DEED_REACH = {"village": 3, "town": 8, "realm": 100}  # the most, by how far it is felt
DEED_WEEK = 30  # the most that all deeds of a week together move one condition; 0: deeds move nothing
TOPPLE = 16  # a ruler falls by one deed only to a roll won against so much; two less where there is unrest
USURPER = 35  # the hold of one who takes a realm
# decision 391: how a character who rules moves their realm
DECREE = 8  # how far a decree goes at once for whom it helps; half by letter, half again where nobody obeys
DECREE_PRICE = 0.7  # what it costs who pays, as a share of that; so good rule makes a realm better, slowly
DECREE_WEEKS = 0.18  # how a decree that stands weighs on every week, beside chance; its price by the same share
DECREES = 6  # so many stand at a time
ABSENT = 0.15  # how a rule slips from whoever does not live in their realm
TREASURY_POINT = 20_000  # Pfennig in a point of the treasury, for what a ruler takes for themselves
PAYS = {"harvest": "treasury", "order": "treasury", "hold": "treasury", "treasury": "hold", "peace": "treasury", "war": "treasury"}
GRADES = {  # how a condition reads to whoever rules; never a number (296)
    "harvest": ("famine", "bread is dear", "bread is scarce", "enough to eat", "full barns"),
    "order": ("the roads are closed", "robbers on the roads", "thieves about", "mostly safe roads", "safe roads"),
    "treasury": ("an empty treasury", "wages unpaid", "a tight treasury", "a sound treasury", "a full treasury"),
    "hold": ("hardly anybody obeys", "unrest against the rule", "grumbling", "the rule is accepted", "the rule stands firm"),
}


@dataclass(frozen=True)
class Happening:
    kind: str
    realm: str
    other: str = ""  # the second realm of a war or an alliance
    day: int = 1
    ended: int | None = None
    who: str = ""  # who ruled before

    @property
    def key(self) -> tuple[str, str, str]:
        return self.kind, self.realm, self.other


@dataclass(frozen=True)
class Ruler:
    name: str
    age: int  # on the day they came to rule; 0: a council, which does not die
    since: int = 1


@dataclass(frozen=True)
class Deed:
    """What the character did to a realm (decision 388)."""

    day: int
    realm: str
    what: str  # a condition, "peace" with the other realm, or "ruler"
    shift: int
    reach: str
    text: str
    other: str = ""
    known: bool = True  # whether people know whose doing it was


@dataclass(frozen=True)
class Standing:
    """A decree of the character's that stands until it is taken back (decision 391)."""

    realm: str
    helps: str  # a condition, or "peace" with another realm
    costs: str
    text: str
    since: int
    other: str = ""


@dataclass
class World:
    values: dict[str, int] = field(default_factory=dict)  # "skarn.harvest" or "league/skarn", 0 bad to 100 good
    rulers: dict[str, Ruler] = field(default_factory=dict)
    going: dict[tuple[str, str, str], Happening] = field(default_factory=dict)  # what lasts
    past: list[Happening] = field(default_factory=list)
    deeds: list[Deed] = field(default_factory=list)  # the character's, the oldest first
    decrees: list[Standing] = field(default_factory=list)  # what the character ordered where they rule, and what still stands
    stored: bool = False  # whether the game has it written down

    def copy(self) -> World:
        return World(dict(self.values), dict(self.rulers), dict(self.going), list(self.past), list(self.deeds), list(self.decrees),
                     self.stored)

    def pairs(self, realm: str) -> list[str]:
        return [key for key in self.values if "/" in key and realm in key.split("/")]


# --- how it stands at the start ---


@lru_cache(maxsize=4)
def _neighbours(cells: int = 4) -> tuple[str, ...]:
    """The pairs of realms with a border of some length, read off the map once."""
    earth = continent.first()
    if earth is None:
        return ()
    names = earth.realms
    grid = [[c for n, c in re.findall(r"(\d*)(\D)", row) for _ in range(int(n or 1))] for row in earth.data["realm"]]
    border: dict[str, int] = {}
    for r, row in enumerate(grid):
        for c, own in enumerate(row):
            for other in (*((grid[r + 1][c],) if r + 1 < len(grid) else ()), *((row[c + 1],) if c + 1 < len(row) else ())):
                if own != other and own in names and other in names:
                    pair = "/".join(sorted((names[own], names[other])))
                    border[pair] = border.get(pair, 0) + 1
    return tuple(sorted(pair for pair, length in border.items() if length >= cells))


@lru_cache(maxsize=1)
def written() -> World:
    """The world as the setting has it; empty for a setting without a continent."""
    data, pages = setting.drift(), default_wiki().pages
    if not data:
        return World()
    realms = [key for key, page in sorted(pages.items()) if page.game.realm is not None and key not in data["still"]]
    values = {f"{key}.{what}": value for key in realms
              for what, value in zip(CONDITIONS, data["start"].get(key, (USUAL,) * len(CONDITIONS)), strict=True)}
    pairs = {pair for pair in _neighbours() if all(end in realms for end in pair.split("/"))} | set(data["between"])
    values |= {pair: data["between"].get(pair, 60) for pair in sorted(pairs)}
    rulers = {key: Ruler(pages[key].game.realm.ruler, 0 if key in data["councils"] else pages[key].game.realm.age) for key in realms}
    return World(values, rulers)


@lru_cache(maxsize=16)
def _first(seed: int, year_days: int) -> World:
    world, dice = written().copy(), random.Random(f"valar:{seed}:drift")
    world.values = {key: min(95, max(5, value + dice.randint(-APART, APART))) for key, value in world.values.items()}
    settle(world, 1, year_days, dice)
    return world


def first(seed: int, year_days: int = 336) -> World:
    """The world on the first day of a game."""
    return _first(seed, year_days).copy()


def load(conn: sqlite3.Connection, campaign_id: str) -> World:
    """How the world stands in a game; one that has not moved yet stands as on its first day."""
    row = conn.execute("SELECT seed, EXISTS (SELECT 1 FROM world_condition w WHERE w.campaign_id = c.campaign_id) FROM campaign c"
                       " WHERE campaign_id = ?", (campaign_id,)).fetchone()
    if row is None or not written().values:
        return World()
    if not row[1]:
        return first(row[0])
    world = written().copy()
    world.stored = True
    world.values |= {row[0]: row[1] for row in conn.execute("SELECT what, value FROM world_condition WHERE campaign_id = ?", (campaign_id,))
                     if row[0] in world.values}
    world.rulers |= {row[0]: Ruler(*row[1:]) for row in conn.execute(
        "SELECT realm, name, age, since FROM world_ruler WHERE campaign_id = ?", (campaign_id,)) if row[0] in world.rulers}
    for row in conn.execute("SELECT kind, realm, other, day, ended, who FROM world_happening WHERE campaign_id = ? ORDER BY day, rowid",
                            (campaign_id,)):
        happening = Happening(*row)
        if happening.ended is None:
            world.going[happening.key] = happening
        else:
            world.past.append(happening)
    world.deeds = [Deed(*row[:-1], known=bool(row[-1])) for row in conn.execute(
        "SELECT day, realm, what, shift, reach, text, other, known FROM realm_deed WHERE campaign_id = ? ORDER BY deed_id", (campaign_id,))]
    world.decrees = [Standing(*row) for row in conn.execute(
        "SELECT realm, helps, costs, text, since, other FROM realm_decree WHERE campaign_id = ? AND NOT over ORDER BY decree_id",
        (campaign_id,))]
    return world


# --- a week ---


def moves(day: int) -> bool:
    return EVERY_DAYS > 0 and day > 1 and (day - 1) % EVERY_DAYS == 0


SEASON = {"autumn": 0.16, "winter": -0.09, "spring": -0.12, "summer": 0.04}  # the harvest: stores are full in autumn and empty in spring


def week(before: World, day: int, season: str, year_days: int, dice: random.Random, absent: frozenset[str] = frozenset()) -> World:
    """The world a step later. Every condition moves up or down a little; which way is chance, weighted. `absent`: the realms whose
    ruler, the character, lives elsewhere."""
    world = before.copy()
    if not world.values:
        return world
    at_war = {realm for kind, *ends in world.going if kind == "war" for realm in ends}
    begun = written().values
    ordered: dict[str, float] = {f"{realm}.hold": -ABSENT for realm in absent}  # decision 391
    for standing in before.decrees:
        if spent(before, standing.realm, standing.costs):
            continue
        for what, weight in ((standing.helps, DECREE_WEEKS), (standing.costs, -DECREE_WEEKS * DECREE_PRICE)):
            key = pair_of(before, standing.realm, standing.other) if what == "peace" else f"{standing.realm}.{what}"
            ordered[key] = ordered.get(key, 0) + weight
    for key, value in before.values.items():
        home = (begun[key] + USUAL) / 2  # what it swings around: what the realm is like
        lean = (home - value) * 0.006
        if "/" in key:
            a, b = key.split("/")
            poor = sum(before.values[f"{end}.treasury"] <= BAD for end in (a, b))
            hungry = sum(before.values[f"{end}.harvest"] <= BAD for end in (a, b))
            if ("war", a, b) in world.going:  # it wears both down, and ends where the money does
                lean = 0.04 + 0.14 * poor + 0.004 * (day - world.going["war", a, b].day) / 7
            else:
                lean -= 0.05 * poor + 0.05 * hungry + 0.10 * (_allied(world, a, b) or _allied(world, b, a))
        else:
            realm, what = key.split(".")
            own = {name: (before.values[f"{realm}.{name}"] - 50) / 50 for name in CONDITIONS}
            war = realm in at_war
            lean += {"harvest": SEASON.get(season, 0) - 0.10 * war,
                     "order": 0.10 * own["harvest"] + 0.08 * own["treasury"] + 0.08 * own["hold"] - 0.10 * war,
                     "treasury": 0.08 * own["harvest"] + 0.08 * own["order"] - 0.20 * war,
                     "hold": 0.10 * own["order"] + 0.08 * own["harvest"] + 0.06 * own["treasury"]}[what]
        up = dice.random() < min(0.9, max(0.1, 0.5 + lean + ordered.get(key, 0)))
        world.values[key] = min(100, max(0, value + (1 if up else -1) * dice.randint(0, STEP)))
    for realm, ruler in before.rulers.items():
        if ruler.age and dice.random() < 1 - (1 - mortality(ruler.age + (day - ruler.since) / year_days)) ** (EVERY_DAYS / year_days):
            _succeeds(world, realm, "death", day, year_days, dice)
    settle(world, day, year_days, dice)
    return world


def _allied(world: World, one: str, other: str) -> bool:
    """Whether an ally of the one is at war with the other: then the one is drawn in."""
    foes = {end for kind, *ends in world.going if kind == "war" and other in ends for end in ends} - {other}
    return any(("pact", *sorted((one, foe))) in world.going for foe in foes)


def mortality(age: float) -> float:
    """The chance to die within a year: one in a hundred at forty, one in ten at seventy."""
    return min(0.6, 0.01 * 2 ** ((age - 40) / 9))


def settle(world: World, day: int, year_days: int, dice: random.Random) -> None:
    """What has gone far enough happens, and what has recovered is over."""
    def shift(key: str, by: int) -> None:
        world.values[key] = min(100, max(0, world.values[key] + by))

    for realm in list(world.rulers):
        if world.values[f"{realm}.hold"] <= WORSE // 2:
            _succeeds(world, realm, "fallen", day, year_days, dice)
        for what, bad, worse in (("harvest", "dear", "famine"), ("order", "robbers", "closed"), ("treasury", "empty", None), ("hold", "unrest", None)):
            value = world.values[f"{realm}.{what}"]
            _lasts(world, Happening(bad, realm, day=day), value <= BAD, value >= BAD + BACK)
            if worse:
                _lasts(world, Happening(worse, realm, day=day), value <= WORSE, value >= WORSE + BACK)
        _lasts(world, Happening("quarrel", realm, day=day), False, world.values[f"{realm}.hold"] >= USUAL)
    for pair in [key for key in world.values if "/" in key]:
        a, b = pair.split("/")
        war = world.going.get(("war", a, b))
        if war is not None and world.values[pair] >= TRUCE:
            _over(world, war, day)
            rich, poor = sorted((a, b), key=lambda realm: -world.values[f"{realm}.treasury"])
            if world.values[f"{poor}.treasury"] <= BAD < world.values[f"{rich}.treasury"]:
                world.past.append(Happening("won", rich, poor, day, day))
                shift(f"{poor}.hold", -12)
                shift(f"{rich}.hold", 8)
            else:
                world.past.append(Happening("peace", a, b, day, day))
        elif war is None and world.values[pair] <= WAR:
            _lasts(world, Happening("war", a, b, day), True, False)
        _lasts(world, Happening("pact", a, b, day), world.values[pair] >= PACT, world.values[pair] < PACT - BACK)


def _lasts(world: World, happening: Happening, begins: bool, ends: bool) -> None:
    going = world.going.get(happening.key)
    if going is None and begins:
        world.going[happening.key] = happening
    elif going is not None and ends:
        _over(world, going, happening.day)


def _over(world: World, going: Happening, day: int) -> None:
    del world.going[going.key]
    world.past.append(Happening(going.kind, going.realm, going.other, going.day, day, going.who))


def _succeeds(world: World, realm: str, how: str, day: int, year_days: int, dice: random.Random) -> None:
    """Who comes after a ruler who died or was driven out follows from how firmly the realm was held (374)."""
    data, before, hold = setting.drift(), world.rulers[realm], world.values[f"{realm}.hold"]
    page = default_wiki().pages[realm]
    gone = {happening.who for happening in world.past if happening.realm == realm} | {before.name}
    heirs = [(name, age + (day - 1) // year_days) for name, age in data["heirs"].get(realm, ()) if name not in gone]
    heirs = [(name, age) for name, age in heirs if age < 80]
    seat = page.game.realm.seat
    new_power = not heirs or how == "fallen" and before.age and dice.random() < 0.5
    if new_power:
        seat = default_wiki().pages[seat].title if seat in default_wiki().pages else seat
        name, age = dice.choice([power for power in data["powers"] if power.format(seat=seat) != before.name]).format(seat=seat), 0
    else:
        name, age = heirs[0]
    _follows(world, realm, Ruler(name, age, day), how, day)
    if how == "left":
        return
    if how == "fallen":
        world.values[f"{realm}.hold"] = 45
        world.values[f"{realm}.order"] = max(0, world.values[f"{realm}.order"] - 12)
        for kind in ("quarrel", "unrest"):
            if (kind, realm, "") in world.going:
                _over(world, world.going[kind, realm, ""], day)
    elif hold < (66 if realm in data["disputed"] else 45):
        world.values[f"{realm}.hold"] = max(0, hold - 15)
        world.going["quarrel", realm, ""] = Happening("quarrel", realm, day=day, who=before.name)


def _follows(world: World, realm: str, ruler: Ruler, how: str, day: int) -> None:
    """Somebody else rules now; what the one before had decreed no longer stands."""
    world.past.append(Happening(how, realm, day=day, ended=day, who=world.rulers[realm].name))
    world.rulers[realm] = ruler
    world.decrees = [standing for standing in world.decrees if standing.realm != realm]


# --- what the character does (decision 388) ---


def granted(*, better: bool, reach: str, near: bool, dc: int | None, won: bool, critical: bool) -> int:
    """How far a deed goes: by the roll that was won for it, by how far it is felt, and by whether the character was there."""
    if dc is None:
        most = DEED_SMALL
    elif won:
        most = DEED_SMALL + round(1.5 * max(0, dc - 8)) + 5 * critical  # hard 11, very hard 14, extreme 20
    else:
        most = 0 if better else DEED_LOST + 4 * critical
    return min(most, DEED_REACH[reach], 100 if near else DEED_AFAR)


def topples(world: World, realm: str, *, near: bool, dc: int | None, won: bool) -> bool:
    """Whether a won roll was hard enough to bring the ruler down in one deed."""
    return near and won and dc is not None and dc >= TOPPLE - 2 * (world.values[f"{realm}.hold"] <= BAD)


def pair_of(world: World, realm: str, other: str) -> str | None:
    pair = "/".join(sorted((realm, other)))
    return pair if pair in world.values else None


def deed(before: World, done: MoveRealm, *, near: bool, day: int, year_days: int, dice: random.Random) -> World | str:
    """The world after what the character did, or why it stays as it was."""
    world, realm = before.copy(), done.realm
    if done.what == "ruler":
        if not topples(before, realm, near=near, dc=done.dc, won=done.won):
            return f"{before.rulers[realm].name} still rules: only a very hard roll, won there, brings a ruler down at once."
        world.deeds.append(Deed(day, realm, "ruler", 0, "realm", done.why, known=done.known))
        how = {"dead": "death", "gave_up": "left"}.get(done.fate, "fallen")
        _falls(world, realm, "fallen" if how == "death" and _council(realm, before.rulers[realm]) else how, done.next, day, year_days, dice)
        settle(world, day, year_days, dice)
        return world
    key = pair_of(world, realm, done.other) if done.what == "peace" else f"{realm}.{done.what}"
    if key is None:
        return "Between these two there is neither peace nor quarrel to speak of."
    most = granted(better=done.better, reach=done.reach, near=near, dc=done.dc, won=done.won, critical=done.critical)
    if not most:
        return "The attempt failed."
    lately = [past.shift for past in before.deeds if past.day > day - 7 and _key(before, past) == key]
    most = min(most, DEED_WEEK - sum(map(abs, lately)))
    if most <= 0:
        return "That has changed as much as one person can change it in a week."
    value = world.values[key]
    world.values[key] = min(100, max(0, value + (most if done.better else -most)))
    world.deeds.append(Deed(day, realm, done.what, most if done.better else -most, done.reach, done.why,
                            done.other if done.what == "peace" else "", done.known))
    settle(world, day, year_days, dice)
    return world


def _key(world: World, past: Deed) -> str | None:
    return pair_of(world, past.realm, past.other) if past.what == "peace" else f"{past.realm}.{past.what}"


def _council(realm: str, ruler: Ruler) -> bool:
    return not ruler.age and (ruler == written().rulers[realm] or ruler.name[:1].islower())


def _falls(world: World, realm: str, how: str, successor: str, day: int, year_days: int, dice: random.Random) -> None:
    """A ruler brought down by the character: the heirs follow as ever, or whoever the character put there."""
    before = world.rulers[realm]
    if not successor or successor.casefold() == before.name.casefold():
        world.values[f"{realm}.hold"] = max(0, world.values[f"{realm}.hold"] - 15)
        _succeeds(world, realm, how, day, year_days, dice)
        return
    _follows(world, realm, Ruler(successor[:80], 0, day), how, day)  # no age: whether they live is for the game, not for the dice of a week
    if how == "left":  # handed over before everybody's eyes: nobody has to be won over by force
        return
    world.values[f"{realm}.hold"] = USURPER
    world.values[f"{realm}.order"] = max(0, world.values[f"{realm}.order"] - 12)
    for kind in ("quarrel", "unrest"):
        if (kind, realm, "") in world.going:
            _over(world, world.going[kind, realm, ""], day)
    if how == "death":
        world.going["quarrel", realm, ""] = Happening("quarrel", realm, day=day, who=before.name)


# --- what a character who rules decrees (decision 391) ---


def ruled_by(world: World, name: str) -> list[str]:
    return [realm for realm, ruler in world.rulers.items() if ruler.name.casefold() == name.casefold()] if name else []


def reaches(world: World, realm: str, near: bool) -> int:
    """How far a decree goes: a letter does less than the ruler's own word, and little is done where nobody obeys."""
    return max(1, round(DECREE * (1 if near else 0.5) * (0.5 if world.values[f"{realm}.hold"] <= BAD else 1)))


def spent(world: World, realm: str, pays: str) -> bool:
    """Whether there is nothing left to pay with. A ruler's hold can always be spent, down to the fall."""
    return pays != "hold" and world.values[f"{realm}.{pays}"] <= WORSE


def decree(before: World, act: Decree, *, near: bool, day: int, year_days: int, dice: random.Random) -> World | str:
    """The world after a decree of the character who rules there, or why it stays as it was. Somebody always pays."""
    world, realm = before.copy(), act.realm
    if act.helps == "purse":
        return _takes(world, act, near=near, day=day, year_days=year_days, dice=dice)
    between = act.helps in ("peace", "war")
    helped = pair_of(world, realm, act.other) if between else f"{realm}.{act.helps}"
    if helped is None:
        return "Between these two there is neither peace nor quarrel to speak of."
    pays = act.costs if act.costs and act.costs != act.helps else PAYS[act.helps]
    if spent(world, realm, pays):
        return f"Nothing is left to pay for it with ({GRADES[pays][0]}): somebody else would have to pay."
    if act.lasts and act.helps != "war":
        standing = Standing(realm, act.helps, pays, act.text, day, act.other if between else "")
        if sum(past.realm == realm for past in world.decrees) >= DECREES:
            return "More decrees than anybody can keep standing: one has to be taken back first."
        if any((past.realm, past.text) == (realm, act.text) for past in world.decrees):
            return "That is already decreed."
        world.decrees.append(standing)
    far = reaches(before, realm, near)
    moved = False
    if act.helps == "war":  # it takes one to begin a war
        if ("war", *helped.split("/")) in world.going:
            return "These two are already at war."
        moved = _moves(world, helped, min(0, WAR - world.values[helped]), act, "peace", day, free=True)
    else:
        moved = _moves(world, helped, far, act, act.helps, day)
    if not moved and len(world.decrees) == len(before.decrees):
        return "That has changed as much as anybody can change it in a week."
    _moves(world, f"{realm}.{pays}", -round(DECREE * DECREE_PRICE), act, pays, day, free=True)  # paid in full, however little of it arrives
    settle(world, day, year_days, dice)
    return world


def _moves(world: World, key: str, shift: int, act: Decree, what: str, day: int, *, free: bool = False) -> bool:
    """One condition moved by a decree and written down as the character's; within what a week can bear, unless `free`."""
    if not free:
        lately = sum(abs(past.shift) for past in world.deeds if past.day > day - 7 and _key(world, past) == key)
        shift = max(0, min(shift, DEED_WEEK - lately))
    if not shift and act.helps != "war":
        return False
    world.values[key] = min(100, max(0, world.values[key] + shift))
    world.deeds.append(Deed(day, act.realm, what, shift, "realm", act.text, act.other if what == "peace" else ""))
    return True


def _takes(world: World, act: Decree, *, near: bool, day: int, year_days: int, dice: random.Random) -> World | str:
    """The ruler takes money for themselves: never more than is there, and every hand in the chest is felt."""
    key = f"{act.realm}.treasury"
    if not near:
        return "The treasury is in the realm, not here."
    points = -(-act.pennies // TREASURY_POINT)
    if points < 1 or world.values[key] - points < WORSE:
        return "There is not so much in the treasury."
    _moves(world, key, -points, act, "treasury", day, free=True)
    settle(world, day, year_days, dice)
    return world


def takes_back(before: World, realm: str, number: int) -> World | str:
    """A standing decree is taken back; the number is the one the storyteller reads."""
    standing = [decree for decree in before.decrees if decree.realm == realm]
    if not 1 <= number <= len(standing):
        return "There is no such decree."
    world = before.copy()
    world.decrees.remove(standing[number - 1])
    return world


def gives_up(before: World, realm: str, to: str, *, day: int, year_days: int, dice: random.Random) -> World:
    """The character hands the rule over: to whom they name, or to whoever comes next."""
    world = before.copy()
    if to and to.casefold() != before.rulers[realm].name.casefold():
        _follows(world, realm, Ruler(to[:80], 0, day), "left", day)
    else:
        _succeeds(world, realm, "left", day, year_days, dice)
    settle(world, day, year_days, dice)
    return world


def grade(world: World, realm: str, what: str) -> int:
    """How a condition stands, from 0 (the worst) to 4."""
    value = world.values[f"{realm}.{what}"]
    return sum(value > edge for edge in (WORSE, BAD, 44, 69))


def neighbours(world: World, realm: str) -> list[tuple[str, str]]:
    """Only those with whom something is the matter, good or bad, the worst first."""
    found = []
    for pair in sorted(world.pairs(realm), key=lambda pair: world.values[pair]):
        a, b = pair.split("/")
        other, value = b if a == realm else a, world.values[pair]
        kind = "war" if ("war", a, b) in world.going else "pact" if ("pact", a, b) in world.going else "hostile" if value < TRUCE else ""
        if kind:
            found.append((other, kind))
    return found


def reign(world: World, realm: str) -> str:
    """How a realm stands for the character who rules it, as the storyteller reads it."""
    lines = [f"The character rules {called(realm)} since day {world.rulers[realm].since}: "
             + ", ".join(GRADES[what][grade(world, realm, what)] for what in CONDITIONS) + "."]
    told_of = {"war": "at war with {}", "hostile": "on bad terms with {}", "pact": "allied with {}"}
    if around := neighbours(world, realm):
        lines.append("It is " + ", ".join(told_of[kind].format(called(other)) for other, kind in around) + ".")
    if standing := [decree for decree in world.decrees if decree.realm == realm]:
        lines.append("Decrees that stand: " + " ".join(f"{number}. {_sentence(decree.text)}" for number, decree in enumerate(standing, 1)))
    lines.append("What they decree there is carried out without a roll, unless somebody stands up against it, and somebody pays for it."
                 " They need not decide anything now.")
    return " ".join(lines)


MATTERS = {"harvest": "bread", "order": "the safety of the roads", "treasury": "the treasury", "hold": "your hold on power", "peace": "peace"}


def proclaimed(moved: WorldDrift) -> list[str]:
    """What the player reads of their own decree: whom it helps and who pays, never how much."""
    if moved.ended and not moved.rulers:
        return [u("No longer in force: {decree}", decree=_sentence(moved.ended[0].text))]
    lines = []
    for realm in dict.fromkeys(deed.realm for deed in moved.deeds):
        own = [deed for deed in moved.deeds if deed.realm == realm]
        name = called(realm)
        better = [u(MATTERS[deed.what]) for deed in own if deed.shift > 0]
        worse = [u(MATTERS[deed.what]) for deed in own if deed.shift < 0]
        said = [u("better for {what}", what=what) for what in better] + [u("at the cost of {what}", what=what) for what in worse]
        lines.append(u("Proclaimed in {realm}: {effect}.", realm=name, effect=", ".join(said)) if said else u("Proclaimed in {realm}.", realm=name))
    return lines


def word_to_the_ruler(conn: sqlite3.Connection, campaign_id: str, name: str, moved: WorldDrift | None) -> list[str]:
    """What reaches a character who rules after a week: what began in their realm, or that they rule no longer."""
    if moved is None or not moved.happenings:
        return []
    world = load(conn, campaign_id)
    own = ruled_by(world, name)
    happened = [Happening(**happening.model_dump()) for happening in moved.happenings]
    return [told(world, happening) for happening in happened if happening.kind in ENDS and happening.who.casefold() == name.casefold()
            or happening.ended is None and {happening.realm, happening.other} & set(own)]


def dies(before: World, name: str, *, day: int, year_days: int, dice: random.Random) -> World | None:
    """A ruler the story let die: the realm goes to whoever comes next."""
    realm = next((realm for realm, ruler in before.rulers.items() if ruler.name.casefold() == name.casefold()), None)
    if realm is None:
        return None
    world = before.copy()
    _succeeds(world, realm, "death", day, year_days, dice)
    settle(world, day, year_days, dice)
    return world


def came_of(before: World, after: World) -> list[str]:
    """What people will hear of a deed, in the words of the game: the deed itself, and what followed at once."""
    old = {*before.past, *before.going.values()}
    new = [happening for happening in (*after.past, *after.going.values()) if happening not in old
           and (happening.kind in MOMENTS or happening.ended is None and happening.kind in ("war", "pact", "famine", "closed", "unrest"))]
    return [told(after, happening) for happening in new]


def _whose(past: Deed) -> str:
    return _sentence(past.text) + (" People know whose doing it was." if past.known else " Nobody knows whose doing it was.")


def _sentence(text: str) -> str:
    return text if text[-1:] in ".!?" else text + "."


# --- what of it reaches the game ---


def called(realm: str) -> str:
    """A realm's name within a sentence, as people say it."""
    return setting.drift().get("called", {}).get(realm) or continent._the(default_wiki().pages[realm].title)


def told(world: World, happening: Happening) -> str:
    """The sentence in which people speak of it."""
    ruler = world.rulers[happening.realm].name if happening.realm in world.rulers else ""
    later = [past for past in world.past if past.kind in ENDS and past.realm == happening.realm and past.day > happening.day]
    line = setting.drift()["told"][happening.kind].format(
        realm=called(happening.realm), other=called(happening.other) if happening.other else "",
        ruler=min(later, key=lambda past: past.day).who if later else ruler, who=happening.who)
    return line[0].upper() + line[1:] + "."


def now(world: World, realm: str, day: int) -> str:
    """How a realm stands today, for its entry: who rules, if not who the entry names, and what lasts."""
    if realm not in world.rulers:
        return ""
    lines = [told(world, max(changes, key=lambda past: past.day))] if (
        changes := [past for past in world.past if past.realm == realm and past.kind in ENDS]) else []
    lines += [told(world, happening) for happening in lasting(world, [realm])]
    lines += list(dict.fromkeys(f"Day {past.day}: {_whose(past)}" for past in world.deeds if realm in (past.realm, past.other)))[-DEEDS_SHOWN:]
    return f"Today, and this goes before the entry: {' '.join(lines)}" if lines else ""


def lasting(world: World, realms: Iterable[str]) -> list[Happening]:
    """What lasts in these realms, the gravest first; of two degrees of one thing the worse."""
    realms = set(realms)
    found = [happening for happening in world.going.values() if realms & {happening.realm, happening.other}]
    covered = {(COVERS[happening.kind], happening.realm) for happening in found if happening.kind in COVERS}
    return sorted((happening for happening in found if (happening.kind, happening.realm) not in covered),
                  key=lambda happening: (WORST.index(happening.kind), happening.day, happening.realm))


def home(realm: str | None) -> str | None:
    """The realm whose bread and roads count at a place: its own, or for the college that of its neighbour."""
    return setting.drift().get("near", {}).get(realm, realm) if realm else None


def realm_at(content: Content, location_id: str) -> str | None:
    """The realm a place lies in: as written, or as the map has it."""
    place = content.locations.get(content.top(location_id)) if location_id in content.locations else None
    if place is None:
        return None
    if place.realm:
        return place.realm
    earth = continent.of(content)
    ground = earth.at(*place.point) if earth is not None else None
    return (ground.realm or None) if ground is not None else None


def news(world: World, content: Content, location_id: str, day: int) -> list[str]:
    """What people at a place speak of: how it stands with them, and what has happened elsewhere, once word of it is here."""
    here, earth = home(realm_at(content, location_id)), continent.of(content)
    if not world.rulers or earth is None:
        return []
    place = content.locations[content.top(location_id)].point
    lines = list(dict.fromkeys(_whose(past) for past in reversed(world.deeds) if past.reach != "village" and _heard(
        past.day, day, 0 if here in (past.realm, past.other) else _nearest(content, earth, place, past.realm, past.other))))[:DEEDS_SHOWN]
    lines += [told(world, happening) for happening in lasting(world, [here])] if here else []
    far, covered = {}, {(COVERS[kind], realm) for kind, realm, _ in world.going if kind in COVERS}
    for happening in (*world.going.values(), *world.past):
        since = happening.day if happening.ended is None or happening.kind in MOMENTS else None
        if since is None or here in (happening.realm, happening.other) and happening.kind not in MOMENTS \
                or happening.kind == "pact" or (happening.kind, happening.realm) in covered:
            continue
        metres = _nearest(content, earth, place, happening.realm, happening.other)
        if _heard(since, day, metres) and not (happening.kind in ("dear", "robbers", "empty") and metres > 250_000):
            far[happening] = metres
    ordered = sorted(far, key=lambda happening: (here not in (happening.realm, happening.other), far[happening], -happening.day))
    return list(dict.fromkeys([*lines, *(told(world, happening) for happening in ordered)]))[:NEWS_SHOWN]


def _nearest(content: Content, earth: continent.Continent, place: tuple[int, int], *realms: str) -> float:
    return min(math.dist(place, _seat(content, earth, realm)) for realm in realms if realm)


def _heard(since: int, day: int, metres: float) -> bool:
    heard = since + (metres / 1000 / NEWS_KM if since > 1 else 0)  # what stood so when the game began is known
    return heard <= day <= heard + NEWS_DAYS


def _seat(content: Content, earth: continent.Continent, realm: str) -> tuple[int, int]:
    seat = default_wiki().pages[realm].game.realm.seat
    if seat in content.locations:
        return content.locations[seat].point
    site = earth.sites[earth.seat(realm)]
    return site.x, site.y


def food_percent(world: World, realm: str | None) -> int:
    realm = home(realm)
    return FAMINE if ("famine", realm, "") in world.going else DEAR if ("dear", realm, "") in world.going else 100


def on_the_way(world: World, realms: list[str]) -> tuple[list[str], bool]:
    """What a traveller meets on a way through these realms, in order, and whether the mail coach runs."""
    ends = [home(realm) for realm in realms]
    crossed = {tuple(sorted(pair)) for pair in zip(ends, ends[1:], strict=False)}
    found = [happening for happening in lasting(world, ends) if happening.kind in ("robbers", "closed", "famine")
             or happening.kind == "war" and (happening.realm, happening.other) in crossed]
    return [told(world, happening) for happening in found], not any(happening.kind in ("closed", "war") for happening in found)


def named(world: World, text: str) -> list[str]:
    """The realms whose present ruler a text names, where the entry still has the old one."""
    said = text.casefold()
    return [realm for realm, ruler in world.rulers.items() if ruler != written().rulers[realm] and not _council(realm, ruler)
            and re.sub(r"^(?:the |young )*(?:\w+ )?", "", ruler.name.split(",")[0], count=1).casefold() in said]


def spoken_of(world: World, text: str) -> bool:
    """Whether a text names a realm, or whoever rules one now."""
    said = text.casefold()
    return bool(named(world, text)) or any(re.search(rf"\b{re.escape(called(realm).casefold().removeprefix('the '))}\b", said) for realm in world.rulers)


def names(world: World) -> set[str]:
    return {ruler.name for ruler in world.rulers.values()} | {happening.who for happening in world.past if happening.who}


def season_of(content: Content, day: int) -> tuple[str, int]:
    from valar import climate
    return climate.season(content, day), content.year.days if content.year is not None else 336


def changes(before: World, after: World) -> tuple[dict[str, int], dict[str, Ruler], list[Happening]]:
    """What of a step has to be written down: everything, where the game has nothing of it yet."""
    old = {*before.going.values(), *before.past} if before.stored else set()
    return (after.values if not before.stored else {key: value for key, value in after.values.items() if before.values[key] != value},
            {realm: ruler for realm, ruler in after.rulers.items() if ruler != (before if before.stored else written()).rulers[realm]},
            [happening for happening in (*after.past, *after.going.values()) if happening not in old])


def effect(before: World, after: World) -> WorldDrift:
    values, rulers, happenings = changes(before, after)
    return WorldDrift(values=values, rulers={realm: RulerNow(**asdict(ruler)) for realm, ruler in rulers.items()},
                      happenings=tuple(HappeningNow(**asdict(happening)) for happening in happenings),
                      deeds=tuple(DeedNow(**asdict(past)) for past in after.deeds[len(before.deeds):]),
                      decrees=tuple(StandingNow(**asdict(decree)) for decree in after.decrees if decree not in before.decrees),
                      ended=tuple(StandingNow(**asdict(decree)) for decree in before.decrees if decree not in after.decrees))


def step(world: World, content: Content, seed: int, day: int, absent: frozenset[str] = frozenset()) -> World:
    """The world after the week that ends on this day of a game."""
    season, year_days = season_of(content, day)
    return week(world, day, season, year_days, random.Random(f"valar:{seed}:drift:{day}"), absent)
