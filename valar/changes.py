"""The one-call turn's reply (decision 252): narration plus proposed changes and an optional roll, with names instead of
IDs. This module only describes and matches; the turn pipeline submits the changes as ordinary actions, so resolvers
check them and only apply.py writes."""

import difflib
import re
import typing
from typing import Annotated, Literal, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, ValidationError, create_model, model_validator
from pydantic.json_schema import SkipJsonSchema, WithJsonSchema

from valar import rules
from valar.models import Growth
from valar.setting import current_names
from valar.wiki import slug

_STRICT = ConfigDict(extra="forbid", frozen=True)
# decision 297: money as it is said ("3 Groschen"); a bare number is the smallest coin (measured: "amount": 3 meant
# three Groschen and was read as three Pfennig)

MAX_CHANGES = 8
MAX_TEXT = 2000


NUMBERS = {"one": 1, "a": 1, "an": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
           "nine": 9, "ten": 10, "twelve": 12,
           # a German reply counts in German (decision 310)
           "ein": 1, "eine": 1, "einen": 1, "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
           "neun": 9, "zehn": 10, "zwölf": 12}


def _money(value):
    """Money as it is said, the count in words too: "zwei Groschen" (decision 335)."""
    if isinstance(value, str):
        value = re.sub(r"[^\W\d_]+", lambda m: str(NUMBERS.get(m[0].casefold(), m[0])), value)
    return rules.parse_money(value)


def _price(value):
    """A price without its coin is meant in the everyday one, as the seller says it (measured: gloves for 2 Pfennig, 335)."""
    if len(rules.CURRENCY) > 1 and (isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit())):
        return int(value) * rules.CURRENCY[-2][1]
    return _money(value)


def _worth(value):
    """What is at stake, where it is said at all: "Casimirs Geldbeutel (unbekannter Inhalt)" lost a whole turn (336)."""
    try:
        return _money(value)
    except ValueError:
        return 0


# for the model an amount is words with their coin: the schema asked for a bare number, and fourteen Groschen came as 14 Pfennig
# (measured, decision 394)
_SAID = WithJsonSchema({"type": "string"})
Money = Annotated[int, BeforeValidator(_money), _SAID]
Price = Annotated[int, BeforeValidator(_price), _SAID]


def _hours(value):
    """Hours as they are said (decision 298: measured "hours": "4 hours" failed a turn): a number in the text, a day,
    a night; nothing is 0."""
    if value is None:
        return 0
    if isinstance(value, str):
        said = value.strip().casefold()
        found = re.search(r"\d+", said)
        count = int(found.group()) if found else next((n for word, n in NUMBERS.items() if re.search(rf"\b{word}\b", said)), 0)
        unit = (7 * 24 if "week" in said or "woche" in said else 24 if "day" in said or "tag" in said
                else 12 if "night" in said or "nacht" in said else 1)  # a night in the cell is twelve hours
        return (count or (1 if unit > 1 else 0)) * unit
    return value


Hours = Annotated[int, BeforeValidator(_hours)]
# a day's walk is thirty kilometres (376), a kilometre twelve minutes
_WALK_UNITS = (("week", 7 * 6 * 60), ("day", 6 * 60), ("min", 1), ("hour", 60), ("km", 12), ("kilomet", 12), ("mile", 19))


def _walk(value):
    """A distance as people say it, in minutes on foot (decision 361): "two hours", "half a day", "3 days' walk"."""
    if value is None or isinstance(value, (int, float)):
        return None if not value or value < 0 else max(1, round(value * 60))  # a bare number: hours
    said = str(value).strip().casefold().replace("-", " ")
    if said in PLACEHOLDERS or said in ("0", "here"):
        return None
    unit = next((minutes for word, minutes in _WALK_UNITS if word in said), 60)
    count = re.search(r"\d+(?:\.\d+)?", said)
    many = float(count[0]) if count else 0.5 if re.match(r"(?:about |some |roughly )?(?:a )?half\b", said) else next(
        (n for word, n in NUMBERS.items() if re.search(rf"\b{word}\b", said)), 1)
    return max(1, round((many + (0.5 if "and a half" in said else 0)) * unit))


Walk = Annotated[int | None, BeforeValidator(_walk), WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]})]
MIN_TEXT = 20
# measured (decision 254): DeepSeek once narrated a whole turn and a roll reason in Chinese. The games are written in
# Latin script, so a reply with CJK characters is invalid and the client asks again.
FOREIGN_SCRIPT = re.compile("[%s]" % "".join(f"{chr(low)}-{chr(high)}" for low, high in (
    (0x3040, 0x30FF), (0x3400, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF))))
