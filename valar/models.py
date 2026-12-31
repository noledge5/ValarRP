"""Actions (asked for by the model), effects (decided by the code) and the result of a turn."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter
from pydantic.json_schema import SkipJsonSchema

from valar.setting import SETTING

_STRICT = ConfigDict(extra="forbid", frozen=True)

DifficultyId = Literal["DIFF-01", "DIFF-02", "DIFF-03", "DIFF-04", "DIFF-05", "DIFF-06", "DIFF-07"]
Way = Literal["plain", "careful", "all_in"]  # decision 389
Growth = Literal["none", "step", "leap"]  # how much a check or a lesson taught, by the storyteller's word (decision 400)
Outcome = Literal["critical_success", "success", "near_miss", "failure", "fumble"]
# Duration of a free attempt (decision 59); the code sets the minutes.
AttemptDuration = Literal["moment", "hour", "half_day"]
# Kind of way of a connection; it decides the travel speed (decision 76).
RouteKind = Literal["road", "path", "rough", "water"]  # water: a boat, day and night (376)
# How often something occurs (decision 88), from common to very rare. The numbers come with 1e.
Frequency = Literal["common", "uncommon", "rare", "very_rare"]
# The setting's attributes (Valar 1: ATTR-01 to ATTR-06), like rules.ATTRIBUTES (decision 249).
AttributeId = Literal[tuple(a.id for a in SETTING.rules.attributes)]  # type: ignore[valid-type]


# --- Actions: the model asks for them, the code decides the consequences ---


class SubmitQuestItems(BaseModel):
    """Hand in items for a quest.

    Names only the quest. Item, quantity, place and reward stand in the content,
    never in the action.
    """

    model_config = _STRICT

    type: Literal["submit_quest_items"] = "submit_quest_items"
    quest_id: str = Field(min_length=1)


class Gain(BaseModel):
    """What is at stake on success: nothing, money or a ware, from an NPC here or ownerless (`fund`).
    The code sets the amount by tier and source; a number from the model is only an upper limit
    (decisions 196 and 231: measured, the model never names an amount otherwise)."""

    model_config = _STRICT

    kind: Literal["nichts", "geld", "ware"] = "geld"
    source: str = Field(min_length=1)
    item: str | None = Field(default=None, min_length=1, max_length=60)  # the ware
    pennies: int = Field(default=0, ge=0, le=1_000_000)  # 0: as much as tier and source yield
    wage: bool = False  # what a nameless employer pays for work, no find (413)


FUND = "fund"  # the source of an ownerless find


class AttemptAction(BaseModel):
    """Attempt with a roll. The model proposes only skill, tier, duration and reason (decisions 10
    and 59); the code works out DC, bonus, possible ticks and minutes. Opens an open roll."""

    model_config = _STRICT

    type: Literal["attempt"] = "attempt"
    skill_id: str = Field(pattern=r"^SKILL-\d{3}$")
    difficulty: DifficultyId
    duration: AttemptDuration
    reason: str = Field(min_length=1, max_length=200)
    gain: Gain | None = None  # stake (decision 231)
    loss: bool = False  # a failure costs money; the code decides how much
    formula_id: str | None = None  # a formula cast with an effect skill (decision 255)
    practice: bool = False  # an exercise is never routine (decision 400)


class Move(BaseModel):
    """Go to a connected place. Names only the target; the duration stands in the content (decision 55)."""

    model_config = _STRICT

    type: Literal["move"] = "move"
    destination_id: str = Field(min_length=1)
    # who comes for the duel fought there: set by the code, no model is shown it (decision 337)
    along: SkipJsonSchema[str | None] = Field(default=None, min_length=1)
    # how they travel and how long the story says it took, in minutes (decision 378): set by the code
    way: SkipJsonSchema[Literal["foot", "cart", "horse", "coach", "ship", "broom"]] = "foot"
    told: SkipJsonSchema[int | None] = Field(default=None, gt=0, le=1_000_000)
    free: SkipJsonSchema[bool] = False  # the ferryman was talked round: a roll won the fare (394), set by the code


class SneakMove(BaseModel):
    """A move right after a successful sneak (decision 256): the curfew patrol has been beaten already; locks still
    hold. Only the code makes it, never a model."""

    model_config = _STRICT

    type: Literal["sneak_move"] = "sneak_move"
    destination_id: str = Field(min_length=1)


class Examine(BaseModel):
    """Examine a wiki page at the place more closely (decisions 64 and 92). Names only the page;
    skill and tier come from the next unknown level of knowledge."""

    model_config = _STRICT

    type: Literal["examine"] = "examine"
    page_id: str = Field(min_length=1)


class Gather(BaseModel):
    """Gather something that occurs here according to the wiki (decision 92). Names only the page;
    the code decides skill, tier and quantity."""

    model_config = _STRICT

    type: Literal["gather"] = "gather"
    page_id: str = Field(min_length=1)


class MeetNpc(BaseModel):
    """Speak to a new NPC (decision 11). The model chooses the template (an NPC type page in the wiki)
    and gives name and description; the code rolls the values. The NPC stands at the character's place."""

    model_config = _STRICT

    type: Literal["meet_npc"] = "meet_npc"
    template_id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    wants: str = Field(default="", max_length=200)  # what they want, one sentence each (decision 197)
    fears: str = Field(default="", max_length=200)
    circle: str | None = None  # a student's Circle, when the story names it (decision 284)
    # decision 293: nobody is born nice by default; a person grown in play has edges like the written ones
    gender: str = Field(default="", max_length=20)
    temperament: str = Field(default="", max_length=200)
    lines: str = Field(default="", max_length=200)
    pull: str = Field(default="", max_length=200)
    origin: str = Field(default="", max_length=80)  # where they come from (decision 371)


class IntroduceNpc(MeetNpc):
    """A person who appears for the first time in the narration (decision 217): like `meet_npc`, but without time of its own;
    comes with the narration, not as a chosen action."""

    type: Literal["introduce_npc"] = "introduce_npc"


class RememberNpc(BaseModel):
    """What happened between the character and an NPC here, and whether their attitude changes by one step
    (decision 197). Comes with the narration; the game master's code decides the allowed direction before."""

    model_config = _STRICT

    type: Literal["remember_npc"] = "remember_npc"
    npc_id: str = Field(min_length=1)
    text: str = Field(default="", max_length=200)
    step: Literal[-1, 0, 1] = 0
    tie: Literal["lover", "affair", "friend", "ally", "rival", "enemy", "none"] | None = None  # what the two have become (401)
    was_here: bool = False  # decision 352: with the character in this turn, before its minutes took one of them elsewhere


class DeepenNpc(BaseModel):
    """A person the character keeps having to do with gets wishes, fears and edges, once (decision 372). Comes from the
    game master's code, not as a chosen action."""

    model_config = _STRICT

    type: Literal["deepen_npc"] = "deepen_npc"
    npc_id: str = Field(min_length=1)
    wants: str = Field(min_length=1, max_length=200)
    fears: str = Field(min_length=1, max_length=200)
    lines: str = Field(min_length=1, max_length=200)
    pull: str = Field(min_length=1, max_length=200)


