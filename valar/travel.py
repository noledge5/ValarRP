"""Journeys are the storyteller's to tell (decision 378): the code gives it the distance from the map and the usual times,
and afterwards checks that the time it tells fits the way. Nothing here forbids a journey or a means of travel."""

import math
import re
from dataclasses import dataclass
from typing import Literal

from valar import rules
from valar.content import Content, Route

Way = Literal["foot", "cart", "horse", "coach", "ship", "broom"]
NAMES: dict[str, str] = {"foot": "on foot", "cart": "by cart", "horse": "on horseback", "coach": "by mail coach",
                         "ship": "by ship", "broom": "on a broom"}

# The engine room's to change (decision 301): usual kilometres in a day; the words for them stand in the world's own page
# on travelling, these are what a told time is checked against
FOOT_KM = 30
CART_KM = 30
HORSE_KM = 50
COACH_KM = 80
SHIP_KM = 120  # day and night
BROOM_KM = 20
BROOM_SKILL = "Broom Flying"
PUSH = 10 * 60  # minutes on the road that a last day may stretch to
QUICKEST, SLOWEST = 0.5, 4.0  # so far a told time may lie from the usual one: haste, a detour, days of rest

DAYLIGHT, DUSK, LATE = 8 * 60, 18 * 60, 21 * 60
SEAT_METRES = 2000  # of the mail coach for a Pfennig, as the world's page has it: three Gulden had been asked for sixty kilometres (413)

PACE = {"foot": None, "cart": 4000, "horse": 8000, "coach": 10_000, "broom": 30_000}  # metres an hour on a good road; on foot: the rules'
ROUGHER = {"road": 1.0, "path": 1.4, "rough": 2.0}  # so many times as long off the road

_SAID = (
    ("broom", re.compile(r"\b(?:broom\w*|fly|flies|flying)\b", re.IGNORECASE)),
    ("coach", re.compile(r"\b(?:(?:mail|stage|post)[\s-]?coach|coach|carriage)\b", re.IGNORECASE)),
    ("cart", re.compile(r"\b(?:by|on|in|with)\s+(?:a|an|the|his|her|their|my)\s+(?:\w+\s+){0,2}?(?:cart|wagon)\b|\b(?:cart|wagon)\s+ride\b", re.IGNORECASE)),
    ("horse", re.compile(r"\b(?:ride|rides|riding|horseback|(?:on|by|with|mount|saddle)\s+(?:(?:a|my|the)\s+)?(?:horse|pony|mare|mule))\b", re.IGNORECASE)),
    ("ship", re.compile(r"\b(?:sail|(?:by|board|take)\s+(?:(?:a|the)\s+)?(?:ship|boat|barge))\b", re.IGNORECASE)),
)


def said(plain: str) -> Way:
    """How the player's words mean to travel. A ride in a coach or on a wagon is no ride on a horse."""
    return next((way for way, words in _SAID if words.search(plain)), "foot")  # type: ignore[return-value]


_BY = (("broom", r"broom"), ("coach", r"coach|carriage|stage"), ("cart", r"cart|wagon|sledge"), ("horse", r"horse(?:back)?|pony|mare|mule|donkey"),
       ("ship", r"ship|boat|barge|cog|schooner|vessel|ferry|sail\w*"))


def by(told: str | None) -> Way | None:
    """How the storyteller has them travel, from its own field; None on foot or unsaid (measured: "ship" was read as on foot, and six
    days at sea became thirteen on the road, 413)."""
    return next((way for way, words in _BY if re.search(rf"\b(?:{words})\b", told or "", re.IGNORECASE)), None)  # type: ignore[return-value]


@dataclass(frozen=True)
class Journey:
    way: Way
    metres: int
    moving: int  # minutes on the move
    camps: int  # nights on the way, each with the rest of its day
    camp: int  # minutes of each
    last_leg: int  # minutes since the last rest
    fare: int  # ferries and tolls on the way
    afloat: int = 0  # minutes of it on the water

    @property
    def minutes(self) -> int:
        return self.moving + self.camps * self.camp

    @property
    def days(self) -> int:
        return self.camps + 1


