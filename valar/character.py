"""Charaktererschaffung (Schritt 1i, CHAR aus RULES.md, Entscheidungen 30, 31, 33 und 148 bis 152).

Prüft einen Charakterbogen gegen die Regeln. Liest keine Datenbank und schreibt nichts; angelegt wird die Figur
in `apply.create_character`. Jede Abweichung ist ein `CharacterError` mit Code und deutscher Meldung.
"""

import random
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from valar import rules
from valar.content import Content, StartKit
from valar.wiki import slug

MAX_NAME = 40
MAX_KEEPSAKE = 80
MAX_BACKGROUND = 600
MAX_GENDER = 30


def _printable(text: str) -> str:
    """Keine Steuerzeichen: Der Text landet später im Terminal und im Kontext des Modells."""
    if any(unicodedata.category(char) == "Cc" for char in text):
        raise ValueError("Control characters are not allowed")
    return text


def _text(min_length: int, max_length: int):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length),
        AfterValidator(_printable),
    ]


class CharacterSheet(BaseModel):
    """Was der Spieler bei der Erschaffung wählt. Nicht genannte Attribute stehen auf dem Startwert 8."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: _text(1, MAX_NAME)
    attributes: dict[str, int] = {}
    main_skills: tuple[str, ...]
    side_skills: tuple[str, ...]
    kit_id: str
    keepsake: _text(1, MAX_KEEPSAKE)  # persönlicher Gegenstand ohne großen Wert, weicher Zustand
    background: _text(0, MAX_BACKGROUND) = ""  # frei erzählt, weicher Zustand
    formula_id: str | None = None  # decision 277: one first-year formula the student already knows from home
    family_id: str | None = None  # decision 280: where the student comes from
    gender: _text(0, MAX_GENDER) = ""  # decision 292: set by the player, kept as a fact

    @property
    def player_id(self) -> str:
        return slug(self.name)


CharacterCode = Literal[
    "invalid_name",
    "invalid_text",
    "unknown_attribute",
    "attribute_range",
    "points_not_spent",
    "skill_count",
    "skill_twice",
    "unknown_skill",
    "skill_locked",
    "unknown_kit",
    "unknown_formula",
    "unknown_family",
    "no_start_location",
    "unknown_campaign",
    "player_exists",
]


class CharacterError(ValueError):
    """Der Bogen weicht von den Regeln ab. Es wird nichts angelegt."""

    def __init__(self, code: CharacterCode, message: str) -> None:
        super().__init__(message)
        self.code = code


def check_text(text: str, max_length: int, *, required: bool = True) -> str:
    """Name, Gegenstand oder Hintergrund wie im Bogen: getrimmt, Länge, keine Steuerzeichen."""
    text = text.strip()
    if (required and not text) or len(text) > max_length:
        limit = f"1 to {max_length}" if required else f"at most {max_length}"
        raise CharacterError("invalid_text", f"Please use {limit} characters.")
    try:
        return _printable(text)
    except ValueError as error:
        raise CharacterError("invalid_text", f"{error}.") from None


def check_name(name: str) -> str:
    """Gibt die player_id zurück, die aus dem Namen entsteht."""
    player_id = slug(name)
    if not player_id:
        raise CharacterError("invalid_name", "The name needs at least one letter or digit.")
    return player_id


def check_attributes(attributes: Mapping[str, int]) -> dict[str, int]:
    """Punktekauf: alle starten bei 8, genau 18 Punkte dazu, keines über 15. Gibt alle sechs Werte zurück."""
    unknown = sorted(set(attributes) - set(rules.ATTRIBUTES))
    if unknown:
        raise CharacterError("unknown_attribute", f"Unknown attributes: {', '.join(unknown)}.")
    values = {attribute: rules.START_ATTRIBUTE for attribute in rules.ATTRIBUTES} | dict(attributes)
    wrong = [a for a, v in values.items() if not rules.START_ATTRIBUTE <= v <= rules.MAX_START_ATTRIBUTE]
    if wrong:
        raise CharacterError(
            "attribute_range",
            f"Starting attributes go from {rules.START_ATTRIBUTE} to {rules.MAX_START_ATTRIBUTE}: {', '.join(wrong)}.",
        )
    spent = rules.attribute_points_spent(values)
    if spent != rules.START_ATTRIBUTE_POINTS:
        raise CharacterError(
            "points_not_spent",
            f"Spend exactly {rules.START_ATTRIBUTE_POINTS} points; spent: {spent}.",
        )
    return values


def check_skill_choice(chosen: Sequence[str], count: int, what: str) -> None:
    """Eine Auswahl (Haupt- oder Nebenskills): bekannte, nicht gesperrte Skills, genau `count`, keiner doppelt."""
    for skill_id in chosen:
        if skill_id in rules.LOCKED_SKILLS:
            raise CharacterError(
                "skill_locked", f"{rules.LOCKED_SKILLS[skill_id]} is still locked."
            )
        if skill_id not in rules.SKILLS:
            raise CharacterError("unknown_skill", f"There is no skill {skill_id!r}.")
    if len(chosen) != count:
        raise CharacterError("skill_count", f"Choose exactly {count} {what}; chosen: {len(chosen)}.")
    if len(set(chosen)) != len(chosen):
        raise CharacterError("skill_twice", "Each skill counts only once.")


def check_skills(main: Sequence[str], side: Sequence[str]) -> dict[str, int]:
    """2 Hauptskills auf 30, 4 Nebenskills auf 15, jeder nur einmal. Gibt die Startwerte zurück."""
    check_skill_choice(main, rules.MAIN_SKILLS, "main skills")
    check_skill_choice(side, rules.SIDE_SKILLS, "side skills")
    if set(main) & set(side):
        raise CharacterError("skill_twice", "Each skill counts only once.")
    return rules.start_skills(main, side)


def check_kit(kit_id: str, content: Content) -> StartKit:
    kit = content.start_kits.get(kit_id)
    if kit is None:
        raise CharacterError("unknown_kit", f"There is no such starting kit. To choose from: {', '.join(content.start_kits)}.")
    return kit


FIRST_NAMES = (
    "Grete", "Konrad", "Ulla", "Hedwig", "Bertram", "Agnes", "Wolfram", "Irmgard", "Lienhard", "Gisela", "Ruprecht",
    "Mechthild", "Hartmut", "Adelheid", "Utz", "Walburga",
)
FAMILY_NAMES = (
    "Müller", "vom Hag", "Steinbrech", "Fuhrmann", "Kessler", "Eisfeld", "Brandner", "Gerber", "Holzapfel",
    "Krähenbühl", "Schwarzkopf", "Weidner", "Rotbart", "Haselbach", "Sturmfels", "Lindner",
)
KEEPSAKES = (
    "A worn bone die", "A horn button", "A lock of hair in a linen cloth", "A rusty key",
    "A pewter pilgrim's badge", "A letter you never opened", "A carved wooden figure",
    "A cracked brass ring", "A piece of pale amber", "A leather dice cup",
)


def random_sheet(content: Content, rng: random.Random) -> CharacterSheet:
    """Eine zufällige, regelgerechte Figur als Vorschlag für den Bogen. Die Punkte gehen bevorzugt auf die
    Leit-Attribute der Hauptskills, damit die Figur zusammenpasst; der Hintergrund bleibt dem Spieler."""
    skills = [s for s in rules.SKILLS if s not in rules.LOCKED_SKILLS]
    main = rng.sample(skills, rules.MAIN_SKILLS)
    side = rng.sample([s for s in skills if s not in main], rules.SIDE_SKILLS)
    weights = {a: 1 for a in rules.ATTRIBUTES}
    for skill in main:
        for attribute in rules.SKILLS[skill].attributes:
            weights[attribute] += 3
    values = dict.fromkeys(rules.ATTRIBUTES, rules.START_ATTRIBUTE)
    for _ in range(rules.START_ATTRIBUTE_POINTS):
        room = [a for a in rules.ATTRIBUTES if values[a] < rules.MAX_START_ATTRIBUTE]
        values[rng.choices(room, [weights[a] for a in room])[0]] += 1
    return CharacterSheet(
        name=f"{rng.choice(FIRST_NAMES)} {rng.choice(FAMILY_NAMES)}",
        attributes=values,
        main_skills=tuple(main),
        side_skills=tuple(side),
        kit_id=rng.choice(list(content.start_kits)),
        keepsake=rng.choice(KEEPSAKES),
    )


def starting_formulas(content: Content) -> list[str]:
    """The formulas a new student may already know (decision 277): those the lessons teach, none from books or the
    sealed stacks. Empty in a setting without magic."""
    if rules.MAGIC is None:
        return []
    taught = {formula_id for entry in content.timetable for formula_id in entry.teaches if formula_id in rules.FORMULAS}
    return sorted(taught, key=lambda f: (rules.FORMULAS[f].effect, rules.FORMULAS[f].name))


def check_formula(formula_id: str | None, content: Content) -> None:
    if formula_id is not None and formula_id not in starting_formulas(content):
        raise CharacterError("unknown_formula", "A new student can only know one formula the lessons teach.")


def check_family(family_id: str | None, content: Content) -> None:
    if family_id is not None and family_id not in content.families:
        raise CharacterError("unknown_family", "There is no such family to come from.")


def check_sheet(sheet: CharacterSheet, content: Content) -> None:
    """Prüft den ganzen Bogen gegen Regeln und Inhalt."""
    if content.start_location_id is None:
        raise CharacterError("no_start_location", "The content names no start location for new characters.")
    check_name(sheet.name)
    check_attributes(sheet.attributes)
    check_skills(sheet.main_skills, sheet.side_skills)
    check_kit(sheet.kit_id, content)
    check_formula(sheet.formula_id, content)
    check_family(sheet.family_id, content)
