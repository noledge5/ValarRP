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

SETTINGS_DIR = Path(__file__).parent / "settings"
DEFAULT_SETTING = "academy"

DifficultyKey = str  # "DIFF-01" … "DIFF-07"; checked below
DIFFICULTY_KEYS = tuple(f"DIFF-0{n}" for n in range(1, 8))
ROUTE_KINDS = ("road", "path", "rough")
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
    language: str = "English"  # the language the game master narrates in (decision 252)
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

# Decision 308: the setting's data in German. german.yaml beside the data files maps the English text of the fields
# below to German; a field whose text the author changed in the engine room is not in the table and stays as written.
GERMAN_FILE = "german.yaml"
GERMAN_FIELDS = {
    "rules.yaml": (
        ("attributes", "*", "name"), ("skills", "*", "name"), ("skills", "*", "group"), ("weather", "*", "name"),
        ("magic", "burn", "*", "name"), ("magic", "burn", "*", "text"), ("formulas", "*", "name"),
        ("formulas", "*", "description"), ("names", "hunger", "*"), ("names", "exhaustion", "*"),
        ("names", "attitude", "*"), ("names", "wealth", "*")),
    "content.yaml": (
        ("weekdays", "*"), ("maps", "*", "title"), ("start_kits", "*", "name"), ("start_kits", "*", "description"), ("families", "*", "name"),
        ("families", "*", "description"), ("titles", "*"), ("prices", "*", "what"), ("year", "terms", "*", "name"), ("year", "end_feast"),
        ("detention", "what"), ("hearing", "what"), ("circles", "*", "effect"), ("circles", "*", "colours"), ("circles", "*", "reputation"),
        ("timetable", "*", "what"), ("locations", "*", "name"), ("locations", "*", "description"), ("locations", "*", "lock", "text"), ("cast", "*", "name"), ("cast", "*", "title"),
        ("cast", "*", "description")),
}
PLACE_NAMES: dict[str, tuple[str, str]] = {}  # location id -> (English, German) name as written (decision 339)
CAST_NAMES: dict[str, tuple[str, str]] = {}  # npc id -> the same for the people, whose titles are German (decision 340)
TRANSLATED: dict[str, str] = {}  # English -> German, for what the game shows in German since the start


def shown(english: str) -> str:
    """A name from the data as the game shows it: German when the data is German (decision 308)."""
    return TRANSLATED.get(english, english)


def in_german(data: Any, path: tuple[str, ...], table: dict[str, str]) -> Any:
    """`data` with the text at `path` ("*": every entry) put into German where the table has it."""
    if not path:
        return table.get(data, data) if isinstance(data, str) else data
    key, rest = path[0], path[1:]
    if key == "*":
        if isinstance(data, dict):
            return {k: in_german(v, rest, table) for k, v in data.items()}
        return [in_german(v, rest, table) for v in data] if isinstance(data, list) else data
    if isinstance(data, dict) and key in data:
        return {**data, key: in_german(data[key], rest, table)}
    return data


def german_table(folder: Path) -> dict[str, str]:
    path = folder / GERMAN_FILE
    return {str(k): str(v) for k, v in (_read(path) or {}).items()} if path.is_file() else {}


WORDS_FILE = "german_words.yaml"


@cache
def german_words(kind: str, name: str | None = None) -> dict[str, tuple[str, ...]]:
    """German words for what the storyteller reads in English (decision 310): kind "threads", "wiki" or "places", key -> words.
    Empty in an English game."""
    if SETTING.rules.language != "German":
        return {}
    path = SETTINGS_DIR / (name or SETTING.name) / WORDS_FILE
    data = (_read(path) or {}).get(kind) or {} if path.is_file() else {}
    found = {str(key): tuple(str(word) for word in words) for key, words in data.items()}
    if kind == "places":  # the English name counts on: older stories and notes have it (decision 339)
        found = {key: (*found.get(key, ()), *(PLACE_NAMES[key][:1] if key in PLACE_NAMES else ())) for key in {**found, **PLACE_NAMES}}
    return found


@cache
def _names_read() -> tuple[re.Pattern[str], dict[str, str]] | None:
    """English place names and the German ones the storyteller reads instead; None in an English game."""
    if SETTING.rules.language != "German":
        return None
    pairs = {english.removeprefix("The "): german for english, german in PLACE_NAMES.values()
             if english != german and not (english.startswith("The ") and " " not in english[4:])}  # "The Tower" is any tower
    pairs |= {english: german for english, german in CAST_NAMES.values() if english != german}
    pairs |= {english: words[0] for english, words in german_words("names").items()}
    if not pairs:
        return None
    either = "|".join(re.escape(name).replace(r"\ ", r"\s+") for name in sorted(pairs, key=len, reverse=True))
    return re.compile(rf"(?<![\w-])({either})(?![\w-])"), pairs


