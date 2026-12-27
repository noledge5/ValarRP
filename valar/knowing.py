"""Who knows what of the world (decisions 371 and 385). The code decides it, not the storyteller: from where somebody comes
from and lives, from what they learned, and else from how far off a thing is.

"knows": tells it right. "heard": hearsay, vague but not wrong. "wrong": hearsay with a mistake in it, which they believe.
"no": never heard of it (a country's name everybody has heard). The same person always gets the same answer about the same entry, in the same game.
"""

import math
import sqlite3
import zlib
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from valar import continent, setting
from valar.content import Content
from valar.wiki import Page, Wiki, linked_pages

Knows = Literal["knows", "heard", "wrong", "no"]

LEARNED, HALF = 40, 15  # a skill of 40 knows the entry, from 15 on one has read or heard something of it
AT_HOME_KM, NEAR_KM, FAR_KM = 100, 350, 800
HEARD_NEAR, HEARD_FAR, HEARD_FARTHEST = 60, 30, 12  # percent who have heard of it at all, by the way to it
HEARD_SOMEWHERE = 35  # the same for what lies nowhere in particular
HEARD_FAMOUS = 25  # so many more of a land or a power
HEARD_LEARNED = 80  # ... and for whoever half learned it, or comes from where it is talked of
WRONG, WRONG_LEARNED = 34, 12  # percent of the hearsay that is false


@dataclass(frozen=True)
class Person:
    npc_id: str
    name: str
    school: bool  # lives at the college
    pages: frozenset[str]  # places, regions and powers they come from or live in
    regions: frozenset[str]
    skills: tuple[tuple[str, int], ...]


def knows(campaign_id: str, person: Person, page: Page, world: Wiki, content: Content) -> Knows:
    data = setting.knowing()
    if page.page_id in data.get("common", ()) or person.school and page.page_id in data.get("school", ()):
        return "knows"
    lies = spread(page, world, content)
    if page.page_id in person.pages or person.regions & lies:
        return "knows"
    learned = data.get("learned", {})
    teaches = learned.get("pages", {}).get(page.page_id) or learned.get("types", {}).get(page.type) or ()
    skill = max((value for key, value in person.skills if key in teaches), default=0)
    if skill >= LEARNED:
        return "knows"
    way = _way(person.regions, lies, content)
    if way is not None and way <= AT_HOME_KM:
        return "knows"
    if skill >= HALF or _talked_of(page, person, world):
        heard, wrong = HEARD_LEARNED, WRONG_LEARNED
    else:
        heard = (HEARD_SOMEWHERE if way is None else HEARD_NEAR if way <= NEAR_KM else HEARD_FAR if way <= FAR_KM else HEARD_FARTHEST)
        heard += HEARD_FAMOUS * (page.type in ("Region", "Macht"))
        wrong = WRONG
    luck = zlib.crc32(f"{campaign_id}:{person.npc_id}:{page.page_id}".encode())
    if luck % 100 >= heard and not _a_land(page):
        return "no"
    return "wrong" if luck // 100 % 100 < wrong else "heard"


def _a_land(page: Page) -> bool:
    """A country, a region or a kind of land: whoever it is, they have at least heard the name."""
    return page.type in ("Region", "Landschaft") or page.game.realm is not None


def _talked_of(page: Page, person: Person, world: Wiki) -> bool:
    """The entry stands in what is told of the places and powers they come from, or the other way round."""
    return bool(person.pages.intersection(linked_pages(page, world))) or any(
        page.page_id in linked_pages(world.pages[page_id], world) for page_id in person.pages)


def people(conn: sqlite3.Connection, campaign_id: str, npc_ids: Iterable[str], world: Wiki, content: Content) -> list[Person]:
    """Who these people are to the world: where from, where they live, what they learned."""
    cast = {member.npc_id: member for member in content.cast}
    skills: dict[str, list[tuple[str, int]]] = {}
    for row in conn.execute("SELECT npc_id, skill_id, value FROM npc_skill WHERE campaign_id = ?", (campaign_id,)):
        skills.setdefault(row[0], []).append((row[1], row[2]))
    rows = {row["npc_id"]: row for row in conn.execute(
        "SELECT npc_id, name, origin, role, home, location_id FROM npc WHERE campaign_id = ?", (campaign_id,))}
    found = []
    for npc_id in npc_ids:
        row, member = rows.get(npc_id), cast.get(npc_id)
        if row is None:
            continue
        role = member.role if member else row["role"]
        home = member.home if member else row["home"] or row["location_id"]
        pages = _come_from(row["origin"] or (member.origin if member else ""), world, content) | _live_at(home, world, content)
        regions = {page_id for page_id in pages if world.pages[page_id].type == "Region"}
        found.append(Person(npc_id, row["name"], role in ("teacher", "student", "staff"), frozenset(pages), frozenset(regions),
                            tuple(sorted(skills.get(npc_id, ())))))
    return found


