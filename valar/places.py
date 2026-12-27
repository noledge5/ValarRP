"""The world grows in play (decision 289).

The written world is fixed: its places, where they lie, who rules them, what is locked, the people of the cast and the
hidden threads. Small things a place like that plainly has may be imagined by the story when the player goes there or
asks: the latrine off a common room, a stair, an alcove, a store room. Such a place hangs off one written place, a
short way from it, and nowhere else; so the map, the locks and the curfew stay as written (resolve._guarded_move looks
at the written place a grown one hangs off). Lore is the same for facts: a custom, a feature of a place, a rule of the
house that the story set down is kept, so it stays true later.

Out in the world more than corners may grow (decision 361): a village, an inn on the road, a ruin, a town somebody names
or the character finds. Such a founded place has a point on the map and a way of its own, off any place outside the
college, and from then on counts like a written one: small places grow off it, and further ones lie beyond it.

The content of a game is the written content plus the places grown in it; `grown` builds it and keeps the last one per
game until a place is added.

Decision 382: the towns of the continent (continent.py) are kept in the same tables once they wake. Their point, land and
roads come from the continent; a place founded in play lies on it too and takes its region and realm from there.
"""

import math
import re
import sqlite3
import unicodedata

from valar import continent
from valar.content import MAP_LIMIT, Content, LocationDef, Route
from valar.rules import TRAVEL_METERS_PER_HOUR
from valar.setting import current_names

GROWN_MINUTES = 2  # from the written place to a place off it
MAX_PER_PLACE = 12  # places grown off one written place
MAX_GROWN = 240  # per game
MAX_FOUNDED = 600  # places of their own per game (361)
WALK_LEAST, WALK_MOST = 5, 30 * 6 * 60  # minutes on foot from a known place to a founded one; at most thirty days' walk
WINDING = 0.85  # how much of a way's length is distance as the crow flies
MAX_STORIES = 300  # storylines per game
MAX_LORE = 2000  # per game
MAX_LORE_SHOWN = 5  # lines of lore about the place and the people here, in a prompt
PREFIX = "grown-"

_cache: dict[tuple[int, str], tuple[tuple, Content, Content]] = {}
_bases: dict[int, tuple[Content, Content]] = {}  # id of a built content -> (it, the written content it grew from)


def forget() -> None:
    """The continent has changed (the author set a place on the map, 384): every game's content is built anew."""
    _cache.clear()
    _bases.clear()


def grown(conn: sqlite3.Connection, campaign_id: str, content: Content) -> Content:
    """`content` with the places grown in this game. Unchanged when none grew; built again when one is added."""
    if any(location.grown or location.founded for location in content.locations.values()):
        base = _bases.get(id(content))
        if base is None or base[0] is not content:
            return content  # grown elsewhere (a test): taken as it is
        content = base[1]  # built earlier: from the written content again, so a place added since is in it
    try:
        signature = tuple(conn.execute(  # what the places are, not only how many: another save has other ones
            "SELECT count(*), group_concat(location_id || char(31) || parent_id || char(31) || name || char(31)"
            " || description, char(30)), (SELECT count(*) FROM grown_way WHERE campaign_id = ?1)"
            " FROM grown_place WHERE campaign_id = ?1", (campaign_id,)).fetchone())
    except sqlite3.OperationalError:  # a save from before decision 289 that is not migrated yet
        return content
    if not signature[0]:
        return content
    key = (id(content), campaign_id)
    kept = _cache.get(key)
    if kept is not None and kept[0] == signature and kept[1] is content:
        return kept[2]
    locations = dict(content.locations)
    routes = list(content.routes)
    earth = continent.of(content)
    for row in conn.execute("SELECT p.location_id, p.parent_id, p.name, p.description, s.x, s.y FROM grown_place p"
                            " LEFT JOIN grown_spot s USING (campaign_id, location_id) WHERE p.campaign_id = ? ORDER BY p.rowid", (campaign_id,)):
        if earth is not None and row[0] in earth.sites:  # decision 382; the author's words for it win
            locations[row[0]] = earth.place(row[0]).model_copy(update={"name": row[2], "description": row[3]})
            continue
        parent = locations.get(row[1])
        if parent is None or row[0] in locations:  # the setting lost the place it hung off: it rests
            continue
        if row[4] is not None:  # decision 361
            ground = earth.at(row[4], row[5]) if earth is not None else None
            locations[row[0]] = LocationDef(location_id=row[0], name=row[2], description=row[3], x=row[4], y=row[5],
                                            founded=True, like=parent.like if parent.founded else parent.location_id,
                                            land=land_of(f"{row[2]} {row[3]}", ground.land if ground else ""),
                                            region=ground.region or None if ground else None, realm=ground.realm or None if ground else None)
            if row[0].startswith(continent.PREFIX):  # a town the continent has lost since: it stays, by the nearest known place
                near = min((key for key, place in content.locations.items() if place.parent_id is None),
                           key=lambda key: math.dist(content.locations[key].point, (row[4], row[5])))
                routes.append(Route(a=near, b=row[0], kind="path"))
            continue
        locations[row[0]] = LocationDef(location_id=row[0], name=row[2], description=row[3], x=parent.x, y=parent.y,
                                        parent_id=parent.location_id, indoors=parent.indoors, grown=True)
        routes.append(Route(a=parent.location_id, b=row[0], kind="path", minutes=GROWN_MINUTES))
    for a, b, minutes in conn.execute("SELECT a, b, minutes FROM grown_way WHERE campaign_id = ? ORDER BY rowid", (campaign_id,)):
        if a in locations and b in locations:
            routes.append(Route(a=a, b=b, kind="path", minutes=minutes))
    if earth is not None and any(key in earth.sites for key in locations):
        more, roads = earth.woken(content.model_copy(update={"locations": locations}))
        locations |= more
        routes += roads
    built = content.model_copy(update={"locations": locations, "routes": tuple(routes)})
    if kept is not None:
        _bases.pop(id(kept[2]), None)
    _cache[key] = (signature, content, built)
    _bases[id(built)] = (built, content)
    return built