class KeepSecret(BaseModel):
    """An NPC gets their secret, once and fixed afterwards (decision 239). Comes from the game master's code from the
    second meeting on, not as a chosen action."""

    model_config = _STRICT

    type: Literal["keep_secret"] = "keep_secret"
    npc_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=200)


class NotePlace(BaseModel):
    """An outcome visibly changed the place: a sentence into the place memory (decision 198)."""

    model_config = _STRICT

    type: Literal["note_place"] = "note_place"
    text: str = Field(min_length=1, max_length=200)


class OpenPlace(BaseModel):
    """A small place the story imagined, off a written place (decision 289): `near` names it, None for where the
    character stands. It hangs off that place, a short way away, and from then on is part of the world."""

    model_config = _STRICT

    type: Literal["open_place"] = "open_place"
    name: str = Field(min_length=2, max_length=60)
    description: str = Field(min_length=1, max_length=200)
    near: str | None = None
    # decision 361: so many minutes on foot from there: a place of its own out in the world, not a corner of that one
    minutes: int | None = Field(default=None, ge=1)
    direction: str | None = Field(default=None, max_length=40)


class WakePlaces(BaseModel):
    """Towns of the continent that somebody named (decision 382): from now on the game knows them. No roll, no time."""

    model_config = _STRICT

    type: Literal["wake_places"] = "wake_places"
    places: tuple[Annotated[str, Field(min_length=1, max_length=80)], ...] = Field(min_length=1, max_length=12)


class KeepStory(BaseModel):
    """A storyline the game master began or moved on (decision 361), by its title."""

    model_config = _STRICT

    type: Literal["keep_story"] = "keep_story"
    title: str = Field(min_length=1, max_length=80)
    now: str = Field(min_length=1, max_length=400)
    location_id: str | None = None
    over: bool = False


ConditionKind = Literal["injury", "illness", "drink", "exhaustion", "other"]


class NoteCondition(BaseModel):
    """What a body carries for a while (decision 294): an injury, an illness, drink, exhaustion. For the character
    (npc_id None) or a person here; `by_character`: the character did it, and the person thinks worse of them."""

    model_config = _STRICT

    type: Literal["note_condition"] = "note_condition"
    npc_id: str | None = None
    kind: ConditionKind
    text: str = Field(min_length=1, max_length=120)
    serious: bool = False
    hours: int = Field(ge=1, le=24 * 60)
    by_character: bool = False


class NoteState(BaseModel):
    """Where a person stands now (decision 294): what they are doing, their mood, what is unfinished."""

    model_config = _STRICT

    type: Literal["note_state"] = "note_state"
    npc_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=200)


class NoteDeed(BaseModel):
    """Something the character did that others would talk about (decision 294); those here saw it."""

    model_config = _STRICT

    type: Literal["note_deed"] = "note_deed"
    text: str = Field(min_length=1, max_length=200)


class NoteOffence(BaseModel):
    """Something the character did that the school judges (decision 343); only the code makes it."""

    model_config = _STRICT

    type: Literal["note_offence"] = "note_offence"
    kind: Literal["death", "weapon", "injury", "brawl", "theft"]
    npc_id: str | None = None
    text: str = Field(min_length=1, max_length=200)


class Plead(BaseModel):
    """The character's defence at the hearing (decision 343); only the code makes it."""

    model_config = _STRICT

    type: Literal["plead"] = "plead"


class AskReturn(BaseModel):
    """Someone expelled asks for a new hearing (decision 343)."""

    model_config = _STRICT

    type: Literal["ask_return"] = "ask_return"


class AskFinal(BaseModel):
    """The character asks to be examined for good (decision 392)."""

    model_config = _STRICT

    type: Literal["ask_final"] = "ask_final"


class SitFinal(BaseModel):
    """What the character shows at the final examination (decision 392); only the code makes it, from the player's words."""

    model_config = _STRICT

    type: Literal["sit_final"] = "sit_final"
    skill_id: str = Field(min_length=1)
    formula_id: str | None = None
    cheats: bool = False


class AnswerOffer(BaseModel):
    """What the character says to a power that wants them (decision 392)."""

    model_config = _STRICT

    type: Literal["answer_offer"] = "answer_offer"
    offer_id: int = Field(ge=1)
    answer: Literal["take", "decline", "leave", "pay"]


class SpreadWord(BaseModel):
    """The night (decision 295): what is now said of the character, held by a person, a Circle ("circle:<id>") or
    the whole school ("school"); `teller_id` is the witness who talked."""

    model_config = _STRICT

    type: Literal["spread_word"] = "spread_word"
    holder: str = Field(min_length=1, max_length=80)
    teller_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=200)


class CloseNight(BaseModel):
    """The night has carried on the character's deeds up to this one (decision 295; 0: none) and pressed these
    overdue debts (decision 297)."""

    model_config = _STRICT

    type: Literal["close_night"] = "close_night"
    upto_deed: int = Field(ge=0)
    pressed: tuple[int, ...] = ()
    away: bool | None = None  # decision 298: a night away was answered (True) or the character is back (False)


class Sentence(BaseModel):
    """The watch of the town the character is in sentences them (decision 298): a fine, the stocks or the cell. The
    code clamps it; a fine that cannot be paid is sat out in the cell."""

    model_config = _STRICT

    type: Literal["sentence"] = "sentence"
    penalty: Literal["fine", "stocks", "cell"]
    pennies: int = Field(default=0, ge=0, le=1_000_000)
    hours: int = Field(default=0, ge=0, le=10_000)
    reason: str = Field(min_length=1, max_length=120)


class BorrowMoney(BaseModel):
    """The character borrows from a person here (decision 297): `owed` is what they must pay back by `due_day`."""

    model_config = _STRICT

    type: Literal["borrow_money"] = "borrow_money"
    npc_id: str = Field(min_length=1)
    pennies: int = Field(gt=0, le=1_000_000)
    owed: int = Field(gt=0, le=3_000_000)
    due_day: int = Field(ge=1)
    terms: str = Field(default="", max_length=120)
    paid: bool = False  # the money already moved (a roll's stake); only the debt is kept


class KeepLore(BaseModel):
    """A small truth of the world the story set down (decision 289): a custom, a feature of a place, a rule of the
    house. Kept for the whole game and found again when its subject comes up."""

    model_config = _STRICT

    type: Literal["keep_lore"] = "keep_lore"
    about: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=200)


class Talk(BaseModel):
    """Talk to a known NPC at the same place. The model narrates what is said."""

    model_config = _STRICT

    type: Literal["talk"] = "talk"
    npc_id: str = Field(min_length=1)


class RecordFact(BaseModel):
    """A soft fact of the campaign (decisions 8 and 107): what the character has learned.
    A rumour (`rumor`) is not true just because someone says it. Hard state stays untouched."""

    model_config = _STRICT

    type: Literal["record_fact"] = "record_fact"
    kind: Literal["fact", "rumor"] = "fact"
    text: str = Field(min_length=1, max_length=300)
    subject: str | None = Field(default=None, min_length=1, max_length=80)
    source_npc_id: str | None = Field(default=None, min_length=1)


