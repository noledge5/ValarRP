"""The college and the land around it in metres (decision 384), from the setting's plan.yaml: the lake, the rock, the woods,
and the rooms of the castle storey by storey."""

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field

from valar.setting import SETTING

Spot = tuple[float, float]


class _Part(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Rock(_Part):
    top: float
    edge: list[Spot] = Field(min_length=3)


class Home(_Part):
    centre: Spot
    reach: tuple[float, float]
    water: str
    level: float
    lake: list[Spot] = Field(min_length=3)
    rock: Rock
    still: list[tuple[float, float, float]] = []  # x, y, metres round it within which the shore and the woods stay as written
    hills: list[tuple[float, float, float, float]] = []
    lands: list[tuple[str, list[Spot]]] = []


class Room(_Part):
    id: str | None = None  # the place of content.yaml this is; None: a room nobody has named yet
    at: list[int] = Field(min_length=1)  # storeys, the first is where one enters it
    box: tuple[float, float, float, float] | None = None  # west, south, east, north
    round: tuple[float, float, float] | None = None  # middle and radius
    open: bool = False
    hall: bool = False
    doors: list[Spot] = []
    lines: list[list[Spot]] = []

    def holds(self, x: float, y: float) -> bool:
        if self.round is not None:
            cx, cy, radius = self.round
            return (x - cx) ** 2 + (y - cy) ** 2 <= radius * radius
        assert self.box is not None
        west, south, east, north = self.box
        return west <= x <= east and south <= y <= north


class Plan(_Part):
    home: Home
    name: str  # what the whole building is called on the map
    storeys: list[tuple[int, str, float]]  # number, name, metres above the court
    rooms: list[Room]

    def room(self, location_id: str) -> Room | None:
        return next((room for room in self.rooms if room.id == location_id), None)

    def storey(self, location_id: str) -> tuple[int, str, float] | None:
        room = self.room(location_id)
        return None if room is None else next(storey for storey in self.storeys if storey[0] == room.at[0])


@lru_cache(maxsize=1)
def of_setting() -> Plan | None:
    path = Path(__file__).parent / "settings" / SETTING.name / "plan.yaml"
    return Plan.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))) if path.is_file() else None