# measured (decision 358): two of 34 turns read "x — placeholder — will replace" and "placeholder will be replaced"
DUMMY_TEXT = re.compile(r"\W*(?:x\W+)?placeholder\b[^.!?\n]{0,60}[.!]?\s*", re.IGNORECASE)
# what models write when they mean nobody (measured: "niemand", "x"); such a name is no person
PLACEHOLDERS = {"", "x", "niemand", "keiner", "keine", "nobody", "none", "null", "no-one", "noone", "unknown",
                "unbekannt", "n-a"}
FOUND = "found"  # the source of an ownerless find
DIFFICULTY_WORDS = {
    "very_easy": "DIFF-01",
    "easy": "DIFF-02",
    "average": "DIFF-03",
    "hard": "DIFF-04",
    "very_hard": "DIFF-05",
    "extreme": "DIFF-06",
    "legendary": "DIFF-07",
}


# --- What the model may propose ---


def _elapsed(value):
    """Time that went by on a journey, in minutes: "three days" is two nights and a day's road."""
    if value is None or isinstance(value, bool):
        return None
    walked = _walk(value)
    said = str(value).casefold()
    if walked is None or not re.search(r"day|week|month|night", said):
        return walked
    many = _walk(re.sub(r"(?:days?|weeks?|months?|nights?)", "hours", said)) / 60  # the count alone
    days = many * (7 if "week" in said else 30 if "month" in said else 1)
    return max(1, round(360 * days if days < 1 else (days - 1) * 24 * 60 + 8 * 60))


def _cut(limit: int):
    """A text kept to its length instead of failing the whole reply (decision 297)."""
    return BeforeValidator(lambda value: value[:limit] if isinstance(value, str) else value)


class MoveTo(BaseModel):
    model_config = _STRICT
    type: Literal["move"] = "move"
    to: str = Field(min_length=1, max_length=80)
    # decision 289: a small place not in the list, imagined by the story: what it is like, and the written place it
    # lies off (None: where the character is)
    new_place: str | None = Field(default=None, max_length=200)
    near: str | None = Field(default=None, max_length=80)
    # decision 361: a place of its own out in the world: how far on foot from `near`, and which way
    away: Walk = None
    direction: str | None = Field(default=None, max_length=40)
    # decision 378: how they travel, if not on foot, and how long the story says it took
    by: Annotated[str | None, _cut(30)] = None
    takes: Annotated[int | None, BeforeValidator(_elapsed), WithJsonSchema({"anyOf": [{"type": "string"}, {"type": "null"}]})] = None


class Joins(BaseModel):
    model_config = _STRICT
    type: Literal["joins"] = "joins"
    who: str = Field(min_length=1, max_length=80)


class Leaves(BaseModel):
    model_config = _STRICT
    type: Literal["leaves"] = "leaves"
    who: str = Field(min_length=1, max_length=80)


class Pay(BaseModel):
    model_config = _STRICT
    type: Literal["pay"] = "pay"
    amount: Money = Field(gt=0, le=1_000_000)
    to: str | None = Field(default=None, max_length=80)
    reason: str = Field(min_length=1, max_length=120)


class Receive(BaseModel):
    model_config = _STRICT
    type: Literal["receive"] = "receive"
    giver: str = Field(min_length=1, max_length=80)
    what: Literal["money", "item"] = "money"
    item: str | None = Field(default=None, max_length=60)
    amount: Money = Field(default=0, ge=0, le=1_000_000)  # an upper bound; 0: what the code allows
    reason: str = Field(min_length=1, max_length=120)


class HandOver(BaseModel):
    model_config = _STRICT
    type: Literal["hand_over"] = "hand_over"
    item: str = Field(min_length=1, max_length=60)
    quantity: int = Field(default=1, ge=1, le=100)
    to: str | None = Field(default=None, max_length=80)


class GoToSleep(BaseModel):
    model_config = _STRICT
    type: Literal["sleep"] = "sleep"


class NewPerson(BaseModel):
    # decision 297: the richest form ignores what it does not know (measured: "gender_note" failed the reply twice)
    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["new_person"] = "new_person"
    template: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    circle: str | None = Field(default=None, max_length=40)  # a student's Circle, if the story names it (284)
    # decision 372: a stranger is thin; what they want, fear and will not stand for comes with contact (gm._deepen)
    origin: Annotated[str, _cut(80)] = ""
    gender: Annotated[str, _cut(20)] = ""
    temperament: Annotated[str, _cut(200)] = ""