class CreatePage(BaseModel):
    """A new campaign page in the wiki (decisions 91 and 108). The model chooses a page template and
    writes title and text; the code sets hard fields (occurrence, value) from the template."""

    model_config = _STRICT

    type: Literal["create_page"] = "create_page"
    template: str = Field(min_length=1)
    title: str = Field(min_length=1, max_length=80)
    text: str = Field(min_length=1, max_length=1500)


class Contest(BaseModel):
    """Contest against an NPC at the place (MECH-05, decision 63). The model names skill, NPC, duration
    and reason; the code takes the opposing skill from the table of pairs, and the NPC rolls when it opens."""

    model_config = _STRICT

    type: Literal["contest"] = "contest"
    skill_id: str = Field(pattern=r"^SKILL-\d{3}$")
    npc_id: str = Field(min_length=1)
    duration: AttemptDuration
    reason: str = Field(min_length=1, max_length=200)
    gain: Gain | None = None  # stake (decision 231)
    loss: bool = False


class Sleep(BaseModel):
    """Sleep until the morning; the code decides the duration (decision 12)."""

    model_config = _STRICT

    type: Literal["sleep"] = "sleep"


class RaiseAttribute(BaseModel):
    """Spend attribute points from the pool (decision 49). No roll, no time."""

    model_config = _STRICT

    type: Literal["raise_attribute"] = "raise_attribute"
    attribute: AttributeId
    points: int = Field(default=1, ge=1, le=20)


class GiveMoney(BaseModel):
    """Give money or pay (decision 220): a tip, a bribe, a bed. The player names the amount,
    the code takes it off and gives it to the NPC, if one here is named. No roll, no time."""

    model_config = _STRICT

    type: Literal["give_money"] = "give_money"
    pennies: int = Field(gt=0, le=1_000_000)
    npc_id: str | None = Field(default=None, min_length=1)
    reason: str = Field(min_length=1, max_length=120)


class BuyItem(BaseModel):
    """The character buys something (decision 335): the money goes and the thing is in the pack, both or neither. `npc_id`
    is the seller when the game knows them; `pennies` is the price of all of it."""

    model_config = _STRICT

    type: Literal["buy_item"] = "buy_item"
    item: str = Field(min_length=1, max_length=60)
    quantity: int = Field(default=1, ge=1, le=100)
    pennies: int = Field(gt=0, le=1_000_000)
    npc_id: str | None = Field(default=None, min_length=1)


class PickUp(BaseModel):
    """The character pockets a trifle that lies about outdoors (decision 348): a pebble, a feather. Worth a Pfennig at
    most; whatever is worth more, or stands in somebody's house, is won by a roll."""

    model_config = _STRICT

    type: Literal["pick_up"] = "pick_up"
    item: str = Field(min_length=1, max_length=60)
    worth: int = Field(default=1, ge=1, le=10)  # Pfennig: a crust from "the baker", who has no name, is worth a little more (394)


class EarnWage(BaseModel):
    """Pay for work, or for a thing sold (decision 360, replaces 355). The game master names the sum; the code keeps it to
    the payer's purse, or for someone without a name to the two touchstones of the price list."""

    model_config = _STRICT

    type: Literal["earn_wage"] = "earn_wage"
    pennies: int = Field(ge=0, le=10_000_000)
    minutes: int = Field(default=60, ge=1, le=1_000_000)  # how long the work took; weeks of it, where they passed at once (393)
    npc_id: str | None = None  # who pays, when the game knows them
    sold: str | None = None  # the item this is the price of; null: work
    quantity: int = Field(default=1, ge=1, le=100)
    reason: str = Field(default="", max_length=120)


class MarkScarcity(BaseModel):
    """Told scarcity (decision 123): something that occurs here is scarce or wholly gone, for a time.
    The model can only make things harder with it, never easier."""

    model_config = _STRICT

    type: Literal["mark_scarcity"] = "mark_scarcity"
    page_id: str = Field(min_length=1)
    level: Literal["scarce", "gone"]
    duration: Literal["day", "week", "month"]
    reason: str = Field(min_length=1, max_length=200)


class PassTime(BaseModel):
    """Time passes without anything else happening: talk, waiting, a lesson listened to (decision 254)."""

    model_config = _STRICT

    type: Literal["pass_time"] = "pass_time"
    # under a day: the code computes the minutes, never the model (measured by the long-run harness: "until 21:00"
    # at 03:50 crashed the turn at the old cap of 16 hours, decision 263)
    minutes: int = Field(gt=0, lt=24 * 60)
    talking: tuple[str, ...] = ()  # who speaks in the story of this turn: they do not walk off in mid-sentence (398)


class LetPass(BaseModel):
    """Days or weeks pass at once, because the player's words say so (decision 393). The code reckons what they bring and
    stops where something needs the player."""

    model_config = _STRICT

    type: Literal["let_pass"] = "let_pass"
    until_day: int = Field(ge=2, le=1_000_000)  # it ends on the morning of this day
    effort: Literal["study", "usual", "idle"] = "usual"
    attends: bool = True  # goes to the lessons, where there are any
    skill: str | None = None  # what they practise in the evenings
    through: bool = False  # nothing stops it: what is on is missed


class JoinCircle(BaseModel):
    """The character joins a Circle of the academy, once (decision 254). The player chooses at the Trial."""

    model_config = _STRICT

    type: Literal["join_circle"] = "join_circle"
    circle_id: str = Field(min_length=1)


class GivePoints(BaseModel):
    """A teacher or prefect here awards or takes Circle points for the character's Circle (decision 256)."""

    model_config = _STRICT

    type: Literal["give_points"] = "give_points"
    npc_id: str = Field(min_length=1)
    points: int = Field(ge=-100, le=100)
    reason: str = Field(min_length=1, max_length=120)


class Appoint(BaseModel):
    """The character agrees to meet someone at a place and time (decision 265). `start`: minutes after midnight."""

    model_config = _STRICT

    type: Literal["appoint"] = "appoint"
    npc_id: str | None = None
    location_id: str = Field(min_length=1)
    day: int = Field(ge=1)
    start: int = Field(ge=0, le=24 * 60 - 1)
    what: str = Field(min_length=1, max_length=120)


class ChangeThread(BaseModel):
    """The character's own action changes how a hidden thread goes (decision 267)."""

    model_config = _STRICT

    type: Literal["change_thread"] = "change_thread"
    thread: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=300)


RealmMatter = Literal["harvest", "order", "treasury", "hold", "peace", "ruler"]
Reach = Literal["village", "town", "realm"]


class MoveRealm(BaseModel):
    """What the character did changes how a realm stands (decision 388). `dc` and `won` are the roll it hung on; how far it goes the
    code reckons."""

    model_config = _STRICT

    type: Literal["move_realm"] = "move_realm"
    realm: str = Field(min_length=1)
    other: str = ""  # the second realm, for "peace"
    what: RealmMatter
    better: bool = True
    reach: Reach = "village"
    fate: Literal["dead", "driven_out", "gave_up"] = "driven_out"  # for "ruler"
    next: str = Field(default="", max_length=80)  # who rules then; empty: whoever follows
    why: str = Field(min_length=1, max_length=240)
    known: bool = True
    dc: int | None = Field(default=None, ge=1)
    won: bool = False
    critical: bool = False