def _live_at(location_id: str | None, world: Wiki, content: Content) -> set[str]:
    if location_id not in content.locations:
        return set()
    around = world.surroundings(content, location_id)
    top = content.locations[content.top(location_id)]
    pages = {page.page_id for page in (around.location, *around.regions[:1]) if page is not None}
    return pages | {page_id for page_id in (top.region, top.realm) if page_id in world.pages}


def _come_from(origin: str, world: Wiki, content: Content) -> set[str]:
    """What a person's origin, in the story's own words ("a farm near Lindenheim"), means on the map."""
    from valar.context import mentioned

    if not origin.strip():
        return set()
    pages = {page.page_id: page for page in mentioned(world, origin) + mentioned(world, origin, lands=True)
             if page.type in ("Ort", "Region", "Macht")}
    earth = continent.of(content)
    if earth is not None:
        for key in earth.named(origin)[:1]:
            site = earth.sites[key]
            pages |= {page_id: world.pages[page_id] for page_id in (site.region, site.realm) if page_id in world.pages}
    regions = {page_id for page in pages.values() if page.type != "Region" for page_id in (page.game.region, page.game.ruled_by)
               if page_id in world.pages}
    return set(pages) | regions


def spread(page: Page, world: Wiki, content: Content) -> frozenset[str]:
    """The regions an entry belongs to: where it lies or lives; a thing without a place, where what it is tied to lies."""
    own = _own_regions(page, world, content)
    if own or page.type == "Wissen":
        return frozenset(own)
    return frozenset(region for page_id in linked_pages(page, world) if world.pages[page_id].type in ("Region", "Ort", "Macht")
                     for region in _own_regions(world.pages[page_id], world, content))


def _own_regions(page: Page, world: Wiki, content: Content) -> set[str]:
    if page.type == "Region":
        return {page.page_id}
    found = {page.game.region} if page.game.region else set()
    earth = continent.of(content)
    if page.type == "Landschaft":
        return set(_lands(earth).get(page.page_id, frozenset())) if earth is not None else set()
    for occurs in page.game.occurs:
        where = world.pages.get(occurs.where)
        if where is None:
            continue
        if where.type == "Landschaft":
            found |= _lands(earth).get(where.page_id, frozenset()) if earth is not None else set()
            found |= {place.game.region for place in world.pages.values() if place.type == "Ort" and place.game.region
                      and where.page_id in place.game.landscapes}
        elif region := where.page_id if where.type == "Region" else where.game.region:
            found.add(region)
    return found


@lru_cache(maxsize=2)
def _lands(earth: "continent.Continent") -> dict[str, frozenset[str]]:
    """In which regions a landscape is at home: where at least a tenth of the towns stand in it."""
    towns: dict[str, dict[str, int]] = {}
    for site in earth.sites.values():
        towns.setdefault(site.region, {}).setdefault(site.land, 0)
        towns[site.region][site.land] += 1
    return {land: frozenset(region for region, lands in towns.items() if lands.get(land, 0) * 10 >= sum(lands.values()))
            for land in {land for lands in towns.values() for land in lands}}


@lru_cache(maxsize=2)
def _middles(earth: "continent.Continent") -> dict[str, tuple[float, float]]:
    points: dict[str, list[tuple[int, int]]] = {}
    for site in earth.sites.values():
        points.setdefault(site.region, []).append((site.x, site.y))
    return {region: (sum(x for x, _ in at) / len(at), sum(y for _, y in at) / len(at)) for region, at in points.items()}


def _way(here: frozenset[str], there: frozenset[str], content: Content) -> float | None:
    """Kilometres from the nearest region of the one to the nearest of the other."""
    earth = continent.of(content)
    if earth is None:
        return None
    middles = _middles(earth) | {"sturmsee": (0.0, 0.0)}  # the college's own lake has no town of the data
    ways = [math.dist(middles[a], middles[b]) / 1000 for a in here for b in there if a in middles and b in middles]
    return min(ways, default=None)


MAX_NAMES = 4  # of each kind, in a crowd


def line(told: list[tuple[str, Knows]]) -> str:
    """Who of the people here can speak of an entry, as one line for the storyteller. `told`: names and what they know, those
    spoken to first."""
    kinds = {known for _, known in told}
    if len(told) > 1 and len(kinds) == 1 and (word := {"knows": "Everybody here knows it", "no": "Nobody here has heard of it"}.get(*kinds)):
        return f"[{word}]"
    parts, left_out = [], False
    for how, label in (("knows", "Knows it"), ("heard", "Hearsay only"), ("wrong", "Hearsay, false in one thing"), ("no", "Never heard of it")):
        names = [name for name, known in told if known == how]
        if how == "no" and len(told) > MAX_NAMES and names:
            parts.append("The others here: " + ("little or nothing" if left_out else "never heard of it"))
        elif names:
            left_out |= len(names) > MAX_NAMES
            parts.append(f"{label}: {', '.join(names[:MAX_NAMES])}" + (" and others" if len(names) > MAX_NAMES else ""))
    return f"[{'; '.join(parts)}]" if parts else ""