def _usable_tie(said):
    """"Friends", "close friends": a tie in the model's own words; a word that names none is none, and costs no second request."""
    if not isinstance(said, str):
        return None
    found = re.search(r"\b(friend|all(?:y|ies)|lover|affair|rival|enem(?:y|ies)|none|over)", said.casefold())
    return None if found is None or re.search(r"\bnot\b|\bno\s", said.casefold()) else {"all": "ally", "ene": "enemy", "ove": "none"}.get(found[1][:3], found[1])


class BondChange(BaseModel):
    model_config = _STRICT
    type: Literal["bond"] = "bond"
    who: str = Field(min_length=1, max_length=80)
    memory: str = Field(min_length=1, max_length=200)
    attitude: Literal["better", "worse", "same"] = "same"
    tie: Annotated[Literal["friend", "ally", "lover", "affair", "rival", "enemy", "none"] | None, BeforeValidator(_usable_tie)] = None


class NoteChange(BaseModel):
    model_config = _STRICT
    type: Literal["note"] = "note"
    kind: Literal["fact", "rumor"] = "fact"
    text: str = Field(min_length=1, max_length=300)
    subject: str | None = Field(default=None, max_length=80)
    source: str | None = Field(default=None, max_length=80)


PASSES = ("quarter_hour", "until_next", "until", "minutes", "hour")


def _usable_time(said):
    """"5 minutes", "half an hour": a time in the model's own words is one of the form's (measured: a small model wrote "5 minutes",
    and the whole reply was asked for again). What says no time at all stays invalid."""
    if not isinstance(said, str) or said in PASSES:
        return said
    words = said.casefold().replace("_", " ").replace("-", " ")
    if "until" in words:
        return "until_next" if "next" in words else "until"
    if re.search(r"\bquarter|\bhalf\b", words):
        return "quarter_hour" if "quarter" in words else "hour"
    if "hour" in words:
        return "hour"
    number = re.search(r"\d+", words)
    if "min" in words or "moment" in words or "second" in words:
        count = int(number[0]) if number and "second" not in words else 0
        return "minutes" if count < 12 else "quarter_hour" if count < 40 else "hour"
    return said


class TimePasses(BaseModel):
    """How long the turn takes when nothing else in it takes time (decision 254). "until_next": up to the next thing
    on the timetable, e.g. waiting for class or sitting through the feast."""

    model_config = _STRICT
    type: Literal["time"] = "time"
    passes: Annotated[Literal["minutes", "quarter_hour", "hour", "until_next", "until"], BeforeValidator(_usable_time)] = "minutes"
    at: str | None = Field(default=None, pattern=r"^([01]\d|2[0-3]):[0-5]\d$")  # with "until": a clock time today


class ChooseCircle(BaseModel):
    """The player's choice at the Trial of the Circles (decision 254); once, and only when the player chose."""

    model_config = _STRICT
    type: Literal["circle"] = "circle"
    name: str = Field(min_length=1, max_length=60)


class LearnSpell(BaseModel):
    """The character learns a formula a lesson or a book here teaches now (decision 255)."""

    model_config = _STRICT
    type: Literal["learn"] = "learn"
    formula: str = Field(min_length=1, max_length=60)


class GrowthChange(BaseModel):
    """The character learned something without a check (decision 400): how much it is worth, the code reckons."""

    model_config = _STRICT
    type: Literal["growth"] = "growth"
    skill: str = Field(min_length=1, max_length=60)
    much: Literal["step", "leap"] = "step"
    why: Annotated[str, _cut(200)] = ""


class MilestoneChange(BaseModel):
    """Something truly great is behind the character: a level, seldom (decision 400)."""

    model_config = _STRICT
    type: Literal["milestone"] = "milestone"
    why: Annotated[str, _cut(200)] = Field(min_length=1)


class CirclePoints(BaseModel):
    """A teacher or prefect here gives or takes Circle points for what the character did (decision 256)."""

    model_config = _STRICT
    type: Literal["points"] = "points"
    by: str = Field(min_length=1, max_length=80)
    amount: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=1, max_length=120)


class MakeAppointment(BaseModel):
    """The character agrees to meet someone at a place and time (decision 265); the code keeps it."""

    model_config = _STRICT
    type: Literal["appointment"] = "appointment"
    who: str | None = Field(default=None, max_length=80)
    place: str = Field(min_length=1, max_length=80)
    day: str = Field(min_length=1, max_length=20)  # "today", "tomorrow", a weekday, "day 12"
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    what: str = Field(min_length=1, max_length=120)