class Decree(BaseModel):
    """The character decides something for the realm they rule (decision 391). `helps` and `costs` say for whom; how far it goes the code
    reckons. "purse": they take money for themselves."""

    model_config = _STRICT

    type: Literal["decree"] = "decree"
    realm: str = Field(min_length=1)
    helps: Literal["harvest", "order", "treasury", "hold", "peace", "war", "purse"]
    costs: Literal["harvest", "order", "treasury", "hold"] | None = None
    other: str = ""  # the second realm, for "peace" and "war"
    lasts: bool = False
    pennies: int = Field(default=0, ge=0, le=100_000_000)  # for "purse"
    text: str = Field(min_length=1, max_length=240)


class RepealDecree(BaseModel):
    """A standing decree is taken back (decision 391)."""

    model_config = _STRICT

    type: Literal["repeal_decree"] = "repeal_decree"
    realm: str = Field(min_length=1)
    number: int = Field(ge=1)


class Abdicate(BaseModel):
    """The character gives up the rule over a realm (decision 391)."""

    model_config = _STRICT

    type: Literal["abdicate"] = "abdicate"
    realm: str = Field(min_length=1)
    to: str = Field(default="", max_length=80)  # empty: whoever comes next


class LoseNpc(BaseModel):
    """Someone dies or vanishes as the price of the character's failure (decision 282)."""

    model_config = _STRICT

    type: Literal["lose_npc"] = "lose_npc"
    npc_id: str = Field(min_length=1)
    how: Literal["dead", "vanished"]
    why: str = Field(min_length=1, max_length=200)


class FindNpc(BaseModel):
    """A vanished person is found again, as the win of a roll (decision 284)."""

    model_config = _STRICT

    type: Literal["find_npc"] = "find_npc"
    npc_id: str = Field(min_length=1)
    why: str = Field(min_length=1, max_length=200)


class Duel(BaseModel):
    """A duel begins with someone here, or (no npc_id) the character yields (decision 268)."""

    model_config = _STRICT

    type: Literal["duel"] = "duel"
    npc_id: str | None = None


class LearnFormula(BaseModel):
    """The character learns a formula that a lesson here or a book here teaches (decision 255)."""

    model_config = _STRICT

    type: Literal["learn_formula"] = "learn_formula"
    formula_id: str = Field(min_length=1)


class JoinNpc(BaseModel):
    """An NPC here comes along with the character until it leaves (decision 252). No roll, no time."""

    model_config = _STRICT

    type: Literal["join_npc"] = "join_npc"
    npc_id: str = Field(min_length=1)


class LeaveNpc(BaseModel):
    """A companion stays behind (decision 252)."""

    model_config = _STRICT

    type: Literal["leave_npc"] = "leave_npc"
    npc_id: str = Field(min_length=1)


class ReceiveGift(BaseModel):
    """An NPC here gives the character money or a thing without a roll (decision 252). The world laws trim it: at
    most what the NPC has and at most GIFT_CAP; the code decides the amount, the model's number is an upper bound."""

    model_config = _STRICT

    type: Literal["receive_gift"] = "receive_gift"
    npc_id: str = Field(min_length=1)
    kind: Literal["money", "item"] = "money"
    item: str | None = Field(default=None, min_length=1, max_length=60)
    pennies: int = Field(default=0, ge=0, le=1_000_000)
    reason: str = Field(min_length=1, max_length=120)


class GiveItem(BaseModel):
    """The character hands over or leaves a thing it carries (decision 252); to an NPC here or to no one."""

    model_config = _STRICT

    type: Literal["give_item"] = "give_item"
    item_id: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1, le=100)
    npc_id: str | None = Field(default=None, min_length=1)
    reason: str = Field(min_length=1, max_length=120)


class SubmitRoll(BaseModel):
    """The player types in the result of their real d20."""

    model_config = _STRICT

    type: Literal["submit_roll"] = "submit_roll"
    value: int = Field(ge=1, le=20, strict=True)
    way: Way = "plain"  # how the character goes about it (decision 389)
    charge: int = Field(default=0, ge=0, le=9)  # magic: so much more than it needs
    hold: bool = False  # the storyteller says afterwards how much was learned, with Grow (decision 400)


class Grow(BaseModel):
    """The character has learned something (decision 400): from the check `roll` (the request of the die), worth what it was worth
    when it opened, or without one, from a lesson or something shown. The storyteller says how much, the code reckons it."""

    model_config = _STRICT

    type: Literal["grow"] = "grow"
    skill_id: str = Field(pattern=r"^SKILL-\d{3}$")
    much: Growth = "step"
    roll: str | None = None
    why: str = Field(default="", max_length=200)


class Milestone(BaseModel):
    """Something truly great is behind the character: a level of its own, beside those from skills (decision 400)."""

    model_config = _STRICT

    type: Literal["milestone"] = "milestone"
    why: str = Field(min_length=1, max_length=200)


Action = Annotated[
    NoteOffence | Plead | AskReturn | AskFinal | SitFinal | AnswerOffer |
    SubmitQuestItems
    | AttemptAction
    | SubmitRoll
    | Move
    | Examine
    | Gather
    | MeetNpc
    | IntroduceNpc
    | Talk
    | RecordFact
    | CreatePage
    | Contest
    | Sleep
    | MarkScarcity
    | RaiseAttribute
    | GiveMoney
    | RememberNpc
    | NotePlace
    | KeepSecret
    | DeepenNpc
    | JoinNpc
    | LeaveNpc
    | ReceiveGift
    | GiveItem
    | JoinCircle
    | LearnFormula
    | GivePoints
    | Appoint
    | ChangeThread
    | LoseNpc
    | MoveRealm
    | Decree
    | RepealDecree
    | Abdicate
    | FindNpc
    | Duel
    | SneakMove
    | PassTime
    | LetPass
    | Grow
    | Milestone
    | OpenPlace
    | WakePlaces
    | KeepLore
    | KeepStory
    | NoteCondition
    | NoteState
    | NoteDeed
    | SpreadWord
    | CloseNight
    | BorrowMoney
    | BuyItem
    | PickUp
    | EarnWage
    | Sentence,
    Field(discriminator="type"),
]
ACTIONS = TypeAdapter(Action)


# --- Effects: the smallest changes to hard state, only apply.py applies them ---


class RemoveItems(BaseModel):
    model_config = _STRICT

    type: Literal["remove_items"] = "remove_items"
    item_id: str = Field(min_length=1)
    quantity: int = Field(gt=0)


class LoseKeepsake(BaseModel):
    """The keepsake from the character's own story is given away or left behind (decision 397)."""

    model_config = _STRICT

    type: Literal["lose_keepsake"] = "lose_keepsake"
    item: str = Field(min_length=1)


class AddItems(BaseModel):
    model_config = _STRICT

    type: Literal["add_items"] = "add_items"
    item_id: str = Field(min_length=1)
    quantity: int = Field(gt=0)


class AddMoney(BaseModel):
    model_config = _STRICT

    type: Literal["add_money"] = "add_money"
    pennies: int = Field(gt=0)


