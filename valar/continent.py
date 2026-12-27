"""The continent Valar (decisions 369 and 382): coast, lands, realms and some nine hundred towns, inns and ruins, worked
out once by tools/make_continent.py and the same in every game.

It sleeps. The game's content holds the written places and those the story knows; a town of the continent wakes the
first time somebody names it. From then on it is a place like any other: it has its point on the map, its roads and its
people, and it is stored with the game (grown_place, `site-<id>`). The storyteller never hears the whole list, only what
lies round about and on the way.

The roads between waking places run through sleeping ones: `woken` works out the quickest ways over the whole network and
gives the content one route for each pair of waking neighbours, with its true length and what lies along it.

Decision 384: what lies at a point is worked out by ground.py, as finely as the map shows it. The author's own places,
set on the map by coordinates, are sites like the others (`site-own-<name>`), asleep in every game until somebody names
them; `settle` puts them in.
"""

import heapq
import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from valar import plan, rules
from valar.content import CONTENT, Content, LawDef, LocationDef, Route
from valar.ground import Ground as Lie
from valar.ground import spread as _spread
from valar.setting import SETTING

PREFIX = "site-"
OWN = "own-"  # after the prefix: a place of the author's own (384)
WATCH = "-watch"  # the watch-house of a town, where its cell is
KEEPS_LAW = ("city", "town", "harbour", "castle")
TOWNS = ("city", "town", "harbour", "village")
NOTABLE = {"city": 0, "pass": 0, "town": 1, "harbour": 1, "castle": 2, "abbey": 2, "oasis": 2, "ruin": 3, "inn": 3, "mine": 3, "village": 4, "camp": 4,
           "tower": 4}  # what is worth telling of a way, first the first
DAYS_ON_LAND = 4  # a walker is on the road a quarter of the day, a ship sails day and night

# The engine room's to change (decision 301)
NEAR_KM = 60  # so far round about the storyteller hears of sleeping places
NEAR_SHOWN = 7
ON_THE_WAY = 6  # places named along a journey
INN_KM = 100  # an inn named farther off than that is another of the name


@dataclass(frozen=True)
class Site:
    site_id: str  # as a place of the content: site-<id>
    name: str
    kind: str
    x: int
    y: int
    people: str
    region: str
    land: str
    realm: str = ""
    pop: int = 0
    seat: str = ""  # the realm that is ruled from here
    sea: bool = False
    river: bool = False
    about: str = ""  # the author's words for a place of their own


@dataclass(frozen=True)
class Ground:
    """What lies at a point of the map."""

    land: str  # page of the wiki; "" on the water
    region: str
    realm: str


