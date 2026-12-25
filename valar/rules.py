"""Rules engine: tables and pure calculations from docs/RULES.md. No database access.

The IDs (MECH, DIFF, SKILL, PROG) are stable; the code refers to them. Setting-specific tables (attributes, skills,
contest pairs, currency, weather, names, character creation) come from the setting's rules.yaml (decision 249).
"""

import math
import random
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from valar.models import AttemptDuration, DifficultyId, Frequency, Outcome, RouteKind
from valar.setting import SETTING

_DATA = SETTING.rules

# --- Attribute (ATTR-01 bis ATTR-06) ---

ATTRIBUTES = tuple(a.id for a in _DATA.attributes)
ATTRIBUTE_NAMES = {a.id: a.name for a in _DATA.attributes}
MAX_ATTRIBUTE = _DATA.max_attribute  # auch mit Punkten aus dem Vorrat nie höher (PROG, Entscheidung 49)


def attribute_modifier(value: int) -> int:
    """MECH-08: abrunden((Wert - 10) / 2). 9 -> -1, 10 und 11 -> 0, 12 -> +1."""
    return (value - 10) // 2


# --- Skills (SKILL) ---


@dataclass(frozen=True)
class Skill:
    name: str
    attributes: tuple[str, ...]  # Leit-Attribute; MECH-09: der höhere Modifikator zählt
    group: str  # Kategorie aus RULES.md; die Weboberfläche gliedert die Erschaffung danach


SKILLS: dict[str, Skill] = {key: Skill(s.name, s.attributes, s.group) for key, s in _DATA.skills.items()}
PERCEPTION_SKILL = _DATA.perception_skill  # das Wetter wirkt auf diesen Skill (Entscheidung 101)

MAX_SKILL = 100


def skill_bonus(skill_value: int) -> int:
    """MECH-02: abrunden(SKILL / 10). Skill 18 -> +1, Skill 20 -> +2."""
    return skill_value // 10


def check_bonus(skill_id: str, skill_value: int, attributes: Mapping[str, int]) -> int:
    """Bonus auf den W20 (MECH-01): bester Leit-Attribut-Modifikator plus Skill-Bonus."""
    lead = max(attribute_modifier(attributes[a]) for a in SKILLS[skill_id].attributes)
    return lead + skill_bonus(skill_value)


# --- Schwierigkeit (DIFF) ---


@dataclass(frozen=True)
class Difficulty:
    dc: int  # Schwierigkeitsgrad (SG)
    ticks: int  # Ticks bei Erfolg


DIFFICULTIES: dict[DifficultyId, Difficulty] = {
    "DIFF-01": Difficulty(8, 1),
    "DIFF-02": Difficulty(10, 1),
    "DIFF-03": Difficulty(12, 2),
    "DIFF-04": Difficulty(14, 3),
    "DIFF-05": Difficulty(16, 4),
    "DIFF-06": Difficulty(20, 6),
    "DIFF-07": Difficulty(24, 8),  # Vorschlag, noch offen
}

ROUTINE_NEEDED = 5  # Gegen Grinden: war höchstens eine 5 nötig, gibt es keine Ticks


def ticks_on_success(difficulty: DifficultyId, bonus: int, *, ticked_this_scene: bool = False) -> int:
    """Mögliche Ticks, beim Öffnen gerechnet. Keine bei Routine und keine, wenn derselbe Skill
    in dieser Szene schon Ticks gebracht hat (Entscheidungen 50 und 58)."""
    d = DIFFICULTIES[difficulty]
    if ticked_this_scene or d.dc - bonus <= ROUTINE_NEEDED:
        return 0
    return d.ticks


# --- Vergleichsprobe (MECH-05, Entscheidungen 63 und 100) ---

# Spieler-Skill → Gegen-Skill des NPCs. Ein Skill ohne Paar kann keine Vergleichsprobe sein.
CONTEST_PAIRS: dict[str, str] = dict(_DATA.contest_pairs)