def day_minutes(way: str) -> int:
    """The minutes on the move in a day's travel."""
    km = {"cart": CART_KM, "horse": HORSE_KM, "coach": COACH_KM, "broom": BROOM_KM}.get(way, FOOT_KM)
    return max(30, km * 1000 * 60 // (PACE.get(way) or rules.TRAVEL_METERS_PER_HOUR["road"]))


def route_minutes(content: Content, route: Route, way: str) -> int | None:
    """What one road takes; None where this way of travelling has no way through."""
    if route.legs:  # over the continent (382): where wheels do not get through, the rest is walked
        return sum(rules.travel_minutes(metres, kind) if way in ("foot", "ship") or kind == "water" or way in ("cart", "coach") and kind != "road"
                   else max(1, math.ceil(metres * ROUGHER[kind] * 60 / PACE[way])) for kind, metres in route.legs)
    if way == "foot" or route.minutes is not None or route.up or content.locations[route.a].indoors or content.locations[route.b].indoors:  # a ferry, a stair, a house: the same for everyone
        return content.route_time(route)
    if route.kind == "water":
        return content.route_time(route)
    if way in ("cart", "coach") and route.kind == "rough" or way == "coach" and route.kind != "road":
        return None
    return max(1, math.ceil(content.route_length(route) * ROUGHER[route.kind] * 60 / PACE[way]))


def afloat(content: Content, route: Route) -> int:
    """The minutes of a way that are on the water."""
    if route.legs:
        return sum(rules.travel_minutes(metres, kind) for kind, metres in route.legs if kind == "water")
    return content.route_time(route) if route.kind == "water" else 0


def road(content: Content, origin: str, destination: str, way: str = "foot") -> tuple[int, list[Route]] | None:
    """Minutes on the move and the routes of the quickest way there; None when this way of travelling does not get there."""
    if way == "ship":  # by water where there is some, and the rest on foot: a ship sails through the night, a walker sleeps
        found = content.quickest(origin, destination, lambda route: (4 * content.route_time(route) - 3 * afloat(content, route)))
        return None if found is None else (sum(content.route_time(route) for route in found[1]), found[1])
    direct = content.route_between(origin, destination) if way == "foot" else None  # the straight way before a detour
    return (content.route_time(direct), [direct]) if direct else content.quickest(
        origin, destination, None if way == "foot" else lambda route: route_minutes(content, route, way))


def plan(content: Content, origin: str, destination: str, way: str = "foot", weather: float = 1.0) -> Journey | None:
    """The quickest journey, with the nights on the way; None when this way of travelling does not get there."""
    if way == "broom":
        a, b = content.locations[origin].point, content.locations[destination].point
        metres = round(math.dist(a, b))
        return _journey("broom", metres, max(1, math.ceil(metres * 60 / PACE["broom"] * weather)), 0, 0)
    found = road(content, origin, destination, way)
    if found is None:
        return None
    moving, routes = found
    metres = sum(content.route_length(route) for route in routes)
    sailed = sum(afloat(content, route) for route in routes)  # a ship sails through the night
    if way == "ship" and not sailed:
        way = "foot"
    ashore = math.ceil((moving - sailed) * weather)
    return _journey(way, metres, ashore, math.ceil(moving * weather) - ashore, sum(route.fare_pennies for route in routes))


def nights(ashore: int, day: int) -> int:
    """Nights on a way of so many minutes; nobody sleeps by the road for the last hour or two."""
    return max(0, math.ceil((ashore - PUSH) / day))


def _journey(way: str, metres: int, ashore: int, sailed: int, fare: int) -> Journey:
    day = day_minutes(way)
    camps = nights(ashore, day)
    return Journey(way, metres, ashore + sailed, camps, rules.MINUTES_PER_DAY - day, ashore - camps * day, fare, sailed)  # type: ignore[arg-type]


def by_day(minutes: int, clock: int) -> int:
    """The minutes of a journey of days that ends by daylight: whoever would come to the gate at eleven at night has pushed on or slept once
    more ("against the morning sky", told, and it was five past eleven on the clock, 413)."""
    there = (clock + minutes) % rules.MINUTES_PER_DAY
    return minutes - (there - DUSK) if there >= LATE else minutes + DAYLIGHT - there if there < DAYLIGHT else minutes


def settled(journey: Journey, told: int | None) -> int:
    """The minutes the journey took: as the storyteller told it, held to what the distance allows."""
    if told is None:
        return journey.minutes
    slowest = max(journey.minutes * SLOWEST, journey.minutes + 2 * rules.MINUTES_PER_DAY)  # a night or two more is always so
    return round(min(max(told, journey.minutes * QUICKEST), slowest))


SIDES = {"N": "north", "NE": "north-east", "E": "east", "SE": "south-east", "S": "south", "SW": "south-west", "W": "west", "NW": "north-west"}


def near_home(content: Content, location_id: str) -> bool:
    """Within a day's walk of the college: farther off, its bells and its supper mean nothing (decision 382)."""
    if not content.grounds or location_id not in content.locations:
        return True
    at = content.locations[content.top(location_id)].point
    return any(math.dist(at, content.locations[key].point) <= FOOT_KM * 1000 for key in content.grounds)


def times(content: Content, origin: str, destination: str) -> list[list[str]]:
    """[how, how long] for each usual way of travelling, the quicker ones only where they are quicker."""
    foot = plan(content, origin, destination)
    if foot is None:
        return []
    found = [[f"{NAMES['foot']}{' and by ship' if foot.afloat > 60 else ''}", span(foot)]]
    least = foot.minutes
    for way in ("horse", "coach", "ship"):
        way_there = road(content, origin, destination, way)
        if way_there is None or way == "coach" and not _by_coach(way_there[1]):
            continue
        journey = plan(content, origin, destination, way)
        if journey.way == way and journey.minutes < least * 0.95 and journey.metres > 3000:
            found.append([f"{NAMES[way]}{' and by ship' if way != 'ship' and journey.afloat > 60 else ''}", span(journey)])
    return found


def compare(content: Content, origin: str, destination: str) -> str:
    """The distance and what it takes each way, for the storyteller: it never works out a journey itself."""
    foot = plan(content, origin, destination)
    if foot is None:
        return ""
    parts = []
    for way in ("foot", "horse", "coach"):
        found = road(content, origin, destination, way)
        if found is None or way == "coach" and not _by_coach(found[1]):
            continue
        journey = plan(content, origin, destination, way)
        seat = max(1, journey.metres // SEAT_METRES)
        parts.append(f"{NAMES[way]}{' and by ship' if journey.afloat > 60 else ''} {span(journey)}"
                     + (f" (a seat about {rules.format_money(seat if seat < 20 else round(seat, -1))})" if way == "coach" else ""))
    ship = plan(content, origin, destination, "ship")
    if ship.way == "ship" and ship.minutes < foot.minutes * 0.9:  # decision 382: round by sea
        port, over_land = _port(content, content.top(origin), road(content, origin, destination, "ship")[1])
        parts.append(f"by ship as far as there is water {span(ship)} ({far(ship.metres)}" + (
            f"; no ship goes there from here, the first harbour for it is {content.locations[port].name}, {far(over_land)} over land)" if over_land > 3000 else ")"))
    side = rules.compass(content.locations[content.top(origin)].point, content.locations[content.top(destination)].point)
    return f"{far(foot.metres)}{f' to the {SIDES[side]}' if side else ''}: " + ", ".join(parts)


def _port(content: Content, here: str, routes: list[Route]) -> tuple[str, int]:
    """Where on this way the first ship lies, and the metres over land up to there (measured: a rowing ferryman took somebody from a lake in
    the middle of the land to a harbour in the far north, 413)."""
    metres = 0
    for route in routes:
        if afloat(content, route) > 60:
            break
        metres += content.route_length(route)
        here = route.b if route.a == here else route.a
    return here, metres


def _by_coach(routes: list[Route]) -> bool:
    """The mail coach keeps to the great roads: worth naming where they make up most of the way."""
    legs = [leg for route in routes for leg in route.legs]
    return not legs or sum(metres for kind, metres in legs if kind == "road") * 2 > sum(metres for _, metres in legs)


def span(journey: Journey) -> str:
    if journey.afloat > rules.MINUTES_PER_DAY // 2:  # the nights at sea are travelled through
        return f"{math.ceil(journey.minutes / rules.MINUTES_PER_DAY)} days"
    return f"{journey.days} days" if journey.camps else time_text(journey.minutes)


def time_text(minutes: int) -> str:
    if minutes >= rules.MINUTES_PER_DAY:
        return f"{math.ceil(minutes / rules.MINUTES_PER_DAY)} days"
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def far(metres: int) -> str:
    return f"{metres} m" if metres < 1000 else f"{metres / 1000:.1f} km" if metres < 10_000 else f"{round(metres / 1000)} km"