class ThreadChange(BaseModel):
    """The character's own deed changes how a hidden thread goes (decision 267); only as the state allows."""

    model_config = _STRICT
    type: Literal["thread"] = "thread"
    key: str = Field(min_length=1, max_length=40)
    outcome: str = Field(min_length=1, max_length=300)


class GoneChange(BaseModel):
    """Someone dies or vanishes, only as the price of a failure (decision 282); the code checks that one happened."""

    model_config = _STRICT
    type: Literal["gone"] = "gone"
    who: str = Field(min_length=1, max_length=80)
    how: Literal["dead", "vanished"]
    why: str = Field(min_length=1, max_length=200)


class FoundChange(BaseModel):
    """A vanished person is found again, only as the win of a roll (decision 284)."""

    model_config = _STRICT
    type: Literal["found"] = "found"
    who: str = Field(min_length=1, max_length=80)
    why: str = Field(min_length=1, max_length=200)


class DuelChange(BaseModel):
    """A formal duel with someone here begins (decision 268); "with": null when the character yields."""

    model_config = _STRICT
    type: Literal["duel"] = "duel"
    with_: str | None = Field(default=None, alias="with", max_length=80)


class PlaceChange(BaseModel):
    model_config = _STRICT
    type: Literal["place"] = "place"
    text: str = Field(min_length=1, max_length=200)


class LoreChange(BaseModel):
    """A small truth of the world the text just set down (decision 289)."""

    model_config = ConfigDict(extra="ignore", frozen=True)  # decision 298: measured "source" failed a reply
    type: Literal["lore"] = "lore"
    about: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=200)


class NewPlaceChange(BaseModel):
    """A place of its own out in the world that somebody names or the character finds (decision 361)."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["new_place"] = "new_place"
    name: str = Field(min_length=1, max_length=80)
    text: Annotated[str, _cut(200)] = Field(min_length=1, max_length=200)
    near: str | None = Field(default=None, max_length=80)
    away: Walk = None
    direction: str | None = Field(default=None, max_length=40)


class StoryChange(BaseModel):
    """A storyline of the game master's own, begun or moved on (decision 361)."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["story"] = "story"
    title: Annotated[str, _cut(80)] = Field(min_length=1, max_length=80)
    now: Annotated[str, _cut(400)] = Field(min_length=1, max_length=400)
    place: str | None = Field(default=None, max_length=80)
    over: bool = False


class BorrowChange(BaseModel):
    """The character borrows money from a person here (decision 297)."""

    model_config = _STRICT
    type: Literal["borrow"] = "borrow"
    lender: str = Field(min_length=1, max_length=80)
    amount: Money = Field(gt=0, le=1_000_000)
    owed: Money = Field(default=0, ge=0, le=3_000_000)  # what must be paid back; 0: the same
    due: Annotated[str, _cut(20)] = Field(default="in a week", max_length=20)  # "tomorrow", a weekday, "day 12"
    terms: Annotated[str, _cut(120)] = Field(default="", max_length=120)


class Buy(BaseModel):
    """The character buys something: price and thing in one change (decision 335)."""

    model_config = _STRICT
    type: Literal["buy"] = "buy"
    item: Annotated[str, _cut(60)] = Field(min_length=1, max_length=60)
    quantity: int = Field(default=1, ge=1, le=100)
    amount: Price = Field(gt=0, le=1_000_000)  # the price of all of it
    seller: str | None = Field(default=None, max_length=80)


class SentenceChange(BaseModel):
    """The watch of the town here sentences the character (decision 298)."""

    model_config = _STRICT
    type: Literal["sentence"] = "sentence"
    penalty: Literal["fine", "stocks", "cell"]
    amount: Money = Field(default=0, ge=0, le=1_000_000)  # the fine
    hours: Hours = Field(default=0, ge=0, le=10_000)  # the stocks or the cell
    reason: str = Field(min_length=1, max_length=120)


class ConditionChange(BaseModel):
    """What a body carries for a while (decision 294)."""

    model_config = _STRICT
    type: Literal["condition"] = "condition"
    who: str = Field(min_length=1, max_length=80)  # a name, or "the character"
    kind: Literal["injury", "illness", "drink", "exhaustion", "other"]
    text: str = Field(min_length=1, max_length=120)
    serious: bool = False
    hours: int = Field(default=24, ge=1, le=24 * 60)
    by_character: bool = False