def contest_difficulty(npc_total: int) -> DifficultyId | None:
    """Die höchste DIFF-Stufe, deren SG das Gesamt des NPCs nicht übersteigt; None unter SG 8."""
    reached = [d for d, values in DIFFICULTIES.items() if values.dc <= npc_total]
    return max(reached, key=lambda d: DIFFICULTIES[d].dc) if reached else None


def contest_ticks(npc_total: int, bonus: int, *, ticked_this_scene: bool = False) -> int:
    """Mögliche Ticks einer Vergleichsprobe: nach der Stufe des NPC-Gesamts; Routine (SG − Bonus ≤ 5)
    und Szenenregel gelten mit dem NPC-Gesamt als SG."""
    difficulty = contest_difficulty(npc_total)
    if difficulty is None or ticked_this_scene or npc_total - bonus <= ROUTINE_NEEDED:
        return 0
    return DIFFICULTIES[difficulty].ticks


# --- Ausgang einer Probe (MECH-03, -04, -07) ---


def outcome(die: int, total: int, dc: int) -> Outcome:
    """Natürliche 20 und 1 gehen vor. Knapp daneben: Gesamt = SG - 1 oder SG - 2."""
    if die == 20:
        return "critical_success"
    if die == 1:
        return "fumble"
    if total >= dc:
        return "success"
    if total >= dc - 2:
        return "near_miss"
    return "failure"


# --- Fortschritt (PROG) ---

# (höchster Skillwert des Bands, Ticks für +1 Skillpunkt); PROG-01 bis PROG-05
PROGRESS_BANDS = ((20, 3), (40, 5), (60, 8), (80, 12), (100, 20))
SKILL_UPS_PER_LEVEL = 10


def ticks_per_point(target_value: int) -> int:
    """Ticks, um den Skillwert `target_value` zu erreichen. Das Band des Zielwerts gilt."""
    if not 1 <= target_value <= MAX_SKILL:
        raise ValueError(f"Skillwert außerhalb 1..{MAX_SKILL}: {target_value}")
    return next(cost for upper, cost in PROGRESS_BANDS if target_value <= upper)


def add_ticks(value: int, ticks: int, gained: int) -> tuple[int, int, int]:
    """Rechnet Ticks in Skillpunkte um. Gibt (neuer Wert, neue Ticks, gewonnene Punkte) zurück.

    Überschüssige Ticks bleiben für den nächsten Punkt, mehrere Aufstiege auf einmal sind möglich.
    Bei Skill 100 verfallen Ticks.
    """
    points = 0
    ticks += gained
    while value < MAX_SKILL and ticks >= ticks_per_point(value + 1):
        ticks -= ticks_per_point(value + 1)
        value += 1
        points += 1
    if value >= MAX_SKILL:
        ticks = 0
    return value, ticks, points


def level(skill_ups: int) -> int:
    """Startlevel 1; je 10 Skill-Aufstiege (in beliebigen Skills) ein Level mehr."""
    return 1 + skill_ups // SKILL_UPS_PER_LEVEL


# --- Zeit und Szene (Entscheidungen 53, 57, 59) ---

MINUTES_PER_DAY = 24 * 60

# Dauer freier Versuche: Das Modell wählt die Kategorie, der Code die Minuten.
ATTEMPT_MINUTES: dict[AttemptDuration, int] = dict(_DATA.attempt_minutes)  # type: ignore[arg-type]


def clock(game_minutes: int, start_minute_of_day: int) -> tuple[int, int]:
    """(Tag ab 1, Minute des Tages). Der Tag wird aus der Spielzeit abgeleitet."""
    day, minute = divmod(start_minute_of_day + game_minutes, MINUTES_PER_DAY)
    return day + 1, minute


def last_midnight(game_minutes: int, start_minute_of_day: int) -> int:
    """Spielminute der letzten Mitternacht vor oder genau bei `game_minutes`.

    Vor der ersten Mitternacht ist das Ergebnis negativ (die Mitternacht vor Spielbeginn).
    """
    return game_minutes - (start_minute_of_day + game_minutes) % MINUTES_PER_DAY


