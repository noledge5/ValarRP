"""The one map of Valar (decisions 375 and 384): what the page draws it from, what lies at a point of it, and the author's
own places.

- `sheet`: everything that is the same in every game, as one file for the page: the ground, rivers, roads, towns and the
  plan of the college.
- `stand`: what this game adds: where the character is, the places the story knows, the ways between them.
- `about`: the answer to a tap: coordinates, height, land, realm, the nearest places, distance and travel times. It asks
  the same reckoning the rules and the storyteller have (continent.py, travel.py).
- `set_place`, `remove_place`: places of the author's own by coordinates. They belong to the world and not to a game, so
  they are kept in the data folder (karte/orte.json) and are there in every game, asleep like the towns of the continent.
"""

import hashlib
import json
import math
import os
import re
import tempfile
import unicodedata
from functools import lru_cache
from pathlib import Path

from valar import continent, places, plan, rules, travel
from valar.content import Content
from valar.ui import u

FILE = "karte/orte.json"
MAX_OWN = 200
KINDS = {"village": "Village", "town": "Town", "city": "City", "harbour": "Harbour", "castle": "Castle", "abbey": "Abbey", "inn": "Inn", "mine": "Mine",
         "tower": "Tower", "ruin": "Ruin", "camp": "Camp", "place": "Another place"}
NAME = re.compile(r"[^\W\d_](?:[\w' .-]{0,38}\w)?")
MAX_ABOUT = 300
CORNER_IN, CORNER_OUT = (3, 6), (30, 80)  # metres: a corner without a point of its own lies so far off its place, indoors and out
NEAR_SHOWN = 3
# metres round a place that are cleared of wood
CLEARED = {"city": 1000, "town": 560, "harbour": 560, "village": 300, "castle": 240, "abbey": 240, "mine": 220, "oasis": 200, "inn": 110, "pass": 110, "camp": 110}


class Refused(ValueError):
    """Why a place cannot stand there, in words for the page."""


# --- the sheet ---


@lru_cache(maxsize=2)
def _sheet(earth: continent.Continent, written: tuple[tuple[str, tuple[int, int], str], ...]) -> tuple[bytes, str]:
    data, lie, drawn = earth.data, earth.lie, plan.of_setting()
    titles = data["titles"]
    home = None
    if drawn is not None:
        home = drawn.home.model_dump(mode="json")
        home["lands"] = [[lie.letter[name], line] for name, line in home["lands"]]
    clear = {(site.x, site.y): CLEARED.get(site.kind, 0) for site in earth.sites.values()}
    clear |= {point: CLEARED.get(kind, 0) for _, point, kind in written}
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
    high = ["".join(letters[value] for value in lie.high[row * lie.cols:(row + 1) * lie.cols]) for row in range(lie.rows)]
    body = {
        "size": lie.size, "west": lie.west, "south": lie.south, "cols": lie.cols, "rows": lie.rows,
        "names": lie.names, "titles": {key: title for key, title in titles.items()},
        "land": data["land"], "region": data["region"], "realm": data["realm"], "high": [_squeeze(row) for row in high],
        "pins": lie.pins, "home": home,
        "still": [[x, y, clear.get((x, y), 0)] for x, y in lie.still],
        "plan": None if drawn is None else {
            "name": drawn.name, "storeys": drawn.storeys, "rooms": [room.model_dump(mode="json", exclude_defaults=True) for room in drawn.rooms]},
        "rivers": [[river["w"], [round(n * 1000) for n in river["line"]]] for river in data["rivers"]],
        "sites": [[site.site_id, site.name, site.kind, site.x, site.y, site.pop, site.seat] for site in earth.sites.values()],
        "ways": earth.lines({key: point for key, point, _ in written}),
        "labels": {name: _labels(lie, name) for name in ("region", "realm")},
    }
    text = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode()
    return text, hashlib.sha256(text).hexdigest()[:12]