class StateChange(BaseModel):
    """Where a person stands now (decision 294)."""

    model_config = _STRICT
    type: Literal["state"] = "state"
    who: str = Field(min_length=1, max_length=80)
    now: str = Field(min_length=1, max_length=200)


class DeedChange(BaseModel):
    """What the character did that others would talk about (decision 294)."""

    model_config = _STRICT
    type: Literal["deed"] = "deed"
    text: str = Field(min_length=1, max_length=200)


def _one_of(*known: str, otherwise: str | None = None):
    """A word of the form, wherever it stands in what the model wrote; a word the form does not know costs no turn."""
    return BeforeValidator(lambda said: next((word for word in known if word in str(said).casefold()), otherwise))


Yes = Annotated[bool, BeforeValidator(lambda said: str(said).casefold() not in ("false", "no"))]  # null is no "no"


CONDITIONS = {"harvest": r"harvest|bread|food|grain|corn|hunger|famine", "treasury": r"treasur|tax|toll|money|coin",
              "order": r"order|road|robber|bandit|safe|secur|crime|law", "peace": r"peace|war\b|truce", "hold": r"\bhold|ruler|rule\b|power|authority|loyal"}


def _usable_condition(said):
    """What of the realm changes, also in the model's own words (measured: "bread" for the harvest)."""
    return next((key for key, words in CONDITIONS.items() if re.search(words, str(said).casefold())), None)


class RealmChange(BaseModel):
    """What the character did changes how a realm stands (decision 388); how far, the code reckons."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["realm"] = "realm"
    realm: Annotated[str | None, _cut(80)] = None
    what: Annotated[Literal["harvest", "order", "treasury", "hold", "peace"] | None,
                    BeforeValidator(_usable_condition)]
    other: Annotated[str | None, _cut(80)] = None
    better: Yes = True
    reach: Annotated[Literal["village", "town", "realm"], _one_of("village", "town", "realm", otherwise="village")] = "village"
    why: Annotated[str, _cut(240)] = Field(min_length=1)
    known: Yes = True


class RulerChange(BaseModel):
    """A ruler falls to the character (decision 388): offered only after a roll that was hard enough, won in the realm."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["ruler"] = "ruler"
    realm: Annotated[str | None, _cut(80)] = None
    fate: Annotated[Literal["dead", "driven_out", "gave_up"], _one_of("dead", "driven_out", "gave_up", otherwise="driven_out")] = "driven_out"
    next: Annotated[str | None, _cut(80)] = None
    why: Annotated[str, _cut(240)] = Field(min_length=1)
    known: Yes = True


def _usable_cost(said):
    """Who pays for a decree; "peace" and "war" pay for nothing."""
    found = _usable_condition(said) if said else None
    return found if found != "peace" else None


def _usable_help(said):
    """Whom a decree helps, also in the model's own words."""
    text = str(said).casefold().strip()
    return text if text in ("war", "purse") else _usable_condition(text)


class DecreeChange(BaseModel):
    """The character decides something for the realm they rule (decision 391); how far it goes, the code reckons."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["decree"] = "decree"
    realm: Annotated[str | None, _cut(80)] = None
    helps: Annotated[Literal["harvest", "order", "treasury", "hold", "peace", "war", "purse"] | None, BeforeValidator(_usable_help)]
    costs: Annotated[Literal["harvest", "order", "treasury", "hold"] | None, BeforeValidator(_usable_cost)] = None
    other: Annotated[str | None, _cut(80)] = None
    lasts: Yes = False
    amount: Money = Field(default=0, ge=0, le=100_000_000)
    text: Annotated[str, _cut(240)] = Field(min_length=1)


class RepealChange(BaseModel):
    """A decree that stands is taken back (decision 391)."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["repeal"] = "repeal"
    realm: Annotated[str | None, _cut(80)] = None
    decree: int = Field(ge=1, le=99)


class AbdicateChange(BaseModel):
    """The character gives up the rule (decision 391)."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["abdicate"] = "abdicate"
    realm: Annotated[str | None, _cut(80)] = None
    to: Annotated[str | None, _cut(80)] = None


RULING = (DecreeChange, RepealChange, AbdicateChange)


class OfferChange(BaseModel):
    """The character answers a power that wants them (decision 392)."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    type: Literal["offer"] = "offer"
    of: Annotated[str | None, _cut(80)] = None
    answer: Annotated[Literal["take", "decline", "leave", "pay"] | None, _one_of("take", "decline", "leave", "pay", otherwise=None)] = None
