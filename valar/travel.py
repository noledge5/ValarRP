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


@dataclass(frozen=True)
class Journey:
    way: Way
    metres: int
    moving: int  # minutes on the move
    camps: int  # nights on the way, each with the rest of its day
    camp: int  # minutes of each
    last_leg: int  # minutes since the last rest
    fare: int  # ferries and tolls on the way

    @property
    def minutes(self) -> int:
        return self.moving + self.camps * self.camp

    @property
    def days(self) -> int:
        return self.camps + 1


def day_minutes(way: str) -> int:
    """The minutes on the move in a day's travel."""
    km = {"foot": FOOT_KM, "cart": CART_KM, "horse": HORSE_KM, "coach": COACH_KM, "broom": BROOM_KM}[way]
    return max(30, km * 1000 * 60 // (PACE[way] or rules.TRAVEL_METERS_PER_HOUR["road"]))


def route_minutes(content: Content, route: Route, way: str) -> int | None:
    """What one road takes; None where this way of travelling has no way through."""
    if way == "foot" or route.minutes is not None:  # a ferry, a stair, a town's lanes: the same for everyone
        return content.route_time(route)
    if route.kind == "water":
        return content.route_time(route)
    if way in ("cart", "coach") and route.kind == "rough" or way == "coach" and route.kind != "road":
        return None
    return max(1, math.ceil(content.route_length(route) * ROUGHER[route.kind] * 60 / PACE[way]))


def plan(content: Content, origin: str, destination: str, way: str = "foot", weather: float = 1.0) -> Journey | None:
    """The quickest journey, with the nights on the way; None when this way of travelling does not get there."""
    if way == "broom":
        a, b = content.locations[origin].point, content.locations[destination].point
        metres = round(math.dist(a, b))
        return _journey("broom", metres, max(1, math.ceil(metres * 60 / PACE["broom"] * weather)), 0, 0)
    if way == "ship":  # the water where there is some; the rest on foot
        way = "foot"
    direct = content.route_between(origin, destination) if way == "foot" else None  # the straight way before a detour
    found = (content.route_time(direct), [direct]) if direct else content.quickest(
        origin, destination, None if way == "foot" else lambda route: route_minutes(content, route, way))
    if found is None:
        return None
    moving, routes = found
    metres = sum(content.route_length(route) for route in routes)
    afloat = sum(content.route_time(route) for route in routes if route.kind == "water")  # a ship sails through the night
    ashore = math.ceil((moving - afloat) * weather)
    return _journey(way, metres, ashore, math.ceil(moving * weather) - ashore, sum(route.fare_pennies for route in routes))


def nights(ashore: int, day: int) -> int:
    """Nights on a way of so many minutes; nobody sleeps by the road for the last hour or two."""
    return max(0, math.ceil((ashore - PUSH) / day))


def _journey(way: str, metres: int, ashore: int, afloat: int, fare: int) -> Journey:
    day = day_minutes(way)
    camps = nights(ashore, day)
    return Journey(way, metres, ashore + afloat, camps, rules.MINUTES_PER_DAY - day, ashore - camps * day, fare)  # type: ignore[arg-type]


def settled(journey: Journey, told: int | None) -> int:
    """The minutes the journey took: as the storyteller told it, held to what the distance allows."""
    if told is None:
        return journey.minutes
    slowest = max(journey.minutes * SLOWEST, journey.minutes + 2 * rules.MINUTES_PER_DAY)  # a night or two more is always so
    return round(min(max(told, journey.minutes * QUICKEST), slowest))


def compare(content: Content, origin: str, destination: str) -> str:
    """The distance and what it takes each way, for the storyteller: it never works out a journey itself."""
    foot = plan(content, origin, destination)
    if foot is None:
        return ""
    parts = []
    for way in ("foot", "horse", "coach"):
        journey = plan(content, origin, destination, way)
        if journey is not None:
            parts.append(f"{NAMES[way]} {span(journey)}")
    return f"{far(foot.metres)}: " + ", ".join(parts)


def span(journey: Journey) -> str:
    return f"{journey.days} days" if journey.camps else time_text(journey.minutes)


def time_text(minutes: int) -> str:
    if minutes >= rules.MINUTES_PER_DAY:
        return f"{math.ceil(minutes / rules.MINUTES_PER_DAY)} days"
    return f"{minutes} min" if minutes < 120 else f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


def far(metres: int) -> str:
    return f"{metres} m" if metres < 1000 else f"{metres / 1000:.1f} km" if metres < 10_000 else f"{round(metres / 1000)} km"
