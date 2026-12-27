"""The drifting world (decisions 374 and 386): the realms have conditions that move a little every game week.

The direction is chance, weighted by season, by where a condition stands and by the others. Something happens only when a
condition has gone far enough: bread grows dear, a road is closed, war is declared; rulers age and die. No model is asked.
This module only reckons; `resolve` puts the week into the change of day and `apply` writes it.

What the character does moves them too (decision 388): the storyteller says what was done and for whom, and `deed` reckons how far
it goes, by the roll that was won for it. What comes of it follows from the same thresholds as everything else.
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
from valar.models import DeedNow, HappeningNow, MoveRealm, RulerNow, WorldDrift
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
MOMENTS = ("peace", "won", "death", "fallen")  # over as soon as they have happened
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


@dataclass
class World:
    values: dict[str, int] = field(default_factory=dict)  # "skarn.harvest" or "league/skarn", 0 bad to 100 good
    rulers: dict[str, Ruler] = field(default_factory=dict)
    going: dict[tuple[str, str, str], Happening] = field(default_factory=dict)  # what lasts
    past: list[Happening] = field(default_factory=list)
    deeds: list[Deed] = field(default_factory=list)  # the character's, the oldest first
    stored: bool = False  # whether the game has it written down

    def copy(self) -> World:
        return World(dict(self.values), dict(self.rulers), dict(self.going), list(self.past), list(self.deeds), self.stored)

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
    return world


# --- a week ---


def moves(day: int) -> bool:
    return EVERY_DAYS > 0 and day > 1 and (day - 1) % EVERY_DAYS == 0


SEASON = {"autumn": 0.16, "winter": -0.09, "spring": -0.12, "summer": 0.04}  # the harvest: stores are full in autumn and empty in spring


def week(before: World, day: int, season: str, year_days: int, dice: random.Random) -> World:
    """The world a step later. Every condition moves up or down a little; which way is chance, weighted."""
    world = before.copy()
    if not world.values:
        return world
    at_war = {realm for kind, *ends in world.going if kind == "war" for realm in ends}
    begun = written().values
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
        up = dice.random() < min(0.9, max(0.1, 0.5 + lean))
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
    world.rulers[realm] = Ruler(name, age, day)
    world.past.append(Happening(how, realm, day=day, ended=day, who=before.name))
    if how == "fallen":
        world.values[f"{realm}.hold"] = 45
        world.values[f"{realm}.order"] = max(0, world.values[f"{realm}.order"] - 12)
        for kind in ("quarrel", "unrest"):
            if (kind, realm, "") in world.going:
                _over(world, world.going[kind, realm, ""], day)
    elif hold < (66 if realm in data["disputed"] else 45):
        world.values[f"{realm}.hold"] = max(0, hold - 15)
        world.going["quarrel", realm, ""] = Happening("quarrel", realm, day=day, who=before.name)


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
        _falls(world, realm, "death" if done.fate == "dead" and not _council(realm, before.rulers[realm]) else "fallen",
               done.next, day, year_days, dice)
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
    world.rulers[realm] = Ruler(successor[:80], 0, day)  # no age: whether they live is for the game, not for the dice of a week
    world.past.append(Happening(how, realm, day=day, ended=day, who=before.name))
    world.values[f"{realm}.hold"] = USURPER
    world.values[f"{realm}.order"] = max(0, world.values[f"{realm}.order"] - 12)
    for kind in ("quarrel", "unrest"):
        if (kind, realm, "") in world.going:
            _over(world, world.going[kind, realm, ""], day)
    if how == "death":
        world.going["quarrel", realm, ""] = Happening("quarrel", realm, day=day, who=before.name)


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
    later = [past for past in world.past if past.kind in ("death", "fallen") and past.realm == happening.realm and past.day > happening.day]
    line = setting.drift()["told"][happening.kind].format(
        realm=called(happening.realm), other=called(happening.other) if happening.other else "",
        ruler=min(later, key=lambda past: past.day).who if later else ruler, who=happening.who)
    return line[0].upper() + line[1:] + "."


def now(world: World, realm: str, day: int) -> str:
    """How a realm stands today, for its entry: who rules, if not who the entry names, and what lasts."""
    if realm not in world.rulers:
        return ""
    lines = [told(world, max(changes, key=lambda past: past.day))] if (
        changes := [past for past in world.past if past.realm == realm and past.kind in ("death", "fallen")]) else []
    lines += [told(world, happening) for happening in lasting(world, [realm])]
    lines += [f"Day {past.day}: {_whose(past)}" for past in world.deeds if realm in (past.realm, past.other)][-DEEDS_SHOWN:]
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
    lines = [_whose(past) for past in reversed(world.deeds) if past.reach != "village" and _heard(
        past.day, day, 0 if here in (past.realm, past.other) else _nearest(content, earth, place, past.realm, past.other))][:DEEDS_SHOWN]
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
                      deeds=tuple(DeedNow(**asdict(past)) for past in after.deeds[len(before.deeds):]))


def step(world: World, content: Content, seed: int, day: int) -> World:
    """The world after the week that ends on this day of a game."""
    season, year_days = season_of(content, day)
    return week(world, day, season, year_days, random.Random(f"valar:{seed}:drift:{day}"))