Change = (MoveTo | Joins | Leaves | Pay | Receive | HandOver | GoToSleep | ChooseCircle | LearnSpell | CirclePoints
          | MakeAppointment | ThreadChange | GoneChange | FoundChange | DuelChange | TimePasses | NewPerson | BondChange | NoteChange | PlaceChange | LoreChange
          | NewPlaceChange | StoryChange | GrowthChange | MilestoneChange
          | ConditionChange | StateChange | DeedChange | BorrowChange | Buy | SentenceChange | RealmChange | RulerChange
          | DecreeChange | RepealChange | AbdicateChange | OfferChange)
HARD = (MoveTo, Joins, Leaves, Pay, Receive, HandOver, GoToSleep, ChooseCircle, LearnSpell, CirclePoints,
        MakeAppointment, ThreadChange, GoneChange, FoundChange, DuelChange, BorrowChange, Buy,
        SentenceChange, RealmChange, RulerChange, *RULING, OfferChange)  # become game turns with consequences


def _first_changes(value):
    """Too many changes keep the ones with consequences first, in their order (decision 298: measured 9 and 12
    changes failed whole turns)."""
    if not isinstance(value, (list, tuple)):
        return value
    # decision 299: a kind of change no form knows is left out, not the whole reply (measured: "idea_note")
    value = [c for c in value if not isinstance(c, dict) or c.get("type") in KNOWN_TYPES]
    if len(value) <= MAX_CHANGES:
        return value
    hard = {cls.model_fields["type"].default for cls in HARD}
    weight = [0 if isinstance(c, dict) and c.get("type") in hard else 1 for c in value]
    keep = sorted(sorted(range(len(value)), key=lambda i: weight[i])[:MAX_CHANGES])
    return [value[i] for i in keep]


KNOWN_TYPES = {cls.model_fields["type"].default for cls in typing.get_args(Change)}
FirstChanges = BeforeValidator(_first_changes)


class RollProposal(BaseModel):
    model_config = _STRICT
    skill: str = Field(min_length=1)
    difficulty: Literal[tuple(DIFFICULTY_WORDS)] = "average"  # type: ignore[valid-type]
    against: str | None = Field(default=None, max_length=80)
    reason: str = Field(min_length=1, max_length=200)
    duration: Literal["moment", "hour", "half_day"] = "moment"
    win: Literal["nothing", "money", "item"] = "nothing"
    item: str | None = Field(default=None, max_length=60)
    source: str | None = Field(default=None, max_length=80)  # a person here or "found"
    loss: bool = False
    formula: str | None = Field(default=None, max_length=60)  # a formula cast with an effect skill (decision 255)
    # decision 298: what is at stake is worth what it is worth (measured: a stolen honey cake came out at a Gulden)
    worth: Annotated[int, BeforeValidator(_worth)] = Field(default=0, ge=0, le=1_000_000)


class Suggestion(BaseModel):
    model_config = _STRICT
    kind: Literal["action", "speech"]
    text: str = Field(min_length=1, max_length=120)


def _usable_ideas(value):
    """An idea that does not fit is dropped: it never costs a second call."""
    kept = []
    for one in value if isinstance(value, (list, tuple)) else ():
        try:
            kept.append(Suggestion.model_validate(one))
        except ValidationError:
            continue
    return tuple(kept[:3])


ANSWER_CHARS = 400


class Answer(BaseModel):
    """What the one spoken to says, decided before the story is written (decision 324)."""

    model_config = _STRICT
    who: str = Field(min_length=1, max_length=80)
    words: str = Field(max_length=ANSWER_CHARS)


def _usable_answer(value):
    """An answer that cannot be read is no reason to lose the turn. One that runs on is cut after a sentence (measured with
    Gemini: the innkeeper told the news at length, and the player read of her silence, decision 351)."""
    if isinstance(value, dict) and isinstance(words := value.get("words"), str) and len(words) > ANSWER_CHARS:
        kept = words[:ANSWER_CHARS]
        end = max(kept.rfind(mark) for mark in ".!?…")
        value = {**value, "words": kept[:end + 1] if end > 0 else kept[:ANSWER_CHARS - 1].rsplit(" ", 1)[0] + "…"}
    try:
        return Answer.model_validate(value) if value else None
    except ValidationError:
        return None


