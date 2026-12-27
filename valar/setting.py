"""Setting data: rule tables and content as YAML files under valar/settings/<name>/ (decision 249).

The setting is chosen once per process with the environment variable VALAR_SETTING (default "academy", decision 254;
"valar1" is the old crystal-rush game the engine tests run on).
Engine maths (dice, DC tiers, progression, time) stays in rules.py. This module only loads and validates the data
and imports nothing from valar, so models.py and rules.py can build on it.
"""

import os
import re
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

LANGUAGE = "English"  # what the game is told in (decision 359)
SETTINGS_DIR = Path(__file__).parent / "settings"
DEFAULT_SETTING = "academy"

DifficultyKey = str  # "DIFF-01" … "DIFF-07"; checked below
DIFFICULTY_KEYS = tuple(f"DIFF-0{n}" for n in range(1, 8))
ROUTE_KINDS = ("road", "path", "rough", "water")
WATER = 5000  # metres an hour, day and night, where a setting says nothing (decision 376)
ATTEMPT_DURATIONS = ("moment", "hour", "half_day")
FREQUENCIES = ("common", "uncommon", "rare", "very_rare")


class _Data(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AttributeDef(_Data):
    id: str = Field(pattern=r"^[A-Z]{2,4}$")
    name: str = Field(min_length=1)


class SkillDef(_Data):
    name: str = Field(min_length=1)
    attributes: tuple[str, ...] = Field(min_length=1)  # lead attributes; the higher modifier counts
    group: str = Field(min_length=1)  # category; the web UI groups character creation by it


class Denomination(_Data):
    name: str = Field(min_length=1)
    value: int = Field(gt=0)  # in the smallest unit


class WeatherDef(_Data):
    up_to: int = Field(ge=1, le=20)  # highest d20 roll for this weather
    name: str = Field(min_length=1)
    perception: int = 0  # modifier on the perception skill
    checks: int = 0  # modifier on all checks
    travel: float = Field(default=1.0, gt=0)  # factor on travel time


class GatherDef(_Data):
    difficulty: DifficultyKey
    max_quantity: int = Field(gt=0)


class PageTemplateDef(_Data):
    type: str = Field(min_length=1)
    frequency: str | None = None
    value_pennies: int | None = Field(default=None, ge=0)
    gather_skill: str | None = None


class Names(_Data):
    hunger: tuple[str, ...] = Field(min_length=5, max_length=5)
    exhaustion: tuple[str, ...] = Field(min_length=5, max_length=5)
    attitude: dict[int, str]
    wealth: dict[int, str]


class CharacterDef(_Data):
    start_attribute: int = Field(ge=1)
    start_attribute_points: int = Field(ge=0)
    max_start_attribute: int = Field(ge=1)
    main_skills: int = Field(ge=0)
    main_skill_value: int = Field(ge=0, le=100)
    side_skills: int = Field(ge=0)
    side_skill_value: int = Field(ge=0, le=100)


class FormulaDef(_Data):
    """A formula (decision 255): a learned shape for one of the five effects. Casting it is a roll on the effect's skill
    plus the formula's mastery, and costs charge."""

    name: str = Field(min_length=1)
    effect: str  # the effect skill it shapes
    cost: int = Field(ge=1, le=10)  # charge drawn per cast
    description: str = Field(min_length=1)
    books: tuple[str, ...] = ()  # location ids where a book teaches it


class BurnDef(_Data):
    """A row of the storm-burn table: the burn roll (the code's d20 + modifier − overdraw) up to this total."""

    up_to: int
    name: str = Field(min_length=1)
    text: str = Field(min_length=1)  # what happens, for the story
    malus: int = Field(default=0, ge=0, le=6)  # on all checks until the next night's sleep
    mark: bool = False  # a lasting frost-mark
    lose: dict[str, int] = {}  # attribute → points lost for good
    collapse: bool = False  # the drawer collapses and wakes later in collapse_location


class MagicDef(_Data):
    effect_skills: tuple[str, ...] = Field(min_length=1)  # skills that draw charge
    charge_attribute: str  # its modifier adds to charge_base
    charge_base: int = Field(ge=1)
    regen_minutes: int = Field(gt=0)  # one charge back per this many minutes
    raw_cost: int = Field(ge=1)  # drawing without a formula the character knows (one step harder)
    learned_mastery: int = Field(ge=0, le=100)  # mastery of a newly learned formula
    overdraw_penalty: int = Field(ge=0)  # per point overdrawn, off the burn roll
    burn: tuple[BurnDef, ...] = Field(min_length=1)  # ascending up_to; above the last row the drawer holds it
    collapse_location: str | None = None
    collapse_minutes: int = Field(default=360, ge=0)


class RulesData(_Data):
    language: str = "English"  # read by nobody since decision 359; an author's own rules.yaml may still have it
    meals_provided: bool = False  # the academy feeds everyone: no rations, no hunger (decision 254)
    multi_hop_moves: bool = False  # a move may cross several routes, the shortest way (the campus; decision 254)
    turn_minutes: int = Field(default=0, ge=0, le=60)  # a turn in which nothing else takes time takes this (254)
    attributes: tuple[AttributeDef, ...] = Field(min_length=1)
    max_attribute: int = Field(ge=1, le=20)  # the database allows 1 to 20
    skills: dict[str, SkillDef] = Field(min_length=1)
    locked_skills: dict[str, str] = {}  # gifts that cannot be chosen yet: id → name
    perception_skill: str  # weather modifiers on perception apply to this skill
    contest_pairs: dict[str, str]  # player skill → the NPC's opposing skill
    currency: tuple[Denomination, ...] = Field(min_length=1)  # largest first, the last one has value 1
    travel_meters_per_hour: dict[str, int]
    attempt_minutes: dict[str, int]
    weather: tuple[WeatherDef, ...] = Field(min_length=1)
    gather: dict[str, GatherDef]
    stake_cap: dict[DifficultyKey, int]
    ware_template: str
    page_templates: dict[str, PageTemplateDef]
    ration: str
    names: Names
    character: CharacterDef
    formulas: dict[str, FormulaDef] = {}  # decision 255
    magic: MagicDef | None = None

    @model_validator(mode="after")
    def _check(self) -> "RulesData":
        ids = [a.id for a in self.attributes]
        if len(set(ids)) != len(ids):
            raise ValueError(f"duplicate attribute ids: {ids}")
        for skill_id, skill in self.skills.items():
            unknown = set(skill.attributes) - set(ids)
            if unknown:
                raise ValueError(f"skill {skill_id} names unknown attributes {sorted(unknown)}")
        for name, skill_id in [("perception_skill", self.perception_skill), *self.contest_pairs.items()]:
            if skill_id not in self.skills:
                raise ValueError(f"{name} names unknown skill {skill_id!r}")
        if self.formulas and self.magic is None:
            raise ValueError("formulas need a magic section")
        if self.magic is not None:
            for skill_id in self.magic.effect_skills:
                if skill_id not in self.skills:
                    raise ValueError(f"magic names unknown effect skill {skill_id!r}")
            if self.magic.charge_attribute not in ids:
                raise ValueError(f"magic names unknown attribute {self.magic.charge_attribute!r}")
            tops = [row.up_to for row in self.magic.burn]
            if tops != sorted(set(tops)):
                raise ValueError("storm-burn rows must rise by up_to")
            for row in self.magic.burn:
                if set(row.lose) - set(ids):
                    raise ValueError(f"storm-burn row {row.name!r} names unknown attributes")
        for formula_id, formula in self.formulas.items():
            if self.magic is not None and formula.effect not in self.magic.effect_skills:
                raise ValueError(f"formula {formula_id} shapes {formula.effect!r}, which is no effect skill")
        for skill_id in self.contest_pairs:
            if skill_id not in self.skills:
                raise ValueError(f"contest pair for unknown skill {skill_id!r}")
        values = [d.value for d in self.currency]
        if values != sorted(values, reverse=True) or values[-1] != 1 or len(set(values)) != len(values):
            raise ValueError("currency: largest first, distinct values, the last one 1")
        self.travel_meters_per_hour.setdefault("water", WATER)
        if set(self.travel_meters_per_hour) != set(ROUTE_KINDS):
            raise ValueError(f"travel_meters_per_hour needs exactly {ROUTE_KINDS}")
        if set(self.attempt_minutes) != set(ATTEMPT_DURATIONS):
            raise ValueError(f"attempt_minutes needs exactly {ATTEMPT_DURATIONS}")
        limits = [w.up_to for w in self.weather]
        if limits != sorted(set(limits)) or limits[-1] != 20:
            raise ValueError("weather: up_to rising, the last one 20")
        if set(self.gather) - set(FREQUENCIES):
            raise ValueError(f"gather keys must be among {FREQUENCIES}")
        if set(self.stake_cap) != set(DIFFICULTY_KEYS):
            raise ValueError(f"stake_cap needs exactly {DIFFICULTY_KEYS}")
        for key, entry in self.gather.items():
            if entry.difficulty not in DIFFICULTY_KEYS:
                raise ValueError(f"gather {key}: unknown difficulty {entry.difficulty!r}")
        for key, template in self.page_templates.items():
            if template.frequency is not None and template.frequency not in FREQUENCIES:
                raise ValueError(f"page template {key}: unknown frequency {template.frequency!r}")
            if template.gather_skill is not None and template.gather_skill not in self.skills:
                raise ValueError(f"page template {key}: unknown skill {template.gather_skill!r}")
        if self.character.max_start_attribute > self.max_attribute:
            raise ValueError("character.max_start_attribute is above max_attribute")
        return self


class Setting(_Data):
    name: str
    rules: RulesData
    content: dict[str, Any]  # validated by valar.content.Content
    world: str = ""  # world.md: the world in a few lines, for the game master's prompt (decision 252)
    wiki_dir: Path | None = None  # the setting's own wiki (folder "wiki"); without one the world wiki "welt"


def _read(path: Path) -> Any:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


DATA_ENV = "VALAR_DATEN"  # decision 301: the data folder, whose werkstatt/data holds the author's own data files
OWN_DATA = ("rules.yaml", "content.yaml")
OWN_LOADED: dict[str, str] = {}  # the author's data files in use since the start: name -> their text
OWN_PROBLEMS: dict[str, str] = {}  # the author's data files that could not be used at the start: name -> why

# Decision 359: the game is English again. What it was called while it was played in German stays known for older saves.
OLDER_FILE = "older_names.yaml"
WORDS_FILE = "words.yaml"
WAKES_FILE = "wakes.yaml"
KNOWING_FILE = "knowing.yaml"
ORDINARY_FILE = "ordinary.yaml"
DRIFT_FILE = "drift.yaml"
OLDER_NAMES: dict[str, tuple[str, str]] = {}  # id of a place or person -> (its name now, its German name)


@cache
def words(kind: str, name: str | None = None) -> dict[str, tuple[str, ...]]:
    """Everyday words for what is written under another name: kind "places", location id -> words."""
    path = SETTINGS_DIR / (name or SETTING.name) / WORDS_FILE
    data = (_read(path) or {}).get(kind) or {} if path.is_file() else {}
    return {str(key): tuple(str(word) for word in found) for key, found in data.items()}


@cache
def wakes() -> dict[str, tuple[str, ...]]:
    """Words by which an entry of the world can be meant without its name (decision 385): page id -> words."""
    path = SETTINGS_DIR / SETTING.name / WAKES_FILE
    data = _read(path) or {} if path.is_file() else {}
    return {str(key): tuple(str(word) for word in found or ()) for key, found in data.items()}


@cache
def ordinary() -> tuple[str, ...]:
    """Words of ordinary doings, which alone wake no entry of the world (decision 385)."""
    path = SETTINGS_DIR / SETTING.name / ORDINARY_FILE
    return tuple((_read(path) or {}).get("ordinary") or ()) if path.is_file() else ()


@cache
def knowing() -> dict:
    """Who knows what by common knowledge, by living at the college and by learning (decision 371)."""
    path = SETTINGS_DIR / SETTING.name / KNOWING_FILE
    return _read(path) or {} if path.is_file() else {}


@cache
def drift() -> dict:
    """How the realms stand at the start, who comes after whom, and how people speak of it (decision 386)."""
    path = SETTINGS_DIR / SETTING.name / DRIFT_FILE
    return _read(path) or {} if path.is_file() else {}


@cache
def said_bare() -> frozenset[str]:
    """Location ids whose name is said without "the"."""
    path = SETTINGS_DIR / SETTING.name / WORDS_FILE
    return frozenset((_read(path) or {}).get("bare") or ()) if path.is_file() else frozenset()


@cache
def _names_read() -> tuple[re.Pattern[str], dict[str, str]] | None:
    path = SETTINGS_DIR / SETTING.name / OLDER_FILE
    if not path.is_file():
        return None
    pairs = {older: now for now, older in OLDER_NAMES.values() if older not in now} | {
        str(older): str(now) for older, now in (_read(path).get("phrases") or {}).items()}
    either = "|".join(re.escape(name).replace(r"\ ", r"\s+") for name in sorted(pairs, key=len, reverse=True))
    return re.compile(rf"(?<![\w-])({either})(?![\w-])"), pairs


def other_name(key: str, name: str) -> str | None:
    """The other written name of a place or person, if `name` is one of the two (decision 339)."""
    now, older = OLDER_NAMES.get(key, ("", ""))
    return None if now == older else older if name == now else now if name == older else None


def older_names(text: str) -> list[str]:
    """The German names of the places and people a text names: an older save's moments have only those (decision 339)."""
    plain = text.casefold()
    return [older.casefold() for now, older in OLDER_NAMES.values()
            if re.search(rf"(?<!\w){re.escape(re.sub('^the ', '', now.casefold()))}(?!\w)", plain)]


def current_names(text: str) -> str:
    """`text` with the names of now for the German ones of an older save, for what a model reads and answers."""
    found = _names_read()
    return text if found is None else found[0].sub(lambda m: found[1][" ".join(m[1].split())], text)


def own_data_dir() -> Path | None:
    """Where the engine room keeps the author's own data files (decision 301), if the data folder is known."""
    folder = os.environ.get(DATA_ENV)
    return Path(folder) / "werkstatt" / "data" if folder else None


def _own(name: str) -> Path | None:
    folder = own_data_dir()
    return folder / name if folder is not None and (folder / name).is_file() else None


@cache
def load(name: str | None = None) -> Setting:
    """Loads a setting by folder name; without a name the one from VALAR_SETTING, else the default. The author's own
    rules.yaml and content.yaml from the engine room stand in for the built-in ones; one that cannot be read is set
    aside for this start and named in the engine room (decision 301)."""
    name = name or os.environ.get("VALAR_SETTING") or DEFAULT_SETTING
    folder = SETTINGS_DIR / name
    if not folder.is_dir():
        raise RuntimeError(f"Unknown setting {name!r}: there is no folder {folder}")
    try:
        world = folder / "world.md"
        data = {}
        for file_name in OWN_DATA:
            own = _own(file_name) if name == DEFAULT_SETTING else None
            data[file_name] = _read(folder / file_name)
            if own is not None:
                try:
                    text = own.read_text(encoding="utf-8")
                    mine = yaml.safe_load(text)
                    if file_name == "rules.yaml":
                        RulesData.model_validate(mine)
                    data[file_name] = mine
                    OWN_LOADED[file_name] = text
                except (OSError, yaml.YAMLError, ValidationError) as error:
                    OWN_PROBLEMS[file_name] = str(error)[:2000]
        if name == DEFAULT_SETTING and (folder / OLDER_FILE).is_file():
            older = _read(folder / OLDER_FILE)["ids"]
            now = {str(key): place["name"] for key, place in (data["content.yaml"].get("locations") or {}).items()
                   if isinstance(place, dict) and place.get("name")}
            now |= {member["npc_id"]: member["name"] for member in data["content.yaml"].get("cast") or []
                    if isinstance(member, dict) and member.get("npc_id") and member.get("name")}
            OLDER_NAMES.update({key: (now[key], str(german)) for key, german in older.items() if key in now})
        return Setting(
            name=name, rules=data["rules.yaml"], content=data["content.yaml"],
            world=world.read_text(encoding="utf-8").strip() if world.exists() else "",
            wiki_dir=folder / "wiki" if (folder / "wiki").is_dir() else None,
        )
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise RuntimeError(f"Setting {name!r} cannot be loaded: {error}") from error


def builtin_data(file_name: str, name: str | None = None) -> str:
    """The setting's own data file as shipped (decision 301)."""
    return (SETTINGS_DIR / (name or SETTING.name) / file_name).read_text(encoding="utf-8")


SETTING = load()


def in_language(prompt: str) -> str:
    """A helper call's prompt with the game's language in it: a save begun in German has German days, and the model
    would go on in the language it reads (decisions 327 and 359)."""
    return f"{prompt}\nWrite every text in {LANGUAGE}; names stay as they are."
