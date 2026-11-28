"""Content of a setting: places, routes, quests, starting kits. The data lives in the setting's content.yaml
(decision 249); this module defines and checks its shape.

Valar 1: the names come from the start region Rauhenau (decision 85). Positions, routes, numbers, test character and
quest are test values, not fixed world content. The ID constants below belong to the setting "valar1".
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from valar import rules
from valar.models import RouteKind
from valar.rules import MINUTES_PER_DAY, Point
from valar.setting import SETTING

# Koordinaten in Metern liegen in diesem Rahmen um den Nullpunkt der Karte (Entscheidung 75).
MAP_LIMIT = 1_000_000
Coordinate = Annotated[int, Field(ge=-MAP_LIMIT, le=MAP_LIMIT)]

CRYSTAL_SHARD = "crystal_shard"
RATION = rules.RATION  # Wiki-Seite gegenstaende/ration
GUILD_SHARD_ORDER = "guild_shard_order"

BOOMTOWN = "boomtown"
GUILD_HALL = "guild_hall"
TAVERN = "tavern"
CRYSTAL_FIELD = "crystal_field"
VILLAGE = "village"


class QuestDef(BaseModel):
    """Auftrag zum Abgeben von Gegenständen. Die Belohnung kommt von hier, nie aus der Aktion."""

    model_config = ConfigDict(frozen=True)

    quest_id: str
    turn_in_location_id: str
    item_id: str
    quantity: int = Field(gt=0)
    reward_pennies: int = Field(gt=0)


class LocationDef(BaseModel):
    """Ein Ort mit seinem Punkt auf der Karte (x nach Osten, y nach Norden, in Metern).

    Ein Unterort nennt seinen Ort als `parent_id` (Entscheidung 11) und hat einen eigenen Punkt.
    `wiki` nennt die Seite im Welt-Wiki, aus der Region und Landschaft kommen (Entscheidung 93);
    ohne sie gilt die Seite des Oberorts.
    """

    model_config = ConfigDict(frozen=True)

    location_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    x: Coordinate
    y: Coordinate
    parent_id: str | None = None
    indoors: bool = False  # drinnen wächst und lebt nichts zum Sammeln (Entscheidung 216)
    wiki: str | None = None

    @property
    def point(self) -> Point:
        return (self.x, self.y)


class Route(BaseModel):
    """Verbindung zwischen zwei Orten, in beide Richtungen gleich lang (Entscheidungen 55 und 76).

    Der Weg führt von `a` über die Zwischenpunkte nach `b`. Die Reisezeit rechnet der Code aus
    Länge und Wegart; `minutes` setzt sie fest, wo die Rechnung nicht passt (Fähre, Pass).
    """

    model_config = ConfigDict(frozen=True)

    a: str
    b: str
    kind: RouteKind = "road"
    waypoints: tuple[tuple[Coordinate, Coordinate], ...] = ()
    minutes: int | None = Field(default=None, gt=0)


class PlayerTemplate(BaseModel):
    """Feste Testfigur für eine neue Kampagne (Schritt 1d), bis es die Charaktererschaffung gibt (1i)."""

    model_config = ConfigDict(frozen=True)

    player_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    location_id: str
    money_pennies: int = Field(ge=0)
    attributes: dict[str, int] = {}
    skills: dict[str, int] = {}
    items: dict[str, int] = {}
    active_quests: tuple[str, ...] = ()


class StartKit(BaseModel):
    """Startausrüstung zur Wahl bei der Charaktererschaffung (Entscheidung 33): Geld und Gegenstände.
    Bis es eine Preisliste gibt, ist das eine Testliste im Inhalt."""

    model_config = ConfigDict(frozen=True)

    kit_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    money_pennies: int = Field(ge=0)
    items: dict[str, Annotated[int, Field(gt=0)]] = {}
    description: str = ""  # ein Satz für die Auswahl bei der Erschaffung


class Content(BaseModel):
    model_config = ConfigDict(frozen=True)

    quests: dict[str, QuestDef]
    # Dauer jeder Aktion in Spielminuten; der Code legt sie fest, nicht das Modell.
    action_minutes: dict[str, int]
    locations: dict[str, LocationDef]
    routes: tuple[Route, ...]
    # Uhrzeit bei Spielminute 0, in Minuten nach Mitternacht (Entscheidung 57).
    start_minute_of_day: int = Field(ge=0, lt=MINUTES_PER_DAY)
    start_player: PlayerTemplate
    # Charaktererschaffung (1i): Startort neuer Figuren und die Ausrüstung zur Wahl.
    start_location_id: str | None = None
    start_kits: dict[str, StartKit] = {}
    # Anzeigenamen für IDs ohne Wiki-Seite (Testgegenstände, Aufträge); die IDs bleiben für alte Spielstände.
    titles: dict[str, str] = {}
    # Wiki-Seite zu einer ID, die keine gültige Seiten-ID ist (Entscheidung 95), z. B. wegen Unterstrich.
    pages: dict[str, str] = {}

    def page_id(self, item_id: str) -> str:
        """Seiten-ID, unter der das Wiki eine ID des Inhalts beschreibt."""
        return self.pages.get(item_id, item_id)

    @model_validator(mode="after")
    def _check_references(self) -> "Content":
        for key, location in self.locations.items():
            if key != location.location_id:
                raise ValueError(f"Schlüssel {key!r} passt nicht zu {location.location_id!r}")
            seen = {key}
            parent = location.parent_id
            while parent is not None:
                if parent not in self.locations:
                    raise ValueError(f"Unbekannter Ort {parent!r} über {key!r}")
                if parent in seen:
                    raise ValueError(f"Kreis bei den Unterorten von {key!r}")
                seen.add(parent)
                parent = self.locations[parent].parent_id

        pairs: set[frozenset[str]] = set()
        for route in self.routes:
            if route.a == route.b:
                raise ValueError(f"Verbindung von {route.a!r} zu sich selbst")
            for end in (route.a, route.b):
                if end not in self.locations:
                    raise ValueError(f"Verbindung zu unbekanntem Ort {end!r}")
            pair = frozenset((route.a, route.b))
            if pair in pairs:
                raise ValueError(f"Doppelte Verbindung {route.a!r} – {route.b!r}")
            pairs.add(pair)

        for location in self.locations.values():
            if location.parent_id and frozenset((location.location_id, location.parent_id)) not in pairs:
                raise ValueError(f"Unterort {location.location_id!r} ohne Verbindung zu seinem Ort")

        for key, quest in self.quests.items():
            if key != quest.quest_id:
                raise ValueError(f"Schlüssel {key!r} passt nicht zu {quest.quest_id!r}")
            if quest.turn_in_location_id not in self.locations:
                raise ValueError(f"Auftrag {key!r} an unbekanntem Ort {quest.turn_in_location_id!r}")

        start = self.start_player
        if start.location_id not in self.locations:
            raise ValueError(f"Testfigur an unbekanntem Ort {start.location_id!r}")
        unknown = set(start.active_quests) - set(self.quests)
        if unknown:
            raise ValueError(f"Testfigur mit unbekannten Aufträgen {sorted(unknown)}")
        if any(quantity <= 0 for quantity in start.items.values()):
            raise ValueError("Testfigur mit Menge ≤ 0")

        if self.start_location_id is not None and self.start_location_id not in self.locations:
            raise ValueError(f"Startort {self.start_location_id!r} unbekannt")
        for key, kit in self.start_kits.items():
            if key != kit.kit_id:
                raise ValueError(f"Schlüssel {key!r} passt nicht zu {kit.kit_id!r}")
        return self

    def route_points(self, route: Route) -> list[Point]:
        """Der Weg als Linienzug: Punkt von `a`, Zwischenpunkte, Punkt von `b`."""
        return [self.locations[route.a].point, *route.waypoints, self.locations[route.b].point]

    def route_length(self, route: Route) -> int:
        """Weglänge in Metern."""
        return rules.path_length(self.route_points(route))

    def route_time(self, route: Route) -> int:
        """Reisezeit in Spielminuten: fest gesetzt oder aus Länge und Wegart gerechnet."""
        if route.minutes is not None:
            return route.minutes
        return rules.travel_minutes(self.route_length(route), route.kind)

    def route_between(self, origin: str, destination: str) -> Route | None:
        """Die direkte Verbindung zweier Orte, oder None."""
        pair = frozenset((origin, destination))
        return next((r for r in self.routes if frozenset((r.a, r.b)) == pair), None)

    def route_minutes(self, origin: str, destination: str) -> int | None:
        """Reisezeit zwischen zwei Orten, oder None, wenn sie nicht verbunden sind."""
        route = self.route_between(origin, destination)
        return None if route is None else self.route_time(route)

    def exits(self, origin: str) -> list[tuple[str, int]]:
        """Alle von `origin` aus erreichbaren Orte mit Reisezeit, in der Reihenfolge des Inhalts."""
        result = []
        for route in self.routes:
            if origin == route.a:
                result.append((route.b, self.route_time(route)))
            elif origin == route.b:
                result.append((route.a, self.route_time(route)))
        return result


CONTENT = Content.model_validate(SETTING.content)