class Die(BaseModel):
    """The storyteller's answer to whether the die is asked for (decision 377), given before the story."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    open: bool  # could it really go either way
    costs: bool  # would failing cost the character something now
    why: Annotated[str, _cut(200)] = ""

    @property
    def asks(self) -> bool:
        return self.open and self.costs


def _usable_growth(value):
    """How much a check taught; what no one can read counts as the usual step (decision 400)."""
    return value if value in ("none", "step", "leap") else "step"


def _usable_die(value):
    try:
        return Die.model_validate(value) if value is not None and not isinstance(value, Die) else value
    except ValidationError:
        return None


class StoryReply(BaseModel):
    model_config = _STRICT
    # settled before the story, so it stands first; in the schema only when it is asked for (`weighs`)
    die: SkipJsonSchema[Annotated[Die | None, BeforeValidator(_usable_die)]] = None
    # measured: a model once answered "x"; a too short text is an invalid reply, so the client asks again
    text: str = Field(min_length=MIN_TEXT, max_length=MAX_TEXT)
    changes: Annotated[tuple[Change, ...], FirstChanges] = Field(default=(), max_length=MAX_CHANGES)
    roll: RollProposal | None = None
    answer: SkipJsonSchema[Annotated[Answer | None, BeforeValidator(_usable_answer)]] = None  # asked for by `speaks`
    learned: SkipJsonSchema[Annotated[Growth, BeforeValidator(_usable_growth)]] = "step"  # asked for by `learns`
    # asked for by `ideas` (decision 414), and last: small models wrote them before the story, and the player waited (321)
    ideas: SkipJsonSchema[Annotated[tuple[Suggestion, ...], BeforeValidator(_usable_ideas)]] = Field(default=(), max_length=3)

    @model_validator(mode="before")
    @classmethod
    def _story_as_key(cls, data):
        """Measured with a small model: "text": [[null]] with the story behind it as the name of a field, because the
        speaker's mark came before the quotation mark (decision 319). The story is taken from where it stands."""
        if isinstance(data, dict) and not isinstance(data.get("text"), str):
            strays = [key for key in data if key not in cls.model_fields]
            if any(len(key) > 100 for key in strays) or any(isinstance(data[key], str) and len(data[key]) > 100 for key in strays):
                told = [part for key in strays for part in (key, data[key]) if isinstance(part, str) and part.strip()]
                text = "\n".join(re.sub(r"\s{2,}", " ", part) for part in told if re.search(r"[.!?…“”]", part))
                end = max(text.rfind(mark, 0, MAX_TEXT) for mark in (". ", "! ", "? ", "“", "\n"))
                text = text if len(text) <= MAX_TEXT else text[: end + 1 if end > MIN_TEXT else MAX_TEXT]
                return {k: v for k, v in data.items() if k not in strays} | {"text": text}
        return data

    @model_validator(mode="after")
    def _one_script(self) -> "StoryReply":
        if FOREIGN_SCRIPT.search(self.model_dump_json()):
            raise ValueError("the reply must be written in the game's language, not in another script")
        if DUMMY_TEXT.fullmatch(self.text):
            raise ValueError("text must be the story itself, not a placeholder")
        return self


class WeighedReply(StoryReply):
    """A reply to a turn where the storyteller settles whether the die is asked for (decisions 377 and 400): it may not say that
    the die decides and then decide itself."""

    @model_validator(mode="after")
    def _agrees(self) -> "WeighedReply":
        if self.die is not None and self.die.asks and self.roll is None:
            raise ValueError("die says the outcome is open and failing costs something: propose the roll and end the text before the"
                             " outcome")
        return self


class RuledReply(StoryReply):
    """A reply to a turn in which the die has to fall: sent back when it does not (the player asked for it, 400; the code, 377)."""

    @model_validator(mode="after")
    def _rolled(self) -> "RuledReply":
        if self.roll is None and (self.die is None or self.die.asks):
            raise ValueError("the die decides this: propose the roll and end the text before the outcome; only if it cannot go"
                             " either way at all, say so in die")
        return self


class AskedReply(StoryReply):
    """The player said that this needed a roll (decision 400): there is no way around it."""

    @model_validator(mode="after")
    def _rolled(self) -> "AskedReply":
        if self.roll is None:
            raise ValueError("the player wants the die to decide this: propose the roll and end the text before the outcome")
        return self