def scene_start(arrived_at: int, game_minutes: int, start_minute_of_day: int) -> int:
    """Beginn der laufenden Szene einer Spielfigur, in Spielminuten. Er kennzeichnet die Szene.

    Eine Szene endet beim Ortswechsel (Ankunft) und um Mitternacht; es gilt das Spätere.
    """
    return max(arrived_at, last_midnight(game_minutes, start_minute_of_day))


# --- Raum: Koordinaten, Wege, Reisezeit (Entscheidungen 75 bis 78) ---

# Karte: x nach Osten, y nach Norden, in ganzen Metern.
Point = tuple[int, int]

# Reisetempo zu Fuß je Wegart, in Metern pro Stunde. Vorschlag, Testwerte.
TRAVEL_METERS_PER_HOUR: dict[RouteKind, int] = dict(_DATA.travel_meters_per_hour)  # type: ignore[arg-type]

# in the setting's language (measured: "SO" for south-east in the English academy, decision 261)
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW") if _DATA.language == "English" else (
    "N", "NO", "O", "SO", "S", "SW", "W", "NW")


def path_length(points: Sequence[Point]) -> int:
    """Länge eines Linienzugs in ganzen Metern (gerundet)."""
    return round(sum(math.dist(a, b) for a, b in zip(points, points[1:])))