def written_names() -> dict[str, tuple[str, str]]:
    """Id -> (English, German) name of every written place and person."""
    return {**PLACE_NAMES, **CAST_NAMES}


def other_name(key: str, name: str) -> str | None:
    """The other language's written name of a place or person, if `name` is one of the two (decision 339)."""
    english, german = written_names().get(key, ("", ""))
    return None if english == german else german if name == english else english if name == german else None


def german_names(text: str) -> str:
    """`text` with the German names of places and titles of people (340), for what a model reads: the wiki, the threads and older stories have the
    English ones, and it would mix both (decision 339). The same text in an English game."""
    names = _names_read()
    return text if names is None else names[0].sub(lambda m: names[1][" ".join(m[1].split())], text)


def own_data_dir() -> Path | None:
    """Where the engine room keeps the author's own data files (decision 301), if the data folder is known."""
    folder = os.environ.get(DATA_ENV)
    return Path(folder) / "werkstatt" / "data" if folder else None


def _own(name: str) -> Path | None:
    folder = own_data_dir()
    return folder / name if folder is not None and (folder / name).is_file() else None


def with_maps(own: Any, shipped: dict) -> Any:
    """The author's own content.yaml from before there were painted maps gets the shipped ones, with the places it still
    has (decision 345)."""
    if not isinstance(own, dict) or "maps" in own or not shipped.get("maps"):
        return own
    places = own.get("locations") or {}
    maps = []
    for drawn in shipped["maps"]:
        spots = {key: at for key, at in drawn["spots"].items() if key in places}
        if spots and drawn.get("inside", next(iter(spots))) in places:
            maps.append({**drawn, "spots": spots, "names": {k: v for k, v in drawn.get("names", {}).items() if k in spots}})
    return {**own, "maps": maps}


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
                    data[file_name] = with_maps(mine, data[file_name]) if file_name == "content.yaml" else mine
                    OWN_LOADED[file_name] = text
                except (OSError, yaml.YAMLError, ValidationError) as error:
                    OWN_PROBLEMS[file_name] = str(error)[:2000]
        chosen = chosen_language() if name == DEFAULT_SETTING else None
        if chosen:  # decision 305: the language picked in the engine room wins over the data file's
            data["rules.yaml"] = {**data["rules.yaml"], "language": chosen}
        if name == DEFAULT_SETTING:
            table = german_table(folder)
            PLACE_NAMES.update({str(key): (place["name"], table[place["name"]]) for key, place in (
                data["content.yaml"].get("locations") or {}).items() if isinstance(place, dict) and place.get("name") in table})
            CAST_NAMES.update({member["npc_id"]: (member["name"], table[member["name"]]) for member in (
                data["content.yaml"].get("cast") or []) if isinstance(member, dict) and member.get("npc_id") and member.get("name") in table})
        if name == DEFAULT_SETTING and data["rules.yaml"].get("language") == "German":  # decision 308
            for file_name, paths in GERMAN_FIELDS.items():
                for path in paths:
                    data[file_name] = in_german(data[file_name], path, table)
            TRANSLATED.update(table)
        return Setting(
            name=name, rules=data["rules.yaml"], content=data["content.yaml"],
            world=world.read_text(encoding="utf-8").strip() if world.exists() else "",
            wiki_dir=folder / "wiki" if (folder / "wiki").is_dir() else None,
        )
    except (OSError, yaml.YAMLError, ValidationError) as error:
        raise RuntimeError(f"Setting {name!r} cannot be loaded: {error}") from error


LANGUAGES = ("English", "German")  # decision 305: what the game can be played in
LANGUAGE_KEY = "rule.language"


def chosen_language() -> str | None:
    """The language the author picked in the engine room (DATEN/werkstatt/rules.json), read once at the start."""
    folder = os.environ.get(DATA_ENV)
    if not folder:
        return None
    try:
        import json
        value = json.loads((Path(folder) / "werkstatt" / "rules.json").read_text(encoding="utf-8")).get(LANGUAGE_KEY)
    except (OSError, ValueError, AttributeError):
        return None
    return value if value in LANGUAGES else None


def builtin_data(file_name: str, name: str | None = None) -> str:
    """The setting's own data file as shipped (decision 301)."""
    return (SETTINGS_DIR / (name or SETTING.name) / file_name).read_text(encoding="utf-8")


SETTING = load()
BUILTIN_LANGUAGE = (_read(SETTINGS_DIR / SETTING.name / "rules.yaml") or {}).get("language", "English")
CHOSEN_LANGUAGE = BUILTIN_LANGUAGE  # the engine room's knob points here; the language itself applies at the start


def in_language(prompt: str) -> str:
    """A helper call's prompt with the game's language in it. "The language of the days" was not enough: 3 of 17 day
    summaries of a German game came in English, and the German words of the recall found nothing in them (decision 327)."""
    language = SETTING.rules.language
    return prompt if language == "English" else f"{prompt}\nWrite every text in {language}; names stay as they are."