class PayMoney(BaseModel):
    """Money leaves the character, to an NPC or to nobody known."""

    model_config = _STRICT

    type: Literal["pay_money"] = "pay_money"
    pennies: int = Field(gt=0)
    npc_id: str | None = None


class TakeFromNpc(BaseModel):
    """An NPC's purse gets lighter by this value: money or a ware they give away (law of source)."""

    model_config = _STRICT

    type: Literal["take_from_npc"] = "take_from_npc"
    npc_id: str = Field(min_length=1)
    pennies: int = Field(gt=0)


class SetQuestStatus(BaseModel):
    model_config = _STRICT

    type: Literal["set_quest_status"] = "set_quest_status"
    quest_id: str = Field(min_length=1)
    status: Literal["active", "completed"]


class AdvanceTime(BaseModel):
    model_config = _STRICT

    type: Literal["advance_time"] = "advance_time"
    minutes: int = Field(gt=0)


class EnterLocation(BaseModel):
    """The character arrives at a place. `arrived_at` (game minute of arrival) begins a new scene."""

    model_config = _STRICT

    type: Literal["enter_location"] = "enter_location"
    location_id: str = Field(min_length=1)
    arrived_at: int = Field(ge=0)


class LearnKnowledge(BaseModel):
    """The character knows this level of the page now, for good (decision 64).
    `dc`: as the consequence of a roll the level counts only if the total reaches it."""

    model_config = _STRICT

    type: Literal["learn_knowledge"] = "learn_knowledge"
    page_id: str = Field(min_length=1)
    skill_id: str = Field(min_length=1)
    difficulty: DifficultyId
    dc: int = Field(gt=0)


class CreateNpc(BaseModel):
    """An NPC comes to be, with the values the code rolled from the template."""

    model_config = _STRICT

    type: Literal["create_npc"] = "create_npc"
    npc_id: str = Field(min_length=1)
    template_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    attributes: dict[str, int]
    skills: dict[str, int]
    money_pennies: int = Field(ge=0)
    wants: str = ""
    fears: str = ""
    role: Literal["teacher", "student", "staff"] | None = None  # decision 284
    home: str | None = None
    circle: str | None = None
    edges: str = Field(default="", max_length=600)  # decision 293
    origin: str = Field(default="", max_length=80)  # decision 371


class SetDepth(BaseModel):
    """What a person met in play turned out to be like (decision 372)."""

    model_config = _STRICT

    type: Literal["set_depth"] = "set_depth"
    npc_id: str = Field(min_length=1)
    wants: str = Field(min_length=1, max_length=200)
    fears: str = Field(min_length=1, max_length=200)
    edges: str = Field(min_length=1, max_length=600)


class SetBond(BaseModel):
    """The NPC's attitude to the acting character (absolute, -2 to 2) and, if not empty, a line of memory."""

    model_config = _STRICT

    type: Literal["set_bond"] = "set_bond"
    npc_id: str = Field(min_length=1)
    attitude: int = Field(ge=-2, le=2)
    text: str = ""
    tie: Literal["lover", "affair", "friend", "ally", "rival", "enemy", "none"] | None = None  # None: as it was (decision 401)


class SetSecret(BaseModel):
    model_config = _STRICT

    type: Literal["set_secret"] = "set_secret"
    npc_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=200)


class AddPlaceMemory(BaseModel):
    model_config = _STRICT

    type: Literal["add_place_memory"] = "add_place_memory"
    location_id: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=200)


class AddPlace(BaseModel):
    """A place grown in play (decision 289)."""

    model_config = _STRICT

    type: Literal["add_place"] = "add_place"
    location_id: str = Field(min_length=1)
    parent_id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    x: int | None = None  # decision 361: with a point of its own it is a place out in the world
    y: int | None = None


class AddWay(BaseModel):
    """A way between a founded place and another (decision 361)."""

    model_config = _STRICT

    type: Literal["add_way"] = "add_way"
    a: str = Field(min_length=1)
    b: str = Field(min_length=1)
    minutes: int = Field(gt=0)


class SetStory(BaseModel):
    """A storyline as it stands now (decision 361)."""

    model_config = _STRICT

    type: Literal["set_story"] = "set_story"
    story_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    now: str = Field(min_length=1)
    location_id: str | None = None
    over: bool = False


class AddCondition(BaseModel):
    """A condition (decision 294): `npc_id` None is the character."""

    model_config = _STRICT

    type: Literal["add_condition"] = "add_condition"
    npc_id: str | None = None
    kind: ConditionKind
    text: str = Field(min_length=1)
    serious: bool = False
    since: int = Field(ge=0)
    until: int = Field(ge=0)
    instead: bool = False  # in place of what holds of the same kind: tired and more tired is one state (decision 402)


class SetNpcState(BaseModel):
    """A person's current state (decision 294)."""

    model_config = _STRICT

    type: Literal["set_npc_state"] = "set_npc_state"
    npc_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    at: int = Field(ge=0)


class AddDeed(BaseModel):
    """A deed of the character and who saw it (decision 294)."""

    model_config = _STRICT

    type: Literal["add_deed"] = "add_deed"
    text: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    witnesses: tuple[str, ...] = ()
    at: int = Field(ge=0)


class AddWord(BaseModel):
    """Reputation (decision 295)."""

    model_config = _STRICT

    type: Literal["add_word"] = "add_word"
    holder: str = Field(min_length=1)
    teller_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    at: int = Field(ge=0)


class MarkSpread(BaseModel):
    """Deeds up to this one have been carried on (decision 295), these debts pressed (decision 297)."""

    model_config = _STRICT

    type: Literal["mark_spread"] = "mark_spread"
    upto_deed: int = Field(ge=0)
    pressed: tuple[int, ...] = ()
    away: bool | None = None  # decision 298


class AddDebt(BaseModel):
    """A debt to a person (decision 297)."""

    model_config = _STRICT

    type: Literal["add_debt"] = "add_debt"
    npc_id: str = Field(min_length=1)
    lent: int = Field(gt=0)
    owed: int = Field(gt=0)
    due_day: int = Field(ge=1)
    terms: str = ""
    at: int = Field(ge=0)


class ReduceDebt(BaseModel):
    """Money paid to a lender counts against what the character owes them, oldest debt first (decision 297)."""

    model_config = _STRICT

    type: Literal["reduce_debt"] = "reduce_debt"
    npc_id: str = Field(min_length=1)
    pennies: int = Field(gt=0)


class AddLore(BaseModel):
    """A line of lore (decision 289)."""

    model_config = _STRICT

    type: Literal["add_lore"] = "add_lore"
    about: str = Field(min_length=1)
    text: str = Field(min_length=1)


class AddFact(BaseModel):
    """A soft fact the character knows."""

    model_config = _STRICT

    type: Literal["add_fact"] = "add_fact"
    kind: Literal["fact", "rumor"]
    text: str = Field(min_length=1)
    subject: str | None = None
    source_npc_id: str | None = None