# decision 362: the land a founded place lies in, by the words it is described with; else farmland
LAND_WORDS = {
    "bog": r"bogs?|marsh\w*|fens?|peat\w*|swamps?|mires?",
    "old-forest": r"forests?|woods?|woodland|birch\w*|oaks?|spruces?|pines?|firs?|charcoal|timber|logg\w+|clearing",
    "lake-and-shore": r"lakes?|lakeside|shores?|fisher\w*|fishing|jetty|boats?",
    "sea-coast": r"seas?|seaside|coast\w*|dunes?|dykes?|tides?|tidal|salt pans?|harbours?|port",
    "mountains": r"mountains?|peaks?|glaciers?|gorges?|avalanches?|pass|mines?|miners?",
    "glass-heath": r"dusty?|deserts?|sands?|ash|fused|glass\w*|wells of",
    "high-moor": r"hills?|hilltop|moors?|ridges?|heath\w*|shepherds?|crags?|quarry|cliffs?",
    "storm-ground": r"crystals?|shards?|storm-torn|lightning",
    "settlement": r"villages?|towns?|hamlet|market|city|port|inn|streets?",
}


def land_of(text: str, beneath: str = "") -> tuple[str, ...]:
    """The landscapes a description speaks of; where it names none, the land that lies there (`beneath`)."""
    found = tuple(land for land, words in LAND_WORDS.items() if re.search(rf"\b(?:{words})\b", text, re.IGNORECASE))
    return found if set(found) - {"settlement"} else (beneath or "farmland", *found)


def trailhead(content: Content, location_id: str) -> str:
    """The place outside from which a way into the world begins: the town for its inn; for the college, which no way
    leaves but the ferry, the place across the water."""
    top = content.top(location_id)
    if content.away(top) or content.hearing is None:
        return top
    return content.hearing.outside


COMPASS = {"north": (0, 1), "northeast": (1, 1), "east": (1, 0), "southeast": (1, -1), "south": (0, -1),
           "southwest": (-1, -1), "west": (-1, 0), "northwest": (-1, 1)}


def spot(content: Content, start: str, minutes: int, direction: str | None) -> tuple[int, int]:
    """Where a founded place lies: so far off `start` in the direction said, or where the map is emptiest."""
    far = minutes * TRAVEL_METERS_PER_HOUR["path"] / 60 * WINDING
    at = content.locations[start]
    taken = [(place.x, place.y) for place in content.locations.values() if not place.parent_id]

    def point(way: tuple[int, int]) -> tuple[int, int]:
        length = math.hypot(*way)
        return tuple(max(-MAP_LIMIT, min(MAP_LIMIT, round(value + step / length * far)))
                     for value, step in zip((at.x, at.y), way, strict=True))

    said = re.sub(r"[^a-z]", "", (direction or "").casefold())
    named = next((way for name, way in sorted(COMPASS.items(), key=lambda pair: -len(pair[0])) if name in said), None)
    if named is not None:
        found = point(named)
    else:
        found = max((point(way) for way in COMPASS.values()), key=lambda p: min(math.dist(p, other) for other in taken))
    earth = continent.of(content)
    return found if earth is None else earth.ashore(at.point, found)  # decision 382: nothing is founded in the sea


def least_minutes(content: Content, a: str, b: str) -> int:
    """No way between two places is shorter than the straight road between them."""
    one, other = content.locations[a], content.locations[b]
    return max(WALK_LEAST, math.ceil(math.dist((one.x, one.y), (other.x, other.y)) * 60 / TRAVEL_METERS_PER_HOUR["road"]))


def new_id(name: str, taken) -> str:
    """`grown-<name>`, unique among `taken`."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    base = PREFIX + (re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:40] or "place")
    candidate, number = base, 2
    while candidate in taken:
        candidate, number = f"{base}-{number}", number + 1
    return candidate


def lore_about(conn: sqlite3.Connection, campaign_id: str, subjects, limit: int = MAX_LORE_SHOWN) -> list[str]:
    """The newest lore whose subject is one of `subjects` (names of the place and the people here), oldest first."""
    wanted = [f" {_fold(current_names(subject))} " for subject in subjects if subject and _fold(subject)]
    if not wanted:
        return []
    found = []
    for row in conn.execute("SELECT about, text FROM lore WHERE campaign_id = ? ORDER BY lore_id DESC",
                            (campaign_id,)):
        about = f" {_fold(current_names(row[0]))} "  # an older save has the German name (339)
        if about.strip() and any(about in subject or subject in about for subject in wanted):  # "Ironwind", "Eck"
            found.append(f"{row[0]}: {row[1]}")
            if len(found) >= limit:
                break
    return found[::-1]


def _fold(text: str) -> str:
    return " ".join(re.sub(r"^(?:the|a|an)\s+", "", re.sub(r"[^\w\s]", " ", text.casefold()).strip()).split())