class Continent:
    def __init__(self, data: dict, own: tuple[dict, ...] = (), lie: Lie | None = None) -> None:
        self.data = data
        self.written = {end[2:] for way in data["ways"] for end in way[:2] if end.startswith("w:")}
        home = plan.of_setting()
        self.lie = lie or Lie(data, None if home is None else home.home.model_dump(),
                              [(round(raw["x"] * 1000), round(raw["y"] * 1000)) for raw in data["sites"].values()] +
                              [place.point for place in CONTENT.locations.values() if place.parent_id is None and max(map(abs, place.point)) > 7000])
        self.own = own
        self.sites = {PREFIX + key: Site(site_id=PREFIX + key, **{**{k: v for k, v in raw.items()}, "x": round(raw["x"] * 1000), "y": round(raw["y"] * 1000)})
                      for key, raw in data["sites"].items()}
        self.lands, self.regions, self.realms = data["lands"], data["regions"], data["realms"]
        self._names = {_key(site.name): key for key, site in self.sites.items()}
        # a name of one word is known in small letters too ("i ride to velm"); an inn only as it is written
        plain = sorted((re.escape(site.name) for site in self.sites.values() if not site.name.startswith("The ")), key=len, reverse=True)
        self._said = re.compile(rf"(?<![\w-])(?:{'|'.join(plain)})(?![\w-])", re.IGNORECASE)
        signs = sorted((re.escape(site.name[4:]) for site in self.sites.values() if site.name.startswith("The ")), key=len, reverse=True)
        self._signs = re.compile(rf"\b[Tt]he ({'|'.join(signs)})(?![\w-])")
        self._ways: dict[str, list[tuple[str, str, int, tuple]]] = {}
        for a, b, kind, line in data["ways"]:
            a, b = (end[2:] if end.startswith("w:") else PREFIX + end for end in (a, b))
            points = tuple((round(line[n] * 1000), round(line[n + 1] * 1000)) for n in range(0, len(line), 2))
            self._ways.setdefault(a, []).append((b, kind, points, False))
            self._ways.setdefault(b, []).append((a, kind, points, True))
        self._trees: dict[tuple, dict] = {}
        for place in own:
            self._join(self.sites[PREFIX + OWN + place["key"]])

    def _join(self, site: Site) -> None:
        """A path from a place of the author's own to the two nearest others that can be walked to; over water, if none can."""
        ends = {key: (other.x, other.y) for key, other in self.sites.items() if key != site.site_id} | self.data.get("written", {})
        near = sorted(ends, key=lambda key: math.dist(ends[key], (site.x, site.y)))[:12]
        dry = [key for key in near if all(self.walkable(site.x + (ends[key][0] - site.x) * n / 9, site.y + (ends[key][1] - site.y) * n / 9)
                                          for n in range(1, 9))][:2]
        for key in dry or near[:1]:
            kind = "water" if not dry else "path" if math.dist(ends[key], (site.x, site.y)) < 40_000 else "rough"
            self._ways.setdefault(site.site_id, []).append((key, kind, (), False))
            self._ways.setdefault(key, []).append((site.site_id, kind, (), True))

    def walkable(self, x: float, y: float) -> bool:
        ground = self.lie.at(x, y)
        return ground is not None and not ground["water"]

    # --- what lies where ---

    def at(self, x: int, y: int) -> Ground | None:
        """The land, region and realm at a point in metres; None off the map."""
        found = self.lie.at(x, y)
        return None if found is None else Ground(found["land"], found["region"], found["realm"])

    def ashore(self, start: tuple[int, int], point: tuple[int, int]) -> tuple[int, int]:
        """The point itself, or where it would lie in the water the nearest dry one round about, first at the same distance."""
        ground = self.at(*point)
        if ground is not None and ground.land:
            return point
        far, turn = math.dist(start, point), math.atan2(point[1] - start[1], point[0] - start[0])
        for share in (1.0, 0.75, 0.5, 0.25):
            for step in range(1, 13):
                for side in (1, -1):
                    angle = turn + side * step * math.pi / 12
                    other = round(start[0] + math.cos(angle) * far * share), round(start[1] + math.sin(angle) * far * share)
                    ground = self.at(*other)
                    if ground is not None and ground.land:
                        return other
        return point

    def near(self, x: int, y: int, limit: int | None = None, reach_km: float | None = None) -> list[tuple[int, Site]]:
        """The sites round about, the nearest first, with their distance in metres."""
        reach = (NEAR_KM if reach_km is None else reach_km) * 1000
        found = sorted((round(math.dist((x, y), (site.x, site.y))), key) for key, site in self.sites.items()
                       if abs(site.x - x) <= reach and abs(site.y - y) <= reach)
        return [(far, self.sites[key]) for far, key in found if far <= reach][:NEAR_SHOWN if limit is None else limit]

    def asleep(self, keys, content: Content) -> list[str]:
        """Those of the keys that are towns still asleep; not one whose name a place of this game already bears."""
        names = {_key(place.name) for place in content.locations.values()}
        return [key for key in dict.fromkeys(keys) if key in self.sites and key not in content.locations and _key(self.sites[key].name) not in names]

    def between(self, shown: list[str], reach: list[str]) -> list[str]:
        """The inns among `reach` that stand on a road between two of these places."""
        inns = [key for key in reach if self.sites[key].kind == "inn"]
        return [key for key in inns if sum(way[0] in shown or way[0] in inns for way in self._ways.get(key, ())) > 1]

    def lines(self, written: dict[str, tuple[int, int]]) -> list[list]:
        """Every road and sea lane of the continent, each once: [kind, [x, y, x, y, …]]; `written`: where the written places lie."""
        ends = {key: (site.x, site.y) for key, site in self.sites.items()} | written
        return [[kind, [n for point in (*([ends[a]] if a in ends else []), *points, *([ends[b]] if b in ends else [])) for n in point]]
                for a in self._ways for b, kind, points, back in self._ways[a] if not back and (len(points) > 1 or a in ends and b in ends)]

    def own_lines(self) -> list[list]:
        """The paths to the author's own places."""
        keys = {PREFIX + OWN + place["key"] for place in self.own}
        ends = {key: (site.x, site.y) for key, site in self.sites.items()} | self.data.get("written", {})
        return [[kind, [*ends[a], *ends[b]]] for a in self._ways for b, kind, _, back in self._ways[a] if not back and a in keys]

    def tracks(self, keys: set[str]) -> list[tuple[str, list[tuple[int, int]]]]:
        """The roads and sea lanes between these places, as (kind, line)."""
        ends = {key: (site.x, site.y) for key, site in self.sites.items() if key in keys}
        return [(kind, [ends[a], *points, ends[b]]) for a in sorted(ends) for b, kind, points, back in self._ways.get(a, ()) if b in ends and not back]

    def named(self, text: str, exact: bool = False, near: tuple[int, int] | None = None) -> list[str]:
        """The sites a text names, in the order they appear. `exact`: only as they are written (a story's own words).
        `near`: a point; an inn with a common sign ("The Crown") counts only round about it."""
        found = [(match.start(), self._names[_key(match.group())]) for match in self._said.finditer(text)
                 if not exact or self.sites[self._names[_key(match.group())]].name == match.group()]
        for match in self._signs.finditer(text):
            site = self.sites[self._names[_key("The " + match.group(1))]]
            if near is None or " at " in site.name or site.kind == "pass" or math.dist(near, (site.x, site.y)) <= INN_KM * 1000:
                found.append((match.start(), site.site_id))
        return list(dict.fromkeys(key for _, key in sorted(found)))

    def meant(self, name: str, start: tuple[int, int], minutes: int) -> str | None:
        """The sleeping place a story means that comes upon a place of this name, so many minutes from `start`. Towns have
        their names to themselves; "The Crown" is another inn when the one of the map lies elsewhere."""
        key = self._names.get(_key(name)) or self._names.get(_key(f"The {name}"))
        if key is None:
            return None
        site = self.sites[key]
        if not site.name.startswith("The "):
            return key
        return key if math.dist(start, (site.x, site.y)) <= minutes * rules.TRAVEL_METERS_PER_HOUR["road"] / 60 * 1.5 else None

    def first_town(self, content: Content, start: str, region: str) -> str | None:
        """The first town one comes to on the way into a region, from a place of the content."""
        tree = self._tree(content, start, "foot") if start in self._ways or start in content.locations else {}
        inside = [(key, site.kind) for key, site in self.sites.items() if site.region == region]
        towns = [key for key, kind in inside if kind in KEEPS_LAW] or [key for key, _ in inside]
        at = content.locations[start].point
        return min(towns, key=lambda key: (tree[key][0] if key in tree else math.inf, math.dist(at, (self.sites[key].x, self.sites[key].y))), default=None)

    def seat(self, realm: str) -> str | None:
        """Where a realm is ruled from: a site, or None where it is a written place."""
        return next((key for key, site in self.sites.items() if site.seat == realm), None)

    def sounds(self, x: int, y: int) -> dict | None:
        """How names sound round about: {"places": […], "people": […]}, by the nearest town."""
        close = self.near(x, y, limit=1, reach_km=300)
        return self.data["peoples"].get(close[0][1].people) if close else None

    # --- waking ---

    def place(self, key: str) -> LocationDef:
        """A site as a place of the content."""
        site = self.sites[key]
        return LocationDef(location_id=key, name=site.name, description=self.describe(site), x=site.x, y=site.y, founded=True,
                           region=site.region or None, realm=site.realm or None, kind=site.kind,
                           land=(site.land, "settlement") if site.kind in ("city", "town") else (site.land,),
                           law=LawDef(watch=f"the {site.name} watch", cell=key + WATCH) if site.kind in KEEPS_LAW else None)

    def describe(self, site: Site) -> str:
        """A plain sentence from the data; the story fills in the rest."""
        if site.about:
            return site.about
        titles = self.data["titles"]
        what = {"city": "A city", "town": "A town", "village": "A village", "harbour": "A harbour town", "castle": "A castle with its village",
                "abbey": "An abbey with its farms", "mine": "A mining settlement", "inn": "An inn on the road", "ruin": "A ruin, long left", "camp": "A camp of people who move on with the seasons",
                "oasis": "An oasis with its gardens", "place": "A place", "tower": "A watchtower" if not site.sea else "A lighthouse", "pass": "A pass over the Eastwall, with a toll-house and an inn"}[site.kind]
        if site.kind in TOWNS + ("mine", "oasis") and site.pop:
            what += f" of about {site.pop:,} people"
        if site.sea and site.kind not in ("harbour", "tower"):
            what += " by the sea"
        elif site.river:
            what += " on a river"
        text = what + (f" {'on' if site.region in OPEN_LANDS else 'in'} {_the(titles[site.region])}" if site.region in titles else "")
        if site.seat and site.seat in titles:
            return f"{text}, the seat of {_the(titles[site.seat])}."
        return text + (f", held by {_the(titles[site.realm])}." if site.realm in titles else ", under no lord.")

    def woken(self, content: Content) -> tuple[dict[str, LocationDef], list[Route]]:
        """The roads for the sites already in `content.locations`, and their watch-houses: (places to add, routes to add)."""
        awake = [key for key in content.locations if key in self.sites]
        more: dict[str, LocationDef] = {}
        routes: list[Route] = []
        for key in awake:
            place = content.locations[key]
            if place.law is not None:
                more[key + WATCH] = LocationDef(location_id=key + WATCH, name=f"Watch-house of {place.name}", x=place.x, y=place.y, parent_id=key, indoors=True,
                                                description="A guardroom with a bench, a stove and a cell behind a barred door.")
                routes.append(Route(a=key, b=key + WATCH, kind="path", minutes=5))
        nodes = set(awake) | {key for key, place in content.locations.items() if place.parent_id is None and not place.founded}
        for number, key in enumerate(awake):
            others = nodes - set(awake[:number + 1])
            for other in sorted(others):
                seen = set()
                for way in ("foot", "coach", "ship"):
                    steps = self._steps(content, key, other, way)
                    if not steps or any(step[1] in nodes for step in steps[:-1]):
                        continue  # no way, or it leads through a waking place: that has routes of its own
                    line = self._line(content, steps)
                    if line.through not in seen:
                        seen.add(line.through)
                        routes.append(line)
        return more, routes

    def _tree(self, content: Content, start: str, way: str) -> dict[str, tuple]:
        """The quickest ways from one place over the whole network: place -> (cost, the step that leads there)."""
        key = (start, way)
        if key in self._trees:
            return self._trees[key]
        ways = _written_ways(content, frozenset(self.written))
        best: dict[str, tuple] = {start: (0.0, None)}
        todo = [(0.0, start)]
        while todo:
            cost, here = heapq.heappop(todo)
            if cost > best[here][0]:
                continue
            for other, kind, points, back in (*self._ways.get(here, ()), *ways.get(here, ())):
                metres = points if isinstance(points, int) else self._metres(content, here, other, points, back)
                total = cost + metres * COST[way][kind]
                if other not in best or total < best[other][0]:
                    best[other] = (total, (here, other, kind, metres, points, back))
                    heapq.heappush(todo, (total, other))
        if len(self._trees) > 900:
            self._trees.clear()
        self._trees[key] = best
        return best

    def _steps(self, content: Content, start: str, goal: str, way: str) -> list[tuple]:
        tree = self._tree(content, start, way)
        steps = []
        while goal in tree and goal != start:
            step = tree[goal][1]
            steps.append(step)
            goal = step[0]
        return steps[::-1]

    def _point(self, content: Content, key: str) -> tuple[int, int]:
        return (self.sites[key].x, self.sites[key].y) if key in self.sites else content.locations[key].point

    def _metres(self, content: Content, a: str, b: str, points: tuple, back: bool) -> int:
        return rules.path_length([self._point(content, a), *(points[::-1] if back else points), self._point(content, b)])

    def _line(self, content: Content, steps: list[tuple]) -> Route:
        legs: list[list] = []
        through, line = [], []
        for number, (_, other, kind, metres, points, back) in enumerate(steps):
            if legs and legs[-1][0] == kind:
                legs[-1][1] += metres
            else:
                legs.append([kind, metres])
            line += points[::-1] if back else points
            if number < len(steps) - 1:
                through.append((other, sum(leg[1] for leg in legs)))
                line.append(self._point(content, other))
        return Route(a=steps[0][0], b=steps[-1][1], kind=max(legs, key=lambda leg: leg[1])[0], waypoints=tuple(line),
                     legs=tuple((kind, metres) for kind, metres in legs), through=tuple(through))

    # --- a journey ---

    def along(self, content: Content, origin: str, routes: list[Route]) -> tuple[list[tuple[str, int]], list[str]]:
        """What lies along a way: (names with their distance from the start in metres, the regions it crosses in order)."""
        here, gone, passed, regions = origin, 0, [], []
        for route in routes:
            ahead = route.a == here
            length = content.route_length(route)
            passed += [(key, gone + (far if ahead else length - far)) for key, far in (route.through if ahead else route.through[::-1])]
            here = route.b if ahead else route.a
            line = content.route_points(route)
            for x, y in line if ahead else line[::-1]:
                ground = self.at(x, y)
                if ground is not None and ground.region and (not regions or regions[-1] != ground.region) and ground.region not in regions:
                    regions.append(ground.region)
            gone += length
            if route is not routes[-1]:
                passed.append((here, gone))
        spaced: list[tuple[int, int, str]] = []
        for rank, far, key in sorted((NOTABLE.get(self.sites[key].kind, 4) if key in self.sites else 0, far, key) for key, far in passed):
            if len(spaced) < ON_THE_WAY and all(abs(far - other) > max(20_000, gone // (ON_THE_WAY * 2)) for _, other, _ in spaced):
                spaced.append((rank, far, key))
        names = [(self.sites[key].name if key in self.sites else content.locations[key].name, far) for _, far, key in sorted(spaced, key=lambda s: s[1])]
        return names, regions

    def crossed(self, content: Content, origin: str, routes: list[Route]) -> list[str]:
        """The realms a way leads through, in order."""
        here, found = origin, []
        for route in routes:
            line = content.route_points(route)
            for x, y in line if route.a == here else line[::-1]:
                ground = self.at(x, y)
                if ground is not None and ground.realm and (not found or found[-1] != ground.realm):
                    found.append(ground.realm)
            here = route.b if route.a == here else route.a
        return found


OPEN_LANDS = {"inner-sea", "grass-sea", "salt-coast", "skerry-coast", "lantern-coast"}  # one lives on them, not in them
COST = {  # what a metre costs, for choosing the way
    "foot": {kind: 60 / pace for kind, pace in rules.TRAVEL_METERS_PER_HOUR.items()},
    "coach": {"road": 1.0, "path": 2.6, "rough": 4.0, "water": 2.6},
    "ship": {**{kind: 60 * DAYS_ON_LAND / pace for kind, pace in rules.TRAVEL_METERS_PER_HOUR.items()}, "water": 60 / rules.TRAVEL_METERS_PER_HOUR["water"]},
}


@lru_cache(maxsize=4)
def _roads_of(routes: tuple, tops: frozenset, lengths: tuple) -> dict:
    ways: dict[str, list] = {}
    for (a, b, kind), metres in zip(routes, lengths, strict=True):
        if a in tops and b in tops:
            ways.setdefault(a, []).append((b, kind, metres, False))
            ways.setdefault(b, []).append((a, kind, metres, True))
    return ways


def _written_ways(content: Content, written: frozenset) -> dict:
    """The roads of content.yaml between its places on the big map."""
    tops = frozenset(key for key, place in content.locations.items() if place.parent_id is None and not place.founded and not place.grown)
    routes = [route for route in content.routes if route.a in tops and route.b in tops and not route.legs]
    return _roads_of(tuple((r.a, r.b, r.kind) for r in routes), tops, tuple(content.route_length(r) for r in routes))


def _key(name: str) -> str:
    return " ".join(name.casefold().split())


def _the(title: str) -> str:
    """A title within a sentence: "the Kingdom of Skarn", "the Kornmark", "Rauhenau"."""
    return "the " + title[4:] if title.startswith("The ") else title if " " not in title else f"the {title}"


@lru_cache(maxsize=1)
def _loaded() -> Continent | None:
    path = Path(__file__).parent / "settings" / SETTING.name / "continent.json"
    return Continent(json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else None


_settled: Continent | None = None  # with the author's own places


def settle(own: list[dict], written: dict[str, tuple[int, int]]) -> None:
    """Puts the author's own places on the continent (decision 384), as atlas.py keeps them; an empty list takes them off.
    `written`: the points of the written places, which a path may lead to."""
    global _settled
    first = _loaded()
    if first is None or not own:
        _settled = None
        return
    keys = ("name", "kind", "x", "y", "people", "region", "land", "realm", "about")
    sites = first.data["sites"] | {OWN + place["key"]: {**{k: place[k] for k in keys}, "x": place["x"] / 1000, "y": place["y"] / 1000} for place in own}
    _settled = Continent({**first.data, "sites": sites, "written": written}, tuple(own), first.lie)


def first() -> Continent | None:
    """The continent as it was made, without the author's own places."""
    return _loaded()


def of(content: Content) -> Continent | None:
    """The continent the content's places lie on; None for a setting, or a test's content, without one."""
    found = _settled or _loaded()
    return found if found is not None and found.written <= content.locations.keys() else None