class CreateCampaignPage(BaseModel):
    """A campaign page with the fields the code set from the page template."""

    model_config = _STRICT

    type: Literal["create_campaign_page"] = "create_campaign_page"
    page_id: str = Field(min_length=1)
    template: str = Field(min_length=1)
    page_type: str = Field(min_length=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    where: str | None = None  # page of the place where it occurs
    frequency: Frequency | None = None
    value_pennies: int | None = Field(default=None, ge=0)
    gather_skill: str | None = None


class PlayerDay(BaseModel):
    """What the change of day brings a character: ration eaten or not, hunger afterwards."""

    model_config = _STRICT

    player_id: str = Field(min_length=1)
    ate: bool
    hunger: int = Field(ge=0, le=4)
    allowance: int = Field(default=0, ge=0)  # money from home at the start of the week (decision 297)


class RulerNow(BaseModel):
    model_config = _STRICT

    name: str = Field(min_length=1, max_length=80)
    age: int = Field(ge=0)
    since: int = Field(ge=1)


class HappeningNow(BaseModel):
    model_config = _STRICT

    kind: str = Field(min_length=1)
    realm: str = Field(min_length=1)
    other: str = ""
    day: int = Field(ge=1)
    ended: int | None = None
    who: str = ""


class DeedNow(BaseModel):
    """What the character did to a realm (decision 388)."""

    model_config = _STRICT

    day: int = Field(ge=1)
    realm: str = Field(min_length=1)
    what: RealmMatter
    shift: int = Field(ge=-100, le=100)
    reach: Reach
    text: str = Field(min_length=1, max_length=240)
    other: str = ""
    known: bool = True


class StandingNow(BaseModel):
    """A decree that stands until it is taken back (decision 391)."""

    model_config = _STRICT

    realm: str = Field(min_length=1)
    helps: Literal["harvest", "order", "treasury", "hold", "peace"]
    costs: Literal["harvest", "order", "treasury", "hold"]
    text: str = Field(min_length=1, max_length=240)
    since: int = Field(ge=1)
    other: str = ""


class WorldDrift(BaseModel):
    """A step of the drifting world (decision 386): what of it changed."""

    model_config = _STRICT

    values: dict[str, int] = {}
    rulers: dict[str, RulerNow] = {}
    happenings: tuple[HappeningNow, ...] = ()
    deeds: tuple[DeedNow, ...] = ()
    decrees: tuple[StandingNow, ...] = ()
    ended: tuple[StandingNow, ...] = ()


class SetRealms(BaseModel):
    """The realms after what the character did (decision 388), and what people will say of it."""

    model_config = _STRICT

    type: Literal["set_realms"] = "set_realms"
    world: WorldDrift
    said: tuple[str, ...] = ()
    decreed: bool = False  # by the character who rules there (391)


class DayChange(BaseModel):
    """Midnight (decisions 57 and 101): a new day, its weather, ration or hunger for every character."""

    model_config = _STRICT

    type: Literal["day_change"] = "day_change"
    day: int = Field(ge=2)
    weather_roll: int = Field(ge=1, le=20)
    weather: str = Field(min_length=1)
    players: tuple[PlayerDay, ...] = ()
    purses: dict[str, int] = {}  # what people of the cast have again at the start of the week (decision 321)
    points: dict[str, int] = {}  # Circle points the other students won that day (decision 256)
    cup_year: int | None = None  # a new school year begins: the Cup of this year is awarded and reset (decision 266)
    cup_winner: str | None = None
    world: WorldDrift | None = None  # once a game week the realms move (decision 386)


class Rest(BaseModel):
    """After sleep: levels of exhaustion left and the time of waking."""

    model_config = _STRICT

    type: Literal["rest"] = "rest"
    debt: int = Field(ge=0, le=4)
    awake_since: int = Field(ge=0)


class Wear(BaseModel):
    """Everything given at a roll (decision 389): tired as if awake so much longer."""

    model_config = _STRICT

    type: Literal["wear"] = "wear"
    minutes: int = Field(gt=0)


class AddScarcity(BaseModel):
    model_config = _STRICT

    type: Literal["add_scarcity"] = "add_scarcity"
    location_page: str = Field(min_length=1)
    page_id: str = Field(min_length=1)
    level: Literal["scarce", "gone"]
    until: int = Field(ge=0)  # game minute from which it no longer counts
    reason: str = Field(min_length=1)


class AwardPoints(BaseModel):
    """Circle points (decision 256): won or lost for a Circle, with the reason for the story."""

    model_config = _STRICT

    type: Literal["award_points"] = "award_points"
    circle_id: str = Field(min_length=1)
    points: int
    reason: str = ""


class AddAppointment(BaseModel):
    """An appointment or a detention goes into the character's calendar (decision 265)."""

    model_config = _STRICT

    type: Literal["add_appointment"] = "add_appointment"
    npc_id: str | None = None
    location_id: str = Field(min_length=1)
    day: int = Field(ge=1)
    start: int = Field(ge=0, le=24 * 60 - 1)
    what: str = Field(min_length=1, max_length=120)
    kind: Literal["meeting", "detention", "hearing", "final"] = "meeting"


class SetAppointment(BaseModel):
    """An appointment was kept or missed (decision 265)."""

    model_config = _STRICT

    type: Literal["set_appointment"] = "set_appointment"
    appointment_id: int
    status: Literal["kept", "missed"]
    what: str = ""


class AddMark(BaseModel):
    """A mark (decision 266): a roll in class or exam, or attendance."""

    model_config = _STRICT

    type: Literal["add_mark"] = "add_mark"
    subject: str = Field(min_length=1)
    day: int = Field(ge=1)
    kind: Literal["class", "exam", "present", "absent"]
    score: int = Field(default=0, ge=0, le=4)


class WeeksPassed(BaseModel):
    """What a stretch of time that passed at once has brought (decision 393). Written into the turn only, for whoever tells it:
    everything that counts are effects of their own."""

    model_config = _STRICT

    type: Literal["weeks_passed"] = "weeks_passed"
    since: int = Field(ge=1)
    day: int = Field(ge=1)
    asked: int = Field(ge=1)  # the day the player's words meant
    why: str = ""  # what stopped it before that
    lessons: int = 0
    called: int = 0  # how often they were called on or examined
    cut: int = 0
    better: tuple[str, ...] = ()  # names of the skills that have grown, what they practised first


class SetThreadOutcome(BaseModel):
    """A hidden thread takes the character's outcome (decision 267)."""

    model_config = _STRICT

    type: Literal["set_thread_outcome"] = "set_thread_outcome"
    thread: str = Field(min_length=1)
    day: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=300)


class SetNpcGone(BaseModel):
    """Someone is dead or vanished (decision 282): out of every scene and every timetable."""

    model_config = _STRICT

    type: Literal["set_npc_gone"] = "set_npc_gone"
    npc_id: str = Field(min_length=1)
    how: Literal["dead", "vanished"]
    why: str = Field(min_length=1, max_length=200)


class SetNpcBack(BaseModel):
    """A vanished person is back, where the character found them (decision 284)."""

    model_config = _STRICT

    type: Literal["set_npc_back"] = "set_npc_back"
    npc_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)


class AddTalk(BaseModel):
    """Something the castle talks about (decision 267)."""

    model_config = _STRICT

    type: Literal["add_talk"] = "add_talk"
    day: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=300)