def travel_minutes(length_m: int, kind: RouteKind) -> int:
    """Reisezeit für eine Weglänge, auf ganze Minuten aufgerundet, mindestens 1."""
    return max(1, -(-length_m * 60 // TRAVEL_METERS_PER_HOUR[kind]))


def compass(origin: Point, target: Point) -> str | None:
    """Himmelsrichtung von `origin` nach `target` in acht Richtungen, Luftlinie. None bei gleichem Punkt."""
    dx, dy = target[0] - origin[0], target[1] - origin[1]
    if dx == dy == 0:
        return None
    degrees = math.degrees(math.atan2(dx, dy)) % 360  # 0 = Norden, im Uhrzeigersinn
    return COMPASS[round(degrees / 45) % 8]


# --- Geld (Entscheidung 32) ---

# Stückelung der Währung, größte zuerst, gespeichert wird in der kleinsten (Valar 1: Gulden, Groschen, Pfennig).
CURRENCY: tuple[tuple[str, int], ...] = tuple((d.name, d.value) for d in _DATA.currency)


def parse_money(value: int | str) -> int:
    """Money as it is said (decision 297): "3 Groschen", "1 Gulden 5 Groschen", "3 groschen and 4 pfennig"; a bare
    number is the smallest coin. Raises ValueError when nothing in it is money."""
    if isinstance(value, bool):
        raise ValueError("not money")
    if isinstance(value, int):
        return value
    if value is None:  # decision 299: "amount": null is no money, never a crash (measured: the law bench)
        return 0
    if isinstance(value, float):
        return int(value)
    if not isinstance(value, str):
        raise ValueError(f"not money: {value!r}")
    text = value.strip().casefold()
    if re.fullmatch(r"\d+", text):
        return int(text)
    total, found = 0, False
    for count, word in re.findall(r"(\d+)\s*([a-zäöüß]+)", text):
        coin = next((v for name, v in CURRENCY if word.startswith(name.casefold()[:4])), None)
        if coin is not None:
            total, found = total + int(count) * coin, True
    if not found:
        raise ValueError(f"not money: {value!r}")
    return total


def format_money(pennies: int) -> str:
    """Betrag in der kleinsten Einheit als Stückelung, z. B. „1 Gulden, 2 Groschen“; null als „0 Pfennig“."""
    parts = []
    rest = pennies
    for name, value in CURRENCY:
        count, rest = divmod(rest, value)
        if count:
            parts.append(f"{count} {name}")
    return ", ".join(parts) if parts else f"0 {CURRENCY[-1][0]}"


# --- Zufall des Codes (Entscheidung 62) ---


def turn_rng(seed: int, revision: int) -> random.Random:
    """Zufall eines Spielzugs: aus dem Seed der Kampagne und der Revision vor dem Zug.
    Gleicher Seed und gleicher Verlauf ergeben dieselben Würfe."""
    return random.Random(f"valar:{seed}:{revision}")


# --- Untersuchen und Sammeln (Entscheidungen 64 und 92) ---

PASSIVE_BASE = 10  # MECH-01 ohne Wurf: 10 + Bonus


def passive_known(bonus: int, dc: int) -> bool:
    """Eine Wissensstufe ist ohne Wurf sichtbar, wenn 10 + Bonus den SG erreicht."""
    return PASSIVE_BASE + bonus >= dc


# Sammeln je Häufigkeit: Stufe der Probe und höchste Menge bei Erfolg (1 bis Höchstmenge, gleich verteilt).
# Vorschlag, Testwerte.
GATHER: dict[Frequency, tuple[DifficultyId, int]] = {
    key: (entry.difficulty, entry.max_quantity) for key, entry in _DATA.gather.items()  # type: ignore[misc]
}


# --- Kampagnen-Seiten (Entscheidungen 91 und 117) ---


@dataclass(frozen=True)
class PageTemplate:
    """Was eine Seitenvorlage festlegt. Vorkommen gilt am Ort der Spielfigur; ein Wert macht die Seite
    zum Gegenstand, der sich mit `gather_skill` sammeln lässt."""

    type: str
    frequency: Frequency | None = None
    value_pennies: int | None = None
    gather_skill: str | None = None


# Testwerte. Wichtige Figuren (Person) und Orte legt das Modell nie an (Entscheidung 11).
# Obergrenze eines Gewinns nach Stufe der Probe in Pfennig (Entscheidung 196: ½, 1, 3, 10, 30, 100, 300 Tagelöhne
# zu 10 Pfennig). Ein kritischer Erfolg bringt Geld doppelt, nie mehr als die Quelle hat; ein Fehlschlag kostet
# höchstens die Hälfte (Entscheidung 231).
STAKE_CAP: dict[DifficultyId, int] = dict(_DATA.stake_cap)  # type: ignore[arg-type]
# A gift without a roll is at most what an average check could win (decision 252, world law "scale").
GIFT_CAP = STAKE_CAP["DIFF-03"]
WARE_TEMPLATE = _DATA.ware_template  # Kampagnen-Seite einer Ware aus einem Einsatz

PAGE_TEMPLATES: dict[str, PageTemplate] = {
    key: PageTemplate(**t.model_dump()) for key, t in _DATA.page_templates.items()  # type: ignore[arg-type]
}


# --- Tageswechsel mit Folgen (Entscheidungen 12, 57 und 101) ---

RATION = _DATA.ration  # Gegenstand im Gepäck; Wiki-Seite gegenstaende/ration
MEALS_PROVIDED = _DATA.meals_provided  # the academy feeds everyone: nobody goes hungry (decision 254)
MULTI_HOP_MOVES = _DATA.multi_hop_moves  # a move takes the shortest way over several routes (decision 254)
TURN_MINUTES = _DATA.turn_minutes  # time a turn takes when nothing in it takes time (decision 254)
MAX_STAGE = 4
CONDITION_MALUS = (0, -1, -2, -4, -6)  # je Stufe von Hunger und Erschöpfung
HUNGER_NAMES = _DATA.names.hunger
# Haltung eines NPCs zur Spielfigur (Entscheidung 197): harte Skala, zählt als Bonus in der Vergleichsprobe.
ATTITUDE_NAMES = dict(_DATA.names.attitude)
MAX_NPC_MEMORY_SHOWN = 4  # so viele Zeilen „was zwischen euch geschah“ stehen im Kontext
MAX_PLACE_MEMORY_SHOWN = 5  # Orts-Gedächtnis (Entscheidung 198)
# Wohlstand eines Orts im Wiki, 1 bis 5 (Entscheidung 203)
WEALTH_NAMES = dict(_DATA.names.wealth)
EXHAUSTION_NAMES = _DATA.names.exhaustion
EXHAUSTION_HOURS = (18, 24, 36, 48)  # ab so vielen Stunden ohne Schlaf eine Stufe mehr
SLEEP_MINUTES_PER_STAGE = 6 * 60  # je 6 Stunden Schlaf am Stück eine Stufe weniger
WAKE_MINUTE_OF_DAY = 6 * 60  # Testwert: geschlafen wird bis 6 Uhr
MAX_SLEEP_MINUTES = 12 * 60


def hunger_after_midnight(hunger: int, ate: bool) -> int:
    """Mit Ration eine Stufe weniger, ohne eine mehr; höchstens Stufe 4."""
    return max(0, hunger - 1) if ate else min(MAX_STAGE, hunger + 1)


def exhaustion(debt: int, awake_since: int, now: int) -> int:
    """Erschöpfungsstufe: offene Stufen aus dem letzten Schlaf plus die Stufen der wachen Stunden."""
    hours = (now - awake_since) // 60
    return min(MAX_STAGE, debt + sum(1 for limit in EXHAUSTION_HOURS if hours >= limit))


def sleep_minutes(game_minutes: int, start_minute_of_day: int, wake: int = WAKE_MINUTE_OF_DAY) -> int:
    """Schlafen bis zum nächsten Morgen um 6 Uhr (oder `wake`), höchstens 12 Stunden, mindestens 1 Minute."""
    _, minute = clock(game_minutes, start_minute_of_day)
    until_morning = (wake - minute) % MINUTES_PER_DAY or MINUTES_PER_DAY
    return max(1, min(until_morning, MAX_SLEEP_MINUTES))


def debt_after_sleep(stage: int, minutes: int) -> int:
    return max(0, stage - minutes // SLEEP_MINUTES_PER_STAGE)


@dataclass(frozen=True)
class Weather:
    """Wetter eines Tages (Herbsttabelle, Entscheidung 101). Unwetter ist kein Grollwetter."""

    name: str
    perception: int = 0  # Malus auf Wahrnehmung (SKILL-405)
    checks: int = 0  # Malus auf alle Proben
    travel: float = 1.0  # Faktor auf die Reisezeit


# (höchster W20-Wert, Wetter)
WEATHER_TABLE: tuple[tuple[int, Weather], ...] = tuple(
    (w.up_to, Weather(w.name, w.perception, w.checks, w.travel)) for w in _DATA.weather
)


def weather_roll(seed: int, day: int) -> int:
    """Der W20 für das Wetter eines Tages: aus Seed und Tag, also für jeden Tag fest (Entscheidung 109)."""
    return random.Random(f"valar:wetter:{seed}:{day}").randint(1, 20)


def weather(roll: int) -> Weather:
    return next(entry for limit, entry in WEATHER_TABLE if roll <= limit)


CALM = WEATHER_TABLE[0][1]


def weather_of_day(seed: int, day: int) -> Weather:
    """Gewürfelt wird um Mitternacht; der erste Tag ist ruhig."""
    return CALM if day <= 1 else weather(weather_roll(seed, day))


# decision 294: what the body carries weighs on every roll: (light, serious) per kind; all together at most BODY_MALUS_MAX
BODY_MALUS = {"injury": (0, 2), "illness": (1, 2), "drink": (1, 2), "exhaustion": (1, 2), "other": (0, 1)}
BODY_MALUS_MAX = 4


def body_malus(conditions: list[tuple[str, bool]]) -> int:
    """The malus of the character's conditions, as a positive number: (kind, serious) pairs."""
    return min(BODY_MALUS_MAX, sum(BODY_MALUS.get(kind, (0, 1))[int(serious)] for kind, serious in conditions))


def check_malus(skill_id: str, hunger: int, exhaustion_stage: int, today: Weather) -> int:
    """Malus beim Öffnen einer Probe: Hunger und Erschöpfung zählen zusammen, dazu das Wetter."""
    malus = CONDITION_MALUS[hunger] + CONDITION_MALUS[exhaustion_stage] + today.checks
    return malus + (today.perception if skill_id == PERCEPTION_SKILL else 0)


def travel_minutes_in(minutes: int, today: Weather) -> int:
    return math.ceil(minutes * today.travel)


# --- Erzählte Knappheit (Entscheidung 123) ---

SCARCITY_LEVELS = ("scarce", "gone")  # knapp: eine Stufe schwerer; weg: Sammeln abgelehnt
SCARCITY_MINUTES = {"day": MINUTES_PER_DAY, "week": 7 * MINUTES_PER_DAY, "month": 30 * MINUTES_PER_DAY}


# --- Magic (decision 255): formulas, charge, storm-burn ---

FORMULAS = dict(_DATA.formulas)
MAGIC = _DATA.magic  # None: a setting without magic


def effect_skill(skill_id: str) -> bool:
    """True for the skills whose use draws charge."""
    return MAGIC is not None and skill_id in MAGIC.effect_skills


def charge_cap(attributes: Mapping[str, int]) -> int:
    """The most charge a body holds: the base plus the modifier of the charge attribute, at least 1."""
    assert MAGIC is not None
    return max(1, MAGIC.charge_base + attribute_modifier(attributes[MAGIC.charge_attribute]))


def charge_now(stored: int, stored_at: int, now: int, cap: int) -> int:
    """Charge comes back by itself, one point per regen_minutes, up to the cap."""
    assert MAGIC is not None
    if stored >= cap:
        return cap
    return min(cap, stored + max(0, now - stored_at) // MAGIC.regen_minutes)


def formula_bonus(mastery: int) -> int:
    """A formula's mastery adds like a skill: one per full ten."""
    return mastery // 10


def burn_row(total: int):
    """The storm-burn row for a burn total; None above the last row: the drawer held it."""
    assert MAGIC is not None
    return next((row for row in MAGIC.burn if total <= row.up_to), None)


def harder(difficulty: DifficultyId) -> DifficultyId:
    """Die nächstschwerere Stufe; DIFF-07 bleibt."""
    order = list(DIFFICULTIES)
    return order[min(order.index(difficulty) + 1, len(order) - 1)]


# --- Charaktererschaffung (CHAR, Entscheidungen 30, 31, 33) ---

_CHAR = _DATA.character
START_ATTRIBUTE = _CHAR.start_attribute  # alle Attribute starten hier
START_ATTRIBUTE_POINTS = _CHAR.start_attribute_points  # dazu genau so viele Punkte, je Punkt +1
MAX_START_ATTRIBUTE = _CHAR.max_start_attribute
MAIN_SKILLS, MAIN_SKILL_VALUE = _CHAR.main_skills, _CHAR.main_skill_value
SIDE_SKILLS, SIDE_SKILL_VALUE = _CHAR.side_skills, _CHAR.side_skill_value
# Begabungen, die es noch nicht gibt (Energie hat noch keine Zahlen): wählbar erst später.
LOCKED_SKILLS = dict(_DATA.locked_skills)


def attribute_points_spent(attributes: Mapping[str, int]) -> int:
    """Punkte über dem Startwert; nicht genannte Attribute stehen auf dem Startwert."""
    return sum(value - START_ATTRIBUTE for value in attributes.values())


def start_skills(main: Sequence[str], side: Sequence[str]) -> dict[str, int]:
    """Skillwerte zum Start: Hauptskills und Nebenskills, alle anderen 0 (fehlen)."""
    return {skill: MAIN_SKILL_VALUE for skill in main} | {skill: SIDE_SKILL_VALUE for skill in side}