def sheet(content: Content) -> tuple[bytes, str] | None:
    """The file for the page and its mark; None for a setting without a continent."""
    if continent.of(content) is None:
        return None
    earth = continent.first()  # the author's own places come with `stand`
    return _sheet(earth, tuple(sorted((key, content.locations[key].point, content.locations[key].kind or _kind(content.locations[key].description)) for key in earth.written if key in content.locations)))


def _squeeze(row: str) -> str:
    return re.sub(r"(.)\1+", lambda m: f"{len(m.group())}{m.group(1)}", row)


def _labels(lie, name: str) -> list[list]:
    """Where the name of each realm or region stands: [page, x, y, room], in the widest part of it, `room` its half width."""
    cells, known = lie.maps[name], lie.names[name]
    deep = [0 if letter not in known else 1 << 20 for letter in cells]
    todo = []
    for i, letter in enumerate(cells):
        if deep[i] and (i % lie.cols in (0, lie.cols - 1) or not 0 < i // lie.cols < lie.rows - 1
                        or any(cells[j] != letter for j in (i - 1, i + 1, i - lie.cols, i + lie.cols))):
            deep[i] = 1
            todo.append(i)
    for i in todo:  # grows while it runs: from the borders inwards
        for j in (i - 1, i + 1, i - lie.cols, i + lie.cols):
            if 0 <= j < len(cells) and deep[j] > deep[i] + 1 and cells[j] == cells[i]:
                deep[j] = deep[i] + 1
                todo.append(j)
    best: dict[str, int] = {}
    for i, letter in enumerate(cells):
        if letter in known and deep[i] > deep[best.get(letter, i)] or letter in known and letter not in best:
            best[letter] = i
    return [[known[letter], lie.west + (i % lie.cols * 2 + 1) * lie.size // 2, lie.south + (i // lie.cols * 2 + 1) * lie.size // 2, deep[i] * lie.size]
            for letter, i in sorted(best.items())]


# --- this game ---


def point_of(content: Content, location_id: str) -> tuple[int, int]:
    """Where a place stands on the map: its point; a corner that grew in play, which has none, beside the place it is off."""
    place = content.locations[location_id]
    parent = content.locations.get(place.parent_id or "")
    if parent is None or (place.x, place.y) != (parent.x, parent.y):
        return place.point
    chance = int(hashlib.sha256(location_id.encode()).hexdigest()[:8], 16)
    least, most = CORNER_IN if parent.indoors or content.top(location_id) in content.grounds else CORNER_OUT
    far, turn = least + chance % (most - least + 1), (chance >> 8) % 360 * math.pi / 180
    x, y = point_of(content, parent.location_id)
    return round(x + math.cos(turn) * far), round(y + math.sin(turn) * far)


def storey_of(content: Content, location_id: str) -> int | None:
    """The storey of the college a place lies on; None outside it."""
    drawn = plan.of_setting()
    here: str | None = location_id
    while drawn is not None and here in content.locations:
        room = drawn.room(here)
        if room is not None:
            return room.at[0]
        here = content.locations[here].parent_id
    return None


def stand(content: Content, here: str, known: set[str], been: set[str], with_master: bool = True) -> dict:
    """What this game puts on the map. A secret place is on it once the character saw the way there (345)."""
    drawn, own, earth = plan.of_setting(), continent.PREFIX + continent.OWN, continent.of(content)
    shown = {key: place for key, place in content.locations.items() if key == here or not place.secret or key in known}
    rows = []
    for key, place in shown.items():
        x, y = point_of(content, key)
        inner = place.parent_id is not None
        rows.append({"id": key, "name": place.name, "x": x, "y": y, "kind": place.kind or ("" if inner else _kind(place.description)), "storey": storey_of(content, key),
                     "room": bool(drawn and drawn.room(key)), "been": key in been, "top": not inner, "pop": 0, "own": key.startswith(own),
                     "home": bool(drawn) and math.dist((x, y), drawn.home.centre) < drawn.home.reach[0]})
    asleep = [site for key, site in earth.sites.items() if key.startswith(own) and key not in shown] if earth is not None else []
    rows += [{"id": site.site_id, "name": site.name, "x": site.x, "y": site.y, "kind": site.kind, "storey": None, "room": False, "been": False, "top": True, "pop": 0,
              "own": True, "home": bool(drawn) and math.dist((site.x, site.y), drawn.home.centre) < drawn.home.reach[0]} for site in asleep]
    ways = [["water" if route.minutes and route.fare_pennies else route.kind, [n for point in content.route_points(route) for n in point]] for route in content.routes
            if route.a in shown and route.b in shown and not route.legs and shown[route.a].parent_id is None and shown[route.b].parent_id is None]
    if earth is not None:
        ways += earth.own_lines()
    x, y = point_of(content, here) if here in content.locations else (0, 0)
    return {"here": {"id": here, "x": x, "y": y, "storey": storey_of(content, here)}, "places": rows, "ways": ways}


KIND_WORDS = (("city", r"city"), ("harbour", r"harbour|port"), ("town", r"town"), ("village", r"village|hamlet"), ("inn", r"inn|alehouse"), ("mine", r"mine|quarry"),
              ("tower", r"tower"), ("ruin", r"ruin\w*"))


def _kind(description: str) -> str:
    """What a place without a kind is, by the first such word of its description: how the map draws it."""
    found = [(match.start(), kind) for kind, words in KIND_WORDS if (match := re.search(rf"\b(?:{words})\b", description, re.IGNORECASE))]
    return min(found)[1] if found and min(found)[0] < 60 else ""


# --- a point ---


def coordinates(x: int, y: int) -> str:
    """East and north of the ferry landing at Sturmfels: "12.4 km E, 3.1 km N"."""
    small = max(abs(x), abs(y)) < 10_000

    def part(value: int, plus: str, minus: str) -> str:
        far = abs(value)
        return (f"{far} m" if small else f"{far / 1000:.1f} km") + f" {plus if value >= 0 else minus}"

    return f"{part(x, 'E', 'W')}, {part(y, 'N', 'S')}"


def with_place(content: Content, key: str) -> Content | None:
    """The content with one more town of the continent awake, for asking the way there; nothing is stored."""
    earth = continent.of(content)
    if key in content.locations:
        return content
    if earth is None or key not in earth.sites:
        return None
    more = content.model_copy(update={"locations": {**content.locations, key: earth.place(key)}})
    houses, roads = earth.woken(more)
    awake = {route for route in content.routes if not route.legs}
    return more.model_copy(update={"locations": {**more.locations, **houses},
                                   "routes": tuple(dict.fromkeys((*(r for r in content.routes if r in awake), *roads)))})


def about(content: Content, here: str, x: int, y: int, key: str | None = None, storey: int | None = None, known: frozenset[str] = frozenset(), wiki=None) -> dict | None:
    """What lies at a point, or what a place is, for the card on the map; None off the map. `key`: the place tapped."""
    earth = continent.of(content)
    if earth is None:
        return None
    place = content.locations.get(key or "") or (earth.place(key) if key in earth.sites else None)
    if place is not None and place.secret and key != here and key not in known:
        place = None
    if place is not None:
        x, y = point_of(content, key) if key in content.locations else place.point
    ground = earth.lie.at(x, y)
    if ground is None:
        return None
    titles = earth.data["titles"]
    drawn = plan.of_setting()
    lines: list[tuple[str, str]] = [(u("Coordinates"), coordinates(x, y))]
    floor = storey_of(content, key) if place is not None and key in content.locations else storey
    level = next((s for s in drawn.storeys if s[0] == floor), None) if drawn is not None and floor is not None else None
    rooms = [room for room in drawn.rooms if room.holds(x, y) and (floor is None or floor in room.at)] if drawn is not None else []
    within = drawn is not None and any(room.holds(x, y) for room in drawn.rooms)
    inside = bool(level and within)
    if level is not None and (place is not None or within):
        lines.append((u("Storey"), level[1]))
        ground = {**ground, "height": round(drawn.home.level + drawn.home.rock.top + level[2])}
    if ground["water"] == "home":
        lines.append((u("Depth"), u("nobody has found the bottom")))
    elif ground["water"] != "sea":
        lines.append((u("Height"), u("{metres} m above the sea", metres=f"{ground['height']:,}")))
    land = place.land[0] if place is not None and place.land else ground["land"]
    pages = wiki.pages if wiki is not None else {}
    land_title = pages[land].title if land in pages else land.replace("-", " ").capitalize()
    water = {"home": drawn.home.water if drawn else "", "lake": u("A lake"), "sea": u("The sea")}.get(ground["water"], "")
    if land and not inside:
        lines.append((u("Land"), land_title))
    realm = (place.realm if place is not None and place.realm is not None else ground["realm"]) or ""
    region = (place.region if place is not None and place.region is not None else ground["region"]) or ""
    if region in titles:
        lines.append((u("Region"), titles[region]))
    if not ground["water"]:
        lines.append((u("Realm"), titles.get(realm, u("under no lord"))))
    title = place.name if place is not None else drawn.name if inside else water or land_title or u("Open country")
    answer: dict = {"x": x, "y": y, "title": title, "lines": lines, "own": bool(key and place is not None and key.startswith(continent.PREFIX + continent.OWN)),
                    "id": key if place is not None else None, "here": key == here, "water": bool(ground["water"]), "inside": inside}
    near = _nearest(content, earth, x, y, known | {here}, key)
    if place is not None:
        answer["about"] = place.description
    elif inside:
        answer["about"] = u("A passage.") if any(room.hall for room in rooms) else u("A room nobody has named yet.") if rooms else u("Nothing on this storey.")
    if near and not inside:
        answer["near"] = [{"id": other, "name": name, "text": f"{travel.far(metres)} {travel.SIDES.get(side or '', '')}".strip()} for metres, other, name, side in near]
    if here in content.locations and key != here:
        start = point_of(content, here)
        metres = round(math.dist(start, (x, y)))
        side = rules.compass(start, (x, y))
        if place is not None:
            asked = with_place(content, key)
            answer["ways"] = [] if asked is None else travel.times(asked, here, key)
            answer["from"] = u("From where you are")
        elif not ground["water"] and not within and near:
            answer["ways"] = _across(content, here, near[0], metres)
            answer["from"] = u("From where you are, over {place}", place=near[0][2]) if metres > 3000 else u("From where you are")
        answer["crow"] = f"{travel.far(metres)}{f' {side}' if side else ''}"
        if place is None and near and not within and not ground["water"]:
            answer["words"] = u("I set out for the {land} {far} {side} of {place}.", land=_plain(land_title), far=travel.far(near[0][0]),
                                side=travel.SIDES.get(near[0][3] or "", ""), place=near[0][2]).replace("  ", " ")
    return answer


def _plain(title: str) -> str:
    return re.sub(r"^the ", "", title[:1].lower() + title[1:])


def _nearest(content: Content, earth, x: int, y: int, known: frozenset[str] | set[str], key: str | None) -> list[tuple[int, str, str, str | None]]:
    """The nearest places a map would name: (metres, place, name, the side of it the point lies on)."""
    names = {place.name for place in content.locations.values()}
    spots = [(place.point, other, place.name) for other, place in content.locations.items() if place.parent_id is None and (not place.secret or other in known)]
    spots += [((site.x, site.y), site.site_id, site.name) for _, site in earth.near(x, y, 6, 200) if site.site_id not in content.locations and site.name not in names]
    drawn = plan.of_setting()
    found = sorted((round(math.dist(point, (x, y))), other, drawn.name if drawn and other in content.grounds and drawn.room(other) else name, point) for point, other, name in spots if other != key)
    return [(metres, other, name, rules.compass(point, (x, y))) for metres, other, name, point in found[:NEAR_SHOWN]]


def _across(content: Content, here: str, near: tuple[int, str, str, str | None], metres: int) -> list[list[str]]:
    """On foot to a point without a place: straight over country, or by road to the nearest place and on from there."""
    straight = rules.travel_minutes(metres, "rough")
    asked = with_place(content, near[1])
    journey = travel.plan(asked, here, near[1]) if asked is not None and near[1] != here and metres > 3000 else None
    if journey is None:
        return [[travel.NAMES["foot"], travel.time_text(straight)]]
    moving = journey.moving + rules.travel_minutes(near[0], "rough")
    camps = travel.nights(moving, travel.day_minutes("foot"))
    return [[travel.NAMES["foot"], f"{camps + 1} {u('days')}" if camps else travel.time_text(moving)]]


# --- places of the author's own ---


def own_places(data_dir: Path) -> list[dict]:
    try:
        found = json.loads((Path(data_dir) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    needed = {"key": str, "name": str, "kind": str, "x": int, "y": int, "people": str, "region": str, "land": str, "realm": str, "about": str}
    return [place for place in found if isinstance(place, dict) and all(isinstance(place.get(k), kind) for k, kind in needed.items())
            and re.fullmatch(r"[a-z0-9-]{1,48}", place["key"]) and place["kind"] in KINDS] if isinstance(found, list) else []


def settle(data_dir: Path, content: Content) -> None:
    """Puts the author's own places into the world, at the start and after every change."""
    continent.settle(own_places(data_dir), {key: place.point for key, place in content.locations.items() if place.parent_id is None})
    places.forget()


def set_place(data_dir: Path, content: Content, name: str, kind: str, x: int, y: int, text: str = "", taken: set[str] | None = None) -> str:
    """Sets a place of the author's own on these coordinates; gives its id. Refused: water, off the map, a name that is taken."""
    earth = continent.of(content)
    name, text = " ".join(name.split()), " ".join(text.split())
    if earth is None:
        raise Refused(u("This world has no map to set a place on."))
    if not NAME.fullmatch(name):
        raise Refused(u("A name has 1 to 40 letters; spaces, hyphens and apostrophes may stand in it."))
    if kind not in KINDS:
        raise Refused(u("Choose what kind of place it is."))
    if len(text) > MAX_ABOUT:
        raise Refused(u("At most {count} characters for the description.", count=MAX_ABOUT))
    ground = earth.lie.at(x, y)
    if ground is None:
        raise Refused(u("That is off the map."))
    if ground["water"]:
        raise Refused(u("That is water. A place needs ground under it."))
    drawn = plan.of_setting()
    if drawn is not None and any(room.holds(x, y) for room in drawn.rooms):
        raise Refused(u("That is inside the college, which is already drawn."))
    fold = name.casefold().removeprefix("the ")
    names = {place.name for place in content.locations.values()} | {site.name for site in earth.sites.values()} | (taken or set())
    if drawn is not None:
        names.add(drawn.name)
    if fold in {other.casefold().removeprefix("the ") for other in names}:
        raise Refused(u("There is already a place called {name}.", name=name))
    kept = own_places(data_dir)
    if len(kept) >= MAX_OWN:
        raise Refused(u("There are already {count} places of your own.", count=MAX_OWN))
    plain = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()).strip("-")[:40] or "place"
    key, number = plain, 2
    while key in {place["key"] for place in kept}:
        key, number = f"{plain}-{number}", number + 1
    close = earth.near(x, y, 1, 600)
    kept.append({"key": key, "name": name, "kind": kind, "x": x, "y": y, "people": close[0][1].people if close else next(iter(earth.data["peoples"])),
                 "region": ground["region"], "land": ground["land"], "realm": ground["realm"], "about": text})
    _write(data_dir, kept)
    settle(data_dir, content)
    return continent.PREFIX + continent.OWN + key


def remove_place(data_dir: Path, content: Content, location_id: str) -> bool:
    """Takes a place of the author's own off the map. A game in which it has woken keeps it."""
    kept = own_places(data_dir)
    left = [place for place in kept if continent.PREFIX + continent.OWN + place["key"] != location_id]
    if len(left) == len(kept):
        return False
    _write(data_dir, left)
    settle(data_dir, content)
    return True


def _write(data_dir: Path, found: list[dict]) -> None:
    path = Path(data_dir) / FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".orte-")
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(found, out, ensure_ascii=False, indent=1)
    os.replace(temporary, path)