class SetDuel(BaseModel):
    """The duel's score, or its end (decision 268)."""

    model_config = _STRICT

    type: Literal["set_duel"] = "set_duel"
    npc_id: str = Field(min_length=1)
    wins: int = Field(default=0, ge=0, le=2)
    losses: int = Field(default=0, ge=0, le=2)
    over: bool = False


class AddCharge(BaseModel):
    """A deed the school knows of (decision 343)."""

    model_config = _STRICT

    type: Literal["add_charge"] = "add_charge"
    kind: Literal["death", "weapon", "injury", "brawl", "theft"]
    npc_id: str | None = None
    text: str = Field(min_length=1, max_length=200)
    witnesses: tuple[str, ...] = ()
    at: int = Field(ge=0)
    status: Literal["known", "called"]


class CloseCharges(BaseModel):
    """The verdict on every charge that was called (decision 343)."""

    model_config = _STRICT

    type: Literal["close_charges"] = "close_charges"
    verdict: Literal["acquitted", "probation", "expelled"]


class ReopenCharges(BaseModel):
    """What the character was expelled for is heard again (decision 343)."""

    model_config = _STRICT

    type: Literal["reopen_charges"] = "reopen_charges"


class SetStanding(BaseModel):
    """What the character is at the school (decision 343)."""

    model_config = _STRICT

    type: Literal["set_standing"] = "set_standing"
    standing: Literal["probation", "expelled", "graduate"]
    day: int = Field(ge=1)
    until_day: int | None = None  # the last day of a probation; for a graduate the last day of their bed and board


class CloseFinal(BaseModel):
    """How the final examination ended (decision 392)."""

    model_config = _STRICT

    type: Literal["close_final"] = "close_final"
    result: Literal["distinction", "passed", "failed"]
    day: int = Field(ge=1)
    again_day: int | None = None  # after a failure: not before this day


class OfferNow(BaseModel):
    """A letter from a power that wants the character, as it will arrive (decision 392)."""

    model_config = _STRICT

    power: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=60)
    place: str = Field(max_length=80)
    post: str = Field(min_length=1, max_length=240)
    asks: str = Field(max_length=240)
    why: str = Field(max_length=240)
    claim: int = Field(default=0, ge=0)  # Pfennig it paid for the character and wants back if they do not come
    day: int = Field(ge=1)
    until_day: int | None = None


class AddOffers(BaseModel):
    model_config = _STRICT

    type: Literal["add_offers"] = "add_offers"
    offers: tuple[OfferNow, ...] = Field(min_length=1)


class SetOffer(BaseModel):
    model_config = _STRICT

    type: Literal["set_offer"] = "set_offer"
    offer_id: int = Field(ge=1)
    status: Literal["taken", "declined", "left", "settled"]
    day: int = Field(ge=1)


class SetDemerits(BaseModel):
    """Demerits toward the next detention (decision 265), absolute."""

    model_config = _STRICT

    type: Literal["set_demerits"] = "set_demerits"
    demerits: int = Field(ge=0)


class Unlock(BaseModel):
    """A locked place is open for good in this campaign (decision 256)."""

    model_config = _STRICT

    type: Literal["unlock"] = "unlock"
    location_id: str = Field(min_length=1)


class Stake(BaseModel):
    """A part of the stake (decision 231): counts only for these outcomes. The player sees `label` before the
    roll; the values are trimmed when it opens."""

    model_config = _STRICT

    type: Literal["stake"] = "stake"
    outcomes: tuple[Outcome, ...]
    effects: tuple[Annotated[AddMoney | PayMoney | AddItems | CreateCampaignPage | TakeFromNpc | EnterLocation | AwardPoints
                             | Unlock | CloseCharges | SetStanding | CloseFinal, Field(discriminator="type")], ...]
    label: str = Field(min_length=1)

    def line(self) -> str:
        if "failure" in self.outcomes:
            return f"On failure: {self.label}"
        if self.outcomes == ("critical_success",):
            return f"On a critical success, also: {self.label}"
        if self.outcomes == ("near_miss",):
            return f"On a near miss: {self.label}"
        return f"On success: {self.label}"


# What an outcome does; fixed when opened, applied at the roll (decision 61). Without `Stake` only on success.
RollConsequence = Annotated[AddItems | LearnKnowledge | Stake, Field(discriminator="type")]
CONSEQUENCES = TypeAdapter(tuple[RollConsequence, ...])


class NpcRoll(BaseModel):
    """The NPC's roll in a contest. Its total is the DC (decision 63)."""

    model_config = _STRICT

    npc_id: str = Field(min_length=1)
    skill_id: str = Field(min_length=1)
    die: int = Field(ge=1, le=20)
    bonus: int
    total: int


class Cast(BaseModel):
    """Magic in a check (decision 255): what it draws and the code's d20 for a storm-burn, thrown when the check opens
    like an NPC's roll. Without `formula_id` the character draws raw."""

    model_config = _STRICT

    formula_id: str | None = None
    cost: int = Field(ge=1)
    burn_die: int = Field(ge=1, le=20)


class OpenRoll(BaseModel):
    """Opens the open roll. The values count for the roll exactly as shown to the player.

    `minutes` are credited at the roll, `scene` is the scene when it opened (decisions 58, 59).
    `on_success` are the consequences of a success, with everything the code rolled for them (decision 61).
    """

    model_config = _STRICT

    type: Literal["open_roll"] = "open_roll"
    skill_id: str = Field(min_length=1)
    difficulty: DifficultyId
    dc: int = Field(gt=0)
    bonus: int
    ticks_on_success: int = Field(ge=0)
    reason: str = Field(min_length=1)
    minutes: int = Field(gt=0)
    scene: int = Field(ge=0)
    on_success: tuple[RollConsequence, ...] = ()
    npc_roll: NpcRoll | None = None  # only in a contest
    cast: Cast | None = None  # magic: charge and storm-burn are settled at the roll (decision 255)


class ClearOpenRoll(BaseModel):
    model_config = _STRICT

    type: Literal["clear_open_roll"] = "clear_open_roll"


class AdjustSkill(BaseModel):
    """A change to a skill: `points` skill points more (they count as raises),
    `ticks` added to the ticks (can be negative: a raise uses ticks up)."""

    model_config = _STRICT

    type: Literal["adjust_skill"] = "adjust_skill"
    skill_id: str = Field(min_length=1)
    points: int = Field(ge=0)
    ticks: int
    gained: int = 0  # for the line under the story (decision 400): the experience, and where the skill stands after it
    value: int | None = None
    now: int = 0


class MarkSkillScene(BaseModel):
    """The skill brought ticks in the scene `scene`; there are no more there (decision 53)."""

    model_config = _STRICT

    type: Literal["mark_skill_scene"] = "mark_skill_scene"
    skill_id: str = Field(min_length=1)
    scene: int = Field(ge=0)


class GrantAttributePoints(BaseModel):
    model_config = _STRICT

    type: Literal["grant_attribute_points"] = "grant_attribute_points"
    points: int = Field(gt=0)