def reply_adapter(*, templates: tuple[str, ...], skills: tuple[str, ...], roll: bool,
                  kinds: tuple[type[BaseModel], ...] | None = None, must: str = "",
                  speaks: bool = False, die: str = "", learns: bool = False, ideas: bool = False) -> TypeAdapter:
    """The reply for this turn, with fixed choices where the code has them (templates, skill names). Names of people,
    places and things stay free text; the code matches them (decision 252). Without `roll`, no roll field. `die`: "yes" or "open"
    (decision 377). `must`: the die has to fall (decision 400); "code": where the reply forgets it, the code rolls, so nothing is
    asked twice; "again": the reply is sent back; "own": the code rolls anyway. `learns`: an outcome says how much was learned. `ideas`: what the
    player might say or do next (decision 414)."""
    members = []
    for model in kinds or Change.__args__:
        if model is NewPerson:
            if not templates:
                continue
            model = create_model("NewPerson", __base__=NewPerson, template=(Literal[templates], ...))
        if model is GrowthChange:
            model = create_model("GrowthChange", __base__=GrowthChange, skill=(Literal[skills], ...))
        members.append(model)
    change = members[0] if len(members) == 1 else Annotated[Union[tuple(members)], Field(discriminator="type")]
    fields: dict = {"changes": (Annotated[tuple[change, ...], FirstChanges], Field(default=(), max_length=MAX_CHANGES))}
    if roll:
        proposal = create_model("RollProposal", __base__=RollProposal, skill=(Literal[skills], ...))
        if must == "code":
            def usable(value):
                try:
                    return proposal.model_validate(value) if value is not None else None
                except ValidationError:
                    return None

            schema = proposal.model_json_schema()
            shown = {"anyOf": [schema, {"type": "null"}]} if die else schema
            fields["roll"] = (Annotated[proposal | None, BeforeValidator(usable), WithJsonSchema(shown)], None)
        else:
            fields["roll"] = (proposal | None, None)
    elif must == "own":  # the code rolls for this one: a roll in the reply is no mistake, only not needed (400)
        fields["roll"] = (Annotated[None, BeforeValidator(lambda value: None), WithJsonSchema({"type": "null"})], None)
    else:
        fields["roll"] = (None, None)
    if speaks:  # in the schema it must be there; a reply without it still counts
        fields["answer"] = (Annotated[Answer | None, BeforeValidator(_usable_answer), WithJsonSchema(Answer.model_json_schema())], None)
    if learns:
        fields["learned"] = (Annotated[Growth, BeforeValidator(_usable_growth), WithJsonSchema({"enum": ["none", "step", "leap"], "type": "string"})], "step")
    if ideas:
        fields["ideas"] = (Annotated[tuple[Suggestion, ...], BeforeValidator(_usable_ideas)], Field(default=(), max_length=3))
    if roll and die:
        fields["die"] = (Annotated[Die | None, BeforeValidator(_usable_die), WithJsonSchema(Die.model_json_schema())], None)
    base = StoryReply if not roll or must == "code" else AskedReply if must == "again" else RuledReply if die == "yes" else (
        WeighedReply if die else StoryReply)
    return TypeAdapter(create_model("StoryReply", __base__=base, **fields))


# --- Names instead of IDs ---


def placeholder(given: str | None) -> bool:
    """True for an empty name or one that means nobody."""
    return given is None or slug(given) in PLACEHOLDERS


FAMILY = {"mutter", "bruder", "mother", "brother"}  # alone these mean the player's own, not "Mutter Holm" (340)


def match(given: str | None, names: dict[str, str]) -> str | None:
    """The ID whose name fits `given` (decision 252): the ID itself, the same name, a unique first or last name, or a
    close spelling. `names` maps ID → name. None if nothing fits or two fit equally."""
    if placeholder(given):
        return None
    if given in names:
        return given
    wanted = slug(given)
    exact = [key for key, name in names.items() if slug(name) == wanted or slug(key) == wanted]
    if len(exact) == 1:
        return exact[0]
    if wanted in FAMILY:
        return None
    parts = [key for key, name in names.items() if wanted and wanted in slug(name).split("-")]
    if len(parts) == 1:
        return parts[0]
    said = set(wanted.split("-")) - {""}  # "Bruder Hartig" is Bruder Anselm Hartig (340)
    within = [key for key, name in names.items() if len(said) > 1 and said <= set(slug(name).split("-"))]
    if len(within) == 1:
        return within[0]
    if (now := current_names(given)) != given:  # an older name in a reply (339)
        return match(now, names)
    slugs = {slug(name): key for key, name in names.items()}
    close = difflib.get_close_matches(wanted, list(slugs), n=2, cutoff=0.8)
    if len(close) == 1 or (len(close) == 2 and difflib.SequenceMatcher(None, wanted, close[0]).ratio()
                           > difflib.SequenceMatcher(None, wanted, close[1]).ratio()):
        return slugs[close[0]]
    return None