class SetMilestone(BaseModel):
    """One milestone more, reached at this game minute (decision 400)."""

    model_config = _STRICT

    type: Literal["set_milestone"] = "set_milestone"
    at: int = Field(ge=0)
    why: str = Field(min_length=1, max_length=200)


class SetFollows(BaseModel):
    """An NPC starts or stops accompanying the acting character (decision 252)."""

    model_config = _STRICT

    type: Literal["set_follows"] = "set_follows"
    npc_id: str = Field(min_length=1)
    follows: bool


class SetCircle(BaseModel):
    """The character's Circle (decision 254)."""

    model_config = _STRICT

    type: Literal["set_circle"] = "set_circle"
    circle_id: str = Field(min_length=1)


class MoveNpc(BaseModel):
    """A companion arrives with the character (decision 252), or the timetable moves a member of the cast (254)."""

    model_config = _STRICT

    type: Literal["move_npc"] = "move_npc"
    npc_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)


class SetCharge(BaseModel):
    """The character's charge as of game minute `at` (decision 255); it comes back by itself from there."""

    model_config = _STRICT

    type: Literal["set_charge"] = "set_charge"
    charge: int = Field(ge=0)
    at: int = Field(ge=0)


class SetBurn(BaseModel):
    """Storm-burn (decision 255): `malus` on all checks until the next night's sleep, `marks` new frost-marks.
    `label` is the table row, for the story."""

    model_config = _STRICT

    type: Literal["set_burn"] = "set_burn"
    malus: int = Field(ge=0, le=6)
    marks: int = Field(default=0, ge=0)
    label: str = ""


class LowerAttribute(BaseModel):
    """An attribute lost for good (storm-burn); never below 1."""

    model_config = _STRICT

    type: Literal["lower_attribute"] = "lower_attribute"
    attribute: AttributeId
    points: int = Field(gt=0)


class AddFormula(BaseModel):
    model_config = _STRICT

    type: Literal["add_formula"] = "add_formula"
    formula_id: str = Field(min_length=1)
    mastery: int = Field(ge=0, le=100)


class AdjustFormula(BaseModel):
    """Mastery of a formula rises like a skill: `points` up, `ticks` added (negative when spent)."""

    model_config = _STRICT

    type: Literal["adjust_formula"] = "adjust_formula"
    formula_id: str = Field(min_length=1)
    points: int = Field(ge=0)
    ticks: int
    mastery: int | None = None  # after it, for the line under the story (decision 400)


class AdjustAttribute(BaseModel):
    """Raises an attribute by `points` and takes as many points from the pool."""

    model_config = _STRICT

    type: Literal["adjust_attribute"] = "adjust_attribute"
    attribute: AttributeId
    points: int = Field(gt=0)


Effect = Annotated[
    AddCharge | CloseCharges | ReopenCharges | SetStanding | CloseFinal | AddOffers | SetOffer |
    RemoveItems
    | LoseKeepsake
    | AddItems
    | AddMoney
    | PayMoney
    | TakeFromNpc
    | SetQuestStatus
    | AdvanceTime
    | EnterLocation
    | OpenRoll
    | ClearOpenRoll
    | AdjustSkill
    | MarkSkillScene
    | GrantAttributePoints
    | SetMilestone
    | LearnKnowledge
    | CreateNpc
    | SetBond
    | SetSecret
    | SetDepth
    | AddPlaceMemory
    | AddFact
    | CreateCampaignPage
    | DayChange
    | Rest
    | Wear
    | AddScarcity
    | AdjustAttribute
    | SetFollows
    | MoveNpc
    | SetCircle
    | SetCharge
    | SetBurn
    | LowerAttribute
    | AddFormula
    | AdjustFormula
    | AwardPoints
    | Unlock
    | AddAppointment
    | SetAppointment
    | SetDemerits
    | AddMark
    | WeeksPassed
    | SetThreadOutcome
    | SetNpcGone
    | SetRealms
    | SetNpcBack
    | AddTalk
    | SetDuel
    | AddPlace
    | AddLore
    | AddWay
    | SetStory
    | AddCondition
    | SetNpcState
    | AddDeed
    | AddWord
    | MarkSpread
    | AddDebt
    | ReduceDebt,
    Field(discriminator="type"),
]
EFFECTS = TypeAdapter(list[Effect])


# --- result of a turn ---

RejectCode = Literal[
    "stale_revision",
    "unknown_player",
    "unknown_quest",
    "quest_not_active",
    "wrong_location",
    "not_enough_items",
    "unknown_skill",
    "roll_pending",
    "no_open_roll",
    "unknown_location",
    "already_there",
    "not_connected",
    "unknown_page",
    "not_here",
    "nothing_to_learn",
    "not_gatherable",
    "unknown_template",
    "unknown_npc",
    "npc_exists",
    "important_figure",
    "page_exists",
    "no_counter_skill",
    "scarce",
    "no_attribute_points",
    "attribute_max",
    "not_enough_money",
    "already_following",
    "not_following",
    "nothing_to_give",
    "already_in_circle",
    "unknown_circle",
    "unknown_formula",
    "formula_known",
    "not_taught_here",
    "no_teacher_here",
    "bad_appointment",
    "unknown_thread",
    "truth_unknown",
    "duel_on",
    "no_duel", "not_at_stake", "already_gone", "not_vanished",
    "no_room", "place_known", "locked", "lore_known",  # decision 289
    "npc_not_here", "condition_known",  # decision 294
    "unknown_holder",  # decision 295
    "bad_loan",  # decision 297
    "no_fare",  # decision 298
    "no_law",
    "sentenced_already", "already_agreed",
    "unknown_realm", "no_such_deed",  # decision 388
    "not_the_ruler", "no_such_decree",  # decision 391
    "no_time_now",  # decision 393
    "no_charge", "no_hearing", "not_expelled", "hearing_set", "too_soon", "no_advocate", "not_a_student",  # decision 343
    "no_final", "final_set", "no_such_offer",  # decision 392
]


class CheckResult(BaseModel):
    """The rolled roll with its outcome. Stored with the turn."""

    model_config = ConfigDict(frozen=True)

    die: int | None  # None: routine, succeeded without a roll (decision 252)
    bonus: int
    total: int | None
    dc: int
    outcome: Outcome
    ticks: int  # ticks this roll brought
    skill_points: int  # daraus entstandene Skill-Aufstiege
    skill_id: str | None = None  # the skill rolled (decision 256)
    way: Way = "plain"  # decision 389
    charge: int = 0  # magic: drawn beyond what it needs
    drawn: int = 0  # magic: the charge it took altogether (decision 400)
    worth: int = 0  # the experience it can teach by its outcome, waiting for the storyteller's word (SubmitRoll.hold)
    formula_id: str | None = None
    scene: int = 0


class TurnResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    request_id: str
    status: Literal["accepted", "awaiting_roll", "rejected"]
    reject_code: RejectCode | None = None
    message: str | None = None
    effects: list[Effect] = Field(default_factory=list)
    check: CheckResult | None = None
    # The campaign's revision after this turn (unchanged on a rejection).
    revision: int
    # True if the stored result is given out again for a repeated request_id.
    replayed: bool = False
