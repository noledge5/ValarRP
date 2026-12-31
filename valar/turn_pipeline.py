"""The one-call turn (decision 252, REWORK-ACADEMY.md 4.1).

One model call narrates and proposes changes, with names instead of IDs. The code matches the names, submits every
change as an ordinary action (so resolvers check it against the world laws and only apply.py writes) and keeps what it
refused or trimmed as corrections: shown in small print, and in the model's memory next to the story that claimed it.
With a roll the text stops at the run-up; after the player's d20 a second call narrates the outcome. Routine needs no
roll, so its outcome is narrated right away.

Step IDs under the turn's request_id: `/p` new people, `/x` hard changes, `/t` time, `/l` learning a formula,
`/r` deeds that move a realm, `/a` the roll, `/n` notes, `/h` memory and attitude, `/o` the place; the outcome call uses the same letters after `b` (`/bx1`).
Everything it reads, writes and sends is English (decision 359).
"""

import json
import random
import re
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from types import SimpleNamespace

from pydantic import BaseModel

from valar import apply, approach, bonds, cards, climate, continent, dice, drift, gathering, graduation, hearing, nexts, practice, queries, resolve, rules, schedule, sky, speech, table, travel, weeks
from valar import said as said_in  # what the player's words mean (decisions 310 and 359)
from valar.changes import (
    NUMBERS,
    Answer,
    CirclePoints,
    DuelChange,
    GrowthChange,
    MilestoneChange,
    StoryReply,
    MakeAppointment,
    ThreadChange,
    GoneChange,
    FoundChange,
    LearnSpell,
    DIFFICULTY_WORDS,
    FOUND,
    HARD,
    BondChange,
    Change,
    ChooseCircle,
    TimePasses,
    GoToSleep,
    HandOver,
    Joins,
    Leaves,
    LoreChange,
    NewPlaceChange,
    StoryChange,
    BorrowChange,
    Buy,
    SentenceChange,
    RealmChange,
    RULING,
    AbdicateChange,
    OfferChange,
    DecreeChange,
    RepealChange,
    RulerChange,
    ConditionChange,
    DeedChange,
    StateChange,
    MoveTo,
    NewPerson,
    NoteChange,
    Pay,
    PlaceChange,
    Receive,
    RollProposal,
    match,
    placeholder,
    reply_adapter,
)
from valar.content import CONTENT, Content, ScheduleEntry
from valar.gm import (
    FAILED,
    MAX_BONDS,
    MAX_NOTES,
    MAX_NPCS,
    NARRATION_CHARS,
    OPENING_INPUT,
    OPENING_SEEDS,
    SUCCESS,
    GameMaster,
    GmResult,
    RollFirst,
    _check_input,
    _clean,
    _Exchange,
    _Memory,
)
from valar.llm import ModelClient, ModelError
from valar.models import (
    AnswerOffer,
    AskFinal,
    AskReturn,
    NoteOffence,
    Plead,
    SitFinal,
    Sentence,
    KeepLore,
    KeepStory,
    BorrowMoney,
    BuyItem,
    EarnWage,
    PickUp,
    NoteCondition,
    NoteDeed,
    NoteState,
    OpenPlace,
    WakePlaces,
    SneakMove,
    Appoint,
    ChangeThread,
    LoseNpc,
    MoveRealm,
    Decree,
    RepealDecree,
    Abdicate,
    FindNpc,
    Duel,
    GivePoints,
    LearnFormula,
    FUND,
    Action,
    AttemptAction,
    CheckResult,
    Contest,
    Gain,
    GiveItem,
    GiveMoney,
    IntroduceNpc,
    JoinCircle,
    JoinNpc,
    PassTime,
    LetPass,
    Grow,
    Milestone,
    WeeksPassed,
    LeaveNpc,
    Move,
    NotePlace,
    ReceiveGift,
    RecordFact,
    RememberNpc,
    Sleep,
    SubmitRoll,
    TurnResult,
)
from valar.resolve import campaign_wiki
from valar.recall import STOPWORDS
from valar.setting import LANGUAGE, SETTING, current_names, words
from valar.texts import t
from valar.turns import RequestIdConflict, stored_action
from valar.ui import u
from valar.wiki import Wiki, default_wiki, proper_names, slug

PROMPT_PATH = Path(__file__).parent / "prompts" / "storyteller.md"
MAX_HARD = 4  # hard changes per call; more is a correction
MAX_COMPANY = 8  # joins and leaves per call, apart from MAX_HARD
NOON = 12 * 60  # from here "in the morning" is the next one (413)
EVENING = 19 * 60  # from here "until tomorrow" is sleep (decision 254)
EARLY_BED = 17 * 60  # decision 258: the player's own "I go to bed early" counts from here
SLEEP_WORDS = said_in.SLEEP
MORNING_WORDS = re.compile(r"\b(?:tomorrow|in the morning|at (?:dawn|daybreak|sunrise|first light)|next morning|the next day|next day|after breakfast)\b",
                           re.IGNORECASE)
NEXT_DAY = re.compile(r"\b(?:tomorrow|next morning|next day)\b", re.IGNORECASE)  # "in the morning" at six is today
APPOINTMENT_MINUTES = 12 * 60  # decision 258: a lesson or meal the player names is waited for up to this far ahead
NEXT_CLASS = 90  # minutes: a lesson that near is the one meant by "after the lesson" before it began (354)
ENDING_BELL = 5  # "after the lesson" stops this long before its end, while the teacher is still in the room
APPOINTMENT_LEAD = 15  # set off this long before it begins, so the walk ends at the start
# words of a lesson's name too common to stand for it alone ("the storm", "my crystal")
APPOINTMENT_COMMON = {"storm", "crystal", "beast", "ember", "village", "opening", "arrival"}
APPOINTMENT_ALIASES = {"supper": ("dinner",)}
SPEECH = re.compile(r"[\"“”„«»][^\"“”„«»]*[\"“”„«»]")
FOREIGN_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # measured: a secret in Chinese (258)
# decision 289: the player's own words to wait through an event ("I wait", "until the feast ends")
WAIT_WORDS = re.compile(r"\b(?:(?<!the )(?<!a )wait|waits|waiting|until|till|ends?|finish|finishes|skip|rest of|sit through)\b",
                        re.IGNORECASE)
_AWAKE = r"(?![^.!?;]*\band\s+(?:look|watch|listen|read|talk|think|wait|count|stare|tell|ask)\b)"  # "I lie down in the grass and look at the clouds"
NAP_WORDS = re.compile(  # sleep the character means to have now, by day a nap (decision 317)
    r"(?<!n't )(?<!not )\b(?:go(?:es)?\s+(?:(?:back|up|down|straight|early|off)\s+){0,2}to\s+(?:(?:my|the)\s+)?(?:sleep|bed)|(?:take|have)\s+a\s+(?:\w+\s+)?nap|nap"
    r"|fall\s+asleep|turn\s+in|(?:climb|crawl|fall|slip|get)\s+into\s+(?:my\s+|the\s+)?bed|lie\s+down(?:\s+(?:to|and)\s+sleep|\s+(?:in|on)\s+(?:my|the)\s+bed)?" + _AWAKE +
    r"|lay\s+down\s+to\s+sleep|call\s+it\s+a\s+(?:night|day)|(?:want|try|need)\s+to\s+sleep|(?:I|and|then)\s+sleep)\b(?!\s+(?:with|beside|next\s+to)\b)", re.IGNORECASE)
MONEY_WORDS = re.compile(r"\b(?:borrow|lend|loan|money|groschen|gulden|pfennigs?|penn(?:y|ies)|coins?|bet)\b", re.IGNORECASE)
LOAN_WORDS = re.compile(r"\b(?:borrow(?:s|ed|ing)?|lend(?:s|ing)?|lent|loans?)\b", re.IGNORECASE)
STAKE_WORDS = re.compile(r"\b(?:brib\w+|gambl\w+|gamble|wager\w*|stakes?|bets?|betting|cards?|dice|haggl\w+|trad(?:e|es|ing)|buy|sell)\b", re.IGNORECASE)
SPENDS = re.compile(r"\b(?:pay|rent|buy|purchase|order|tip|how\s+much"
                    r"|(?:take|have|get|bring\s+me|pour\s+me|want)\s+(?:me\s+)?(?:a|an|one|another|two|three|some|your)\s+(?:\w+\s+)?(?:mugs?|pints?|beers?|ales?|ciders?|wine|meals?|soup|stew"
                    r"|bread|loaf|bowls?|plates?|rooms?|beds?)|price|cheap\w*|expensive)\b", re.IGNORECASE)  # what they have counts here too (341)
# they ask for something and take nothing yet: "I ask for a cheap bed" was paid and slept in before anybody had said yes (measured, 412)
ONLY_ASKS = re.compile(r"\b(?:ask|inquire|enquire|look(?:\s+around)?\s+for|search\s+for)\b(?!.*\b(?:pay|rent|buy|purchase|order|take|accept)\b)", re.IGNORECASE | re.DOTALL)
# where the character sleeps when it is not their bed: nobody is carried to the dormitory from the lake shore (404)
SLEEPS_OUT = re.compile(r"\b(?:sleep|fall\s+asleep|doze|nod\s+off|curl\s+up|lie\s+down|bed\s+down|spend\s+the\s+night|(?:make|pitch)\s+(?:a\s+|my\s+)?camp)\b" + _AWAKE +
                        r"(?:(?!\b(?:my\s+(?:own\s+)?(?:bed|room|bunk)|dorm\w*|common\s+room|tower)\b)[^.!?;])*?"
                        r"\b(?:here|there|where\s+(?:I|we)\s+(?:am|are)|outside|outdoors|(?:on|under|by|beside|against|next\s+to|near|in|at)\s+(?:the|a|an|it|her|his|their|this|that|[A-Z]\w+['’]s|(?!My\b)[A-Z]\w+))\b"
                        r"(?!\s+(?:dorm\w*|common\s+room|tower|morning|night|evening))")
NO_SLEEP = re.compile(r"\b(?:not|never|no|nobody|if|whether|could|should|would|might|can|cannot|may|let|watch|see|hear|help|until|while|past|wait|look|find|search|need|want|wish|ask|tell|place|room)\b|n['’]t\b",
                      re.IGNORECASE)  # before it: "I don't want to sleep here", "I watch Ida sleep by the fire"
HOME_WALK = 60  # minutes
MAX_NAP = 90  # minutes
BED_WORDS = re.compile(r"\b(?:dorm|dormitory|dormitories|bed|beds|bedroom|bedchamber|chamber|my room|sleeping quarters|common room)\b", re.IGNORECASE)
# decision 299: laying hands on someone is a body act, rolled on the body, and success at it is no favour (the
# author's play: a grope rolled as Persuasion, an 18, and the prefect let the hand stay and confessed a secret)
# The words are the engine room's to change (decision 301); rebuild_acts() makes them into patterns again.
HARM_WORDS = (  # wrong whether the die lets it land or not, and whatever the one it is done to says
    "grope", "gropes", "groped", "groping", "slap", "slaps", "slapped", "slapping", "punch", "punches", "punched",
    "punching", "hit", "hits", "hitting", "kick", "kicks", "kicked", "kicking", "shove", "shoves", "shoved", "shoving",
    "pinch", "pinches", "pinched", "pinching", "fondle", "fondles", "fondled", "fondling", "smack", "smacks", "smacked",
    "strike", "strikes", "choke", "chokes", "choked", "throttle", "throttles", "throttled", "headbutt", "headbutts",
    "headbutted", "tackle", "tackles", "tackled", "spank", "spanks", "spanked", "stab", "stabs", "stabbed", "strangle",
    "strangles", "strangled", "wrestle", "wrestles",
)
NOT_BLOWS = ("hit on", "hits on", "hitting on", "strike up", "strikes up")  # words that only look like blows
TOUCH_WORDS = (  # wrong only where it is not wanted: rolled against the one it is done to, or on an intimate place
    "grab", "grabs", "grabbed", "grabbing", "touch", "touches", "touched", "touching", "kiss", "kisses", "kissed",
    "kissing", "seize", "seizes", "seized", "squeeze", "squeezes", "squeezed", "caress", "caresses", "caressed", "push",
    "pushes", "pushed", "pushing",
)
INTIMATE_WORDS = ("bum", "arse", "ass", "backside", "butt", "buttocks", "breast", "breasts", "tits", "crotch", "groin",
                  "thigh", "thighs", "bottom")
HANDS_TO_BODY = True  # a hand on someone rolled on a word skill is moved to the body skill
HANDS_NO_FAVOUR = True  # the one it is done to never thinks better of the character for it, and tells no secret
HANDS_ANSWER = True  # those in charge take points for an assault, and nobody gives points in that reply
TALK_LIFTS_UP_TO = 0  # decision 252: talk alone lifts an attitude only while it is at most this


def _pattern(words) -> re.Pattern[str]:
    words = sorted({w.strip() for w in words if w.strip()}, key=len, reverse=True)
    if not words:
        return re.compile(r"(?!x)x")  # matches nothing
    return re.compile(r"\b(?:" + "|".join(re.escape(w) for w in words) + r")\b", re.IGNORECASE)


def rebuild_acts() -> None:
    """The patterns from the word lists, after the engine room changed them (decision 301)."""
    global HARM_ACT, TOUCH_ACT, INTIMATE, NOT_BLOW
    HARM_ACT, TOUCH_ACT, INTIMATE, NOT_BLOW = (_pattern(HARM_WORDS), _pattern(TOUCH_WORDS), _pattern(INTIMATE_WORDS),
                                               _pattern(NOT_BLOWS))


rebuild_acts()


PLAYFUL = re.compile(r"\b(?:playful(?:ly)?|jokingly|teasing(?:ly)?|friendly|gently|in jest|for fun|as a joke)\b", re.IGNORECASE)
CUFF = re.compile(r"\b(?:slap|clap|pat|tap|nudge)\b[^.!?;]*\bon\s+(?:the|his|her|their)\s+(?:shoulder|back|arm)\b", re.IGNORECASE)
HURTS = re.compile(r"\b(?:face|nose|teeth|stomach|belly|throat|neck|fists?|unconscious|bloody|dead)\b", re.IGNORECASE)


def _playful(text: str) -> bool:
    """A cuff among friends, no assault (measured: 20 points for a playful tap on the shoulder, decision 325)."""
    return ((_says(PLAYFUL, text) or _says(CUFF, text)) and not _says(HURTS, text) and not INTIMATE.search(text))


def _blow(text: str) -> bool:
    if _playful(text):
        return False
    return HARM_ACT.search(NOT_BLOW.sub(" ", text)) is not None or said_in.attacks(text)


def body_act(text: str) -> bool:
    """A hand laid on someone, wanted or not (decision 299): rolled on the body, never talked into being."""
    return bool(_blow(text) or TOUCH_ACT.search(text))


def unwanted_act(text: str) -> bool:
    """A hand laid on someone that is wrong without a contest: a blow, or a grab at an intimate place."""
    return bool(_blow(text) or (TOUCH_ACT.search(text) and INTIMATE.search(text)))


def _told_so(pattern: re.Pattern[str], story: str) -> bool:
    """The story tells it as having happened: not "the gate stays shut until morning" or "the coach leaves at dawn" (394)."""
    return any(pattern.search(sentence) and not NOT_YET.search(sentence) for sentence in re.split(r"(?<=[.!?])\s+|\n", story))


def _sleeps_out(words: str) -> bool:
    """They sleep now, and not in their own bed: under the boat, by the fire, right here (404)."""
    for sentence in re.split(r"[.!?;\n]", words):
        found = SLEEPS_OUT.search(sentence)
        if found and not NEXT_DAY.search(sentence) and not NO_SLEEP.search(re.split(r"\b(?:and|then)\b|,", sentence[:found.start()])[-1]):
            return True
    return False


def _says(words: re.Pattern[str], text: str | None) -> bool:
    return bool(text) and words.search(text) is not None


WORD_SKILLS = ("Persuasion", "Deception", "Intimidation")  # words meant to change a mind
CONFESSION_SKILLS = (*WORD_SKILLS, "Insight")  # only talk wins a secret (decision 239)
BODY_SKILL = "Athletics"
HANDS_SKILL = "Sleight of Hand"
BLOW, THEFT = "laying hands on someone", "a theft"
BOUND = (BLOW, THEFT)  # with magic and what is taken in somebody's house: the die always falls (decision 400)
CARDS_SKILL = "Insight"
NIMBLE_SKILLS = ("Acrobatics", "Stealth", "Perception")  # what else a climb or a jump may be rolled on
HANDS_POINTS = 20  # laying hands on someone before those in charge, when they take nothing themselves
NAME_FILLERS = {"von", "van", "der", "the", "magister", "magistra", "mother", "father", "master", "brother", "sister"}
MAX_CORRECTIONS = 3  # shown per call; measured: one model listed eight bystanders as leaving
ANNOUNCED_BEFORE = "You set out to:"  # until decision 400; "You set out to: Marten is lying to a student" was no sentence
ANNOUNCE = t("announce")  # the code's roll announcement (decision 233); a model copying it from the history is cut
CHANGE_FORMS = (
    '- {"type": "move", "to": "place name", "new_place": null, "near": null, "away": null, "direction": null,'
    ' "by": null, "takes": null}: to a place'
    ' of the list; for a small place that is not in the list but that a place like that plainly has (a latrine, a washroom, a stair, an alcove,'
    ' a store room, a balcony, a yard), "to" is its new name, "new_place" one sentence of what it is like, "near" the'
    ' listed place it lies off (null: here). For a place of its own out in the world that is not in the list (a farm, an'
    ' inn on the road, a village, a ruin, a town, a pass), the same with "away", how far it is on foot from "near" ("20'
    ' minutes", "three hours", "two days"), and "direction" ("north"). The code keeps it as part of the world.'
    ' "by": "horse", "mail coach", "cart", "ship" or "broom" when they do not walk; "takes": how long a journey took as you'
    ' told it ("three days"), checked against the map',
    '- {"type": "new_place", "name": "place name", "text": "one sentence of what it is", "near": "listed place" or null,'
    ' "away": "three hours", "direction": "north" or null}: a place of its own out in the world, not in the list, that'
    ' somebody just named or the character sees from afar without going there; from now on it lies there',
    '- {"type": "story", "title": "short, always the same", "now": "one or two sentences: who wants what, where it stands,'
    ' what comes if nobody acts", "place": "place name" or null, "over": false}: a storyline of your own that began or'
    ' moved on in this turn, beyond this one scene; over: true when it has ended, with how',
    '- {"type": "joins", "who": "name"} / {"type": "leaves", "who": "name"}: someone walks with the character from now on, also'
    " to other places, or stops doing so (sitting, talking or eating together here is neither)",
    # decision 297: money as it is said (measured: "amount": 3 meant three Groschen and was read as three Pfennig)
    "Amounts of money as they are said, with the coin: " + ", ".join(
        f'"2 {name}"' for name, _ in rules.CURRENCY) + f" (a bare number is {rules.CURRENCY[-1][0]}).",
    f'- {{"type": "pay", "amount": "2 {rules.CURRENCY[-2][0] if len(rules.CURRENCY) > 1 else rules.CURRENCY[0][0]}",'
    ' "to": "name" or null, "reason": "short"}: paying a lender back is pay to them; the ferry and the toll the code pays',
    '- {"type": "buy", "item": "thing", "quantity": 1, "amount": "2 Groschen", "seller": "name" or null}: the character buys'
    ' a thing and has it from now on; amount is the whole price. A purchase needs no roll and no pay beside it. A meal, a'
    ' bed or a service is pay',
    '- {"type": "borrow", "lender": "name here", "amount": "5 Groschen", "owed": null, "due": "in a week" or "day 12" or a'
    ' weekday, "terms": "short (what happens if it is late, what was pledged)"}: a loan the lender agreed to; owed is'
    ' what must come back. The loan is the money: no receive beside it, and a roll for whether they lend wins nothing',
    '- {"type": "sentence", "penalty": "fine" or "stocks" or "cell", "amount": "1 Groschen", "hours": 4, "reason":'
    ' "short"}: only where the state names the law here, after the watch has caught the character (a roll lost, or'
    ' they gave themselves up) and the sergeant has spoken; amount for a fine, hours for the stocks or the cell',
    '- {"type": "receive", "giver": "name", "what": "money" or "item", "item": "thing" or null, "amount": "0",'
    ' "reason": "short"}: a person here gives something; amount is an upper bound, "0" lets the code decide',
    '- {"type": "hand_over", "item": "thing from the pack", "quantity": 1, "to": "name" or null}',
    '- {"type": "sleep"}',
    '- {"type": "circle", "name": "Circle name"}: only when the player chooses their Circle at the Trial',
    '- {"type": "learn", "formula": "formula name"}: the character learns a formula that is taught here now',
    '- {"type": "growth", "skill": "skill name", "much": "step" or "leap", "why": "short"}: the character has learned something without'
    " a roll in this turn (a lesson really followed, somebody showed them how, hours over a book); the code reckons the XP",
    '- {"type": "milestone", "why": "one sentence"}: a level of its own, seldom, when something truly great has just been brought to its'
    " end (a year's examinations, an enemy beaten for good, a town saved), never for a good roll",
    '- {"type": "points", "by": "teacher or prefect here", "amount": -5, "reason": "short"}: Circle points for what the'
    ' character did in this turn, once for a deed, taken or given by someone here who may; amount below 0 takes points'
    ' (-5: "five from Wardstone"), above 0 gives them, only for merit (at most 20 either way; the text names the same number)',
    '- {"type": "appointment", "who": "name" or null, "place": "place name", "day": "today" or "tomorrow" or a weekday,'
    ' "at": "HH:MM", "what": "short"}: only when the character agrees to meet someone at a set time; the code keeps it',
    '- {"type": "thread", "key": "…", "outcome": "one sentence"}: only where a hidden thread in the state says so',
    '- {"type": "gone", "who": "name", "how": "dead" or "vanished", "why": "one sentence"}: only as the price of a'
    ' failed roll the code decided, when the failure costs someone their life or they are lost',
    '- {"type": "found", "who": "name", "why": "one sentence"}: someone who vanished is found again, only as the win of'
    ' a roll the code decided',
    '- {"type": "realm", "realm": "name", "what": "harvest" or "order" or "treasury" or "hold" or "peace", "other": the second'
    ' realm for "peace", else null, "better": true or false, "reach": "village" or "town" or "realm", "why": "the deed in one plain'
    ' sentence, as people will tell it", "known": true if people know who did it}: only when what the character just did (done,'
    ' not planned or promised) changes how a realm stands: its bread, the safety of its roads, its money, how firmly its ruler'
    ' sits, or its peace with another realm. Food for the hungry, robbers beaten, a tax eased, a ruler shamed, two rulers brought to'
    ' talk are such changes, beside any "deed" or "bond"; reach: how far it is felt. The code decides how much. Never for school matters',
    '- {"type": "ruler", "realm": "name", "fate": "dead" or "driven_out" or "gave_up", "next": who rules now, "the character" or a name, or'
    ' null for the heir, "why": "one plain sentence, as people will tell it", "known": true if people know who did it}: only when'
    ' the character has just brought down the ruler of the realm they are in',
    # decision 391: shown only to a character who rules a realm
    '- {"type": "decree", "realm": "name", "helps": "harvest" or "order" or "treasury" or "hold" or "peace" or "war" or "purse", "costs":'
    ' "harvest" or "order" or "treasury" or "hold", "other": the second realm for "peace" or "war", else null, "lasts": true if it stands'
    ' until it is taken back (a tax, a toll, guards on the roads), false if it is done once, "amount": "0", "text": "the decree in one plain'
    ' sentence, as it is proclaimed"}: only when the character has just decided this for the realm they rule, in the player\'s own words.'
    ' helps: what gets better: "harvest" bread, "order" safe roads, "treasury" the realm\'s money (taxes, tolls), "hold" how firmly they'
    ' rule, "peace" with the other realm, "war" declared on it; costs: which of them pays for it, for nothing is free. "purse" only when'
    ' they take money out of the treasury into their own pocket: "amount" says how much, and no "receive" beside it. One'
    ' decree for one decision, and no "realm" beside it. The code decides how much',
    '- {"type": "repeal", "realm": "name", "decree": 1}: the character takes back a decree that stands; its number is in the state',
    '- {"type": "abdicate", "realm": "name", "to": "name" or null}: the character gives up the rule, to somebody or to whoever comes next',
    # decision 392: shown only while a power waits for an answer or the character serves one
    '- {"type": "offer", "of": "the power as the state names it", "answer": "take" or "decline" or "leave" or "pay"}: only when the character has just'
    ' answered it in the player\'s own words. take: they enter that service; decline: they turn it down for good; leave: they quit the service'
    ' they are in; pay: they pay back what it paid for their place (no "pay" beside it). Asking, bargaining and thinking it over are no answer',
    '- {"type": "duel", "with": "name" or null}: a formal duel with someone here begins (both agree, wands out);'
    ' null: the character yields a duel that is on',
    '- {"type": "time", "passes": "minutes" or "quarter_hour" or "hour" or "until_next" or "until", "at": "HH:MM" or'
    ' null}: how long the turn takes when nothing else takes time; until_next = to the end of the lesson or meal going on'
    ' here, else up to the next thing on the timetable; until = to the clock time "at" today ("in the evening": 19:30)',
    '- {"type": "new_person", "template": "…", "name": "First Last", "description": "one plain sentence: their trade and'
    ' what one sees", "origin": "the town or land they come from", "circle": a student\'s Circle if the story says it, else'
    ' null, "gender": "woman" or "man", "temperament": "two or three words"}: an ordinary person with a trade and a day of'
    ' their own, not a mystery',
    '- {"type": "bond", "who": "name", "memory": "one sentence", "attitude": "better" or "worse" or "same", "tie": null or "friend"'
    ' or "ally" or "lover" or "affair" or "rival" or "enemy" or "none"}: for each person the character\'s act touched; hurt, insulted,'
    ' robbed, mocked or frightened is "worse". "tie" only when the two have now become that to each other; "none" when it has ended',
    '- {"type": "note", "kind": "fact" or "rumor", "text": "one sentence", "subject": "topic" or null,'
    ' "source": "name" or null}',
    '- {"type": "place", "text": "one sentence"}',
    '- {"type": "condition", "who": "name" or "the character", "kind": "injury" or "illness" or "drink" or "exhaustion"'
    ' or "other", "text": "short (split lip, broken nose, drunk, fever)", "serious": false, "hours": 48,'
    ' "by_character": true if the character did it}: what a body carries for a while; it lasts, others see it, and'
    ' a serious one weighs on the character\'s rolls',
    '- {"type": "state", "who": "name", "now": "one sentence"}: where a person stands now (what they are doing, their'
    ' mood, what is unfinished), when it changed or when you tell how they moved on since the character last saw them',
    '- {"type": "deed", "text": "one sentence"}: what the character just did that others would talk about (violence, a'
    ' theft seen, a public humiliation, a kindness in public); those here saw it',
    '- {"type": "lore", "about": "the place, person, Circle or thing", "text": "one sentence"}: a small truth of the'
    ' world your text just set down that should stay true later (a custom, a feature of a place, a rule of the house);'
    ' never a secret, never what the character learned (that is note), never what a new_place already says',
)
MAX_GROWTH = 1  # skills that grow without a check in one turn (decision 400)
MAX_LORE = 2  # lines of lore per call (decision 289)
MAX_NEW_PLACES, MAX_STORIES = 2, 2  # places out in the world and storylines per call (decision 361)
MAX_WOKEN = 6  # towns of the continent that one turn's words wake (382)
MAX_PLACES_LISTED = 40  # founded places in the list of places, the nearest first (361)
MAX_CONDITIONS, MAX_STATES, MAX_DEEDS = 3, 3, 2  # decision 294
MAX_REALM_DEEDS = 2  # bread given out of the count's granary: the harvest better, the treasury worse (388)
# words that touch how a realm stands: only then, or after a roll out in the world, is the form for it shown (388)
REALM_WORDS = re.compile(r"\b(?:harvests?|granar(?:y|ies)|grain|famine|starv\w+|hungry|tax(?:es)?|tolls?|treasur\w+|robbers?|bandits?"
                         r"|rebel\w*|revolt\w*|uprising|war|wars|peace|treat(?:y|ies)|truce|allianc\w+|siege|army|armies|soldiers?|border"
                         r"|count|countess|duke|duchess|king|queen|prince|princess|margrav\w+|consuls?|throne|crown|realm|kingdom)\b", re.IGNORECASE)


REALM_ASKED = ('What was just decided touches the realm. If bread ("harvest"), safe roads ("order"), taxes ("treasury"), the ruler\'s power'
               ' ("hold") or the peace with another realm ("peace", "other") are now better or worse for the people there, "changes" must hold'
               ' a "realm" change for it, beside any "deed"; if nothing changed for them, none.')
AT_WAR = re.compile(r"\b(?:wars?|warring|truce|treat(?:y|ies)|arm(?:y|ies)|lords)\b", re.IGNORECASE)


def _means_character(who: str, name: str) -> bool:
    """"the character", "me", "you" or the character's own name (decision 294)."""
    said = " ".join(who.casefold().split())
    return said in ("the character", "character", "me", "you", "i", "player") or said == name.casefold() \
        or said in name.casefold().split()


ROLL_FORM = (
    'roll: null, or {"skill": "skill name", "difficulty": "average", "against": "name" or null, "reason": "short, in the'
    ' language of the story",'
    ' "duration": "moment" or "hour" or "half_day", "win": "nothing" or "money" or "item", "item": "thing" or null,'
    ' "source": "name" or "found" or null, "worth": "what the money or thing to be won is worth, with the coin'
    ' (a cake \'2 Pfennig\', a purse \'3 Groschen\')" or "0", "loss": false}'
)
FORMULA_FIELD = ' (with magic also "formula": "formula name" or null)'
# decision 301: the plain instructions of the tasks, for the engine room
OUTCOME_TASK = ("Narrate the outcome exactly as the code decided it, and propose its changes. Go on from where the run-up"
                " stopped, repeating none of it; never mention a roll, a die or luck with one.")
LEARNED = ('"learned" is yours to say: what the character takes from this check in {skill} (now {value}, {now} of {need} XP to the next'
           ' point). "step" as a rule ({step} XP); "leap" seldom, when something really clicked ({leap} XP); "none" when it was mere luck or'
           " nothing new.")
OUTCOME_COPIED = ("The last try only repeated what is told already, and the player never read what came of it. Begin after its last"
                  " sentence: who does or says what now that the result stands. No sentence from before.")
OPENING_TASK = ("Say in a few plain sentences where the character is, what is going on and who is near, and let one person"
                " speak to them about something ordinary. No threat, no riddle, no omen. Do not list options.")
# decision 366: how much is told follows the player's words, not the model's mood
BRIEF = ("One to three short sentences, about 20 to 50 words with everything people say: this moment and what these words lead to,"
         " then stop. No scenery.")
CLOSER = ("The player looks closely: describe plainly what is there to see, hear, smell, feel or find, who is here and what they are doing,"
          " in up to about 150 words. No hints and no hidden meaning.")
LOOKS = re.compile(r"\b(?:look(?:s|ing)?\s+(?:around|about|at|over|through|into|inside|closer|closely|out)|take\s+a\s+(?:\w+\s+)?look|have\s+a\s+(?:\w+\s+)?look"
                   r"|examin\w+|inspect\w*|stud(?:y|ies)\s+(?:the|his|her|their|its|this|that)|search\w*|explor\w+|survey\w*|observ\w+|describe"
                   r"|what\s+(?:do|can)\s+i\s+(?:see|hear|smell|notice)|who\s+(?:is|else\s+is)\s+here)\b", re.IGNORECASE)


def make_game_master(pipeline: str, conn: sqlite3.Connection, client: ModelClient, **kwargs) -> GameMaster:
    """The game master the settings ask for (decision 252): `one_call` or the old `two_calls`."""
    return (Storyteller if pipeline == "one_call" else GameMaster)(conn, client, **kwargs)


WALK_WORDS = (r"(?:go|walk|run|head|hurry|stroll|climb|sneak|creep|return|wander|march|stride|ride|slip|set out|make my way|lead|take|follow)")
TALK_WORDS = re.compile(r"\?|[“”„\"][^“”„\"]{2,}[“”\"]|\b(?:ask|asks|tell|tells|say|says|(?:talk|speak|whisper|call|shout|lie|apologi[sz]e) (?:to|with)|answer|reply|promise|beg|greet|thank)\b", re.IGNORECASE)
REPLIES = ('The player\'s words speak to someone. First decide in "answer" who answers and their very words (mostly just a'
           ' plain answer to what was asked; a lie, a dodge or a no only with a reason; "" when they really stay silent), true to what they know and remember. Then tell the story up'
           ' to these words and what comes with them; never stop before them. Only where you propose a roll does the story'
           ' end before the answer.')
HEADS_FOR = ("The player's words set out for {place}: the code takes the character there in this turn. Tell the way in a"
             " sentence or two and play the arrival there; someone they want along may refuse or come later.")
FLIES = re.compile(r"\b(?:fly|flies|mount|get\s+on|take\s+off|by|on)\b", re.IGNORECASE)
OUT_OF_DOOR = re.compile(r"\byou\s+(?:step|walk|go|come|carry|take|head|stride|hurry)\b[^.!?]*\b(?:out|outside|into\s+the\s+(?:court|yard|open))\b", re.IGNORECASE)
WORDS_TOLD = ("The player gave the character no words of their own for this: tell in a clause what the character spoke of, never as a speech"
              " in quotation marks.")  # a whole speech was put into their mouth (the author's round, 397)
FLOWN = ('They are on the broom and have not landed anywhere yet. Where they come down in your text, there goes a move with "by":'
         ' "broom"; if the flight fails, that may be on the way, or back where they started without a move.')
TRAVELS = re.compile(r"\b(?:travel|journey|set\s+out|set\s+off|make\s+my\s+way|leave)\b", re.IGNORECASE)
JOURNEY = ("The way to {place}, from the map: {told}. When their words set out, they go in this turn: no scene before the start and"
           " no obstacle made up at the door. The journey is yours to tell, in as many turns as it deserves: weather,"
           " inns, people, tiredness, what lies along the way. Hold to these distances. What they ride, drive or fly on they"
           " have, hire or borrow. Your text and the move end at the same spot, so decide how far they get. The whole way: one or"
           " two sentences to the days on the road, then the arrival, so that your last sentences play in {place}; with it the move"
           " to {place} with \"by\" and \"takes\". Never that move with a text that only sets out. Or a part of the way, where something happens that the player should"
           " answer: no move to {place}, but one to where they are now, as a new_place with \"away\" and \"direction\". If they only"
           " ask or plan, answer that.")
ARRIVED = re.compile(r"\b(?:reach|arriv|enter|(?:ride|walk|roll|pull|come|sail|limp|stumble|stand|step)s?\s+(?:in|into|at|before|to|down|off|ashore|through)\b|at\s+last\b|finally\b|later\b"
                     r"|gates?\s+of\b|into\s+(?:view|sight)\b|(?:rises?|lies)\s+(?:before|ahead|below)\b)", re.IGNORECASE)
DAYS_TOLD = re.compile(r"\b(?:days|weeks?|nights?|month)\b", re.IGNORECASE)
# measured: she had slapped him and run off, and a turn later stood beside him at the lake, where the game had her not (354)
WALKS_WITH = (" {who} is asked along and thinks of the character: {attitude}. {who} decides as they are: whoever comes gets a joins"
              " change; whoever does not stays behind and is not at {place}.")
THERE = (" There when they arrive: {who}. Of the others with a name nobody is there but who walks along from here: they may be"
         " spoken of or missed, but they do not stand, speak or act there.")
NOBODY_THERE = " Nobody with a name is there when they arrive, but who walks along from here."
MAX_THERE = 6  # people described on arrival; the rest by name
SOUGHT = " {who}, whom they look for, is there: play the meeting at {place}, nowhere else."
# measured: spoken to from the next room, and the story played on where the character had stood, without them and without the way (412)
SPOKEN_TO = (" {who}, whom the words speak to, is not here but over at {place}: the character walks over first. Tell the way in half a"
             " sentence and play the talk at {place}, nowhere else.")
AT_HAND = ("{who}, whom they look for, is right here at {place}: nobody walks anywhere to find them. Play the meeting here;"
           " propose no move.")
ABSENT = "{who} is not here now: nobody answers or acts for them, and they do not turn up. Tell that they are not to be found here."
# decision 377: whether the die is asked for is settled before the story
DIE_DECIDES = ("This is {why}, and that always brings the die: propose the roll, tell only the run-up and stop before the outcome. Only"
               " if nobody can resist at all (asleep, bound, senseless) or it cannot succeed, say so in \"die\" (open: false) and tell it to"
               " its end without a roll.")
DIE_WEIGHED = ("You decide whether the die falls, by rule 16, and say so first in \"die\". open: could it really go either way, because"
               " someone resists, may see through it, or the act itself is hard for this character? costs: would failing change something"
               " in this moment? why: a few words. Both true: propose the roll and stop before the outcome. Otherwise no roll: tell it to its end.")
DIE_HINT = "What is hard about it: {what}."
DIE_EXAMPLES = "The player has said that these needed a roll: {them}."
DIE_DEMANDED = ("The player has sent the last telling back: this needs a roll. Propose it on the skill that fits best, tell only the run-up and"
                " stop before the outcome.")
DIE_NOT = "No roll in this turn ({why}): tell it to its end."
DIE_FORM = '"die": {"open": true or false, "costs": true or false, "why": "…"}, '
LACKS = ("The character has no {what} with them, whatever their words say: they reach for it and find it is not there. Nobody"
         " gets one; tell how the one it was meant for takes that.")  # decision 351
CHALLENGE = ("The player's words challenge someone to a formal duel of magic. That needs no roll: whoever is challenged answers as they"
             ' are, and may refuse. If they accept in your story, propose {"type": "duel", "with": "name"}; end before the first strike,'
             " the next turns are the duel. A brawl with fists is no duel.")
# points as a story names them: "ten points", "five from Wardstone", "five more"
POINTS_TOLD = re.compile(r"\bpoints?\b|\b(?:five|ten|fifteen|twenty|\d+) (?:more|from|off)\b", re.I)
NO_DEED = frozenset("with from into that this them they then your while during class lesson hall".split())


def _stems(text: str) -> set[str]:
    """The words that carry a sentence, cut short: throwing and throw are one deed (decision 409)."""
    return {word[:4] for word in re.findall(r"[a-z]{4,}", text.casefold()) if word not in NO_DEED}


FINED = "The points for this are taken already: {points}. Nobody takes any for it again."
# decision 394 (measured: a hand on the glass, and the Rector wrote a Circle into the ledger that nobody had chosen)
NO_CIRCLE_YET = ("The character has no Circle yet, and choosing one is the player's alone. The glass claims nobody: by its light it"
                 " only hints which effect lies nearest to them. Unless the player's own words name the Circle they take, nobody names it for them or"
                 " writes it down: at the Trial the story ends with the question which Circle it shall be. Until then no Circle's table,"
                 " bench or door is theirs, and nobody treats them as one of a Circle.")
AT_THE_GLASS = ("The character stands at the storm-glass. Tell what its light does and what it may hint at. The Rector writes nothing yet and"
                " says no Circle to them; they ask which one it shall be, and there the story ends: the player answers.")
YOU_GO = re.compile(  # the story takes the character somewhere: "you climb the stair", "she leads you out"
    r"\byou\b[^.!?\n]*\b(?:go|walk|leave|step|follow|cross|climb|descend|head|reach|arrive|enter|pass|turn\s+(?:back|away|into|onto|down|toward)|come|make\s+(?:your|for)|ride|slip|hurry|run"
    r"|set\s+out|wade|row|sail|drift|crawl|sneak|creep|stumble|trudge|tramp|march|travel|move|push\s+(?:through|open|past|into)|find\s+yourself|wake|stand\s+(?:in|on|at|before)|return"
    r"|(?:are|get)\s+(?:led|taken|carried|dragged|brought|marched|thrown|escorted|hauled|swept|shown))\b"
    r"|\b(?:lead|drag|carr|bring|tak|push|pull|march|escort|haul|guid|shov|show|usher|steer|sweep|throw|row|ferr)\w*\s+you\b|\b(?:the\s+two|both|all|four|three)\s+of\s+you\b", re.IGNORECASE)
# decision 394 (measured: four turns of one lesson with the same glance at the slate and the same whispered warning)
LESSON_ON = ("A lesson goes on here ({what}, the bell in {rest} minutes). If the character takes part: beside the answer to the player's words, one"
             " plain thing is taught, tried, asked or goes wrong in the room that has not been told yet. If they do something else, it is only heard"
             " in the background. If they leave, they are out in this turn, with the move, and nobody holds them back. No warning, gesture or remark from the turns before again.")
TRIAL_TRICKS = re.compile(r"\b(?:try|attempt|sense|draw|push|shape|force|charge|steal|break|smash|throw|steer|trick)\b", re.IGNORECASE)
TRIAL_WORDS = re.compile(r"\b(?:glass|plinth|vessel|crystal|hand|palm|fingers?|go\s+first|step\s+(?:up|forward)|my\s+turn|magic|blood|gift|circle"
                         r"|read|shows?)\b", re.IGNORECASE)
STEALING = ("The player's words steal. Whether it works the die decides: propose the roll (win: money or item, source: whose it"
            " is, against: who might notice) and end the story just before the grasp succeeds or fails.")
TAKING = ("The player's words take something in a house where everything belongs to someone: propose the roll (win: item, item:"
          " what it is, source: found, or whose it is; against: who might notice, or null; easy when nobody is near) and end the"
          " story just before the hand closes on it. Whatever else the player's words want after it waits for the die: propose no"
          " move and no sleep.")  # decision 348
# decision 400 (found with the player's words "I practice Ember": told as a story, no roll, no charge, nothing learned)
PRACTICE = ("The character practises {what}{hour}: a real exercise that can fail{price}. The code rolls for it, you propose no roll. Tell where they"
            " stand and how they begin, and stop before it works or fails. Who is here may watch or say a word.")
TRIFLE = ('The player\'s words pick up something that lies about outdoors. A trifle (a stone, a feather) needs no roll: tell it and'
          ' propose {"type": "receive", "giver": "found", "what": "item", "item": "what it is", "amount": "0", "reason": "picked'
          ' up"}. Anything of worth, or somebody\'s, needs the roll (win: item).')
MADE = ('What the character writes, draws or carves themselves is theirs and needs no roll: tell it, and if they keep it, propose'
        ' {"type": "receive", "giver": "found", "what": "item", "item": "what it is", "amount": "0", "reason": "made"}.')
ALL_DAY = re.compile(r"\b(?:until|till|all\s+(?:day|morning|afternoon)|whole|hours?|evening|night|dusk|dark)\b", re.IGNORECASE)
MADE_OF = re.compile(r"\b(?:brew(?:ing)?|cook(?:ing)?|bak(?:e|ing)|boil(?:ing)?|distil(?:l|ling)?|steep(?:ing)?|roast(?:ing)?|stew(?:ing)?|(?:prepar(?:e|ing)|mix(?:ing)?|mak(?:e|ing))\b[^.!?;]*"
                     r"\b(?:draughts?|potions?|poisons?|antidotes?|salves?|ointments?|tinctures?|teas?|soup|broth|remedy|concoctions?))\b", re.IGNORECASE)
POURED = re.compile(r"(?<!to )(?<!him )(?<!her )(?<!them )\b(?:pour|tip|empty|drink|swallow|sprinkle|smear|spread|spill|drizzle|down)\s+((?:\w+\s+){0,6}?\w+)(?=\s+(?:in|into|on|onto|over|out|down|to|and|at|with)\b|[.,;!]|$)",
                    re.IGNORECASE)  # it is out of the bottle, wherever it lands
USED_UP = ('What goes into the pot is used up, whether it turns out well or not: propose {{"type": "hand_over", "item": "its name", "quantity": 1, "to": null}}'
           " for each thing of the pack that went in, once it is in (not while they only lay things out). Growing things in the pack: {pack}.")
MISSED = ("The try at the {item} failed, the die has settled it: there is none, nothing to fill, take or put away. Tell that plainly;"
          " propose no roll and no receive for it. Trying again from the start is open to them.")
OWN_HANDS = re.compile(r"\b(?:write|copy|draw|sketch|scribble|jot|fold|carve|whittle|sew|knit)\b[^.!?;]*\b(?:put|slip|stuff|pack|hide|tuck|stash|slide|shove)\s+(?:it|them|the\s+(?:note|copy|page|sheet|drawing|sketch|letter))\b",
                       re.IGNORECASE)
_POCKETS = r"(?:pack|bag|pockets?|coat|cloak|robes?|satchel|sleeve|jacket|shirt|belt|purse|boot)"
# "and take my wages from the foreman" is no theft: what is theirs already, or is their due (measured, 394)
_THEIRS = r"(?!\s+(?:my|(?:the|your)\s+(?:wages?|pay|payment|change|reward|earnings))\b)"
TAKE_WORDS = re.compile(rf"\b(?:(?<!my )(?<!the )(?<!his )(?<!her )(?<!your )(?<!their )pocket|pick\s+up(?!\s+my\b)|(?:take|grab|snatch|lift)\b{_THEIRS}[^.!?;]*\b(?:(?:from|off|out\s+of)\s+(?:the|a|an|his|her|their)|with\s+me)"
                        rf"|(?:put|slip|stuff|pack|hide|tuck|conceal|stash|slide|shove|drop)\b(?!\s+(?:my|it\s+back|them\s+back|back)\b|[^.!?;]*\bback\s+(?:in|into|under|inside)\b)"
                        rf"[^.!?;]*\b(?:in|into|under|beneath|inside|up)\s+(?:my|the)\s+{_POCKETS}"
                        # "I take some food in my bag": told, and the bag stayed empty (the author's round, 397)
                        rf"|(?:take|grab|get)\b{_THEIRS}[^.!?;]*\b(?:in|into)\s+my\s+(?:pack|bag|pockets?|satchel|sleeve|purse))\b",
                        re.IGNORECASE)
ONLY_LOOKS = re.compile(r"\bwhat\s+(?:else\s+|all\s+)?(?:I\s+(?:can|could|might|may)|there\s+is\s+to)\b", re.IGNORECASE)  # "I check what I can put in my pocket"
SERVED = ("The player's words put food by for later. What stands on the table is there to be eaten and needs no roll: tell which food goes into the bag,"
          ' and for each thing (two at most) propose {"type": "receive", "giver": "found", "what": "item", "item": "what it is", "amount": "0",'
          ' "reason": "from the table"}. Cutlery, salt-pots and the like belong to the house.')  # decision 397
EATS = re.compile(r"\b(?:your|the)\s+(?:plate|bowl|supper|dinner|breakfast|lunch|meal|soup|stew|roast)\b|\byou\s+eat\b|\bin\s+front\s+of\s+you\b", re.IGNORECASE)
SEATS = ("When the character sits at table here: {places}. They keep these places until somebody gets up; say so if the player asks who sits where.")
OTHER_TABLES = " At the tables of their own Circles, out of easy talk: {who}."
MOVED_AWAY = " {who} was asked for space and sits further off."
SAME_CIRCLE = " The Trial has put {who} into {circle} as well: let the story show it once, in passing."
FIRST_BENCH = " The first-years without a Circle share a table until the Trial has called them all."
CALLED = re.compile(  # the name spoken words begin with, titles and a greeting before it left out (348)
    r"\W*(?:(?:hey|hello|hi|good \w+|excuse me|pardon me|magister|magistra|rector|brother|mother|master|mistress|dear)\W+){0,3}"
    r"(\w+(?: (?:von )?\w+)?)\s*[,!?.…:]", re.IGNORECASE)
FOUND_WORDS = {"found", "find", "the room", "the shelf", "the table", "the ground", "the floor"}
LETTER = re.compile(r"\b(?:letter|note|write|message)\b", re.IGNORECASE)
STEAL_WORDS = re.compile(r"\b(?:steal|pickpocket|pilfer|filch|swipe|rob)\b(?!\s+(?:away|out|in|into|off|up|down|through|past)\b)|\b(?:(?:take|pull|draw|lift|fish|slip|snatch)\b[^.!?;]*\b(?:out\s+of|from)\s+"
                         r"(?:his|her|their|the\s+(?:\w+\s+)?\w+['’]s|\w+['’]s)\s+(?:\w+\s+)?(?:pocket|coat|cloak|belt|bag|jacket|robes?|purse|satchel))\b"
                         # somebody's thing into one's own pocket: with its owner present it was a story without a die (measured, 400)
                         r"|\b(?:slip|sneak|palm|stash|tuck|slide)\s+(?:his|her|their|\w+['’]s)\s+(?:\w+\s+){1,3}?(?:in|into|up|under)\s+my\s+(?:\w+\s+)?"
                         r"(?:pockets?|coat|cloak|bag|jacket|robes?|sleeve|satchel|pack|boot)\b", re.IGNORECASE)
ROBS_CHEST = re.compile(r"\b(?:open|search|rummage|go\s+through|break\s+(?:into|open)|pick|force)\b[^.!?;]*(?:['’]s|\b(?:his|her|their))\s+(?:\w+\s+)?"
                        r"(?:trunk|chest|drawer|desk|locker|cupboard|coffer|strongbox|box)\b", re.IGNORECASE)
FARE_ROUTE = r"(?:ferryman|ferrywoman|boatman|coachman)"
CLOSE_BY = 15  # minutes: so near one goes over to speak to someone without saying so (336)
_WAITS = r"\b(?:wait|stay|rest|linger|hide)\b[^.!?;]*?\b(?:until|till|for)\s+"
WAIT_UNTIL = re.compile(_WAITS + r"(\d{1,2}|" + "|".join(said_in.HOURS) + r")(?::(\d\d))?\s*(?:o['’]clock|p\.?m\b|a\.?m\b|h\b|(?=[ .,;!?]|$))"
                        r"(?!\s*(?:minutes?|hours?|days?|weeks?|of|more|\w+\s+to|others?|students?|people))", re.IGNORECASE)
MIDNIGHT = re.compile(_WAITS + r"midnight\b", re.IGNORECASE)
WAITS_DARK = re.compile(_WAITS + r"(?:\w+['’]?\w*\s+){0,3}?(?:evening|dusk|dark|night|nightfall|sunset|sundown|sun)\b", re.IGNORECASE)
IS_EVENING = ("The player's words are at a later hour, and the clock has gone there: it is {now} now. The hours until then went by where the"
              " character was; give them half a sentence at most, then play the words from this hour on. Propose no time.")
ENDS_EVENING = "The player's words go on until the evening: the clock stands at {then} when this turn ends. Tell it up to there; propose no time."
# how long work takes by the time the turn passes; "until" a clock time or the next thing on the timetable is a day's
# work, as the player's "until the evening" means it (355, 360)
WORK_MINUTES = {"minutes": 15, "quarter_hour": 15, "hour": 60, "until_next": 480, "until": 480}
# decision 393: weeks that pass at once. The code has settled everything; the storyteller tells how it was
WEEKS_TASK = ("The player's words let a longer time pass, and the code has done it already: {span}, up to the morning of a {weekday} in {season}."
              " Sum this time up in one short paragraph: three to five plain sentences, about 50 to 90 words. First what the days were like, with"
              " one small ordinary thing that fits the season and the place. Then what came of it: the one or two things settled below that"
              " matter most, in plain words (a subject that goes well or badly, a formula that works now, lessons missed), never as a list."
              " If the player's words name somebody, one sentence on how it went with them, and propose bond. Nothing big happened"
              " that is not settled below: no fight, no death, no secret found, no stranger with news, no gift, no quarrel or promise."
              " Say nothing of what the character thinks or decides. No number of a day and no name of a month: people here say the weekday and"
              " the season. End on that morning, at {place}.")
WEEKS_SETTLED = "Settled by the code:"
WEEKS_WHY = ("The time stops here before the player wanted, because of this: {why}. End with it, as it reaches the character; the player"
             " decides what to do about it.")
# six days had passed, and "the past month brought the chill of autumn" (measured, 394)
WEEKS_ONLY = " Only {span} went by, whatever longer time the player's words name: say so, and tell of no more than that."
WEEKS_TAIL = ("After this time the player's words go on: \"{tail}\". Begin that in one or two sentences more (propose move if it takes"
              " them somewhere else) and stop where somebody has to answer or it could go wrong.")
# the sums are the code's, the judgment stays the storyteller's (360): a small model paid a Pfennig a day (measured)
WEEKS_LIVING = ("They lived away from the college. {days} days of living cost altogether: {costs}. Propose one pay with one whole sum for all of it together;"
                " whoever cannot pay had a corner for a little work.")
LIVING_PLAIN = "{sum} for whoever lives as working people do ({meal} a day, {bed}), which is the rule here"
LIVING_DEAR = "{sum} with {bed}, only if the player's words or the story before gave them that"
LIVING_HOME = "{sum} for food ({meal} a day); their roof costs nothing, it is their own"
WEEKS_OWN = "They lived away from the college, under a roof of their own, on what they caught or grew: these weeks cost them nothing. Propose no pay."
WAGE_AGREED = " Agreed before, a day: {wage}; for the whole time {sum}. Keep to it, unless something told since has changed it."
WEEKS_WORK = ("They worked: {work}. That brings altogether, as examples: {wages}. You judge what this work is worth beside these, by how hard and how"
              " skilled it is; some of it may be paid in food or a bed. Propose one receive with the sum for the whole time; the giver may be"
              " someone without a name (\"the foreman\").")
WEEKS_WITH = "With them in this time, though not here now: {people}."
WEEKS_HELD = ("The player wants to let days pass, but the code holds the time: {why}. No day passes in this turn. Tell what is at hand now;"
              " the player decides.")
WEEKS_KINDS = (Pay, Receive, BondChange, NoteChange, StoryChange)
NIGHT_AFTER = 60  # "at night": this long after the curfew began
BEGINS_SOON = 120  # minutes: what begins where they are is told toward; not a feast two hours off (394)
NIGHT_TOLD = re.compile(r"\b(?:(?:until|till|by|at|toward|before)\s+(?:the\s+)?(?:\w+\s+){0,3}(?:dawn|daybreak|sunrise|morning|daylight)|(?:the\s+)?(?:first|dawn|morning)\s+(?:(?:gr[ae]y|pale)\s+)?light"
                        r"|(?:the\s+)?next\s+morning|(?:the\s+)?night\s+(?:passes|goes\s+by|is\s+over)|you\s+(?:wake|sleep))\b", re.IGNORECASE)
NOT_YET = re.compile(r"\b(?:not|never|nobody|no\s+one|\w+n['’]t|will|would|leaves?|departs?|opens?|closed|shut|starts?|begins?|before)\b", re.IGNORECASE)
TIME_TOLD = re.compile(r"\b(?:(?:hours?|minutes|(?:rest|remainder)\s+of\s+the\s+\w+|the\s+(?:morning|afternoon|evening|day|night))\s+(?:pass(?:es)?|go(?:es)?\s+by|slip(?:s)?\s+(?:by|away|past)|wears?\s+on|drags?|crawls?|later)"
                       r"|(?:until|till|by)\s+(?:the\s+)?(?:\w+\s+){0,2}(?:noon|midday|evening|dusk|nightfall|sunset|dawn|morning|afternoon)|an?\s+hour\s+later)\b", re.IGNORECASE)
LAST_MINUTE = schedule.DAY_MINUTES - 1  # as far as waiting goes: the day after begins with sleep (254)
NO_FARE = ("The way to {place} costs {fare} (ferry or toll) and the character has {money}: the code does not let them across, so"
           " they do not arrive. Tell it up to the landing or the toll, where it is asked for; propose no move there.")
# decision 400: story and purse agree. Said beforehand where the player's own words name too much; else the reply is told once more
BEYOND_PURSE = ("The character has {money}, no more: {named} cannot be paid. Tell how it falls short, in their hand or in the other one's face; propose no payment"
                " beyond what they have.")
HANDS_OUT = re.compile(r"\bI\s+(?:\w+\s+){0,2}?(?:pay|give|hand|count|put|slide|toss|buy|rent|bet|stake)\b", re.IGNORECASE)
HANDED = re.compile(r"\byou\s+(?:\w+\s+){0,2}?(?:pay|hand|give|count|put|slide|push|press|toss|lay|drop|tip|buy)\b", re.IGNORECASE)
AT_THE_DOOR = " The locked door to {place} is there: they stand before it and stay outside; propose no move behind it."
AT_DOOR = re.compile(r"\b(?:listen|eavesdrop|knock|(?:look at|examine|study|inspect)\b[^.!?;]*\bdoor)\b", re.IGNORECASE)
ASKS = re.compile(r"\b(?:i|and|then)\s+(?:\w+ly\s+)?(?:ask|tell|talk|speak|inquire)\b", re.IGNORECASE)
GET_IN = re.compile(r"\b(?:pick|open|break|force|enter|slip in|get in|inside|unlock)\b", re.IGNORECASE)
PAYS_BACK = re.compile(r"\b(?:i\s+)?(?:pay|give|hand)\b[^.!?;]*\bback\b|\b(?:i\s+)?(?:repay|settle|clear)\b", re.IGNORECASE)
NOT_NOW = re.compile(r"\b(?:not|don't|never|later|tomorrow|soon|if|when|until|unless|promise|offer|could|would|want|wish)\b", re.IGNORECASE)
TOWN_PLACES = re.compile(r"\b(?:square|market|street|lane|alley|bridge|quay|wharf|docks?|pier|harbour|gate|well|yard|stables?|inn|tavern|alehouse|smithy|forge|bakery|mill|shop|stall"
                         r"|chapel|church|temple|bath\s?house|warehouse|granary|graveyard|cemetery|garden|orchard|wall|tower|hall|kitchen|cellar|barn|attic|roof)\b", re.IGNORECASE)
DEAL_WORDS = re.compile(r"\b(?:job|advance|up\s?front|half|deals?|hir(?:e|ed|ing)|pay(?:ment)?|paid|wages?|reward|bounty|bargain|agreed|work|earn\w*)\b", re.IGNORECASE)
# decision 413: a life far from the college
URBAN = re.compile(r"\b(?:market(?:place)?|square|harbour|quay|wharf|docks?|pier|town\s+hall|street|lane|alley)\b", re.IGNORECASE)  # in the town, however far off the story puts it
COUNTRY = re.compile(r"\b(?:forests?|woods?|woodlands?|copse|grove|fields?|meadows?|pastures?|hills?|river(?:bank|side)?|stream|brook|shore|beach|coast|cliffs?|dunes?|heath|moors?"
                     r"|bog|marsh|outskirts|countryside|vineyards?)\b", re.IGNORECASE)  # what lies round every town
COUNTRY_MINUTES = 20
PASSAGE = re.compile(r"\b(?:ship|vessel|passage|berth|boat|coach|cart|wagon|caravan|how\s+(?:far|long)|way|road|route)\b", re.IGNORECASE)
STAYS_HERE = ("The player's words ask for the way or a passage; they do not set out. Somebody may agree to take them, say when it leaves and what it costs. The start is the"
              " player's to say: at the end the character is still here. Propose no move there.")
BED_FROM = 14 * 60  # who has taken a bed for the night and lies down from here on sleeps until the morning
FOR_THE_NIGHT = re.compile(r"\b(?:room|bed|cot|chamber|loft|straw|lodging|place|corner)\b[^.!?]*\b(?:night|tonight)\b|\bfor\s+the\s+night\b"
                           r"|\b(?:take|rent|want|ask\s+for|look\s+for)\s+(?:a|the)\s+(?:\w+\s+)?(?:room|bed)\b|\bmy\s+(?:room|bed|chamber|loft)\b", re.IGNORECASE)
LODGES = re.compile(r"\b(?:room|bed|lodgings?|chamber|loft|cot|board|rent|accommodation)\b", re.IGNORECASE)
RENTED_FOR = re.compile(rf"\b(?:({'|'.join(sorted(NUMBERS, key=len, reverse=True))}|\d{{1,2}}|the|this|per)\s+)?(?:(?:whole|full|entire)\s+)?(night|week|fortnight|month)s?\b", re.IGNORECASE)
NIGHTS = {"night": 1, "week": 7, "fortnight": 14, "month": 28}
MOST_RENT = 90 * 24 * 60  # minutes: nobody rents for longer at once
STRAW = 3  # Pfennig a night, the cheapest there is: less than that has not paid for so many nights
SHORT_SLEEP = re.compile(r"\b(?:nap|doze|hours?|while|bit|minutes?|moment|until|till)\b", re.IGNORECASE)
SEEKS_BED = re.compile(r"\b(?:look|search|hunt)\s+(?:around\s+)?for\s+[^.!?;,]*\b(?:sleep|camp|night|bed|room|inn|shelter)\b", re.IGNORECASE)
HALF_DAY = 240  # minutes of work an advance stands for: only gross nonsense is caught (360)
FERRY_NAMED = re.compile(r"\b(?:ferry|ferries|across|cross)\b", re.IGNORECASE)
NO_WARE = re.compile(r"^(?!.*\b(?:key|ticket|chit|token)\b).*\b(?:lodgings?|accommodation|rent|passage|berth|fare|ride|(?:room|bed|seat)(?=\s*$|\s+(?:for|at|in|on|to|and)\b)"
                     r"|(?:night|week|month)(?:['’]?s)?\s+(?:stay|board)|(?:nights?|weeks?|months?)\s+(?:at|in)\s+the)\b", re.IGNORECASE)  # paid for and not carried
FERRY_ASKED = re.compile(r"\b(?:fare|passage|ferry|across|other\s+(?:side|shore|bank)|row\s+(?:me|us)|crossing)\b", re.IGNORECASE)
ON_BOARD = re.compile(r"\byou\s+(?:step|climb|clamber|jump|hop|get)\s+(?:aboard|(?:in|on)(?:to)?\s+the\s+(?:\w+\s+)?(?:ferry|boat|skiff|barge))\b|\b(?:casts?|pushe?s)\s+off\b", re.IGNORECASE)
ROADS = re.compile(r"\b(?:road|track|trail|highway|path|way|crossroads|bridge|ford)\b", re.IGNORECASE)
INTO_THE_STREET = re.compile(r"\byou\s+(?!(?:could|might|may|can|would|want|hope|plan|see|hear|watch|look|do\s+not|don['’]t)\b)(?:[\w'’]+\s+){0,2}?"
                             r"(?:step|push|walk|slip|head|stride|stumble|hurry|leave|go|march|duck|emerge|are)\w*\b[^.!?;“”]{0,70}?\b(?:out\s+(?:in|on)?to|back\s+(?:in|on)?to|(?:in|on)to)\s+the\s+"
                             r"(?:[\w-]+,?\s+){0,3}?(?:streets?|square|lanes?|alley|drizzle|rain|sleet|snow|air|night|daylight|sunlight|cobbles|mud)\b", re.IGNORECASE)
LOCK_COMMON = {"brass", "heavy", "wooden", "rusty", "stone", "steel", "chamber", "house", "tower"}  # words of a lock that name no lock
LOCK_SKILL = re.compile(r"\b(?:locks?|bolts?|padlocks?|break(?:ing)? in(?:to)?|get(?:ting)? in(?:to)?)\b", re.IGNORECASE)
NOT_WAITING = re.compile(r"\b(?:not|don't|never|if|when|whether|while|should)\b", re.IGNORECASE)
ORDERS = re.compile(r"\b(?:buy|purchase|order|rent)\b", re.IGNORECASE)
SETTLED = said_in.SETTLES
AGREES = re.compile(r"(?:^|[.!?,])\W*(?:yes|yeah|aye|good|fine|agreed|deal|done|sure|gladly|all right|alright|okay|ok)\b|\b(?:agreed|it's a deal)\b"
                    r"|\bi(?:['’]ll| will)?\s+take\s+(?:it|them|that|both|one|the\s+room)\b|\b(?:put|lay|count)\b[^.!?]*\b(?:coins?|money|counter|bar)\b", re.IGNORECASE)
REFUSES = re.compile(r"\b(?:no|not|don't|won't|never|too\s+(?:much|dear|expensive|steep)|later)\b", re.IGNORECASE)
BUY_WORDS = said_in.BUYS
PAY_WORDS = re.compile(r"\b(?:pay|give|hand|buy|offer|tip|toss|slip|repay|settle|treat|lay|put|push|throw|drop)\b", re.IGNORECASE)
FARE_WORDS = re.compile(r"ferry|toll|passage|crossing", re.IGNORECASE)
MEET_WORDS = re.compile(r"(?=.*\b(?:ask|invite|suggest|arrange|meet|will you|come)\b)"
                        r"(?=.*\b(?:tomorrow|tonight|later|this evening|(?:mon|tues|wednes|thurs|fri|satur|sun)day|at \w+ o'clock|after)\b)"
                        r"(?=.*\b(?:with me|with us|meet|join|come)\b)", re.IGNORECASE | re.DOTALL)
BUYING = ("The player's words ask to buy or order something. If someone here, or where they arrive in this turn, sells it,"
          " that person names the price or asks back what they need to know, and waits: the player answers in the next turn."
          " Nothing changes hands yet and you propose neither buy nor pay, unless the player's words already name the price"
          " or hand over the money. If nobody there sells it, tell where one might get it.")
AGREED = ("The player's words agree to the price just named or pay it: the money and the thing change hands in this turn."
          " Propose buy for a thing to keep, pay for a drink, a meal, a room or a service, with the price named; no roll.")
# the player's words again at the very end: five thousand characters of lists stood behind them, and small models told
# the turn before once more (measured on two free models: 3 of 35 turns without, 0 of 36 with; decision 353)
NOW = "Tell the turn for these words of the player, and nothing else first (what was told before is over):"
TOO_DEAR = ("The player's words agree to a price of {price}, but the character has only {money}: they count it out and it does not"
            " reach. Nothing is bought, nobody lies down for the night and no hours pass. Whoever asked the price sees the"
            " few coins and answers as they are: no, a cheaper corner, work for it, credit from someone who trusts them. Stop"
            " there; the player answers.")  # decision 353
ROOM = ("The player's words want to sleep here, and a bed for the night costs {price} ({what}); the character has {money}."
        " Whoever keeps the house names this price and waits: the player answers in the next turn. Nobody lies down yet, nothing"
        " changes hands and no night passes. If the money does not reach, they say what else there is: work, a corner, the door.")
PAYS_NOW = re.compile(r"\byou\s+(?:\w+\s+){0,2}?(?:pay|hand|give|count|put|slide|toss)\b", re.IGNORECASE)
OUTSIDE = re.compile(r"\b(?:outside|outdoors|under\s+the\s+(?:open\s+)?(?:sky|stars)|stables?|barn|hayloft|shore|beach)\b", re.IGNORECASE)
PRICES = ("What things usually cost here, as examples: {prices}. Judge everything else in proportion to them, and by place,"
          " season, need and who is asking. Sellers name about that, unless they have a reason of their own.")
DEAR = " (food is dear here now, after a bad harvest)"
WAGES = ("What a day's work usually brings, as examples: {wages}. You judge what this work is worth: how long, how hard, how"
         " dangerous, how skilled, and who pays; a master's hour or a great risk may be worth many days, a clumsy hand"
         " less, and some pay in food, a bed or a promise. When it is done and paid, propose receive with money and the sum"
         " you tell; the giver may be someone without a name (\"the foreman\"). Prices to compare: {prices}.")
SALE = ("A sale is hand_over for the thing and receive for the money, both in this turn, when buyer and character agree on the"
        " price. Traders buy below what they sell for; you judge what it is worth to this buyer.")  # decision 360
# decision 343: the hearing before the Rector
HEARING_OPENS = ("The hearing is on: {rector} sits at the high table and speaks as the Rector of an academy, stern and fair."
                 " Those who saw it are heard: {charge}. Tell the charge and what the witnesses say, true to what they saw and"
                 " to what they think of the character, and end with the Rector asking the character what they have to say."
                 " No verdict yet, no roll.")
APPEAL_OPENS = ("The new hearing is on: {rector} sits at the high table. The character was expelled for this: {charge}. Tell"
                " who speaks for them and who against, and end with the Rector asking why she should take them back. No verdict"
                " yet, no roll.")
PLEADING = ("The player's words are the character's defence before {rector}: {charge}. The code rolls how it is received. Tell"
            " how they speak and how the hall listens, in their own words and no better ones, and stop before the verdict."
            " Propose no roll and no change of place.")
RETURN_SET = ("The player's words ask the academy for a new hearing, and it is granted: they are heard on day {day} at"
              " {start} in the hall. Tell how the word reaches them still in this scene, within the hour, with the day"
              " and the hour, and who at the school had a hand in it; no night passes.")
RETURN_NOT = ("The player's words ask the academy to take the character back, and the answer is no for now: {why} Tell how that"
              " answer comes, and let it show what would help.")
# decision 392: the final examination
FINAL_OPENS = ("The final examination is on: {rector} sits at the high table with the teachers, the hall is empty otherwise. Tell briefly how the"
               " character is called forward and how one of the teachers they know looks at them, and end with {rector} asking what they"
               " will show; it is theirs to choose. No result yet, no roll.")
FINAL_SITS = ("The player's words are what the character shows at the final examination, before {rector} and the teachers; the code rolls how it goes,"
              " on {skill}. Tell how they begin and how the hall falls silent, as they said it and no better, and stop before it succeeds or fails."
              " Propose no roll and no change of place.")
FINAL_CHEATS = " They try it with a trick, right under the teachers' eyes; do not say yet whether anybody notices."
FINAL_SET = ("The player's words ask to sit the final examination, and the Rector grants it: day {day} at {start} in the Storm Hall, before her and the"
             " teachers. The character shows one thing of their own choice. Tell how the answer reaches them in this scene, with the day and the hour;"
             " whoever hears of it may think it early or late. No day passes.")
SET_NAMES = {"final": {"exam", "examination", "final exam", "final examination", "finals"}, "hearing": {"hearing"}, "detention": {"detention"},
             "meeting": {"meeting", "appointment"}}
SUMMONED = "summoned:"  # how a summons of the night begins (valar.night)
PREPARES = re.compile(r"\b(?:practi[sc]e|study|prepare|revise|train|ready\s+myself|get\s+ready|learn|read\s+up)\b", re.IGNORECASE)
FINAL_LATER = ("The character's final examination is on {day}, in {days} days, at {start} at {place}, and not before: until then no examiner sits there, nobody"
               " examines them, and nothing they show now counts.")
FINAL_TODAY = "The character's final examination is today at {start} at {place}, and not before: until then nobody examines them."
FINAL_NOT = "The player's words ask to sit the final examination, and the answer is no for now: {why} Tell how that answer comes."
FINAL_WORDS = r"(?:(?:the|my|a|this)\s+)?(?:final|leaving|graduation)\s+exam(?:ination)?s?\b"
ASKS_FINAL = re.compile(  # asked for, not only spoken of ("I ask Lene about the final exams")
    r"\b(?:sit|take|try|attempt|register for|sign up for|put (?:my|her|his|their) name down for|apply for|be admitted to|be examined in|request|"
    r"ask(?: \S+){0,4}? for)\s+(?:for\s+)?" + FINAL_WORDS + r"|\b(?:ask|want|wish|like|ready)\b[^.!?]{0,40}\bto graduate\b"
    r"|\blet me (?:graduate|be examined)\b", re.IGNORECASE)
WISHES = re.compile(r"\b(?:ask\w*|request\w*|beg|tell\w*|say|says|want\w*|wish\w*|like|decide\w*|go|register|sign up|put)\b", re.IGNORECASE)
WONDERS = re.compile(r"\b(?:how|when|what|which|who|why|whether|if|about|before|after|until)\b|\b(?:will|do|did|would|are|have|can|should) you\b"
                     r"|\byou (?:want|will|should|must|have|are)\b", re.IGNORECASE)
NOT = re.compile(r"\b(?:\w+n['’]t|not|never)\b", re.IGNORECASE)
ASKS_IF = re.compile(r"\bask\w*\b[^.!?]*?\b(?:(?:if|whether|when)\s+(?=I\b)|(?:if|whether)\s+(?=(?:she|he|they)\s+(?:may|can|could|might|is allowed)\b))", re.IGNORECASE)
SOME_DAY = re.compile(r"^[^.!?\n]*\b(?:some ?day|one day|next year|later|eventually|in a few years)\b", re.IGNORECASE)
SHOWS = re.compile(r"\b(?:show\w*|demonstrat\w*|perform\w*|recit\w*|begin|start|commence|(?:do|give|try) (?:it )?my best)\b", re.IGNORECASE)
PLEADS = re.compile(r"[\"“”„«»]|\b(?:confess|admit|deny|explain|apologi[sz]e|defend|plead|say|tell|swear|beg|silent)\b", re.IGNORECASE)
ASKS_BACK = re.compile(r"\b(?:new hearing|take me back|be taken back|readmi\w+|return to the academy|appeal|pardon)\b", re.IGNORECASE)
WEAPON = re.compile(r"\b(?:knife|dagger|blade|sword|axe|hatchet|spear|crossbow|scalpel|razor|stab(?:s|bed)?)\b", re.IGNORECASE)
STRIKES_THERE = ("They go to {who} to lay hands on them: the die decides whether it succeeds. Propose the roll with {who} as"
                 ' "against", tell the way there and the run-up, and stop before the hand or the blade arrives.')
HOUR_PAST = ("The player's words wait until {then}, but it is {now}: that hour is over for today, and a night lies before the"
             " next. No time passes for it. Tell the hour as it is, and nothing of what would happen at {then}.")
MEETING = ("The player's words ask someone for a meeting at a later time. If they agree, propose the appointment with who, place,"
           " day and a clock time: without it nobody comes. If they refuse, none.")
OWED_WORDS = re.compile(r"\b(?:debts?|money|owe|loan)\b", re.IGNORECASE)
HEADS_PAST = ("It is after curfew: whether the character reaches {place} unseen is the die's, and the code rolls it. Tell only"
              " how they set out, nothing of the way or the arrival, and propose no roll.")
OWN_ROOM = r"(?:common room|dormitory|dorm|room)"
PASSES_KM = 40  # a way so long is told with what lies along it (decision 382)
WORD_REACH = 120  # minutes on the way: so far a common word for a place ("the inn") means the written place (decision 316)
PLACE_LEAD = re.compile(r"^(?:(?:in|into|at|on|to|towards?|by|near|outside|inside)\s+)?(?:(?:the|a|an|my|our)\s+)?")

FAR_WORDS = {"tower", "gate tower", "dungeon", "gaol", "jail", "watch house", "alehouse", "guild house"}  # alone they mean the one near by
PROMPT_TEXT: str | None = None  # the author's own storyteller prompt from the engine room (decision 301)
WORLD_TEXT: str | None = None  # the author's own world text from the engine room


SPEAKER_RULE = (  # decision 306: added by the code, also to the author's own prompt, so the right face is shown
    "\n\nMark who speaks: put the speaker's name in double square brackets right before every opening quotation mark,"
    " e.g. [[Lene Achterberg]]“Eight sharp.” or [[the caretaker]]“Boots off.” Mark every quote, also a second one by"
    " the same person. The reader never sees the marks; they only put the right face beside the words. So every sentence"
    " must be whole without them: write [[Lene Achterberg]]“Eight sharp,” Lene says. Never: “Eight sharp,” says.")


# measured: small models set a speaker's mark at the start of the story before the quotation mark, and the reply broke (319)
TEXT_FORM = '"text" is one JSON string in double quotes: it opens with a sentence of narration, never with a mark.'


def load_story_prompt(path: Path = PROMPT_PATH, world: str | None = None) -> str:
    """The storyteller's prompt; `world`: the world text as the author keeps it in the vault (decision 291). The
    engine room's own versions stand in for the built-in prompt and world (decision 301)."""
    text = PROMPT_TEXT if PROMPT_TEXT is not None and path == PROMPT_PATH else path.read_text(encoding="utf-8").strip()
    if world is None:
        world = WORLD_TEXT if WORLD_TEXT is not None else SETTING.world
    text = text if "[[" in text else text + SPEAKER_RULE
    return text.replace("{world}", world or "-").replace(
        "{language}", LANGUAGE)


@dataclass(frozen=True)
class Session:
    """The Rector's hall in this turn (decisions 343 and 392): a hearing or an examination that is on, or the wish for one."""

    kind: str  # "opens", "rolls", "asked" or "refused"
    line: str  # what the storyteller is told
    action: Action | None = None  # what the code does: the roll, or what was asked for
    result: TurnResult | None = None
    why: str = ""


@dataclass
class _Applied:
    steps: list[tuple[Action, TurnResult]] = field(default_factory=list)  # hard changes, in order
    npcs: list[TurnResult] = field(default_factory=list)
    notes: list[TurnResult] = field(default_factory=list)
    bonds: list[TurnResult] = field(default_factory=list)
    place: list[TurnResult] = field(default_factory=list)
    corrections: list[str] = field(default_factory=list)
    opened: TurnResult | None = None  # a hard change that opened a roll: a lock, the curfew patrol (decision 256)


def _announcement(turn: TurnResult) -> str:
    opened = next(e for e in turn.effects if e.type == "open_roll")
    return f"\n\n{ANNOUNCE} {opened.reason.rstrip(' .!?')}. {t('announce_end')}"


class Storyteller(GameMaster):
    """The game master with one call per turn. Same entry points as GameMaster: play, roll, opening."""

    _lacks = False  # the words give away or sell what is not in the pack (351, 353)
    _free_ride = False  # a won roll has settled the fare (394)
    _weeks_worked = 0  # the same over weeks that passed at once (393)
    _spoken_to = False  # whom the words speak to is close by, and the character goes over (336, 412)
    _fell = False  # the player's words are at evening, and the clock has gone there (412)
    _poor_pay = (0, 0)  # what bad work may still bring after a failed roll, and the minutes it took (412)
    _worked = 0  # the minutes of work in this turn that someone may pay for (355, 360)
    _sold: tuple[str, int] | None = None  # the item sold in this turn and how many (360)
    _slept_first = False  # the night passed before the player's words were told (355)
    _fetch: tuple[str, str] | None = None  # who is asked along and where they are, when it is not here (355)
    _lies_here = _wants_bed = False  # they sleep where they are, or in their own bed, by the player's own words (404)
    _sits_through: ScheduleEntry | None = None  # the lesson to come that the words wait for the end of (354)

    def __init__(
        self,
        conn: sqlite3.Connection,
        client: ModelClient,
        *,
        campaign_id: str,
        player_id: str,
        content: Content = CONTENT,
        wiki: Wiki | None = None,
        prompt: str | None = None,
    ) -> None:
        super().__init__(conn, client, campaign_id=campaign_id, player_id=player_id, content=content, wiki=wiki,
                         prompt=prompt if prompt is not None else load_story_prompt())

    # --- a free turn ---

    def _play(self, request_id: str, player_input: str) -> GmResult:
        text = practice.heard(_check_input(player_input))
        stored = self._stored(request_id, text)
        if stored is not None:
            if stored.narration is None and stored.turn_request_id:  # the outcome's narration failed: fetch it
                return self._outcome(request_id, text, self._replay_turn(stored.turn_request_id), recorded=True)
            return self._replay_story(request_id, stored)

        if self._status().open_roll is not None and self.content.timetable:
            raise RollFirst(t("roll_first"))  # the school's web page shows the die; text would only be refused (254)
        self._sought = self._at_hand = self._absent = self._door = self._unpaid = self._waits_at = self._past = self._sits_through = self._fetch = None  # what the words of this turn mean (_heads_for)
        self._served = False
        self._wake(request_id, "p", text)
        held = self._weeks(request_id, text)  # weeks the player's words let pass (393)
        if isinstance(held, GmResult):
            return held
        nights = self._night_first(request_id, text)
        waited = self._wait_until(request_id, text)
        session = self._session(request_id, text)  # a hearing, or the wish for one (343)
        memory = self._memory()
        built = self._context(text, memory.last_narration)
        self._threads_open = any(item.section == "faeden" for item in built.items)
        can_roll = self._status().open_roll is None
        demand = can_roll and self.demanded  # the player's word: this needs a roll (400)
        fights = self._status().duel is not None and not self._bedtime(text) and self._heads_for(text) is None \
            and (uses_magic(text) or not dice.pauses(text))  # else they leave (338), or only talk (402)
        magic = can_roll and (uses_magic(text) or fights)  # a duel's turn is a roll (268)
        speaks = can_roll and self._speaks(text)
        exercise = self._exercise(text, waited=waited is not None) if can_roll and session is None and not fights and not self._bedtime(text) else None
        own = exercise[0] if exercise is not None else None  # the code's own proposal for the die (400)
        keeps = can_roll and not magic and self._takes(SPEECH.sub(" ", text))
        made = keeps and _says(OWN_HANDS, SPEECH.sub(" ", text))  # a note one writes and pockets is no theft (395)
        stake, came = self._last_stake(SPEECH.sub(" ", text)) if keeps else (None, False)
        self._missed, self._theirs = (None, stake) if came else (stake, None)
        gathers = can_roll and not magic and self._goes_gathering(SPEECH.sub(" ", text), memory.last_narration)
        takes = keeps and not made and not gathers and stake is None  # what the die just brought is theirs already
        # where the words take them, not where they stand: wine out of the cellar, asked for at the landing (355)
        there = self.content.locations[(self._heads_for(text) if takes else None) or self._status().location_id]
        self._gathers = gathers
        self._served = takes and self._from_the_table(SPEECH.sub(" ", text), there.location_id, memory.last_narration)
        self._trifle = gathering.KINDS if gathers else 2 if self._served else int(made or takes and not there.indoors)  # so many a turn
        grasps = takes and there.indoors and not self._served  # somebody's house: the die decides (348)
        ruled = self._die(text, magic=magic or own is not None, grasps=grasps, session=session is not None) if can_roll and not demand else None
        die = ruled.answer if ruled is not None and ruled.answer != "no" else ""
        # decision 400: an attack, a theft and magic always bring the die. The reply is not sent back for it: what it forgets, the code fills in
        bound = "" if not can_roll or own is not None else "magic" if magic else "taking" if grasps else ruled.why if ruled is not None and ruled.why in BOUND else ""
        told = memory.last_narration or ""
        adapter, lines = self._reply_form(told=told, roll=can_roll and own is None and (ruled is None or ruled.answer != "no"), must="own" if own is not None else "again" if demand else "code" if bound else "",
                                          magic=magic and own is None, grasps=grasps, speaks=speaks, die=die, said=text)
        form = len(lines)  # what follows are the hints of this turn
        if exercise is not None:
            lines.append(exercise[1])
        appointment = self._appointment(text) if can_roll else None
        struck = self._struck(text) if can_roll and not magic else ""
        if demand and own is None:
            lines.append(DIE_DEMANDED)
        if ruled is not None:
            lines.append({"yes": DIE_DECIDES, "open": DIE_WEIGHED, "no": DIE_NOT}[ruled.answer].replace("{why}", ruled.why))
            if ruled.answer == "open":
                lines += [DIE_HINT.format(what=ruled.why)] if ruled.why else []
                lines += [DIE_EXAMPLES.format(them="; ".join(f"“{one}”" for one in dice.EXAMPLES[-dice.EXAMPLES_SHOWN:]))] if dice.EXAMPLES else []
        if struck:
            lines.append(struck)
        if appointment is not None:  # decision 258: the code walks there and waits; the model tells it
            lines.append(self._appointment_line(*appointment))
        ending = self._ending(text) if can_roll and appointment is None else None
        note = self._not_now(text) if appointment is None and ending is None else None
        if note:  # "I go to Storm Lore" after it ended (measured, 258)
            lines.append(note)
        nap = self._nap(text) if can_roll and appointment is None and ending is None else None
        self._napping = nap
        if nap is not None:  # measured: the story told a whole night, the clock stayed in the afternoon (317)
            now = self._status().clock.time
            wakes = schedule.minute_of(now) + nap
            lines.append(f"It is {now}, broad day, no time for the night's sleep: the character sleeps only a short while and"
                         f" wakes at {wakes // 60:02d}:{wakes % 60:02d}, the same day. Tell where they lie down (move there if it"
                         " is another place), the nap and the waking, never a night or a morning. Propose sleep; the code"
                         " lets that time pass.")
        if ending is not None:  # "After the lesson I ask Funck …" (measured, 258)
            lines.append(f"Timetable: the player's words wait for the end of {ending.what} ({ending.end}). The clock runs on"
                         f" to {ending.end}: tell the rest of it in a sentence and play what comes after; propose no time.")
        free = can_roll and appointment is None and ending is None and nap is None
        self._lies_here = _sleeps_out(SPEECH.sub(" ", text))
        self._wants_bed = _says(BED_WORDS, SPEECH.sub(" ", text))
        bedtime = free and not grasps and self._bedtime(text)  # what is taken along is won by the die first (355)
        # a bed at an inn is asked for first (344), also from down the street (353)
        inn = self._inn_meant(text) if bedtime else None
        room = self._room(text, memory.last_narration, inn) if bedtime else None
        if room is not None and room[0] == "ask":
            bedtime = False
            lines.append(room[1])
        if bedtime:  # measured: a small model told the night and forgot the sleep; the clock stood at six in the evening (320)
            lines.append(("The character sleeps right where they are, as the player says: the code lets the night pass."
                          if self._lies_here else
                          "The character sleeps where they are, away from the college: the code lets the night pass."
                          if self.content.away(self._status().location_id) and self._bed() is None else
                          "The character goes to bed for the night: the code takes them to their bed and lets the night pass.") +
                         " Tell how the day ends and how they fall asleep, nothing of the morning.")
        agrees = can_roll and self._agrees(text, memory.last_narration)
        price = _first_price(_offer(memory.last_narration)[1])[0] if agrees else 0
        short = price > self._status().money_pennies  # what they agree to and cannot pay (353)
        if short:
            bedtime, room = False, None
            lines.append(TOO_DEAR.format(price=rules.format_money(price), money=rules.format_money(self._status().money_pennies)))
        elif agrees:
            lines.append(AGREED)
        elif can_roll and _says(ORDERS, SPEECH.sub(" ", text)) and not _says(SETTLED, SPEECH.sub(" ", text)):
            lines.append(BUYING)  # the seller asks back (the author's choice, 342)
        if can_roll and self.content.timetable and self._here()[0] and _says(MEET_WORDS, text):
            lines.append(MEETING)  # measured: Lene said yes to tomorrow evening, and the game forgot it (335)
        if session is not None:
            lines.append(session.line)
        pleads = session is not None and session.kind == "rolls" and can_roll
        if speaks and not pleads:  # measured: the story ended before the answer (324)
            lines.append(REPLIES)
        purses = self._purses(text) if can_roll else ""
        if purses:
            lines.append(purses)
        goal = self._heads_for(text) if free and not bedtime else None
        lacks = said_in.gives_missing(SPEECH.sub(" ", text), [title for title, _ in self._pack().values()]) if can_roll else None
        self._lacks = bool(lacks)
        if lacks:
            lines.append(LACKS.format(what=lacks))
        self._goal = goal
        lesson = next((e for e in self._now_on() if e.kind == "class" and e.location_id == self._status().location_id), None)
        if session is None and appointment is None and (later := self._final_later(f"{text}\n{memory.last_narration}")):
            lines.append(later)
        if lesson is not None and session is None and appointment is None and ending is None and goal is None:
            lines.append(LESSON_ON.format(what=lesson.what, rest=schedule.minute_of(lesson.end) - schedule.minute_of(self._status().clock.time)))
        self._walks_off = goal is not None or not free or bool(bedtime)  # the player's own words leave (a duel, 338)
        if goal is not None:  # measured: the story walked to the lake, the character stayed in the hall (318)
            lines.append((HEADS_PAST if self._patrolled(goal) else HEADS_FOR).format(place=self.content.locations[goal].name)
                         + self._there(goal)
                         + self._walks_with(text, goal)
                         + ((SPOKEN_TO if self._spoken_to else SOUGHT).format(who=self._sought, place=self.content.locations[goal].name) if self._sought else "")
                         + (AT_THE_DOOR.format(place=self.content.locations[self._door].name) if self._door else ""))
        elif free and not bedtime and (journey := self._journey(text, asked=True)):
            lines.append(journey)
        if goal is not None and self._sought is not None and unwanted_act(text):
            lines.append(STRIKES_THERE.format(who=self._sought))
        if self._past is not None and waited is None:
            lines.append(HOUR_PAST.format(now=self._status().clock.time, then=self._past))
        if nights is not None:
            lines.append(nights[1])
        if held:
            lines.append(WEEKS_HELD.format(why=held))
        if waited is not None:
            lines.append(IS_EVENING.format(now=self._status().clock.time) if self._fell else
                         f"The character has waited: it is {self._status().clock.time} now. Tell the waiting in a sentence and play"
                         " on from this hour; propose no time.")
        till = self._till_evening(text) if free and waited is None and session is None and not bedtime else None
        if till is not None:
            lines.append(ENDS_EVENING.format(then=f"{till[1] // 60:02d}:{till[1] % 60:02d}"))
        if free and not bedtime and self._unpaid is not None:
            lines.append(NO_FARE.format(place=self._unpaid[0], fare=self._unpaid[1], money=self._unpaid[2]))
        dear = _money_said(SPEECH.sub(" ", text)) if can_roll and _says(HANDS_OUT, SPEECH.sub(" ", text)) else 0
        if dear > (purse := self._status().money_pennies):
            lines.append(BEYOND_PURSE.format(money=rules.format_money(purse), named=rules.format_money(dear)))
        if can_roll and self.content.timetable and said_in.challenges(text) and self._status().duel is None:
            lines.append(CHALLENGE)
        if can_roll and _says(STEAL_WORDS, plain := SPEECH.sub(" ", text)) and not _says(NOT_WAITING, plain):
            lines.append(STEALING)
        elif gathers:
            lines.append(self._growing(SPEECH.sub(" ", text), memory.history))
        elif self._trifle:
            lines.append(SERVED if self._served else MADE if made else TRIFLE)
        elif self._missed is not None:
            lines.append(MISSED.format(item=self._missed))
        elif stuff := self._stuff(SPEECH.sub(" ", text)):
            lines.append(stuff)
        if free and goal is None and self._absent is None and (called := self._called(text)):
            self._absent = called[0]  # only called to: nobody walks for that, and nobody answers (348)
        if free and goal is None and self._absent is not None:
            lines.append(ABSENT.format(who=self._absent))
        at_hand = self._at_hand if free and not bedtime and goal is None else None
        if at_hand is not None:  # measured: the story walked off to look for the one beside them and paid nobody (334)
            lines.append(AT_HAND.format(who=at_hand, place=self.content.locations[self._status().location_id].name))
        if (seats := self._seated(text, leaves=goal is not None)) and can_roll:
            lines.append(seats)
        at_glass = can_roll and goal is None and self._at_the_trial() and self._own_choice((), text, memory.last_narration) == () \
            and _says(TRIAL_WORDS, SPEECH.sub(" ", text)) and "glass" in f"{text} {memory.last_narration}".casefold()
        if at_glass:
            lines.append(AT_THE_GLASS)
        # a place is described when the character first comes there, and whenever the player looks (366)
        closer = _says(LOOKS, SPEECH.sub(" ", text)) or (
            goal is not None and goal not in queries.places_been(self.conn, self.campaign_id, self.player_id))
        status = self._status()
        # measured: "I look around" in the town at noon described the college's hall, where the timetable had dinner (366)
        here = [] if goal is not None else [f"It is {status.clock.time}; the character is here: {status.location_name}."]
        if appointment is not None:  # "You are in the Gate Court, not at supper" (measured, 412): the two lines spoke against each other
            entry, wait = appointment
            here = [f"The scene is at {self.content.locations[entry.location_id].name}, {entry.start if wait else status.clock.time}; the way there is done."]
        lines += ["", "# Now", *here, CLOSER if closer else BRIEF, NOW, text]
        try:
            reply = self.client.request(self._messages(built, memory, text, ["# Task", *lines]), adapter, schema_name="zug")
        except ModelError as error:
            if error.code != "invalid_reply" or not (demand or die):
                raise
            if demand:  # sent back and still no roll: the code rolls (400)
                own = self._rolls_anyway(text, "demanded")
                if own is None:
                    raise
                reply = SimpleNamespace(value=StoryReply.model_construct(text="", changes=(), roll=None), budget_warning=False)
            else:
                adapter, plain = self._reply_form(told=told, roll=can_roll and own is None, speaks=speaks, said=text)
                reply = self.client.request(self._messages(built, memory, text, ["# Task", *plain, *lines[form:]]), adapter, schema_name="zug")  # with all the hints of this turn (decision 333)
        told_short = any("it does not reach" in line or "cannot be paid" in line for line in lines[form:])  # known, whatever it proposes
        if (dear := _beyond(reply.value.changes, purse)) and (own or reply.value.roll) is None and not told_short and _says(HANDED, reply.value.text):
            # told as paid, and the purse says no (400)
            short_line = BEYOND_PURSE.format(money=rules.format_money(purse), named=rules.format_money(dear))
            try:
                again = self.client.request(self._messages(built, memory, text, ["# Task", *lines[:form], short_line, *(line for line in lines[form:] if line != short_line)]),
                                            adapter, schema_name="zug")
                reply = reply if _beyond(again.value.changes, purse) else again
            except ModelError:
                pass  # the first telling stands, with its correction
        proposal, whole = own or reply.value.roll, reply.value.text
        if magic and not fights and exercise is None and proposal is not None and (cast := self._cast_named(text)) is not None \
                and not proposal.formula and not rules.effect_skill(_skill_named(proposal.skill) or ""):
            proposal = proposal.model_copy(update={"skill": cast.skill, "formula": cast.formula})  # "I cast Ember" draws charge, whatever it is rolled on (400)
        if proposal is None and bound and not (die and reply.value.die is not None and not reply.value.die.open):
            proposal = self._rolls_anyway(text, bound)
            if proposal is not None:  # told to its end without the die: that did not happen, the run-up is the announcement
                reply = SimpleNamespace(value=reply.value.model_copy(update={"text": "", "changes": ()}), budget_warning=reply.budget_warning)
        story = self._voiced(_unrepeated(_story(reply.value.text), "\n".join(memory.history)))
        if at_glass:
            story = said_in.unclaimed({key: circle.name for key, circle in self.content.circles.items()}, story)
        manifest = built.manifest() | {"history": len(memory.history), "chronicle": len(memory.chronicle),
                                       "recalled": len(memory.recalled)}
        if ruled is not None:  # kept with the turn (decision 377)
            said_so = reply.value.die if die else None  # what the storyteller said of it
            manifest["die"] = {"ruling": ruled.answer, "why": said_so.why if said_so else ruled.why,
                               "rolled": proposal is not None}
            self.die_note = manifest["die"]
        changes = reply.value.changes
        self._wake(request_id, "s", "\n".join([story, *_places_told(changes)]), told=True)
        changes = self._where_meant(tuple(_as_said(change, text, reply.value.text, memory.last_narration) for change in changes), text, story)
        changes = self._set_out(_things_meant(changes, "\n".join([*memory.history, text, story])), text)
        rolls = can_roll and proposal is not None
        if session is not None:  # the code sets the days of the Rector's hall (measured: a second one, missed, 344)
            changes = tuple(change for change in changes if not isinstance(change, MakeAppointment))
        if session is not None and session.kind in ("rolls", "opens"):  # the code's roll, and nobody walks out by the story (343)
            rolls = pleads
            changes = tuple(change for change in changes if not isinstance(change, (MoveTo, TimePasses, CirclePoints)))
        if at_glass:  # "the Rector wrote Wardstone", noted as a fact before anybody had chosen (measured, 397)
            changes = tuple(change for change in changes if not (isinstance(change, (NoteChange, LoreChange)) and any(
                circle.name in change.text for circle in self.content.circles.values())))
        changes = self._own_choice(changes, text, memory.last_narration)
        meets = rolls and self._sought is not None and _named_in(self._sought, proposal.against or "")
        if goal is not None and (not rolls or meets or exercise is not None or grasps or self._patrolled(goal)):  # the roll is where the other one is (336)
            changes = self._arriving(changes, goal)
        if at_hand is not None or held and goal is None:  # reminded of what is on, they were in the next hall (measured, 393)
            changes = tuple(change for change in changes if not isinstance(change, MoveTo))
        if lesson is not None and goal is None and appointment is None and ending is None and not _says(said_in.SETS_OFF, SPEECH.sub(" ", text)) \
                and schedule.minute_of(lesson.end) - schedule.minute_of(status.clock.time) > 15:
            # a remark on the bench ended Storm Lore before it began, and it was noon in the next hall (measured, 394). What the story
            # tells of leaving counts: they were out on the wall there, and in the lesson for the game and its pictures (404)
            changes = tuple(change for change in changes if not (isinstance(change, MoveTo) and self._untold(change, f"{text}\n{story}")))
        if goal is None and appointment is None and ending is None and session is None and dice.only_talk(text) \
                and not _says(said_in.SETS_OFF, SPEECH.sub(" ", text)):
            changes = tuple(change for change in changes if not (isinstance(change, MoveTo) and self._untold(change, f"{text}\n{story}")))
        if goal is None and not rolls and not held and at_hand is None and session is None and status.duel is None:
            changes = self._steps_out(changes, story)
        if rolls and (travel.said(SPEECH.sub(" ", text)) == "broom" or proposal is not None and proposal.skill == travel.BROOM_SKILL):
            # nobody has landed before the die fell (measured, 378; "I try a loop around the tower" says no broom, 396)
            changes = tuple(change for change in changes if isinstance(change, MoveTo) and self._out_of_door(change, story)
                            or not isinstance(change, (MoveTo, TimePasses)))
        listens = goal is not None and self._door is not None and rolls and self._names_lock(proposal)
        rolls = rolls and not listens  # they only listen or look: no roll for getting in (measured, 334)
        if listens:
            changes = self._arriving(changes, goal)
        if can_roll and not rolls:
            changes = self._paid_back(changes, text)
            changes = self._dared(self._picked(self._given(changes, text, story), text, story), text, story)
            changes = changes if rolls else self._used_up(changes, text, story)
            changes = self._unagreed(changes, text, story)
            changes = self._paid(changes, text, story, memory.last_narration, takes=room is not None and room[0] == "take")
            if short:
                changes = tuple(c for c in changes if not isinstance(c, (GoToSleep, Pay, Buy, Receive, TimePasses)))
            if not (bedtime or nap is not None) and _says(SEEKS_BED, SPEECH.sub(" ", text)):  # the night was gone before they had lain down (413)
                changes = tuple(c for c in changes if not isinstance(c, GoToSleep))
            if room is not None and room[0] == "ask":
                changes = tuple(c for c in changes if not isinstance(c, (GoToSleep, Pay, Buy, MoveTo, TimePasses)))
                if inn is not None:
                    changes = (MoveTo(to=self.content.locations[inn].name), *changes)
            elif inn is not None and bedtime and not any(isinstance(c, MoveTo) for c in changes):
                changes = (MoveTo(to=self.content.locations[inn].name), *changes)  # paid and slept in it, and lay in the street (412)
            changes = self._waits_there(changes)
        if (bedtime or nap is not None) and not rolls:  # by day too: they lay down in the tower and stood at the lake (324)
            changes = self._to_bed(changes, walk=bedtime or _says(BED_WORDS, SPEECH.sub(" ", text)))
        changes = self._spaced(changes, text)
        self._said_now = text
        # who answers stays too when their words stand in "answer" alone (measured: he refused a duel and was across the court, 402)
        tells = self._answered(story, reply.value.answer) if speaks and not rolls else story
        applied = self._apply(request_id, changes, check=None, manifest=manifest, said=text, tells=tells,
                              appointment=appointment, ending=ending, rolling=rolls)
        applied.steps += self._parts_ways(request_id, applied.steps)
        if till is not None and not rolls and applied.opened is None:
            applied.steps += self._runs_on(request_id, "z", till)
        if waited is not None:
            applied.steps.insert(0, waited)
        if nights is not None:
            applied.steps[:0] = nights[0]
        if session is not None and session.kind == "asked":  # the player reads the day, whatever the story made of it (344)
            applied.steps.append((session.action, session.result))
        if session is not None and session.kind == "refused":  # the player reads it, whatever the story made of it (343)
            applied.corrections.insert(0, t("not_happened", what=session.why))
        ideas = reply.value.ideas
        story = self._with_arrival(story, applied.steps)

        turn = None
        if pleads:
            result = self._submit_step(request_id, "h", session.action, self._status().revision, None)
            applied.opened = result if result.status == "awaiting_roll" else None
            if applied.opened is not None:
                applied.steps.append((session.action, result))
        elif applied.opened is None and rolls and exercise is None:
            applied.opened = self._lock_instead(request_id, text, proposal.reason)
        if applied.opened is not None:  # a lock or the patrol: the code's roll comes first (decision 256)
            turn = applied.opened
            announce = _announcement(turn)
            story = _without_announcement(story)[:NARRATION_CHARS - len(announce)] + announce
        elif rolls and not pleads:
            action, problem = self._roll_action(proposal, said=text)
            if exercise is not None and isinstance(action, AttemptAction):
                action = action.model_copy(update={"practice": True})
            if isinstance(action, AttemptAction) and action.formula_id is not None:
                # practising what the lesson or the book here teaches is learning it (measured, decision 256)
                if rules.FORMULAS[action.formula_id].name in self._status().magic.taught_here:
                    learned = self._submit_step(request_id, "l0", LearnFormula(formula_id=action.formula_id),
                                                self._status().revision, None)
                    applied.steps.append((stored_action(self.conn, self.campaign_id, learned.request_id), learned))
            if action is None:
                story = story or _story(whole)
                applied.corrections.append(t("no_check", why=problem))
            else:
                turn = self._submit_step(request_id, "a", action, self._status().revision, None if applied.steps else manifest)
                if turn.status == "rejected":
                    story = story or _story(whole)
                    applied.corrections.append(t("no_check", why=self._why(turn)))
                elif turn.status == "accepted":  # routine (decision 252): no roll, the outcome is told right away
                    self._record_story(request_id, text, turn.request_id, None, applied, [(action, turn)])
                    return self._outcome(request_id, text, turn, recorded=True, prefix=story, earlier=applied,
                                         budget_warning=reply.budget_warning)
                else:  # awaiting the roll: the code announces it (decision 233)
                    announce = _announcement(turn)
                    story = _without_announcement(story)[:NARRATION_CHARS - len(announce)]
                    story = ((story if re.search(r"\w", story) else "") + announce).strip()  # no lonely dash before the code's own roll (413)
        if turn is None and speaks:
            story = self._answered(story, reply.value.answer)[:NARRATION_CHARS]
        rolled = [(stored_action(self.conn, self.campaign_id, turn.request_id), turn)] if (
            turn and turn.status != "rejected" and turn is not applied.opened) else []
        self._record_story(request_id, text, turn.request_id if turn else None, story, applied, rolled)
        return self._result(request_id, story, turn, applied, ideas, reply.budget_warning)

    def _exercise(self, text: str, *, waited: bool) -> tuple[RollProposal, str] | None:
        """What the player's words practise, as the code's own roll and the task's line for it (decision 400). An effect is practised
        with a formula of it, the one they master least; without any it is a raw draw."""
        found = practice.meant(text)
        if found is None:
            if not practice.any_magic(SPEECH.sub(" ", text)) or not uses_magic(text) or not (known := self._mastered()):
                return None
            found = practice.Practice(rules.FORMULAS[known[0]].effect, known[0])
        magic = rules.effect_skill(found.skill_id)
        formula_id = found.formula_id or next((key for key in self._mastered() if rules.FORMULAS[key].effect == found.skill_id), None) if magic else None
        what = rules.FORMULAS[formula_id].name if formula_id else rules.SKILLS[found.skill_id].name
        short = found.short or waited or any(e.location_id == self._status().location_id for e in self._now_on())  # a lesson goes on
        line = PRACTICE.format(what=what, hour="" if short else " for an hour", price=" and draws charge" if magic else "")
        return RollProposal(skill=rules.SKILLS[found.skill_id].name, difficulty="easy", reason=f"Practising {what}",
                            duration="moment" if short else "hour", formula=rules.FORMULAS[formula_id].name if formula_id else None), line

    def _mastered(self) -> list[str]:
        """The formulas the character knows, the one they master least first."""
        magic = self._status().magic
        return [f.formula_id for f in sorted(magic.formulas, key=lambda f: (f.mastery, f.cost, f.formula_id))] if magic is not None else []

    def _cast_named(self, text: str) -> RollProposal | None:
        """The magic the player's words name themselves: a formula, or an effect."""
        formula_id = next((key for key, formula in rules.FORMULAS.items() if _casts(formula.name, text)), None)
        skill_id = rules.FORMULAS[formula_id].effect if formula_id else practice.works_effect(SPEECH.sub(" ", text)) or practice.sends_effect(text)
        return self._casting(skill_id, formula_id) if skill_id is not None else None

    def _casting(self, skill_id: str, formula_id: str | None) -> RollProposal:
        if formula_id is None:  # an effect by its own name, with the formula of it they know best; without any it is a raw draw
            formula_id = next((key for key in reversed(self._mastered()) if rules.FORMULAS[key].effect == skill_id), None)
        what = rules.FORMULAS[formula_id].name if formula_id else rules.SKILLS[skill_id].name
        return RollProposal(skill=rules.SKILLS[skill_id].name, reason=f"Casting {what}", formula=rules.FORMULAS[formula_id].name if formula_id else None)

    def _rolls_anyway(self, text: str, bound: str) -> RollProposal | None:
        """The roll the storyteller left out where the die has to fall (decision 400), made from the player's words. So nothing is
        asked twice."""
        plain = SPEECH.sub(" ", text)
        here, _ = self._here()
        if bound == "demanded":  # by what it is; else the skill the words come down to
            bound = "magic" if uses_magic(text) else BLOW if self._struck(text) else THEFT if _says(STEAL_WORDS, plain) else bound
        if bound == "magic":
            if (named := self._cast_named(text)) is not None:
                return named
            duel = self._status().duel is not None
            if duel and re.search(r"\b(?:dodge|duck|step\s+(?:aside|back)|jump|leap|roll|run|evade)\b", plain, re.IGNORECASE):
                return RollProposal(skill=BODY_SKILL, reason="Getting out of the way")
            own = {skill.skill_id: skill.value for skill in self._status().skills}
            best = next(iter(reversed(self._mastered())), None)
            return self._casting(rules.FORMULAS[best].effect if best else max(rules.MAGIC.effect_skills, key=lambda key: own.get(key, 0)), best)
        whom = next((name for name in here.values() if _named_in(name, text)), None) or (next(iter(here.values())) if len(here) == 1 else None)
        if bound == BLOW:
            return RollProposal(skill=BODY_SKILL, against=whom, reason=f"Laying hands on {whom}" if whom else "Laying hands on someone")
        if bound in (THEFT, "taking"):
            coins = said_in.PURSE.search(plain) is not None
            thing = said_in.lifted(plain)
            if _skill_named(HANDS_SKILL) is None:
                return None
            return RollProposal(skill=HANDS_SKILL, difficulty="average" if here else "easy", against=whom, win="money" if coins else "item" if thing else "nothing",
                                item=thing or None, source=whom if whom and _named_in(whom, text) else FOUND, reason=f"Taking the {'money' if coins else thing}" if coins or thing else "Taking it unnoticed")
        skill = dice.skill_for(text)
        return RollProposal(skill=skill, against=whom if skill in (*WORD_SKILLS, "Insight", "Stealth") else None, reason=_clean(text)[:80] or skill) \
            if skill and _skill_named(skill) else None

    def _die(self, text: str, *, magic: bool, grasps: bool, session: bool) -> dice.Ruling | None:
        """Whether the die is asked for: the storyteller decides, by the one rule in its prompt (decision 400). An attack and a theft
        always bring it, and a few moments of the game never. None: another rule of the turn settles it (magic, a thing taken in
        somebody's house, a hearing)."""
        if magic or grasps or session or self._trifle:
            return None
        if self._missed is not None:
            return dice.Ruling("no", "the die has fallen on it")
        plain = SPEECH.sub(" ", text)
        if self.content.timetable and said_in.challenges(text):
            return dice.Ruling("no", "a challenge")
        if self._struck(text):
            return dice.Ruling("yes", BLOW)
        if self._at_the_trial() and TRIAL_WORDS.search(plain) and not _says(TRIAL_TRICKS, plain):  # everybody lays a hand on it; a failed die sent one away (394)
            return dice.Ruling("no", "the storm-glass at the Trial")
        if travel.said(plain) == "broom" and _says(FLIES, plain) and not _says(NOT_WAITING, plain):  # decision 376
            today = resolve._weather_today(self.conn, self.campaign_id, self.content, self._status().location_id)
            if today.travel > 1 or today.checks < 0:
                return dice.Ruling("open", f"flying in this weather, on {travel.BROOM_SKILL}")
        if _says(STEAL_WORDS, plain) and not _says(NOT_WAITING, plain):
            return dice.Ruling("yes", THEFT)
        return dice.ruling(text) if dice.CODE_DECIDES or dice.is_author(text) else dice.Ruling("open", "")

    def _takes(self, plain: str) -> bool:
        """The words pocket a thing that lies or stands there (decision 348; measured: the story pocketed the oldest book
        of the Sealed Stacks, and the pack stayed empty). Not what is in the pack already, bought, or a person."""
        if not _says(TAKE_WORDS, plain) or _says(NOT_WAITING, plain) or _says(ORDERS, plain) or _says(ONLY_LOOKS, plain):
            return False
        title = self._title_of()
        own = [title(item_id) for item_id, quantity in self._status().inventory.items() if quantity]
        return not any(_names(part, plain) for name in [*self._here()[0].values(), *own] for part in re.findall(r"\w{4,}", name)
                       if part.casefold() not in STOPWORDS)

    def _last_stake(self, plain: str) -> tuple[str | None, bool]:
        """The thing the last die was about, when the words put it away, and whether it came: a brew that boiled over was filled
        into bottles, and for a good one a theft was rolled (measured, 395). A thing that was to be taken is still there."""
        turns = self.conn.execute("SELECT action_json, check_json FROM turn WHERE campaign_id = ? AND player_id = ? ORDER BY turn_id DESC LIMIT 10",
                                  (self.campaign_id, self.player_id)).fetchall()
        last = next((i for i, row in enumerate(turns) if row["check_json"]), None)
        gain = next((g for row in turns[last + 1:] if (g := json.loads(row["action_json"]).get("gain"))), None) if last is not None else None
        said = [row["player_input"] for row in self.conn.execute("SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ?"
                                                                 " ORDER BY exchange_id DESC LIMIT 3", (self.campaign_id, self.player_id))]
        rolled = next((i for i, words in enumerate(said) if words.startswith("wurf ")), None)
        if not gain or gain.get("kind") != "ware" or not gain.get("item") or rolled is None or rolled + 1 >= len(said):
            return None, False
        came = json.loads(turns[last]["check_json"])["outcome"] in SUCCESS
        if not came and (_says(TAKE_WORDS, said[rolled + 1]) or _says(STEAL_WORDS, said[rolled + 1])):
            return None, False
        thing = re.findall(r"\w+", gain["item"])[-1]
        meant = re.search(rf"\b{re.escape(thing)}", plain, re.IGNORECASE) or rolled == 0 and re.search(r"\b(?:it|them)\b", plain, re.IGNORECASE)
        return (gain["item"], came) if meant else (None, False)

    def _plants_of(self):
        return self.wiki or default_wiki()

    def _goes_gathering(self, plain: str, before: str) -> bool:
        """The words go for what grows wild (395); "I pick as many as I need", out where it grows, goes on with it."""
        if not self.content.timetable or not (gathering.meant(plain, self._plants_of(), False) or gathering.goes_on(plain)):
            return False
        indoors = self.content.locations[self._heads_for(plain) or self._status().location_id].indoors
        return gathering.meant(plain, self._plants_of(), indoors) or not indoors and gathering.goes_on(plain) and bool(gathering.named(before or "", self._plants_of()))

    def _growing(self, plain: str, history: Sequence[str]) -> str:
        """The task's line for gathering: what grows around here, and of what was spoken of what does not."""
        noted = [row["text"] for row in self.conn.execute("SELECT text FROM fact WHERE campaign_id = ? AND player_id = ? ORDER BY fact_id DESC LIMIT 12",
                                                          (self.campaign_id, self.player_id))]
        told = plain if gathering.named(plain, self._plants_of()) else "\n".join([plain, *history[-6:], *noted])
        status = self._status()
        return gathering.brief(self._plants_of(), self.content, status.location_id, status.clock.day, told)

    def _picks(self, item: str) -> tuple[Action | None, str]:
        """A trifle into the pack. A plant of the world only where and when it grows (395)."""
        plant = next(iter(gathering.named(item, self._plants_of())), None) if self._gathers else None
        if plant is None:
            return PickUp(item=_clean(item)[:60]), ""
        status = self._status()
        found = gathering.around(self._plants_of(), self.content, status.location_id, status.clock.day).get(plant.page_id)
        if found is None:
            return None, t("does_not_grow", item=plant.title)
        if found.frequency not in gathering.COMMON:
            return None, t("found_not_won", item=plant.title)
        worth = plant.game.item.value_pennies if plant.game.item is not None else 1
        return PickUp(item=plant.title, worth=max(1, min(10, worth))), ""

    def _grown(self) -> dict[str, str]:
        """The plants and beasts' parts of the pack, by their names."""
        pages, title = self._plants_of().pages, self._title_of()
        return {key: title(key) for key, have in self._status().inventory.items() if have and key in pages and pages[key].type in ("Pflanze", "Tier", "Rohstoff")}

    def _stuff(self, said: str) -> str:
        """The task's line when something is made of what the pack holds: it goes into the pot (395)."""
        grown = self._grown() if self.content.timetable and _says(MADE_OF, said) else {}
        return USED_UP.format(pack=", ".join(grown.values())) if grown else ""

    def _used_up(self, changes: tuple, said: str, story: str, words: str = "") -> tuple:
        """The changes with what the story puts into the pot, or the player's words pour out, where the reply forgot it (measured:
        one nettle for three brews, and a draught spilled over the bench was in the pack still, 395)."""
        if not self.content.timetable or any(isinstance(change, HandOver) for change in changes):
            return changes
        if _says(MADE_OF, said):
            grown = self._grown()
            return (*changes, *[HandOver(item=page.title, quantity=1, to=None) for page in gathering.found(SPEECH.sub(" ", story), self._plants_of())
                                if page.page_id in grown][:gathering.KINDS])
        poured = POURED.search(SPEECH.sub(" ", words or said))  # after a roll in the player's own words, not in its reason
        thing = self._in_pack(poured[1]) if poured else None
        return (*changes, HandOver(item=thing, quantity=1, to=None)) if thing else changes

    def _in_pack(self, words: str) -> str | None:
        """The name of the thing in the pack the words speak of, by its last word: "the draught" is the sleeping draught."""
        title, spoken = self._title_of(), set(re.findall(r"\w+", words.casefold()))
        return next((title(key) for key, have in self._status().inventory.items()
                     if have and re.findall(r"\w+", title(key).casefold())[-1:] and re.findall(r"\w+", title(key).casefold())[-1] in spoken), None)

    def _struck(self, text: str) -> str:
        """The player's words strike or grope someone here: said once more beside the task that the die decides
        (decision 313; measured: a punch was told to its end, blood and all, without a roll)."""
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        names = {npc.npc_id: npc.name for npc in seen.npcs}
        hit = [names[npc_id] for npc_id in laid_hands(text, names)]
        if not hit and names and unwanted_act(text) and PRONOUN.search(text):
            hit = ["the one they mean"]  # several people here: the story knows who "him" is
        if not hit:
            return ""
        return (f"The character lays hands on {hit[0]}: the die decides whether it succeeds, not you."
                f' Propose the roll with that person as "against", tell only the run-up and stop before the hand or the blow'
                " arrives. No roll only when they cannot resist at all (asleep, bound, senseless).")

    def _roll(self, request_id: str, action: SubmitRoll) -> GmResult:
        text = approach.line(action)
        stored = self._stored(request_id, text)
        if stored is not None and stored.narration is not None:
            return self._replay_story(request_id, stored)
        if stored is not None:
            return self._outcome(request_id, text, self._replay_turn(stored.turn_request_id), recorded=True)
        self._poor_pay = (0, 0)
        status = self._status()
        probe = status.open_roll.reason if status.open_roll else None
        against = status.open_roll.npc_roll.npc_id if status.open_roll and status.open_roll.npc_roll else None
        skill = rules.SKILLS[status.open_roll.skill_id].name if status.open_roll and status.open_roll.skill_id in rules.SKILLS else ""
        # decision 299: the act the roll was opened for, in the player's words
        opener = self.conn.execute("SELECT player_input, request_id FROM exchange WHERE campaign_id = ? AND player_id = ?"
                                   " AND player_input NOT LIKE 'wurf %' ORDER BY exchange_id DESC LIMIT 1",
                                   (self.campaign_id, self.player_id)).fetchone()
        # rolled against the one it is done to: they would have stopped it, so it is unwanted whatever the verb
        laid = {against: opener[0]} if against and opener and body_act(opener[0]) and not status.duel else {}
        self._stolen = opener is not None and _says(STEAL_WORDS, SPEECH.sub(" ", opener[0])) and not laid
        self._robbed = against
        turn = self._submit_step(request_id, "a", action.model_copy(update={"hold": True}), status.revision, None)
        if turn.status == "rejected":
            return GmResult(request_id, None, turn)
        if self.on_check is not None and turn.check is not None:  # decision 408: the page shows the die landing before the story is told
            self.on_check(turn.check)
        if opener and turn.check is not None and turn.check.outcome in FAILED and turn.check.outcome != "fumble":
            self._poor_pay = self._paid_poorly(opener[1], opener[0])
        talk = skill in CONFESSION_SKILLS or not rules.SKILLS  # a secret is talked out of someone, never groped out
        sought = opener is not None and said_in.after_hidden(opener[0])  # decision 400: 239 gave it away after any won talk
        confession = self._confess(request_id, against) if turn.check and turn.check.outcome in SUCCESS and talk and sought \
            and not (laid and HANDS_NO_FAVOUR) else None
        return self._outcome(request_id, text, turn, recorded=False, probe=probe, confession=confession, laid=laid,
                             words=opener[0] if opener else "", fined=self._fined(opener[1]) if opener else "")

    def _points_taken_last(self, request_id: str) -> dict[str, str]:
        """Who took Circle points from the character in the turn before this one, and what for (decision 409). A turn with a roll
        is two exchanges: the run-up, where the points were taken, and the outcome."""
        last = []
        for asked, words in self.conn.execute("SELECT request_id, player_input FROM exchange WHERE campaign_id = ? AND player_id = ?"
                                              " AND request_id != ? ORDER BY exchange_id DESC LIMIT 4", (self.campaign_id, self.player_id, request_id)):
            last.append(asked)
            if not words.startswith("wurf "):
                break
        actions = [json.loads(action) for asked in reversed(last) for (action,) in self.conn.execute(
            "SELECT action_json FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted'"
            " AND (request_id = ? OR substr(request_id, 1, length(?) + 1) = ? || '/')",
            (self.campaign_id, self.player_id, asked, asked, asked))]
        return {action["npc_id"]: action["reason"] for action in actions if action.get("type") == "give_points" and action.get("points", 0) < 0}

    def _fined(self, request_id: str) -> str:
        """The points somebody took in the run-up to a roll: "10, duelling (Henrike Vossberg)". Measured: she took them for the same
        blow before the die and after it (decision 402)."""
        taken = [effect for (effects,) in self.conn.execute(
            "SELECT effects_json FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted'"
            " AND substr(request_id, 1, length(?) + 1) = ? || '/'", (self.campaign_id, self.player_id, request_id, request_id))
            for effect in json.loads(effects) if effect.get("type") == "award_points" and effect.get("points", 0) < 0]
        return f"{-sum(e['points'] for e in taken)}, {taken[0]['reason']}" if taken else ""

    def _realm_kinds(self, said: str, check: CheckResult | None) -> tuple[type[BaseModel], ...]:
        """Which changes to a realm this turn may propose (decision 388): where the words touch on such things, and out in the world
        after any roll; the fall of a ruler only after one that was hard enough."""
        world, where = drift.load(self.conn, self.campaign_id), self._status().location_id
        if not world.rulers or not drift.DEED_WEEK:
            return ()
        own = drift.ruled_by(world, self._status().name)  # decision 391: who rules decides by what they say, whatever the words
        ruling = tuple(kind for kind in RULING if own and (kind is not RepealChange or any(d.realm in own for d in world.decrees)))
        if not (check is not None and self.content.away(where) or _says(REALM_WORDS, said) or drift.spoken_of(world, said)):
            return ruling
        realm = drift.home(drift.realm_at(self.content, where))
        falls = realm in world.rulers and check is not None and check.die is not None and drift.topples(
            world, realm, near=True, dc=check.dc, won=check.outcome in SUCCESS)
        return ((RealmChange, RulerChange) if falls else (RealmChange,)) + ruling

    def _claimed(self, change: Pay, said: str) -> graduation.OfferView | None:
        """The power this money goes back to, when it paid for the character's place (392). Measured: sixty Gulden went to the
        guild as an ordinary payment, and what it wanted back stood on."""
        now = self._status().schooling
        there = {str(o.offer_id): o for o in (*now.offers, *now.owed) if o.claim}
        if not there:
            return None
        to = match(change.to, {key: o.name for key, o in there.items()})
        offer = there[to] if to else next((o for o in there.values() if _names(o.name.removeprefix("the "), f"{change.to or ''} {change.reason}")), None)
        if offer is None or change.amount < offer.claim and not PAYS_BACK.search(SPEECH.sub(" ", said)):  # a crystal bought there is a crystal bought
            return None
        return offer

    def _decreed(self, change: DecreeChange | RepealChange | AbdicateChange, failed: bool) -> tuple[Action | None, str]:
        """A decision of the character's for a realm they rule: which realm, and in which words (decision 391)."""
        world = drift.load(self.conn, self.campaign_id)
        own = drift.ruled_by(world, self._status().name)
        realm = self._realm_meant(change.realm, world)
        if realm not in own:  # the realm it is about instead of the one it is decreed in
            realm = own[0] if len(own) == 1 else None
        if realm is None:
            return None, t("no_realm", realm=change.realm) if change.realm else ""
        if isinstance(change, RepealChange):
            return RepealDecree(realm=realm, number=change.decree), ""
        if isinstance(change, AbdicateChange):
            to = "" if placeholder(change.to) else _clean(change.to or "")[:80]
            return Abdicate(realm=realm, to=to), ""
        text = _clean(change.text)[:240]
        if failed:
            return None, t("failed_decree", what=text)
        if change.helps is None:
            return None, ""
        if change.helps == "purse" and not change.amount:  # measured: a doubled toll fills the realm's treasury, not a pocket
            change = change.model_copy(update={"helps": "treasury"})
        other = ""
        if change.helps in ("peace", "war"):
            other = self._realm_meant(change.other, world) if change.other and not placeholder(change.other) else None
            if other in (None, realm):
                return None, t("no_realm", realm=change.other) if change.other else ""
        return Decree(realm=realm, helps=change.helps, costs=change.costs, other=other, lasts=change.lasts, text=text,
                      pennies=change.amount if change.helps == "purse" else 0), ""

    def _realm_meant(self, given: str | None, world: drift.World) -> str | None:
        """The realm a name means: its own, that of a town in it, or the one the character is in."""
        here = drift.home(drift.realm_at(self.content, self._status().location_id))
        if not given or placeholder(given):
            return here
        found = match(given, {realm: drift.called(realm) for realm in world.rulers}) or match(
            given, {realm: default_wiki().pages[realm].title for realm in world.rulers})
        if found is None and (place := self._place_named(given)) is not None:
            found = drift.home(drift.realm_at(self.content, place))
        return found

    def _outcome(
        self,
        request_id: str,
        text: str,
        turn: TurnResult,
        *,
        recorded: bool,
        prefix: str = "",
        earlier: _Applied | None = None,
        probe: str | None = None,
        confession: str | None = None,
        budget_warning: bool = False,
        laid: dict[str, str] | None = None,
        words: str = "",
        fined: str = "",
    ) -> GmResult:
        """The second call: narrate what the code decided about a roll (or routine), with its own changes."""
        action = stored_action(self.conn, self.campaign_id, turn.request_id)
        if not recorded:
            self._record_story(request_id, text, turn.request_id, None, _Applied(), [(action, turn)])
        memory = self._memory(exclude=request_id)
        built = self._context(text, memory.last_narration)
        self._threads_open = any(item.section == "faeden" for item in built.items)
        result = self.describe(action, turn)
        if probe:
            result = [f"Roll for: {probe}.", *result]
        if prefix:
            result = [f"Already told (the run-up, do not repeat it): {prefix}", *result]
        if confession:
            result.append(confession)
        if turn.check is not None and turn.check.skill_id is not None and rules.SKILLS[turn.check.skill_id].name == travel.BROOM_SKILL:
            result.append(FLOWN)
        if turn.check is not None and turn.check.skill_id is not None and rules.SKILLS[turn.check.skill_id].name in WORD_SKILLS and not SPEECH.search(text):
            result.append(WORDS_TOLD)
        if fined:
            result.append(FINED.format(points=fined))
        said = f"{text}\n{probe or ''}\n{words}"
        adapter, lines = self._reply_form(roll=False, said=said, told=f"{prefix or memory.last_narration}\n{probe or ''}", check=turn.check)
        if turn.check is not None and turn.check.worth:
            lines.append(self._learning(turn.check))
        if turn.check is not None and turn.check.die is not None and _says(REALM_WORDS, said) and self._realm_kinds(said, turn.check):
            lines.append(REALM_ASKED)  # measured: in the long list of forms alone a small model overlooked it (388)
        if stuff := self._stuff(said):
            result.append(stuff)
        # a day's work goes on after the one hour the die was about; only a fumble ends it (412)
        till = self._till_evening(words or text) if turn.check is not None and turn.check.outcome != "fumble" else None
        if till is not None:
            lines.append(ENDS_EVENING.format(then=f"{till[1] // 60:02d}:{till[1] % 60:02d}"))
        if _says(PASSAGE, asked := SPEECH.sub(" ", words or text)) and said_in.only_asks_the_way(asked):
            lines.append(STAYS_HERE)
        task = ["# Task", OUTCOME_TASK, *lines]
        try:
            reply = self.client.request(self._messages(built, memory, text, ["# Result of the code", *result, "", *task]),
                                        adapter, schema_name="ausgang")
        except ModelError as error:
            self._grows(request_id, turn, "step")  # nothing is lost with a story that failed (400)
            return GmResult(request_id, None, turn, error=error, more=tuple(r for _, r in (earlier or _Applied()).steps))
        told = "\n".join([*memory.history, prefix])
        if _only_copied(_story(reply.value.text), told):  # measured: the verdict of a hearing was never told (344)
            try:
                again = self.client.request(self._messages(built, memory, text, ["# Result of the code", *result, "", *task,
                                                                                OUTCOME_COPIED]), adapter, schema_name="ausgang")
                reply = again if not _only_copied(_story(again.value.text), told) else reply
            except ModelError:
                pass  # the copy is better than no story
        story = self._voiced(_unrepeated(_story(reply.value.text), told))
        narration = (f"{prefix}\n\n{story}" if prefix else story)[:NARRATION_CHARS]
        self._write(lambda: apply.set_narration(self.conn, campaign_id=self.campaign_id, request_id=request_id, narration=narration))
        self._wake(request_id, "o", "\n".join([story, *_places_told(reply.value.changes)]), told=True)
        changes = self._where_meant(tuple(_as_said(change, "", reply.value.text) for change in reply.value.changes), "", story)
        changes = self._set_out(_things_meant(changes, "\n".join([*memory.history, prefix, story])), words or text)
        changes = self._used_up(changes, said, f"{prefix or memory.last_narration}\n{story}", words)
        if _says(STEAL_WORDS, SPEECH.sub(" ", words or text)):  # what is stolen is not bought (413)
            changes = tuple(change for change in changes if not isinstance(change, Buy))
        over = self._across() if turn.check is not None and turn.check.outcome in SUCCESS and _says(FERRY_ASKED, said) else None
        moves = any(isinstance(change, MoveTo) and (change.by == "ship" or self._place_named(change.to) == over) for change in changes)
        if over is not None and (moves or _says(ON_BOARD, SPEECH.sub(" ", story))):
            # a nineteen talked the ferryman round, he cast off, and they stood on the same shore without a Pfennig (measured, 394)
            changes = (MoveTo(to=self.content.locations[over].name), *(change for change in changes if not isinstance(change, (MoveTo, TimePasses))))
            self._free_ride = True
        if any(effect.type == "enter_location" for effect in turn.effects):
            # the die has put them somewhere: the way there, told, is no second move (measured: back to the ferry, 343)
            changes = tuple(change for change in changes if not isinstance(change, (MoveTo, TimePasses)))
        applied = self._apply(request_id, changes, check=turn.check, letter="b",
                              rolled_skill=turn.check.skill_id if turn.check else None, laid=laid or {},
                              settled=frozenset([*(effect.type for effect in turn.effects), *(("award_points",) if fined else ())]))
        self._free_ride = False
        self._poor_pay = (0, 0)
        applied.steps += self._grows(request_id, turn, reply.value.learned)
        applied.steps += self._parts_ways(request_id, applied.steps)
        if till is not None and applied.opened is None:
            applied.steps += self._runs_on(request_id, "bz", till)
        if applied.opened is not None:  # decision 256: the outcome walks into a lock or the patrol
            announce = _announcement(applied.opened)
            narration = narration[:NARRATION_CHARS - len(announce)] + announce
            self._write(lambda: apply.amend_narration(self.conn, campaign_id=self.campaign_id, request_id=request_id,
                                                      note=announce))
        self._write(lambda: apply.add_corrections(self.conn, campaign_id=self.campaign_id, request_id=request_id,
                                                  lines=tuple(applied.corrections)))
        if earlier is not None:  # the run-up's changes belong to the same turn
            applied = _Applied(
                earlier.steps + applied.steps, earlier.npcs + applied.npcs, earlier.notes + applied.notes,
                earlier.bonds + applied.bonds, earlier.place + applied.place, earlier.corrections + applied.corrections,
            )
        return self._result(request_id, narration, turn, applied, reply.value.ideas,
                            reply.budget_warning or budget_warning)

    def _learning(self, check: CheckResult) -> str:
        """The task's line for how much a check taught, with where the skill stands (decision 400)."""
        own = next((skill for skill in self._status().skills if skill.skill_id == check.skill_id), None)
        value, now = (own.value, own.ticks) if own else (0, 0)
        return LEARNED.format(skill=rules.SKILLS[check.skill_id].name, value=value, now=now, need=rules.ticks_per_point(value + 1) if value < rules.MAX_SKILL else "-",
                              step=rules.xp_for(check.worth, check.outcome), leap=rules.xp_for(check.worth, check.outcome, "leap"))

    def _grows(self, request_id: str, turn: TurnResult, much: str) -> list[tuple[Action, TurnResult]]:
        """What the check taught, by the storyteller's word (decision 400); booked once."""
        if turn.check is None or not turn.check.worth:
            return []
        action = Grow(skill_id=turn.check.skill_id, much=much, roll=turn.request_id)
        return [(action, result) for result in self._soft(f"{request_id}/y", action)]

    # --- opening ---

    def opening(self, request_id: str, rng: random.Random | None = None) -> GmResult:
        """An opening for a new character (decision 218), in the one-call form: narration, new people, notes, place."""
        stored = self._stored(request_id, OPENING_INPUT)
        if stored is not None and stored.narration is not None:
            return self._replay_story(request_id, stored)
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        rng = rng or random.Random()
        seeds = [t.title for t in seen.things if t.type in OPENING_SEEDS]
        seed = ", ".join(rng.sample(seeds, min(2, len(seeds)))) or seen.name
        indoors = " (indoors)" if self.content.locations[seen.location_id].indoors else ""
        built = self._context(OPENING_INPUT, "")
        adapter, lines = self._reply_form(roll=False, kinds=(NewPerson, NoteChange, PlaceChange))
        task = [
            "# Task: opening",
            f"The character has just arrived; the game begins. The scene plays exactly here: {seen.name}{indoors},"
            f" not in front of it and not elsewhere. Open around: {seed}.",
            OPENING_TASK,
            *lines,
        ]
        reply = self.client.request(self._messages(built, _Memory(), OPENING_INPUT, task), adapter, schema_name="einstieg")
        narration = self._voiced(_story(reply.value.text))
        applied = self._apply(request_id, reply.value.changes, check=None)
        self._record_story(request_id, OPENING_INPUT, None, narration, applied, [])
        return self._result(request_id, narration, None, applied, reply.value.ideas, reply.budget_warning)

    # --- changes ---

    def _apply(
        self, request_id: str, changes: tuple, *, check: CheckResult | None, manifest: dict | None = None, letter: str = "",
        said: str = "", rolled_skill: str | None = None, appointment: tuple[ScheduleEntry, int] | None = None,
        ending: ScheduleEntry | None = None, rolling: bool = False, laid: dict[str, str] | None = None,
        settled: frozenset[str] = frozenset(), timed: bool = False, spent_with: dict[str, str] | None = None, tells: str = "",
    ) -> _Applied:
        """Submits the proposed changes as actions: new people first, then hard changes in their order, then notes,
        memory and the place. Every refusal or trim of a hard change becomes a correction line."""
        out = _Applied()
        self._said_words = said  # how they travel (376)
        failed = check is not None and check.outcome in FAILED
        succeeded = check is not None and check.outcome in SUCCESS
        # right after a successful sneak the patrol has already been beaten (measured: two rolls for one sneak, 256)
        self._unseen = succeeded and self.content.patrol is not None and rolled_skill == self.content.patrol.skill
        title = self._title_of()

        cast = {member.npc_id: member.name for member in self.content.cast}
        people = list(enumerate([c for c in changes if isinstance(c, NewPerson) and match(c.name, cast) is None][:MAX_NPCS], start=1))  # no doubles (254)
        # who is new in a turn that goes somewhere is met there (measured seven times of seven: the baker of a stall outside stood in the
        # tavern they had just left, the landlady of a tavern out in the street, 413); whoever joins them sets out with them
        there_first = [] if appointment is not None or not any(isinstance(c, MoveTo) for c in changes) else [
            (number, person) for number, person in people if not any(isinstance(c, Joins) and match(c.who, {"new": person.name}) for c in changes)]

        def introduce(new: list) -> None:
            for number, person in new:
                action = IntroduceNpc(template_id=person.template, name=_clean(person.name)[:60],
                                      description=_clean(person.description)[:300], circle=person.circle,
                                      origin=_clean(person.origin)[:80], gender=_clean(person.gender)[:20],
                                      temperament=_clean(person.temperament)[:200])
                out.npcs.extend(self._soft(f"{request_id}/{letter}p{number}", action))

        introduce([entry for entry in people if entry not in there_first])

        if appointment is not None:  # decision 258: the code goes there and waits, not the model
            dropped = (MoveTo, TimePasses, GoToSleep) if self._sleeps_first(appointment[1]) else (MoveTo, TimePasses)
            changes = tuple(c for c in changes if not isinstance(c, dropped))
        if ending is not None:  # the code waits for the end; a move comes after it (decision 258)
            changes = tuple(c for c in changes if not isinstance(c, TimePasses))
            # to the bell, not past it: the teacher is still there to be asked (measured, 258)
            rest = schedule.minute_of(ending.end) - ENDING_BELL - schedule.minute_of(self._status().clock.time)
            if rest > 0:
                try:
                    out.steps.append((PassTime(minutes=rest), self._submit_step(
                        request_id, f"{letter}e", PassTime(minutes=rest), self._status().revision, manifest)))
                    manifest = None
                except RequestIdConflict:
                    pass
        if self._fetch is not None and check is None and any(
                isinstance(c, Joins) and match(c.who, {self._fetch[0]: self._name_of(self._fetch[0])}) for c in changes):
            way = Move(destination_id=self._fetch[1])  # by where they are: from there they walk along (355)
            try:
                out.steps.append((way, self._submit_step(request_id, f"{letter}y", way, self._status().revision, manifest)))
                manifest = None
            except RequestIdConflict:
                pass
        here, attitudes = self._here()
        if rolling:  # what the die decides has not happened yet (measured: a theft in everybody's mouth that failed, 336)
            # nor has anybody taken up a duel the die is asked for (measured: the goading itself won the first exchange, 402)
            changes = tuple(c for c in changes if not isinstance(c, (DuelChange, Receive, DeedChange, BondChange, RealmChange, RulerChange, *RULING, OfferChange)) and not (
                isinstance(c, HandOver) and not any(len(w) > 3 and w.casefold() in said.casefold() for w in c.item.split())))
        if any(isinstance(c, Pay) and self._claimed(c, said) is not None for c in changes):  # paid back is said once, not in both forms (392)
            changes = tuple(c for c in changes if not (isinstance(c, OfferChange) and c.answer == "pay"))
        hours = next((c.passes for c in changes if isinstance(c, TimePasses)), "minutes")
        plain = SPEECH.sub(" ", said)
        self._worked = 0 if rolling or check is not None or not (self._weeks_worked or said_in.WORKS.search(plain)) else self._weeks_worked or WORK_MINUTES.get(hours, 0)
        self._sold = None if rolling or failed or not said_in.SELLS.search(plain) else self._handed_over(changes)
        hard = []
        counted = company = 0
        learning, deeds = [], []
        for change in changes:  # joins and leaves of nobody known here are narration, not changes (measured)
            if isinstance(change, (Joins, Leaves)) and match(change.who, here) is None:
                continue
            if not isinstance(change, HARD) or change in hard or change in learning:
                continue
            if isinstance(change, (Joins, Leaves)):  # a group walking along counts apart (measured: five joins)
                company += 1
                if company <= MAX_COMPANY:
                    hard.append(change)
                continue
            counted += 1
            if counted > MAX_HARD:
                out.corrections.append(t("too_much", what=_describe(change)))
            elif isinstance(change, (RealmChange, RulerChange, *RULING)):  # last: where the story ends up counts for them (388)
                deeds.append(change)
            elif isinstance(change, LearnSpell):  # learning comes after the waiting (measured, decision 255)
                learning.append(change)
            else:
                hard.append(change)
        if check is None and any(isinstance(change, DecreeChange) for change in deeds):  # said twice: the decree is the deed (391)
            deeds = [change for change in deeds if not isinstance(change, RealmChange)]
        self._said, self._tells = said, tells
        self._won = succeeded  # decision 284: a vanished person is found only as the win of a roll
        self._rolled = check if check is not None and check.die is not None else None  # what a deed hung on (388)
        # decision 297: a loan is the only way a lender's money moves in a reply (measured: a roll's stake, a receive and
        # a borrow from Casimir in one reply paid three times and recorded one debt)
        self._taken = {}
        for _, result in out.steps:
            for effect in result.effects if result.status == "accepted" else ():
                if effect.type == "take_from_npc":
                    self._taken[effect.npc_id] = self._taken.get(effect.npc_id, 0) + effect.pennies
        # what a roll's stake took from someone is all they give in this reply (measured: stake and receive both paid)
        givers = ({match(c.lender, here) for c in hard if isinstance(c, BorrowChange)} | set(self._taken)) - {None}
        if "award_points" in settled:  # the patrol took them already (measured: ten points twice for one night, 338)
            hard = [c for c in hard if not (isinstance(c, CirclePoints) and c.amount < 0)]
        if "add_money" in settled:  # the roll's win is paid by the code already (measured: 5 Pfennig and 30 for one purse, 336)
            hard = [c for c in hard if not (isinstance(c, Receive) and c.what == "money")]
        hard = [c for c in hard if not (isinstance(c, Receive) and c.what == "money" and match(c.giver, here) in givers)]
        # decision 299: the one it is done to and those who saw it; an assault never earns points (measured: a prefect
        # gave five "for nerve" after a grope at supper)
        if laid is None:
            laid = {} if self._status().duel else laid_hands(said, here)
        if laid and HANDS_ANSWER:
            hard = [c for c in hard if not (isinstance(c, CirclePoints) and c.amount > 0)]
        if check is None and not rolling and not laid and not POINTS_TOLD.search(tells):
            # who took points a turn ago takes more aloud, or for something else the player has just written (measured: five for
            # boots on the desk, and five more without a word for taking them down again, decision 409)
            taken = self._points_taken_last(request_id)
            hard = [c for c in hard if not (isinstance(c, CirclePoints) and c.amount < 0 and (who := match(c.by, here)) in taken
                                            and (_stems(c.reason) & _stems(taken[who]) or not _stems(c.reason) & _stems(said)))]
        bought = [c for c in hard if isinstance(c, Buy)]  # the price is in the purchase: no pay for it beside (335)
        hard = [c for c in hard if not (isinstance(c, Pay) and any(
            c.amount == b.amount or (c.to and b.seller and slug(c.to) == slug(b.seller)) for b in bought))]
        # who is here comes along before the walk, not after it (measured: Fenna told by the lake, left in the hall, 353)
        along = [c for c in hard if isinstance(c, Joins) and match(c.who, here) is not None]
        hard = [*along, *(c for c in hard if c not in along)]
        first = next((i for i, c in enumerate(hard) if isinstance(c, MoveTo)), None)
        if first is not None:  # money for nobody here is paid where they arrive, or it was the fare (335)
            late = [c for c in hard[:first] if isinstance(c, Pay) and match(c.to, here) is None]
            hard = [c for c in hard[:first] if c not in late] + [hard[first], *late] + hard[first + 1:]
        # on the way to supper a gift is given at the table, not before the walk (measured: "Ida is not here", 338)
        there = [c for c in hard if isinstance(c, (HandOver, Pay)) and c.to and match(c.to, here) is None] if (
            appointment is not None) else []
        hard = [c for c in hard if c not in there]
        fare = 0
        # a duel agreed here and fought elsewhere: the rival goes there too (measured: he stayed behind at breakfast, 337)
        self._rival = next((match(c.with_, here) for c in hard if isinstance(c, DuelChange) and c.with_), None)
        if self._rival is None and not getattr(self, "_walks_off", False):  # the story moved the fight, not the player (338)
            row = self.conn.execute("SELECT npc_id FROM duel WHERE campaign_id = ? AND player_id = ?",
                                    (self.campaign_id, self.player_id)).fetchone()
            self._rival = row["npc_id"] if row else None
        for number, change in enumerate(hard, start=1):
            if fare and isinstance(change, Pay) and match(change.to, here) is None and (
                    change.amount == fare or FARE_WORDS.search(f"{change.to} {change.reason}")):
                fare = 0  # the code paid the ferry with the move (measured: two Pfennig twice, 335; two Groschen more, 341)
                continue
            action, problem = self._hard_action(change, here, failed, title, after_roll=check is not None)
            if isinstance(action, OpenPlace):  # decision 289: the place grows first, then the move goes there
                try:
                    grew = self._submit_step(request_id, f"{letter}x{number}g", action, self._status().revision, manifest)
                except RequestIdConflict:
                    continue
                manifest = None
                added = next((e.location_id for e in grew.effects if e.type == "add_place"), None)
                if grew.status != "accepted" or added is None:
                    out.corrections.append(t("not_happened", what=f"{t('no_place', to=action.name)} ({self._why(grew)})"))
                    continue
                action = SneakMove(destination_id=added) if getattr(self, "_unseen", False) else Move(
                    destination_id=added, along=self._rival)
            if action is None:
                if problem:  # no problem: nothing was meant (a placeholder name, leaving without following)
                    out.corrections.append(t("not_happened", what=problem))
                continue
            bed = self._bed() if isinstance(action, Sleep) else None
            if bed is not None:  # decision 258: one sleeps in one's own tower, not in the library (measured)
                try:
                    walked = self._submit_step(request_id, f"{letter}x{number}b", Move(destination_id=bed),
                                               self._status().revision, manifest)
                    manifest = None
                    out.steps.append((Move(destination_id=bed), walked))
                except RequestIdConflict:
                    pass
            self._came_from = self._status().location_id
            try:
                result = self._submit_step(request_id, f"{letter}x{number}", action, self._status().revision, manifest)
            except RequestIdConflict:
                continue  # after a crash another change came under this ID; the stored one stands
            manifest = None
            out.steps.append((action, result))
            if result.status == "awaiting_roll":  # the move meets a lock or the patrol: the rest waits for the die
                out.opened = result
                break
            if result.status == "rejected" and result.reject_code not in ("already_there", "already_agreed", "duel_on"):  # going where one is: no news
                out.corrections.append(t("not_happened", what=self._refusal(action, title, result)))
            elif isinstance(change, Receive) and isinstance(action, (ReceiveGift, EarnWage)) and action.npc_id is not None:
                got = sum(e.pennies for e in result.effects if e.type == "take_from_npc")
                if change.amount and got < change.amount:
                    out.corrections.append(t(
                        "trimmed_gift", who=here.get(action.npc_id, action.npc_id), got=rules.format_money(got),
                        asked=rules.format_money(change.amount),
                    ))
            elif isinstance(change, BorrowChange) and isinstance(action, BorrowMoney) and action.pennies < change.amount:
                out.corrections.append(t("trimmed_gift", who=here.get(action.npc_id, action.npc_id),
                                         got=rules.format_money(action.pennies), asked=rules.format_money(change.amount)))
            if result.status == "accepted" and isinstance(action, Move) and action.told is not None:
                took = sum(e.minutes for e in result.effects if e.type == "advance_time")
                if abs(took - action.told) >= 30 and self.content.away(action.destination_id):  # held to the map (378); minutes are no news (394)
                    metres = travel.plan(self.content, self._came_from, action.destination_id, action.way).metres
                    out.corrections.append(t("way_took", place=self.content.locations[action.destination_id].name,
                                             far=travel.far(metres), way=travel.NAMES[action.way], took=travel.time_text(took)))
            if result.status == "accepted" and isinstance(action, (Move, SneakMove)):
                fare = sum(e.pennies for e in result.effects if e.type == "pay_money")
                introduce(there_first)
                there_first = []
                here, attitudes = self._here()
        if there_first:  # they stayed where they were, and so did whoever they met
            introduce(there_first)
            here, attitudes = self._here()

        took_time = any(r.status == "accepted" and any(e.type == "advance_time" for e in r.effects) for _, r in out.steps)
        slept = any(r.status == "accepted" and isinstance(a, Sleep) for a, r in out.steps)
        span = next((c.passes for c in changes if isinstance(c, TimePasses)), None)
        until = next((c.at for c in changes if isinstance(c, TimePasses)), None)
        if out.opened is not None:
            learning = deeds = []
        for change in deeds[MAX_REALM_DEEDS:]:
            out.corrections.append(t("too_much", what=_describe(change)))
        for number, change in enumerate(deeds[:MAX_REALM_DEEDS], start=1):  # decision 388
            action, problem = self._hard_action(change, here, failed, title)
            if action is None:
                out.corrections += [t("not_happened", what=problem)] if problem else []
                continue
            try:
                result = self._submit_step(request_id, f"{letter}r{number}", action, self._status().revision, manifest)
            except RequestIdConflict:
                continue
            manifest = None
            out.steps.append((action, result))
            if result.status == "rejected":
                out.corrections.append(t("not_happened", what=self._refusal(action, title, result)))
        if appointment is not None and check is None and out.opened is None:
            manifest = self._keep(request_id, letter, out, appointment, manifest)
            here, attitudes = self._here()
            for number, change in enumerate(there if out.opened is None else (), start=len(hard) + 1):
                action, problem = self._hard_action(change, here, failed, title)
                if action is None:
                    out.corrections += [t("not_happened", what=problem)] if problem else []
                    continue
                try:
                    result = self._submit_step(request_id, f"{letter}x{number}", action, self._status().revision, manifest)
                except RequestIdConflict:
                    continue
                manifest = None
                out.steps.append((action, result))
                if result.status == "rejected":
                    out.corrections.append(t("not_happened", what=self._refusal(action, title, result)))
        elif rolling:  # the roll takes its own time; waiting first put a night's sleep before a lock (measured, 258)
            pass
        elif check is None and out.opened is None and not slept and not timed and (span or not took_time):  # decision 254: on a timetable, talk takes time too
            # an explicit "time" comes after a move (walk to class, then wait for it); without one, a quiet turn
            # takes TURN_MINUTES
            moved = any(r.status == "accepted" and isinstance(a, (Move, SneakMove)) for a, r in out.steps)
            passing, problem = self._pass_time(span, until, arrived=moved) if span else (
                PassTime(minutes=rules.TURN_MINUTES) if rules.TURN_MINUTES else None, "")
            if passing is None and problem:
                out.corrections.append(t("not_happened", what=problem))
                passing = PassTime(minutes=rules.TURN_MINUTES) if rules.TURN_MINUTES else None
            if isinstance(passing, PassTime) and passing.minutes <= resolve.TALK_MINUTES:
                passing = passing.model_copy(update={"talking": tuple(key for key, name in self._here()[0].items() if f"[[{name}]]" in tells)})
            bed = self._bed() if isinstance(passing, Sleep) else None
            if bed is not None:  # "until tomorrow" is sleep, and sleep is in the Circle's tower (decision 258)
                try:
                    out.steps.append((Move(destination_id=bed), self._submit_step(
                        request_id, f"{letter}tb", Move(destination_id=bed), self._status().revision, manifest)))
                    manifest = None
                except RequestIdConflict:
                    pass
            if passing is not None:
                try:
                    out.steps.append((passing, self._submit_step(request_id, f"{letter}t", passing,
                                                                 self._status().revision, manifest)))
                    manifest = None
                except RequestIdConflict:
                    pass

        if not learning and said and rules.FORMULAS and (re.search(r"\blearn", said, re.IGNORECASE)):
            taught = self._status().magic.taught_here  # "I learn what Kaltenbach teaches" (measured, decision 256)
            named = [name for name in taught if _names(name, said)]
            learning = [LearnSpell(formula=name) for name in (named or taught)[:2]]
        for number, change in enumerate(learning, start=1):  # decision 255
            action, problem = self._hard_action(change, here, failed, title)
            if action is None and rules.FORMULAS and not failed:  # a made-up name for what is taught here (measured, 258)
                status = self._status()
                known = {f.name for f in status.magic.formulas}
                taught = [name for name in status.magic.taught_here if name not in known]
                if taught:
                    action, problem = self._hard_action(LearnSpell(formula=taught[0]), here, failed, title)
            if action is None:
                out.corrections.append(t("not_happened", what=problem))
                continue
            try:
                result = self._submit_step(request_id, f"{letter}l{number}", action, self._status().revision, manifest)
            except RequestIdConflict:
                continue
            manifest = None
            out.steps.append((action, result))
            if result.status == "rejected" and result.reject_code != "formula_known":  # knowing it already: no news
                out.corrections.append(t("not_happened", what=self._refusal(action, title, result)))

        if not rolling:  # learned without a check, and what is truly great (decision 400)
            names = {key: skill.name for key, skill in rules.SKILLS.items()}
            for change in [c for c in changes if isinstance(c, GrowthChange)][:MAX_GROWTH]:
                skill_id = match(change.skill, names)
                if skill_id is not None and skill_id != rolled_skill:
                    action = Grow(skill_id=skill_id, much=change.much, why=_clean(change.why)[:200])
                    out.steps += [(action, result) for result in self._soft(f"{request_id}/{letter}y1", action)]
            for change in [c for c in changes if isinstance(c, MilestoneChange)][:0 if failed else 1]:
                action = Milestone(why=_clean(change.why)[:200])
                out.steps += [(action, result) for result in self._soft(f"{request_id}/{letter}y2", action)]
        gifts = {e.npc_id for _, r in out.steps if r.status == "accepted" for e in r.effects if e.type == "pay_money"}
        # decision 299: whoever the character lays hands on never thinks better of them for it, whatever the die said
        worsened: set[str] = set()
        attitudes |= {row["npc_id"]: row["attitude"] for row in self.conn.execute(
            "SELECT npc_id, attitude FROM npc_bond WHERE campaign_id = ? AND player_id = ?", (self.campaign_id, self.player_id))
            if row["npc_id"] in (spent_with or {})}
        for number, bond in enumerate([c for c in changes if isinstance(c, BondChange)][:MAX_BONDS], start=1):
            npc_id = match(bond.who, here | (spent_with or {}))  # over weeks also whom they spent them with (393)
            if npc_id is None:
                continue
            # Decision 252 (widens 197): talk alone can lift a cool or neutral attitude by one step; above that only a
            # success or a gift does. Worse is always allowed.
            better = succeeded or npc_id in gifts or (not failed and attitudes.get(npc_id, 0) <= TALK_LIFTS_UP_TO)
            step = {"better": 1 if better else 0, "worse": -1}.get(bond.attitude, 0)
            if npc_id in laid and HANDS_NO_FAVOUR:
                step = min(step, 0)
            tie = None if npc_id in laid and bond.tie in bonds.GOOD else bond.tie  # decision 401; hands laid on win no favour (299)
            action = RememberNpc(npc_id=npc_id, text=_clean(bond.memory)[:200], step=step, tie=tie, was_here=True)
            kept = self._soft(f"{request_id}/{letter}h{number}", action)
            out.bonds += kept
            if kept and step < 0:
                worsened.add(npc_id)

        # decision 294: what bodies carry; whoever the character injures thinks worse of them, said or not (the backstop)
        hurt: dict[str, str] = {}
        for number, change in enumerate([c for c in changes if isinstance(c, ConditionChange)][:MAX_CONDITIONS], start=1):
            npc_id = None if _means_character(change.who, self._status().name) else match(change.who, here)
            if npc_id is None and not _means_character(change.who, self._status().name):
                continue
            action = NoteCondition(npc_id=npc_id, kind=change.kind, text=_clean(change.text)[:120],
                                   serious=change.serious, hours=change.hours, by_character=change.by_character)
            if self._soft(f"{request_id}/{letter}c{number}", action) and npc_id and change.by_character \
                    and change.kind == "injury":
                hurt.setdefault(npc_id, action.text)
        # decision 295: whoever takes points for what the character did does not think the same of them after
        for action, result in out.steps:
            if isinstance(action, GivePoints) and action.points < 0 and result.status == "accepted":
                hurt.setdefault(action.npc_id, f"Took {-action.points} points from the character's Circle: {action.reason}")
        for number, (npc_id, wound) in enumerate(sorted(hurt.items()), start=1):
            if npc_id not in worsened:
                text = wound if wound.startswith("Took ") else f"Hurt by the character: {wound}"
                out.bonds += self._soft(f"{request_id}/{letter}f{number}", RememberNpc(npc_id=npc_id, text=text[:200], step=-1, was_here=True))
        if not laid and said and self._sought is not None and not self._status().duel:
            laid = laid_hands(said, here)  # they went there to do it, and the reply asked for no roll (343)
        # decision 299: once the act is settled (no roll waits), the one it was done to thinks worse of the character,
        # and those in charge who saw it answer it
        if laid and (check is not None or not rolling):
            for number, npc_id in enumerate(sorted(laid) if HANDS_NO_FAVOUR else (), start=1):
                if npc_id not in worsened and npc_id not in hurt:
                    text = f"The character laid hands on them: {_clean(laid[npc_id])}"
                    out.bonds += self._soft(f"{request_id}/{letter}x{number}",
                                            RememberNpc(npc_id=npc_id, text=text[:200], step=-1, was_here=True))
            if HANDS_ANSWER:
                self._answer_hands(request_id, letter, laid, here, out)
        if out.opened is None and (check is not None or not rolling) and not self._status().duel:
            self._offence(request_id, letter, laid, hurt, changes, here, out, stolen=failed and check is not None)
        known = {n.npc_id: n.name for n in queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)}
        for number, change in enumerate([c for c in changes if isinstance(c, StateChange)][:MAX_STATES], start=1):
            npc_id = match(change.who, known)
            if npc_id is not None:
                self._soft(f"{request_id}/{letter}z{number}", NoteState(npc_id=npc_id, text=_clean(change.now)[:200]))
        for number, change in enumerate([c for c in changes if isinstance(c, DeedChange)][:MAX_DEEDS], start=1):
            self._soft(f"{request_id}/{letter}d{number}", NoteDeed(text=_clean(change.text)[:200]))

        if not failed:  # after a failure the character learns nothing (decision 219)
            names = {n.npc_id: n.name for n in queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)}
            for number, note in enumerate([c for c in changes if isinstance(c, NoteChange)][:MAX_NOTES], start=1):
                action = RecordFact(
                    kind=note.kind, text=_clean(note.text)[:300], subject=_clean(note.subject)[:80] if note.subject else None,
                    source_npc_id=match(note.source, names),
                )
                out.notes += self._soft(f"{request_id}/{letter}n{number}", action)
        place = next((c for c in changes if isinstance(c, PlaceChange)), None)
        if place is not None:
            out.place += self._soft(f"{request_id}/{letter}o1", NotePlace(text=_clean(place.text)[:200]))
        for number, lore in enumerate([c for c in changes if isinstance(c, LoreChange)][:MAX_LORE], start=1):
            self._soft(f"{request_id}/{letter}k{number}", KeepLore(about=_clean(lore.about)[:80],
                                                                   text=_clean(lore.text)[:200]))  # decision 289
        listed = {key: location.name for key, location in self.content.locations.items()}
        for number, new in enumerate([c for c in changes if isinstance(c, NewPlaceChange)][:MAX_NEW_PLACES], start=1):
            if not placeholder(new.name):  # decision 361
                self._soft(f"{request_id}/{letter}w{number}", OpenPlace(
                    name=_clean(new.name)[:60], description=_clean(new.text)[:200], minutes=new.away or 60,
                    near=match(new.near, listed) if new.near else None, direction=new.direction))
        for number, told in enumerate([c for c in changes if isinstance(c, StoryChange)][:MAX_STORIES], start=1):
            if not placeholder(told.title):
                self._soft(f"{request_id}/{letter}g{number}", KeepStory(
                    title=_clean(told.title)[:80], now=_clean(told.now)[:400], over=told.over,
                    location_id=match(told.place, listed) if told.place else None))
        unique = list(dict.fromkeys(out.corrections))
        out.corrections = unique[:MAX_CORRECTIONS] + (
            [t("more", count=len(unique) - MAX_CORRECTIONS)] if len(unique) > MAX_CORRECTIONS else [])
        return out

    def _hard_action(
        self, change: BaseModel, here: dict[str, str], failed: bool, title, after_roll: bool = False
    ) -> tuple[Action | None, str]:
        """The action for a hard change, with names matched; or None and why not."""
        match change:
            case MoveTo():
                destination = self._place_named(change.to, change.near if change.new_place else None)
                if destination is None and change.new_place and getattr(self, "_goal", None) is not None:
                    # the place the player's words named, described as if it were new (measured, 318)
                    destination = self._goal if self._place_named(change.to) == self._goal else None
                if destination is None:  # "the History room": the place where that subject is taught (254)
                    subjects = {entry.location_id: entry.what for entry in self.content.timetable if entry.kind == "class"}
                    destination = match(change.to.lower().replace(" room", "").replace(" class", ""), subjects)
                far = change.away if change.new_place and change.new_place.strip() else None  # out in the world (361)
                inn = change.new_place and self.content.away(self._status().location_id)  # a room at the inn (measured, 341)
                if destination is None and not inn and not far and _says(BED_WORDS, change.to):  # "the dormitory": the Circle's tower (258)
                    circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                               (self.campaign_id, self.player_id)).fetchone()["circle"]
                    destination = self.content.circles[circle].common_room if circle in self.content.circles else None
                if destination is None and change.new_place and change.new_place.strip() and not placeholder(change.to):
                    # decision 289: a small place the story imagined grows off a written place
                    written = {key: location.name for key, location in self.content.locations.items() if not location.grown}
                    near = match(change.near, written) if change.near else None
                    if far and near is not None and self.content.away(near) and (
                            _says(URBAN, change.to) or re.sub(r"^The ", "", self.content.locations[near].name) in change.to):
                        far = None  # "Gründorf Market", 18 hours south of Gründorf (measured, 413)
                    return OpenPlace(name=_clean(change.to)[:60], description=_clean(change.new_place)[:200],
                                     near=near, minutes=far, direction=change.direction if far else None), ""
                if destination is None and self.content.away(self._status().location_id) and self._in_town(change.to):
                    town = self.content.anchor(self._status().location_id)  # "the market square", told and not there (measured, 394)
                    return OpenPlace(name=_clean(change.to)[:60], description=f"{_clean(change.to)[:60]}, {self.content.locations[town].name}.", near=town), ""
                if destination is None and self.content.away(self._status().location_id) and self._round_town(change.to):
                    town = self.content.top(self._status().location_id)  # "Old forest", before the gates of Karlowitz (measured, 413)
                    return OpenPlace(name=_clean(change.to)[:60], description=f"{_clean(change.to)[:60]}, outside {self.content.locations[town].name}.",
                                     near=town, minutes=COUNTRY_MINUTES), ""
                if destination is None:
                    return None, t("no_place", to=change.to)
                if failed and destination in self._locked():  # the lock held: no second roll at once (measured, 258)
                    return None, ""
                if not after_roll and destination in self._locked() and self._only_asks(destination):
                    return None, ""
                if getattr(self, "_unseen", False):  # decision 256
                    return SneakMove(destination_id=destination), ""
                way = self._travels(getattr(self, "_said_words", ""), destination, change.by)
                if way == "broom" and failed:  # the storm won (376)
                    return None, ""
                return Move(destination_id=destination, along=getattr(self, "_rival", None), way=way, told=change.takes, free=self._free_ride), ""
            case Joins() | Leaves():
                if placeholder(change.who):
                    return None, ""
                npc_id = match(change.who, here)
                if npc_id is None:  # someone of the written cast comes by the timetable anyway (measured, 254)
                    cast = {member.npc_id: member.name for member in self.content.cast}
                    # decision 289: nor does anyone met before who is elsewhere (measured: "Bertram Quell" on the way to
                    # the common room)
                    cast |= {row[0]: row[1] for row in self.conn.execute(
                        "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
                    return None, "" if match(change.who, cast) else t("not_here", who=change.who)
                follows = self.conn.execute("SELECT follows FROM npc WHERE campaign_id = ? AND npc_id = ?",
                                            (self.campaign_id, npc_id)).fetchone()["follows"] == self.player_id
                if isinstance(change, Leaves):
                    # measured: models also say "leaves" when someone just walks off; that changes nothing here
                    return (LeaveNpc(npc_id=npc_id), "") if follows else (None, "")
                return (None, "") if follows else (JoinNpc(npc_id=npc_id), "")
            case BorrowChange():  # decision 297
                lender = match(change.lender, here)
                if lender is None:
                    return None, t("not_here_gives", who=change.lender)
                today = self._status().clock.day
                weeks = re.fullmatch(r"in (a|one|two|three|\d+) (day|days|week|weeks)", change.due.strip().casefold())
                if weeks:
                    count = {"a": 1, "one": 1, "two": 2, "three": 3}.get(weeks.group(1)) or int(weeks.group(1))
                    due = today + count * (7 if weeks.group(2).startswith("week") else 1)
                else:
                    ahead = said_in.day_ahead(change.due)
                    due = today + ahead if ahead else self._day_named(change.due, 0) or today + 7
                owed = change.owed or change.amount
                taken = getattr(self, "_taken", {}).get(lender)
                if taken:  # the roll's stake already moved the money: the loan is what was taken
                    return BorrowMoney(npc_id=lender, pennies=taken, owed=max(taken, owed * taken // change.amount),
                                       due_day=max(due, today + 1), terms=_clean(change.terms)[:120], paid=True), ""
                has = self.conn.execute("SELECT money_pennies FROM npc WHERE campaign_id = ? AND npc_id = ?",
                                        (self.campaign_id, lender)).fetchone()[0]
                lent = min(change.amount, has) or change.amount  # decision 320: they lend what they have; nothing is refused
                return BorrowMoney(npc_id=lender, pennies=lent, owed=max(lent, owed * lent // change.amount),
                                   due_day=max(due, today + 1), terms=_clean(change.terms)[:120]), ""
            case SentenceChange():  # decision 298
                return Sentence(penalty=change.penalty, pennies=change.amount, hours=change.hours,
                                reason=_clean(change.reason)[:120]), ""
            case Pay():
                to = match(change.to, here)
                if to is None and (claimed := self._claimed(change, getattr(self, "_said", "") or "")) is not None:
                    if change.amount < claimed.claim:
                        return None, t("wants_all", who=claimed.name[:1].upper() + claimed.name[1:], amount=rules.format_money(claimed.claim))
                    return AnswerOffer(offer_id=claimed.offer_id, answer="pay"), ""
                if to is None:  # paid to "nobody" while the player pays someone here: the debt stood on (measured, 322)
                    named = [key for key, name in here.items() if _named_in(name, getattr(self, "_said", "") or "")]
                    to = named[0] if len(named) == 1 else None
                    if to is None:  # someone the game knows, but elsewhere: the coins were gone, the debt stood (334)
                        known = {row[0]: row[1] for row in self.conn.execute(
                            "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
                        away = match(change.to, known)
                        speaks = away is not None and f"[[{known[away]}]]" in (getattr(self, "_tells", "") or "") and not any(d.npc_id == away for d in self._status().debts)
                        # the story has them pour the drink: the coins go, though the game has them elsewhere tonight (measured, 394)
                        if away is not None and not speaks and not self._next_door(away):
                            return None, t("not_here_paid", who=known[away])
                said = getattr(self, "_said", "")
                if to is not None and said and not _says(PAY_WORDS, said):
                    owed = self.conn.execute("SELECT SUM(owed) FROM debt WHERE campaign_id = ? AND player_id = ? AND npc_id = ?",
                                             (self.campaign_id, self.player_id, to)).fetchone()[0]
                    if owed == 0:  # quits: "are we even now?" pays nothing again (measured, 335)
                        return None, ""
                amount = change.amount
                if to is not None and amount > self._status().money_pennies and _says(PAYS_BACK, SPEECH.sub(" ", said)):
                    # "her three Groschen back", when she had only two to lend: what is owed (measured, 354)
                    owed = sum(debt.owed for debt in self._status().debts if debt.npc_id == to)
                    amount = owed if 0 < owed <= self._status().money_pennies else amount
                return GiveMoney(pennies=amount, npc_id=to, reason=_clean(change.reason)[:120]), ""
            case Buy():  # decision 335
                if failed:
                    return None, t("failed_gives", who=change.seller or change.item)
                if NO_WARE.search(change.item):  # "week of lodging" lay in the bag, worth two Gulden (measured, 413)
                    return self._hard_action(Pay(amount=change.amount, to=change.seller, reason=_clean(change.item)[:120]), here, failed, title, after_roll) \
                        if change.amount else (None, "")
                return BuyItem(item=_clean(change.item)[:60], quantity=change.quantity, pennies=change.amount,
                               npc_id=match(change.seller, here)), ""
            case Receive():
                if placeholder(change.giver):
                    return None, ""
                npc_id = match(change.giver, here)
                if failed:
                    pennies, minutes = self._poor_pay
                    if change.what == "money" and 0 < change.amount <= pennies:
                        self._poor_pay = (0, 0)  # paid once
                        return EarnWage(pennies=change.amount, minutes=minutes, npc_id=npc_id, reason=_clean(change.reason)[:120]), ""
                    return None, t("failed_gives", who=change.giver)
                if change.what == "item" and change.item and not after_roll and (theirs := getattr(self, "_theirs", None)) and \
                        re.findall(r"\w+", change.item.casefold())[-1:] == re.findall(r"\w+", theirs.casefold())[-1:]:
                    return None, ""  # the salve won a moment ago, only filled into a jar, came a second time from the healer beside them (395)
                if change.what == "money" and not after_roll and (self._worked or self._sold):
                    known = {row[0]: row[1] for row in self.conn.execute(
                        "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
                    places = {key: location.name for key, location in self.content.locations.items()}
                    if npc_id is None and match(change.giver, known) is not None:
                        return None, t("not_here_gives", who=change.giver)
                    if npc_id is not None or match(change.giver, places) is None:
                        # a day's work for "the assayer", who has no name: told, and not a Pfennig came (measured, 355)
                        (sold, count), minutes = self._sold or (None, 1), self._worked or 1
                        self._worked, self._sold = 0, None  # paid once a turn
                        return EarnWage(pennies=change.amount, minutes=minutes, npc_id=npc_id, sold=sold, quantity=count,
                                        reason=_clean(change.reason)[:120]), ""
                trifles = getattr(self, "_trifle", 0)
                if npc_id is None and not after_roll and (change.giver.strip().casefold() in FOUND_WORDS
                                                             or trifles and (self._gathers or self._served) and not self._known(change.giver)):
                    if trifles and change.item and (not self._served or table.FOOD.search(change.item)):
                        self._trifle -= 1
                        return self._picks(change.item)
                    if getattr(self, "_missed", None) is not None or change.item and self._in_pack(change.item):
                        return None, ""  # the die has fallen on it, or it is theirs already and only put away (395)
                    return None, t("found_not_won", item=change.item or change.giver)
                if npc_id is None and change.what == "money" and not after_roll and f"[[{change.giver.strip()}]]".casefold() in self._tells.casefold() \
                        and self._nameless(change.giver) and _says(DEAL_WORDS, f"{self._said}\n{self._said_before()}"):
                    # half in advance from "the man" at the corner table, bargained for with a good roll: "is not here" (measured, 394)
                    return EarnWage(pennies=change.amount, minutes=HALF_DAY, reason=_clean(change.reason)[:120]), ""
                if npc_id is None and change.what == "item" and change.item and not after_roll and self._nameless(change.giver) \
                        and f"[[{change.giver.strip()}]]".casefold() in self._tells.casefold():
                    return PickUp(item=_clean(change.item)[:60], worth=10), ""  # a roll from "the baker": "is not here and gives nothing" (394)
                if npc_id is None:  # after a roll its stake decided what was won (measured: "from" a place)
                    places = {key: location.name for key, location in self.content.locations.items()}
                    if not after_roll and match(change.giver, places) is not None:  # found, not given (measured, 258)
                        return None, t("found_not_won", item=change.item or change.giver)
                    return None, "" if after_roll else t("not_here_gives", who=change.giver)
                item = _clean(change.item)[:60] if change.what == "item" and change.item and change.item.strip() else None
                return ReceiveGift(npc_id=npc_id, kind="item" if item else "money", item=item, pennies=change.amount,
                                   reason=_clean(change.reason)[:120]), ""
            case HandOver():
                status = self._status()
                pack = {item_id: title(item_id) for item_id, quantity in status.inventory.items() if quantity}
                pack |= {resolve.KEEPSAKE: status.keepsake} if status.keepsake else {}
                item_id = match(change.item, pack)
                if item_id is None:
                    return None, t("not_in_pack", item=change.item)
                everyone = {row[0]: row[1] for row in self.conn.execute(
                    "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
                if match(change.to, here) is None and match(change.to, everyone) is not None:
                    return None, t("not_here", who=change.to)  # nothing is handed to someone who is elsewhere (338)
                return GiveItem(item_id=item_id, quantity=change.quantity, npc_id=match(change.to, here),
                                reason=t("as_told")), ""
            case GoToSleep():
                clock = self._status().clock
                minute = int(clock.time[:2]) * 60 + int(clock.time[3:])
                early = minute >= EARLY_BED and _says(SLEEP_WORDS, getattr(self, "_said", ""))  # "to bed early" (258)
                # before waking, not in the curfew's last half hour (measured: asleep again at 06:00 for a day, 258)
                if self.content.timetable and not (minute >= EVENING or early or minute < rules.WAKE_MINUTE_OF_DAY):
                    if getattr(self, "_napping", None):  # decision 317
                        return PassTime(minutes=self._napping), ""
                    return None, t("no_day_sleep")  # measured: a night's sleep at 08:35 skipped the school day
                return Sleep(), ""
            case CirclePoints():  # decision 256
                npc_id = match(change.by, here)
                if npc_id is None:  # after a roll its stake gave the points (measured: the patrol's caretaker, 258)
                    return None, "" if after_roll else t("not_here", who=change.by)
                return GivePoints(npc_id=npc_id, points=change.amount, reason=_clean(change.reason)[:120]), ""
            case MakeAppointment():  # decision 265
                # "Shore Path" for a walk the player's words set by the lake: their place counts (measured, 337)
                location_id = self._place_named(change.place) or self._place_said(self._said)
                if location_id is None:
                    # "ask the master at the wharf house" is advice, and nobody agreed to anything (measured, 394)
                    return None, t("no_appointment_place", place=change.place) if _says(MEET_WORDS, self._said) or _says(AGREES, self._said) else ""
                day = self._day_named(change.day, schedule.minute_of(change.at))
                if day is None:
                    return None, t("no_appointment_day", day=change.day)
                people = {row[0]: row[1] for row in self.conn.execute(
                    "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
                who = match(change.who, people)
                if who is not None and who not in here and _says(MEET_WORDS, self._said) and not LETTER.search(
                        self._said) and any(_names(part, self._said) for part in people[who].split() if len(part) > 2):
                    # measured: Fenna was in class over the lake and yet had agreed to six o'clock (348)
                    return None, t("not_here", who=people[who])
                return Appoint(npc_id=who, location_id=location_id, day=day,
                               start=schedule.minute_of(change.at), what=_clean(change.what)[:120]), ""
            case DuelChange():  # decision 268
                if change.with_ is None:
                    return (Duel() if self._status().duel else None), ""  # nothing on, nothing to yield: no news (338)
                npc_id = match(change.with_, here)
                if npc_id is None:
                    return None, t("not_here", who=change.with_)
                return Duel(npc_id=npc_id), ""
            case GoneChange():  # decision 282: only as the price of a failure
                if not failed:
                    return None, t("gone_needs_failure", who=change.who)
                people = {row[0]: row[1] for row in self.conn.execute(
                    "SELECT npc_id, name FROM npc WHERE campaign_id = ? AND gone IS NULL", (self.campaign_id,))}
                npc_id = match(change.who, here) or match(change.who, people)
                if npc_id is None:
                    return None, t("not_here", who=change.who)
                return LoseNpc(npc_id=npc_id, how=change.how, why=_clean(change.why)[:200]), ""
            case RealmChange() | RulerChange():  # decision 388: what and for whom; how far it goes `drift` reckons
                world = drift.load(self.conn, self.campaign_id)
                falls = isinstance(change, RulerChange)
                realm = self._realm_meant(change.realm, world)
                if realm not in world.rulers or not falls and change.what is None:
                    return None, t("no_realm", realm=change.realm) if change.realm else ""
                what = "ruler" if falls else change.what
                if what == "peace" and not change.other and not AT_WAR.search(change.why):
                    what = "order"  # measured: robbers beaten were "peace", with no other realm
                other = self._realm_meant(change.other, world) if what == "peace" and change.other else ""
                if what == "peace" and other in (None, "", realm):
                    return None, t("no_realm", realm=change.other) if change.other else ""
                roll = self._rolled
                evidence = {"dc": roll.dc, "won": roll.outcome in SUCCESS,
                            "critical": roll.outcome in ("critical_success", "fumble")} if roll is not None else {}
                name = self._status().name
                if falls:
                    follows = _clean(change.next or "")[:80]
                    follows = name if follows and _means_character(follows, name) else "" if placeholder(follows) else follows
                    return MoveRealm(realm=realm, what="ruler", reach="realm", fate=change.fate, next=follows,
                                     why=_clean(change.why)[:240], known=change.known, **evidence), ""
                return MoveRealm(realm=realm, other=other, what=what, better=change.better, reach=change.reach,
                                 why=_clean(change.why)[:240], known=change.known, **evidence), ""
            case DecreeChange() | RepealChange() | AbdicateChange():  # decision 391: only where the character rules
                return self._decreed(change, failed)
            case OfferChange():  # decision 392
                now = self._status().schooling
                there = [o for o in (*now.offers, *now.owed, *([now.service] if now.service else []))
                         if o.claim or change.answer != "pay"]  # only what was paid for can be paid back
                known = {str(o.offer_id): o.name for o in there}
                own = str(now.service.offer_id) if now.service and change.answer == "leave" else None
                offer = own or match(change.of, known) if change.of or own else next(iter(known)) if len(known) == 1 else None
                if offer is None and change.of:  # measured: "assessor's clerk" for the guild that offers it
                    meant = [str(o.offer_id) for o in there if _names(change.of, f"{o.name}, {o.post}, {o.place}")]
                    offer = meant[0] if len(meant) == 1 else None
                if offer is None or change.answer is None or failed:
                    return None, ""
                if change.answer == "take" and now.service is not None and str(now.service.offer_id) == offer:
                    return None, ""  # reported for the post, "take" once more: no news (measured, 394)
                return AnswerOffer(offer_id=int(offer), answer=change.answer), ""
            case FoundChange():  # decision 284: only as the win of a roll
                if not getattr(self, "_won", False):
                    return None, t("found_needs_win", who=change.who)
                lost = {row[0]: row[1] for row in self.conn.execute(
                    "SELECT npc_id, name FROM npc WHERE campaign_id = ? AND gone = 'vanished'", (self.campaign_id,))}
                npc_id = match(change.who, lost)
                if npc_id is None:
                    return None, t("not_here", who=change.who)
                return FindNpc(npc_id=npc_id, why=_clean(change.why)[:200]), ""
            case ThreadChange():  # decision 267
                threads = resolve.threads_of(self.conn, self.campaign_id, self.player_id, self.content)  # 285
                key = match(change.key, {k: thread.title for k, thread in threads.items()})
                if key is None:
                    return None, ""  # a thread of the storyteller's own making: no news to the player (measured after the examination, 394)
                return ChangeThread(thread=key, text=_clean(change.outcome)[:300]), ""
            case LearnSpell():  # decision 255
                formula_id = match(change.formula, {key: f.name for key, f in rules.FORMULAS.items()})
                if formula_id is None:
                    # "Refined Spark", after an hour with a primer on Spark: practice, and no news to the player (measured, 394)
                    known = self._status().magic.formulas if self._status().magic else ()
                    if any(re.search(rf"\b{re.escape(f.name)}\b", change.formula, re.IGNORECASE) for f in known):
                        return None, ""
                    return None, t("no_formula", name=change.formula)
                return LearnFormula(formula_id=formula_id), ""
            case ChooseCircle():
                circles = {key: circle.name for key, circle in self.content.circles.items()}
                circle_id = match(change.name, circles)
                if circle_id is None:
                    return None, t("no_circle", name=change.name)
                return JoinCircle(circle_id=circle_id), ""
        return None, t("unknown_change")

    def _voiced(self, story: str) -> str:
        """The story with its speakers' marks on the people the game knows (394)."""
        known = [row["name"] for row in self.conn.execute("SELECT name FROM npc WHERE campaign_id = ? ORDER BY npc_id", (self.campaign_id,))]
        return speech.voices(story, known, self._status().name)

    def _at_the_trial(self) -> bool:
        """They have no Circle yet, and the event where one is chosen is going on where they are."""
        return bool(self.content.circles) and self.conn.execute(
            "SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?", (self.campaign_id, self.player_id)
        ).fetchone()["circle"] is None and any(e.kind == "event" and e.location_id == self._status().location_id for e in self._now_on())

    def _own_choice(self, changes: tuple, said: str, told: str) -> tuple:
        """The Circle is the player's choice (254, 394): kept when their words take it, added when the reply forgot it."""
        if not self.content.circles or self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?", (
                self.campaign_id, self.player_id)).fetchone()["circle"] is not None:
            return changes
        names = {key: circle.name for key, circle in self.content.circles.items()}
        chosen = said_in.circle_chosen(names, said, told or "")
        if chosen is None and (named := said_in.circle_named(names, said)) and any(
                isinstance(change, ChooseCircle) and match(change.name, names) == named for change in changes):
            chosen = named
        if chosen == "":
            return changes
        kept = tuple(change for change in changes if not isinstance(change, ChooseCircle))
        return (*kept, ChooseCircle(name=self.content.circles[chosen].name)) if chosen and (
            len(kept) < len(changes) or self._at_the_trial()) else kept

    def _now_on(self) -> tuple:
        """What the timetable has going on at this minute."""
        clock = self._status().clock
        found = schedule.agenda(self.content, clock.day, schedule.minute_of(clock.time))
        return tuple(found.now) if found else ()

    def _across(self) -> str | None:
        """Where the ferry goes from this very place, if it goes to one place only (394)."""
        here = self._status().location_id
        over = {r.b if r.a == here else r.a for r in self.content.routes if r.fare_pennies and here in (r.a, r.b)}
        return next(iter(over)) if len(over) == 1 else None

    def _ferry_near(self) -> str | None:
        """The far side of the one ferry within reach, for who is not at its landing yet (413)."""
        here, reach = self._status().location_id, []
        for route in self.content.routes:
            ends = sorted((self.content.path_minutes(here, end) or 0, end) for end in (route.a, route.b)) if route.fare_pennies else []
            if ends and here not in (route.a, route.b) and ends[0][0] <= WORD_REACH:
                reach.append(ends[1][1])
        return reach[0] if len(reach) == 1 else None

    def _heads_for(self, said: str) -> str | None:
        """The place the player's own words set out for ("I walk to the library", "Ich gehe zum See"), when it is known,
        elsewhere and near (decision 318)."""
        plain = SPEECH.sub(" ", said)
        if self._slept_first:
            plain = said_in.BY_MORNING.sub(" ", plain)
        content = self.content
        here = self._status().location_id
        common = words("places")
        found: list[tuple[int, str]] = []
        for key, place in content.locations.items():
            if key == here or (place.grown and place.parent_id != content.anchor(here)):
                continue
            found += [(len(name), key) for name in (place.name, *common.get(key, ())) if said_in.heads_for((name,), plain)]
        circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                   (self.campaign_id, self.player_id)).fetchone()["circle"]
        room = self.content.circles[circle].common_room if circle in self.content.circles else None
        if not found and room not in (None, here) and re.search(  # "the common room" is the one of their own Circle (328)
                rf"\b{WALK_WORDS}\b[^.!?;]*\b(?:to|into)\s+(?:the|my|our)\s+{OWN_ROOM}\b(?!\s+(?:of|at)\b)", plain, re.IGNORECASE) \
                and not said_in.not_now(plain):
            found.append((0, room))
        over = self._across()  # the skiff cast off, crossed the lake for six turns, and the game had never left the landing (measured, 394)
        said_all = " ".join(re.findall(r"[^\W\d_]+(?:['’]\w+)?|[.,;!?]", said))  # what is called to the ferryman counts too
        if not found and over is not None and (said_in.boards(plain) or said_in.boards(said_all)):
            found.append((0, over))
        elif not found and over is None and said_in.boards(plain) and FERRY_NAMED.search(plain) and (over := self._ferry_near()) is not None:
            found.append((0, over))  # told, and they stood on the college's own shore (measured, 413)
        locked = self._locked()  # there the reply says whether they want in or only look at the door (decision 316)
        self._sought = self._at_hand = self._absent = None
        self._spoken_to = False
        if not found:  # decision 322: "Ich suche Wendel": they are where the game has them, not where the story puts them
            sought = self._seeks(plain)
            if sought is not None and sought[1] == here:
                self._at_hand = sought[0]
            if sought is not None and sought[1] != here:  # by the time one gets there they may have gone on (328)
                sought = sought[0], self._met_at(*sought)
            if sought is not None and sought[1] != here:
                self._sought, key = sought
                found.append((0, key))
            elif sought is None and (asked := self._addressed(plain)) is not None:
                # measured: "Ich frage Casimir" with him elsewhere, and he stood there all the same (336)
                name, key = asked[0], self._met_at(*asked)
                way = content.path_minutes(here, key)
                lesson = any(e.location_id == here and e.kind == "class" for e in schedule.active(
                    content, self._status().clock.day, schedule.minute_of(self._status().clock.time)))
                if key != here and way is not None and way <= CLOSE_BY and not lesson and key not in locked and not self._patrolled(key):
                    self._sought, self._spoken_to = name, True
                    found.append((0, key))
                elif asked[1] != here:
                    self._absent = name
        self._door = self._unpaid = None
        money = self.conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
                                  (self.campaign_id, self.player_id)).fetchone()[0]
        for _, key in sorted(found, reverse=True):
            if key in locked and _says(AT_DOOR, plain) and not _says(GET_IN, plain):
                # decision 325: to listen at a locked door one stands before it
                before = [r.a if r.b == key else r.b for r in content.routes if key in (r.a, r.b)]
                if not before or before[0] == here:
                    return None
                self._door, key = key, before[0]
            if key in locked:
                return None
            minutes = content.path_minutes(here, key)
            if minutes is not None and minutes > WORD_REACH and not self._full_name(key, plain):
                continue  # "the inn", said a day's walk from it
            if minutes is not None and (fare := content.fare(here, key)) > money:
                # measured: the story landed across the lake, the penniless character had never left (341)
                self._unpaid = content.locations[key].name, rules.format_money(fare), rules.format_money(money)
                return None
            if minutes is not None and minutes <= WORD_REACH:
                return key
        return None

    def _travels(self, words: str, destination: str, by: str | None = None) -> str:
        """How they travel, from the change or the player's words (decision 378). Within the college everyone walks, and
        where no road leads for wheels they do too."""
        way, here = travel.by(by) or travel.said(SPEECH.sub(" ", words)), self._status().location_id
        if way != "broom" and not self.content.away(destination) and not self.content.away(here):
            return "foot"
        if way == "coach" and not self._roads(here, destination, way)[1]:  # no mail coach through a war or on closed roads (386)
            way = "cart"
        return way if travel.plan(self.content, here, destination, way) is not None else "foot"

    def _roads(self, here: str, goal: str, way: str = "foot") -> tuple[list[str], bool]:
        """What of the state of the realms lies on a way (386): what a traveller meets, and whether the mail coach runs."""
        earth = continent.of(self._content)
        found = travel.road(self.content, here, goal, way) or travel.road(self.content, here, goal)
        if earth is None or found is None or not self.content.away(goal) and not self.content.away(here):
            return [], True
        return drift.on_the_way(drift.load(self.conn, self.campaign_id), earth.crossed(self.content, here, found[1]))

    def _journey(self, text: str, asked: bool = False) -> str:
        """The player's words set out for a place too far for one turn's walk: distance, times and dangers for the
        storyteller, who never works them out (decision 376). `asked`: also when they only ask for a passage there (413)."""
        plain, here = SPEECH.sub(" ", text), self._status().location_id
        aims = self._aims(text)
        for key, place in sorted(self.content.locations.items(), key=lambda pair: pair[0] in aims):  # a town before the land it lies in
            if key == here or place.parent_id or place.grown or not (key in aims or
                    said_in.heads_for((place.name,), plain) or said_in.names_place((place.name,), plain) and (
                        travel.said(plain) != "foot" or TRAVELS.search(plain) or asked and PASSAGE.search(plain))):
                continue
            told = travel.compare(self.content, here, key)
            if not told:
                continue
            dangers = "; ".join(dict.fromkeys(r.danger for r in self.content.path(here, key) or () if r.danger))
            state, coach = self._roads(here, key, travel.said(plain))
            told += (f". {place.name} is {aims[key]}" if key in aims else "") + self._passes(here, key, travel.said(plain)) + (
                f". Dangers of the way: {dangers}" if dangers else "") + (
                f". How things stand there now: {' '.join(state)}" if state else "") + (
                " The mail coach does not go that way until it is over" if not coach else "")
            return JOURNEY.replace("{place}", place.name).replace("{told}", told)
        return ""

    def _with_arrival(self, story: str, steps: list) -> str:
        """Days on the road have passed and the character is elsewhere, but the story only set out: the player reads where
        they are (measured with a small model: the text ended at the inn's bar, the character stood in Velm, 382)."""
        plain = SPEECH.sub(" ", story)
        for _, result in steps:
            days = sum(effect.minutes for effect in result.effects if effect.type == "advance_time") / rules.MINUTES_PER_DAY
            place = next((effect.location_id for effect in result.effects if effect.type == "enter_location"), None)
            if result.status == "accepted" and place in self.content.locations and days > 0.9 and not _says(ARRIVED, plain):
                name = self.content.locations[place].name
                if _says(DAYS_TOLD, plain) and name in plain:
                    return story
                line = u("After {n} days you reach {place}.", n=round(days), place=name) if days > 1.5 else u("The next day you reach {place}.", place=name)
                return f"{story[:NARRATION_CHARS - len(line) - 2]}\n\n{line}"
        return story

    def _wake(self, request_id: str, letter: str, text: str, told: bool = False) -> None:
        """Towns of the continent that the player or the story names are known to the game from now on (decision 382)."""
        earth, known = continent.of(self._content), self.content.locations
        here = known.get(self._status().location_id)
        if earth is None or here is None:
            return
        keys = [*earth.named(text, exact=told, near=here.point), *(() if told else self._aims(text))]
        fresh = earth.asleep(keys, self.content)[:MAX_WOKEN]
        if fresh:
            self._soft(f"{request_id}/{letter}m", WakePlaces(places=tuple(fresh)))

    def _aims(self, text: str) -> dict[str, str]:
        """The player sets out for a land or a realm ("I travel to the Southlands"): the place that means, and what it is
        there (decision 382)."""
        earth, plain = continent.of(self._content), SPEECH.sub(" ", text)
        far = _says(TRAVELS, plain) or travel.said(plain) != "foot"
        if earth is None or not far and not _says(said_in.SETS_OUT, plain):
            return {}
        here, found = self.content.top(self._status().location_id), {}
        for page in (self.wiki or default_wiki()).pages.values():
            realm = page.game.realm
            if page.type != "Region" and realm is None or page.page_id == self.content.locations[here].region:
                continue
            if not said_in.names_place(proper_names(page), plain):
                continue
            if realm is not None and realm.seat in self.content.locations and not far:
                continue  # "I go to the League": its office in town, not its city five days away
            title = re.sub(r"^The ", "the ", page.title)
            if realm is not None:
                key, what = realm.seat if realm.seat in self.content.locations else earth.seat(page.page_id), f"the seat of {title}"
            else:
                key, what = earth.first_town(self.content, here, page.page_id), f"the first town in {title} on this way"
            if key is not None and key != here:
                found[key] = what
        return found

    def _passes(self, here: str, goal: str, way: str) -> str:
        """What lies along the way, for the storyteller (decision 382): towns with their distance, and the lands."""
        earth = continent.of(self._content)
        found = travel.road(self.content, here, goal, way) or travel.road(self.content, here, goal)
        if earth is None or found is None or sum(self.content.route_length(route) for route in found[1]) < PASSES_KM * 1000:
            return ""
        names, regions = earth.along(self.content, here, found[1])
        pages = (self.wiki or default_wiki()).pages
        lands = [re.sub(r"^The ", "the ", pages[key].title) for key in regions if key in pages]
        return ((". Along it, with the distance from here: " + ", ".join(f"{name} {travel.far(far)}" for name, far in names) if names else "")
                + (". It leads through " + ", ".join(lands[1:]) if len(lands) > 1 else ""))

    def _place_said(self, said: str) -> str | None:
        """The one known place the player's words name to go to, now or later: the lake in "ob sie mit zum See geht"."""
        common = words("places")
        named = {key for key, place in self.content.locations.items() if not place.grown
                 and said_in.names_place((place.name, *common.get(key, ())), said) and self._in_reach(key, said)}
        return named.pop() if len(named) == 1 else None

    def _full_name(self, key: str, said: str) -> bool:
        """The words have the place's own name, not a common word for it."""
        name = re.sub(r"^The ", "", self.content.locations[key].name)
        # "the tower" is the one near by, "the Tower" (as a tap on the map writes it) the one of that name
        return name in said or (name.casefold() not in FAR_WORDS and name.casefold() in said.casefold())

    def _in_reach(self, key: str, said: str) -> bool:
        minutes = self.content.path_minutes(self._status().location_id, key)
        return self._full_name(key, said) or (minutes is not None and minutes <= WORD_REACH)

    def _met_at(self, name: str, place: str) -> str:
        """Where the one looked for is when the character gets there."""
        row = self.conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ? AND name = ? AND gone IS NULL",
                                (self.campaign_id, name)).fetchone()
        minutes = self.content.path_minutes(self._status().location_id, place)
        if row is None or minutes is None:
            return place
        return resolve.places_after(self.conn, self.campaign_id, self.content, minutes).get(row["npc_id"], place)

    def _there(self, goal: str, wait: int = 0, first: str | None = None) -> str:
        """Who is met on arrival, so the story does not guess (measured: in 1 of 10 arrivals someone stood who was really
        there, with this in 9 of 10, decision 328)."""
        if not wait and self._patrolled(goal):
            return ""
        minutes = max(wait, self.content.path_minutes(self._status().location_id, goal) or 0)
        there = {key for key, place in resolve.places_after(self.conn, self.campaign_id, self.content, minutes).items()
                 if place == goal}
        pronouns = {member.npc_id: member.pronouns for member in self.content.cast if member.pronouns}
        along, met, more = [], [], []
        # in a full hall those the character knows come first, then their own Circle
        for row in self.conn.execute(
                "SELECT n.npc_id, n.name, n.description, n.follows FROM npc n JOIN player p ON p.campaign_id = n.campaign_id"
                " AND p.player_id = ? LEFT JOIN npc_bond b ON b.campaign_id = n.campaign_id AND b.npc_id = n.npc_id"
                " AND b.player_id = p.player_id WHERE n.campaign_id = ? AND n.gone IS NULL"
                " ORDER BY n.npc_id IS NOT ?, b.npc_id IS NULL, n.circle IS NOT p.circle, n.name",
                (self.player_id, self.campaign_id, first)):
            if row["follows"] == self.player_id:
                along.append(row["name"])
            elif row["npc_id"] in there:
                about = "; ".join(part for part in (pronouns.get(row["npc_id"]), _clean(row["description"] or "")[:160]) if part)
                if len(met) < MAX_THERE:
                    met.append(f"{row['name']} ({about})" if about else row["name"])
                else:
                    more.append(row["name"])
        if more:  # a full hall is no roll call (measured: thirteen names in one arrival)
            met.append(f"further off, to be named only if it matters: {', '.join(more)}")
        return ((f" With the character: {', '.join(along)}." if along else "")
                + (THERE.format(who="; ".join(met)) if met else NOBODY_THERE))

    def _speaks(self, said: str) -> bool:
        """The player's own words speak to someone who is here or whom they go to find (decision 324)."""
        return bool(_says(TALK_WORDS, said) and (self._here()[0] or self._heads_for(said)))

    def _answered(self, story: str, answer: Answer | None) -> str:
        """The story with the answer the model settled on, where the story stopped before it (decision 324)."""
        words = _clean(answer.words).strip(speech.QUOTE + " ") if answer is not None else ""
        words = speech.ANY_MARK.sub("", words).strip(speech.QUOTE + " ")
        if len(words) < 2 or words[:25].casefold() in story.casefold():
            return story
        everyone = {row["npc_id"]: row["name"] for row in self.conn.execute(
            "SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}
        known = match(answer.who, everyone)
        who = everyone[known] if known else _clean(answer.who).strip("[] ")
        said = {name.casefold() for name in speech.MARK.findall(story)}
        for found in re.finditer(r"(\[\[[^\[\]]*\]\]\s*)?[„“]([^“”]{12,})[“”](?!\s*,?\s*(?:you\b))", story):
            if not found[1] and found[2][:20].casefold() not in self._said_now.casefold():
                return story  # they speak already, without a mark (measured: two answers that did not fit, 325)
        parts = {part for part in who.casefold().split() if len(part) >= 3 and part not in NAME_FILLERS}
        if not who or placeholder(who) or any(parts & set(name.split()) for name in said) or _means_character(
                who, self._status().name):
            return story
        return f"{story} [[{who}]]{speech.OPENING}{words}{speech.CLOSING}"

    def _seeks(self, plain: str) -> tuple[str, str] | None:
        """Name and place of a person of the cast the player's own words go to find (decision 322)."""
        for row in self.conn.execute("SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL",
                                     (self.campaign_id,)):
            if row["location_id"] not in self.content.locations:
                continue
            for part in row["name"].split():
                if len(part) < 3 or part.casefold() in NAME_FILLERS:
                    continue
                if said_in.seeks(part, plain):
                    return row["name"], row["location_id"]
        return None

    def _addressed(self, plain: str) -> tuple[str, str] | None:
        """Name and place of someone the words speak to or touch who is not here (decision 336)."""
        here = self._here()[0]
        # a blow at someone who is elsewhere: both models fetched him and told the stab to its end (measured, 343)
        strikes = unwanted_act(plain) and not laid_hands(plain, here) and not said_in.not_now(plain)
        for row in self.conn.execute("SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL",
                                     (self.campaign_id,)):
            if row["npc_id"] in here or row["location_id"] not in self.content.locations:
                continue
            for part in row["name"].split():
                if len(part) >= 3 and part.casefold() not in NAME_FILLERS and (
                        (strikes and _names(part, plain)) or said_in.addresses(part, plain)):
                    return row["name"], row["location_id"]
        return None

    def _called(self, said: str) -> tuple[str, str] | None:
        """Someone who is not here called by name as the spoken words begin: "Magister Weil, was wisst Ihr …" (decision 348;
        measured: said in the locked archive, and Weil stood in its door while the game had him in the library)."""
        spoken = SPEECH.search(said)
        called = CALLED.match(spoken.group()) if spoken else None
        if called is None:
            return None
        here = self._here()[0]
        words = {word.casefold() for word in called.group(1).split()} - NAME_FILLERS
        for row in self.conn.execute("SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL",
                                     (self.campaign_id,)):
            parts = {part.casefold() for part in row["name"].split() if len(part) >= 3} - NAME_FILLERS
            if words and words <= parts:
                if row["npc_id"] in here:
                    return None
                if row["location_id"] in self.content.locations:
                    return row["name"], row["location_id"]
        return None

    def _weeks(self, request_id: str, text: str) -> GmResult | str:
        """The weeks the player's own words let pass (decision 393): the code reckons them, the storyteller sums them up. Else
        nothing: "", or why no day can pass now."""
        self._slept_first, self._weeks_worked = False, 0
        status, content, key = self._status(), self.content, (self.conn, self.campaign_id, self.player_id)
        act = stored_action(self.conn, self.campaign_id, f"{request_id}/lp")
        steps: list[tuple[Action, TurnResult]] = []
        if act is None:
            if status.open_roll is not None or status.duel is not None or (wish := weeks.meant(text, content, status.clock.day, self._dates())) is None:
                return ""
            act = LetPass(until_day=wish.until, effort=wish.effort, attends=wish.attends, skill=wish.skill, through=wish.through)
            tried = weeks.pass_by(*key, act, content)
            if isinstance(tried, resolve.Rejected):
                return tried.message.rstrip(".")
            goal = self._weeks_at(text)
            if goal == "far":  # a long way first, in a turn of its own (376)
                return ""
            if goal is not None:
                way = Move(destination_id=goal)
                result = self._submit_step(request_id, "lm", way, status.revision, None)
                if result.status != "accepted":
                    return self._why(result).rstrip(".")
                steps.append((way, result))
        result = self._submit_step(request_id, "lp", act, self._status().revision, None)
        if result.status != "accepted":
            return self._why(result).rstrip(".")
        steps.append((act, result))
        return self._weeks_told(request_id, text, steps, weeks.passed(result.effects))

    def _dates(self, since: int | None = None) -> dict[str, int]:
        """The days set for the character: the final examination and whatever is set next (394)."""
        day = self._status().clock.day if since is None else since
        found = {}
        for row in self.conn.execute("SELECT day, kind FROM appointment WHERE campaign_id = ? AND player_id = ? AND day > ? ORDER BY day DESC, start DESC",
                                     (self.campaign_id, self.player_id, day)):
            found["final" if row["kind"] == "final" else "set"] = row["day"]
        return found

    def _final_later(self, text: str) -> str:
        """The day of the final examination, for words that speak of it before it has come: a storyteller held it on the spot,
        nothing of it counted, and the character believed they had passed (measured, 394)."""
        if self.content.final is None or graduation.in_session(self.conn, self.campaign_id, self.player_id, self.content):
            return ""
        row = graduation.awaited(self.conn, self.campaign_id, self.player_id)
        clock = self._status().clock
        if row is not None and not re.search(r"\bexam", text, re.IGNORECASE) and (row["day"], row["location_id"]) != (clock.day, self._status().location_id):
            return ""
        if row is None or (row["day"], row["start"]) <= (clock.day, schedule.minute_of(clock.time)):
            return ""
        return FINAL_LATER.format(day=schedule.weekday_name(self.content, row["day"]), days=row["day"] - clock.day, start=f"{row['start'] // 60:02d}:{row['start'] % 60:02d}",
                                  place=self.content.locations[row["location_id"]].name) if row["day"] > clock.day else \
            FINAL_TODAY.format(start=f"{row['start'] // 60:02d}:{row['start'] % 60:02d}", place=self.content.locations[row["location_id"]].name)

    def _weeks_at(self, text: str) -> str | None:
        """Where the player's words spend this time, when it is elsewhere: a place away from the college, or the college itself for a
        student whose words speak of lessons. "far": more than one turn's walk away."""
        content, here = self.content, self._status().location_id
        goal = self._heads_for(text)
        if goal is not None and (content.away(goal) or content.away(here)) and not self._patrolled(goal):
            return goal
        if goal is None and self._journey(text):
            return "far"
        plain = SPEECH.sub(" ", text)
        circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                   (self.campaign_id, self.player_id)).fetchone()["circle"]
        if goal is None and content.away(here) and circle in content.circles and weeks.SCHOOL.search(plain) and not weeks.HERE.search(plain) \
                and hearing.enrolled(self.conn, self.campaign_id, self.player_id):
            room = content.circles[circle].common_room
            minutes = content.path_minutes(here, room)
            if minutes is not None and minutes <= WORD_REACH and content.fare(here, room) <= self._status().money_pennies:
                return room
        return None

    def _weeks_told(self, request_id: str, text: str, steps: list[tuple[Action, TurnResult]], time: WeeksPassed) -> GmResult:
        """The storyteller's few sentences on what the code has settled. Without a storyteller the code's own: the time has passed
        and must not pass again."""
        status, content, effects = self._status(), self.content, steps[-1][1].effects
        wish = weeks.meant(text, content, time.since, self._dates(time.since))
        tail = wish.tail if wish is not None and not time.why else ""
        head = text[:len(text) - len(tail)] if tail and text.endswith(tail) else text
        memory = self._memory()
        built = self._context(text, memory.last_narration)
        adapter, lines = self._reply_form(roll=False, kinds=WEEKS_KINDS + ((MoveTo,) if tail else ()), said=text)
        settled = [*weeks.report(effects, content, self.player_id)[1:], *weeks.meanwhile(effects, content)]
        settled += [f"Kept: {e.what}" if e.status == "kept" else f"Missed: {e.what}" for e in effects if e.type == "set_appointment"]
        settled += [line for e in effects if e.type == "day_change" for line in drift.word_to_the_ruler(
            self.conn, self.campaign_id, status.name, e.world)]
        away, plain = content.away(status.location_id), SPEECH.sub(" ", head)
        works = said_in.WORKS.search(plain if away else weeks.STUDIES.sub(" ", plain)) is not None  # "I work hard in the lessons" earns nothing
        days = time.day - time.since
        post = graduation.schooling(self.conn, self.campaign_id, self.player_id, content, time.day).service
        if post is not None and not (away and content.locations[content.top(status.location_id)].name in post.place):
            post = None  # a month at one's post is a month of work, whatever the words say; elsewhere the words decide (394)
        works = works or post is not None
        if works and days:  # beside the lessons there is an evening, else six days of the week
            self._weeks_worked = max(1, days * 6 // 7) * (120 if time.lessons else 480)
        company = self._kept_company(head) if days else {}
        if company:
            lines.append(WEEKS_WITH.format(people=", ".join(company.values())))
        if days:
            task = WEEKS_TASK  # the author may change it (301): replaced word by word, a stray brace breaks nothing
            for word, value in (("span", weeks.span(days)), ("weekday", schedule.weekday_name(content, time.day)),
                                ("season", climate.season_name(content, time.day)), ("place", status.location_name)):
                task = task.replace("{" + word + "}", str(value))
            lines += ["", "# The time that has passed", task, *([WEEKS_SETTLED, *(f"- {line}" for line in settled)] if settled else [])]
        lines += [WEEKS_WHY.format(why=time.why.rstrip(".")) + (WEEKS_ONLY.format(span=weeks.span(days)) if days else "")] if time.why else []
        home, fed = said_in.OWN_ROOF.search(f"{plain} {status.location_name}") is not None, said_in.OWN_FOOD.search(plain) is not None
        if away and home and post is None and said_in.FOR_HIRE.search(plain) is None:
            self._weeks_worked = 0  # to mend one's own roof is nobody's wages (413)
        if days and away and any(price.daily for price in content.prices):
            lines.append(self._living(days, home, fed))
        agreed = self._wage_agreed(memory.history) if self._weeks_worked and post is None and not time.lessons else 0
        if self._weeks_worked and content.wages:
            shifts = self._weeks_worked / 480
            lines.append(WEEKS_WORK.format(wages=self._over_days(content.wages, shifts), work=f"{round(shifts)} days" + (
                f" at their post in the service of {post.name}, which pays them: {post.post}" if post is not None else "") if not time.lessons else
                                           f"some evenings beside the lessons, as much as {max(1, round(shifts))} whole days")
                         + (WAGE_AGREED.format(wage=rules.format_money(agreed), sum=rules.format_money(agreed * round(shifts))) if agreed else ""))
        lines += [f"The character has {rules.format_money(status.money_pennies)}."] if days and (away or self._weeks_worked) else []
        lines += [WEEKS_TAIL.format(tail=tail)] if tail else []
        lines += ["", "# Now", f"It is {schedule.weekday_name(content, status.clock.day)}, {status.clock.time}; the character is here: {status.location_name}.", NOW, text]
        ideas, warning, changes, failed = (), False, (), None
        try:
            reply = self.client.request(self._messages(built, memory, text, ["# Task", *lines]), adapter, schema_name="zug")
            story = self._voiced(_unrepeated(_story(reply.value.text), "\n".join(memory.history)))
            self._wake(request_id, "s", story, told=True)
            changes = tuple(_as_said(change, text, reply.value.text, memory.last_narration) for change in reply.value.changes)
            ideas, warning = reply.value.ideas, reply.budget_warning
        except ModelError as error:
            failed = error
            story = " ".join([*weeks.report(effects, content, self.player_id)[:1], u("It is {day}, in the morning, and you are at {place}.",
                              day=schedule.weekday_name(content, status.clock.day), place=status.location_name)]
                             + ([u("Then this: {why}.", why=time.why.rstrip("."))] if time.why else [])) if days else u(
                "The hours go by. Then this: {why}.", why=time.why.rstrip("."))
        if self._weeks_worked and content.wages:  # "0" lets the code decide: what was agreed, else a hired hand's (413)
            due = round((agreed or content.wages[0].pennies) * self._weeks_worked / 480)
            changes = tuple(change.model_copy(update={"amount": due}) if isinstance(change, Receive) and change.what == "money" and not change.amount
                            else change for change in changes)
        present = self._here()[0]  # the landlady had her money over the weeks, wherever the last morning finds them ("is not here", measured, 413)
        changes = tuple(change.model_copy(update={"to": None}) if isinstance(change, Pay) and change.to and match(change.to, present) is None
                        else change for change in changes)
        # what was earned comes before what was paid out of it
        changes = tuple(sorted(changes, key=lambda change: isinstance(change, Pay)))
        manifest = built.manifest() | {"history": len(memory.history), "chronicle": len(memory.chronicle), "recalled": len(memory.recalled)}
        applied = self._apply(request_id, changes, check=None, manifest=manifest, said=text, timed=True, spent_with=company)
        self._weeks_worked = 0
        applied.steps[:0] = steps
        self._record_story(request_id, text, None, story[:NARRATION_CHARS], applied, [])
        return replace(self._result(request_id, story[:NARRATION_CHARS], None, applied, ideas, warning), error=failed)

    def _living(self, days: int, home: bool, fed: bool) -> str:
        """The line on what so many days away from the college cost: as working people live, dearer, or under a roof of their own (413)."""
        dear = drift.food_percent(drift.load(self.conn, self.campaign_id), drift.realm_at(self.content, self._status().location_id))
        daily = sorted((price for price in self.content.prices if price.daily), key=lambda price: price.pennies)
        meals, beds = [price for price in daily if price.food], [price for price in daily if not price.food]
        if home and fed:
            return WEEKS_OWN
        if not meals or not beds:
            return WEEKS_LIVING.format(days=days, costs=self._over_days(daily, days))
        food = 0 if fed else round(meals[0].pennies * days * dear / 100)
        money = rules.format_money
        costs = [LIVING_HOME.format(sum=money(max(1, food)), meal=meals[0].what)] if home else [
            LIVING_PLAIN.format(sum=money(food + beds[0].pennies * days), meal=meals[0].what if not fed else "their own catch", bed=beds[0].what),
            *(LIVING_DEAR.format(sum=money(bed.pennies * days), bed=bed.what) for bed in beds[1:])]
        return WEEKS_LIVING.format(days=days, costs="; ".join(costs))

    def _wage_agreed(self, history: Sequence[str]) -> int:
        """What somebody promised for a day's work in the last scenes ("six Pfennig a day plus your noon meal"), 0 when nobody has.
        What the player asks for is no promise."""
        counts = "|".join(sorted(NUMBERS, key=len, reverse=True))
        coins = "|".join(re.escape(coin) for coin, _ in rules.CURRENCY)
        for entry in reversed(history[-12:]):
            told = entry.partition("\nGame master: ")[2].partition("\nCorrections (did not happen)")[0]
            for sentence in reversed(re.split(r"(?<=[.!?;])\s", told)):
                found = re.search(rf"\b((?:\d{{1,4}}|{counts})\s+(?:{coins})\w*)\s+(?:a|per|each|every)\s+day\b", sentence, re.IGNORECASE)
                if found and said_in.A_CHARGE.search(sentence) is None:
                    return _money_said(found[1])
        return 0

    def _over_days(self, listed, days: float) -> str:
        """What the examples of the price list come to over so many days."""
        dear = drift.food_percent(drift.load(self.conn, self.campaign_id), drift.realm_at(self.content, self._status().location_id))
        return ", ".join(f"{one.what} {rules.format_money(max(1, round(one.pennies * days * (dear if getattr(one, 'food', False) else 100) / 100)))}"
                         for one in listed)

    def _kept_company(self, said: str) -> dict[str, str]:
        """Whom the player's words spend the weeks with: people they name who live where the character has been, two at most."""
        content, here = self.content, self._status().location_id
        near = lambda place: place in content.locations and (  # noqa: E731
            not content.away(place) if not content.away(here) else (content.path_minutes(here, place) or 0) <= WORD_REACH and content.away(place))
        found = {row["npc_id"]: row["name"] for row in self.conn.execute(
            "SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL ORDER BY npc_id", (self.campaign_id,))
            if near(row["location_id"]) and _named_in(row["name"], SPEECH.sub(" ", said))}
        return dict(list(found.items())[:MAX_BONDS])

    def _night_first(self, request_id: str, said: str) -> tuple[list, str] | None:
        """The night before what the player's words do "am Morgen", said in the evening or at night (355): in their bed at
        the college, else where they are, for the price just named if they have it. The steps, and what to tell."""
        self._slept_first = False
        status = self._status()
        plain = SPEECH.sub(" ", said)
        now = schedule.minute_of(status.clock.time)
        morning = said_in.by_morning(plain)
        if not (self.content.timetable and (morning or said_in.attends({"breakfast"}, plain))) or (
                rules.WAKE_MINUTE_OF_DAY <= now < (NOON if morning else EVENING)) or status.open_roll is not None or status.duel is not None or (
                self._appointment(said) is not None):
            return None
        price = _first_price(_offer(self._memory().last_narration)[1])[0] if self.content.away(status.location_id) else 0
        paid = 0 < price <= status.money_pennies
        bed = self._bed()
        actions = [("p", GiveMoney(pennies=price, reason=t("as_told")))] if paid else []
        actions += [("m", Move(destination_id=bed))] if bed is not None else []
        steps = []
        for letter, action in (*actions, ("s", Sleep())):
            result = self._submit_step(request_id, f"n{letter}", action, self._status().revision, None)
            if result.status != "accepted":
                return (steps, "") if steps else None
            steps.append((action, result))
        self._slept_first = True
        where = ("in their own bed" if bed is not None or not self.content.away(status.location_id) else
                 "in the bed they paid for" if paid else "badly, without a bed: a bench, a stable, a corner by the stove")
        return steps, (f"The night has passed before the player's words: the character slept {where}, and it is"
                       f" {self._status().clock.time} in the morning. Tell night and waking in a sentence, then play their words;"
                       " propose no sleep.")

    def _bed_waits(self, plain: str, now: int) -> bool:
        """They have just taken a bed for the night and lie down in it: that is the night, in the afternoon too (measured: up again at a
        quarter past six in the evening, "in the morning", 413)."""
        if now < BED_FROM or not self.content.away(self._status().location_id) or not _says(NAP_WORDS, plain) or _says(SHORT_SLEEP, plain):
            return False
        before = [row[0] for row in self.conn.execute(
            "SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 2", (self.campaign_id, self.player_id))]
        return _says(FOR_THE_NIGHT, "\n".join([plain, *(SPEECH.sub(" ", words) for words in before)]))

    def _wait_until(self, request_id: str, said: str):
        """The hours the player's own words wait ("Ich warte bis 22 Uhr und …") pass before the story is told: who is where,
        the lessons and the curfew are those of that hour (measured: the sneak was rolled at supper, decision 336)."""
        status = self._status()
        if not self.content.timetable or status.open_roll is not None or status.duel is not None:
            return None
        waited = stored_action(self.conn, self.campaign_id, f"{request_id}/w")
        self._fell = waited is not None and said_in.by_evening(SPEECH.sub(" ", said)) is not None
        if waited is not None:  # the story behind it failed, and the same input comes again: waited once is enough
            return waited, self._submit_step(request_id, "w", waited, status.revision, None)
        plain = SPEECH.sub(" ", said)
        found = WAIT_UNTIL.search(plain)
        late = None if found else MIDNIGHT.search(plain)
        now = schedule.minute_of(status.clock.time)
        hour = said_in.by_night(plain) if not (found or late) and self.content.curfew else None
        dusk = None if found or late or hour is not None else said_in.by_evening(plain) or (
            said_in.until_evening(plain) if WAITS_DARK.search(plain) and not _says(NOT_WAITING, plain) else None) or (
            "evening" if self._bed_waits(plain, now) else None)
        if dusk is not None and self._appointment(said) is None:
            # measured: "It gets dark. I stay out here tonight" at half past two, and the night under the boat was a nap (412)
            until = self._evening(dusk)
            if not rules.WAKE_MINUTE_OF_DAY <= now < until:
                return None
            told = self._memory().last_narration or ""  # who was with them stays: it is the same scene, a few hours on
            action = PassTime(minutes=until - now, talking=tuple(
                key for key, name in self._here()[0].items() if any(re.search(rf"\b{re.escape(part)}\b", told) for part in table.name_parts(name))))
            result = self._submit_step(request_id, "w", action, status.revision, None)
            self._fell = result.status == "accepted"
            return (action, result) if self._fell else None
        if hour is not None:  # "Ich schleiche nachts …" (measured: told at midnight, rolled at supper, 354)
            until = LAST_MINUTE if hour == "midnight" else schedule.minute_of(self.content.curfew[0]) + NIGHT_AFTER
            if not rules.WAKE_MINUTE_OF_DAY <= now < until <= LAST_MINUTE:
                return None
            action = PassTime(minutes=until - now)
            result = self._submit_step(request_id, "w", action, status.revision, None)
            return (action, result) if result.status == "accepted" else None
        if not (found or late) or _says(NOT_WAITING, plain):
            return None
        if late:  # past midnight already: there is nothing to wait for
            then = LAST_MINUTE if rules.WAKE_MINUTE_OF_DAY <= now < LAST_MINUTE else None
        else:
            hour = int(found[1]) if found[1].isdigit() else said_in.HOURS[found[1].casefold()]
            past = int(found[2] or 0)
            then = None if past > 59 else next(
                (m for m in (hour * 60 + past, (hour + 12) * 60 + past) if now < m < schedule.DAY_MINUTES), None)
        if then is None:
            if found and past <= 59 and hour < 24:
                self._past = f"{hour:02d}:{past:02d}"
            return None
        clause = re.split(r"[.!?;]|\s(?:and|then)\s", plain[(late or found).start():])[0]
        place = self._place_said(clause)
        if place not in (None, status.location_id):  # "I wait until midnight at the Shingle Shore": they go there first (341)
            self._waits_at = place, f"{then // 60:02d}:{then % 60:02d}"
            return None
        action = PassTime(minutes=then - now)
        result = self._submit_step(request_id, "w", action, status.revision, None)
        return (action, result) if result.status == "accepted" else None

    def _evening(self, how: str) -> int:
        """The minute of the day at which it is evening, or dark: when the sun is down in this season, never before a bedtime."""
        if how == "evening":
            return EVENING
        season = climate.season(self.content, self._status().clock.day)
        return max(EARLY_BED, 60 * sky.SUN.get(season, sky.SUN["autumn"])[1])

    def _till_evening(self, said: str) -> tuple[int, int] | None:
        """The day and the minute up to which the player's words go on ("I work until the evening", "all day"), when it is still ahead (412).
        Measured: with a roll in it the day's work ended after six hours, and the night after it was refused."""
        how = said_in.until_evening(SPEECH.sub(" ", said)) if self.content.timetable else None
        status = self._status()
        if how is None or status.duel is not None:
            return None
        until = self._evening(how)
        return (status.clock.day, until) if rules.WAKE_MINUTE_OF_DAY <= schedule.minute_of(status.clock.time) < until else None

    def _runs_on(self, request_id: str, letter: str, till: tuple[int, int]) -> list:
        """The rest of the hours up to there, after what the turn itself took; none when they slept or are on their way for longer."""
        clock = self._status().clock
        rest = till[1] - schedule.minute_of(clock.time)
        if clock.day != till[0] or rest <= 0:
            return []
        try:
            result = self._submit_step(request_id, letter, PassTime(minutes=rest), self._status().revision, None)
        except RequestIdConflict:
            return []
        return [(PassTime(minutes=rest), result)] if result.status == "accepted" else []

    def _paid_poorly(self, asked: str, words: str) -> tuple[int, int]:
        """What work that went badly may still bring, and the minutes it took: up to half of what was at stake, else of a hired
        hand's wage. What it is worth the storyteller judges (360); measured: "one Pfennig for the effort", and it was taken back (412)."""
        if self._stolen or said_in.WORKS.search(SPEECH.sub(" ", words)) is None or not self.content.wages:
            return 0, 0
        for (raw,) in self.conn.execute("SELECT action_json FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'awaiting_roll'"
                                        " AND substr(request_id, 1, length(?) + 1) = ? || '/' ORDER BY turn_id DESC LIMIT 1",
                                        (self.campaign_id, self.player_id, asked, asked)):
            action = json.loads(raw)
            minutes = rules.ATTEMPT_MINUTES.get(action.get("duration"), 0)
            gain = action.get("gain") or {}
            stake = gain.get("pennies", 0) if gain.get("kind") == "geld" else 0
            return max(1, (stake or self.content.wages[0].pennies * minutes // 480) // 2), max(1, minutes)
        return 0, 0

    def _waits_there(self, changes: tuple) -> tuple:
        """The way to where the player's words wait, and the wait, where the reply forgot one of them (341)."""
        if self._waits_at is None or any(isinstance(change, GoToSleep) for change in changes):
            return changes
        place, until = self._waits_at
        if not any(isinstance(change, MoveTo) for change in changes):
            changes = (MoveTo(to=self.content.locations[place].name), *changes)
        if not any(isinstance(change, TimePasses) and change.passes in ("until", "until_next") for change in changes):
            changes = (*(change for change in changes if not isinstance(change, TimePasses)), TimePasses(passes="until", at=until))
        return changes

    def _where_meant(self, changes: tuple, said: str, story: str) -> tuple:
        """Moves that describe a new place and name a known one that neither the player nor the story speaks of: a small
        model mixed up the fields (measured: the inn named under "near" and the watch house under "to"; a stab in the
        hall that moved to the court, away from everyone it concerned, decision 341). The place under "near" is meant
        when it is a new one; when that is where they are, nobody moved."""
        here = self._status().location_id
        told = f"{said}\n{story}".casefold()
        kept = []
        for change in changes:
            if isinstance(change, MoveTo) and change.new_place and change.near and not placeholder(change.near):
                key = self._place_named(change.to, change.near)
                near = self._place_named(change.near)
                if key not in (None, here) and near in (None, here):
                    names = (self.content.locations[key].name, *words("places").get(key, ()))
                    if not any(re.search(rf"\b{re.escape(PLACE_LEAD.sub('', name.casefold()))}", told) for name in names):
                        if near is None:
                            kept.append(MoveTo(to=change.near, new_place=change.new_place))
                        continue
            kept.append(change)
        return tuple(kept)

    def _set_out(self, changes: tuple, said: str) -> tuple:
        """The changes without a journey the player only asked about (measured: asked for a ship, won the skipper over with a fourteen, and
        stood in Kaldvik thirteen days later, 413)."""
        plain = SPEECH.sub(" ", said)
        kept = []
        for change in _told_and_entered(changes):
            if isinstance(change, MoveTo) and self._way_off(change) > WORD_REACH:
                key = self._place_named(change.to, change.near if change.new_place else None)
                if said_in.only_asks_the_way(plain, (change.to, *((self.content.locations[key].name,) if key in self.content.locations else ()))):
                    continue
            kept.append(change)
        return tuple(kept)

    def _way_off(self, move: MoveTo) -> int:
        """The minutes on foot to where a move goes, 0 when nobody knows."""
        key = self._place_named(move.to, move.near if move.new_place else None)
        if key is None:
            return move.away or 0 if move.new_place else 0
        here = self._status().location_id
        return 0 if key == here else self.content.path_minutes(here, key) or 0

    def _parts_ways(self, request_id: str, steps: list) -> list:
        """Whoever only took the character along goes their own way at the end of the ride (measured: the carter of the first day sat beside
        them in a cell, three hundred kilometres and two weeks on, 413)."""
        went = any(result.status == "accepted" and any(effect.type == "enter_location" for effect in result.effects)
                   and sum(effect.minutes for effect in result.effects if effect.type == "advance_time") > WORD_REACH // 2 for _, result in steps)
        parted = []
        for row in self.conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ? AND follows = ?", (self.campaign_id, self.player_id)).fetchall() if went else ():
            joined = self.conn.execute(
                "SELECT request_id FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted' AND json_extract(action_json, '$.type') = 'join_npc'"
                " AND json_extract(action_json, '$.npc_id') = ? ORDER BY turn_id DESC LIMIT 1", (self.campaign_id, self.player_id, row["npc_id"])).fetchone()
            asked = self.conn.execute(  # after a roll the words stand in the turn before it
                "SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ? AND exchange_id <="
                " (SELECT exchange_id FROM exchange WHERE campaign_id = ? AND request_id = ?) ORDER BY exchange_id DESC LIMIT 2",
                (self.campaign_id, self.player_id, self.campaign_id, joined[0].split("/")[0])).fetchall() if joined else ()
            now = joined is not None and joined[0].split("/")[0] == request_id.split("/")[0]  # not in the record yet
            if any(said_in.LIFT.search(words) for words in (*(row[0] for row in asked), *([self._said or ""] if now else []))):
                action = LeaveNpc(npc_id=row["npc_id"])
                parted += [(action, result) for result in self._soft(f"{request_id}/v{row['npc_id'][:20]}", action)]
        return parted

    def _untold(self, move: MoveTo, story: str) -> bool:
        """A move that neither the player's words nor the story speak of (measured: a joke to the fisherman at the landing, and they stood
        in the town half an hour away, decision 394)."""
        told = SPEECH.sub(" ", story)
        key = self._place_named(move.to, move.near if move.new_place else None)
        names = [move.to, *((self.content.locations[key].name, *words("places").get(key, ())) if key in self.content.locations else ())]
        parts = {word for name in names for word in re.findall(r"\w{4,}", name.casefold())}
        return not _says(YOU_GO, told) and not any(re.search(rf"\b{re.escape(part)}", told.casefold()) for part in parts)

    def _steps_out(self, changes: tuple, story: str) -> tuple:
        """The changes with the way out of a house in a town, when the story has them in the street and proposes no move (measured: out of
        the alehouse, over the square, and three turns later still in the alehouse, decision 394)."""
        here = self._status().location_id
        town = self.content.top(here)
        if town == here or not self.content.away(here) or any(isinstance(change, (MoveTo, GoToSleep)) for change in changes) \
                or here in self._locked() or not _says(INTO_THE_STREET, SPEECH.sub(" ", story)):
            return changes
        return (MoveTo(to=self.content.locations[town].name), *changes)

    def _out_of_door(self, move: MoveTo, story: str) -> bool:
        """The few steps on foot out of a house or shed before the start (measured: the broom rose over the court, and its rider was
        still in the shed, 396)."""
        here, to = self._status().location_id, self._place_named(move.to)
        return (move.by in (None, "foot") and to is not None and not self.content.locations[to].indoors
                and any({route.a, route.b} == {here, to} for route in self.content.routes) and _says(OUT_OF_DOOR, SPEECH.sub(" ", story)))

    def _arriving(self, changes: tuple, goal: str) -> tuple:
        """The changes with the move to where the player's words set out for. A move that ends on the way there is taken
        for the way (measured: a small model stopped in the court, 320); one to somewhere else is the story's."""
        if any(isinstance(change, GoToSleep) for change in changes):
            return changes
        move = next((change for change in changes if isinstance(change, MoveTo)), None)
        whole = MoveTo(to=self.content.locations[goal].name)
        if move is None:
            return (whole, *changes)
        if self._sought is not None:  # they are there and nowhere else (measured: a made-up chamber instead, 335)
            return tuple(whole if change is move else change for change in changes)
        if self._door is not None and self._place_named(move.to) in (self._door, None):
            return tuple(whole if change is move else change for change in changes)
        way = {end for route in self.content.path(self._status().location_id, goal) or () for end in (route.a, route.b)}
        named = self._place_named(move.to, move.near if move.new_place else None)
        crosses = named is not None and self.content.fare(here := self._status().location_id, goal) and not self.content.fare(here, named)
        if named in way or crosses:  # over the water, not to this shore (413)
            return tuple(whole if change is move else change for change in changes)
        return changes

    def _only_asks(self, place: str) -> bool:
        """The player's words ask or tell of the locked place and do not go there: no die for its lock (measured: "I ask
        about the Sealed Stacks" rolled for the padlock, decision 339)."""
        plain = SPEECH.sub(" ", getattr(self, "_said", "") or "")
        names = (self.content.locations[place].name, *words("places").get(place, ()))
        return (_says(ASKS, plain) and not _says(GET_IN, plain) and not _says(LOCK_SKILL, plain)
                and not said_in.heads_for(names, plain))

    def _names_lock(self, roll) -> bool:
        """A roll for getting past the door the character only listens at (decision 334)."""
        about = f"{roll.reason} {roll.skill}"
        return _says(GET_IN, about) or _says(LOCK_SKILL, about)

    def _from_the_table(self, plain: str, place: str, told: str) -> bool:
        """What they pocket is food that stands there to be eaten: where the college eats, or from their own plate (397)."""
        thing = next((found[0] for found in re.finditer(r"[^.!?;]+", plain) if _says(TAKE_WORDS, found[0])), "")
        return bool(table.FOOD.search(thing)) and (_says(EATS, told) or any(
            entry.kind == "meal" and entry.location_id == place for entry in self.content.timetable))

    def _seated(self, said: str, *, leaves: bool) -> str:
        """The task's line on who sits where, kept from turn to turn until the character walks away (397)."""
        row = self.conn.execute("SELECT data FROM table_seats WHERE campaign_id = ? AND player_id = ?", (self.campaign_id, self.player_id)).fetchone()
        old = table.read(json.loads(row["data"])) if row else None
        status = self._status()
        served = {entry.location_id for entry in self.content.timetable if entry.kind == "meal"}
        here, day = status.location_id, status.clock.day
        if leaves or here not in served:
            if old is not None:
                self._write(lambda: apply.set_seats(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, seats=None))
            return ""
        if not any(entry.location_id == here for entry in self._now_on()) and not _says(table.AT_TABLE, SPEECH.sub(" ", said)) \
                and (old is None or (old.where, old.day) != (here, day)):
            return ""
        mine = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?", (self.campaign_id, self.player_id)).fetchone()["circle"]
        cast = {member.npc_id: member for member in self.content.cast}
        circles = {key: circle.name for key, circle in self.content.circles.items()}
        people = []  # (row, role, the Circle at whose table they sit)
        for person in self.conn.execute("SELECT npc_id, name, role, circle, follows FROM npc WHERE campaign_id = ? AND location_id = ? AND gone IS NULL"
                                        " ORDER BY name", (self.campaign_id, here)):
            member = cast.get(person["npc_id"])
            role, circle = (member.role, member.circle) if member else (person["role"], person["circle"])
            people.append((person, role, circle if role in ("student", "staff") else None))
        same = old is not None and (old.where, old.day) == (here, day)
        host = table.host_of(old.host if same else "", said, [(person["name"], "" if mine is None and role == "student" else circle or table.ELSEWHERE)
                                                             for person, role, circle in people], circles, mine or "")
        if host == table.ELSEWHERE:  # beside a teacher at the high table: the story knows who else is there
            self._write(lambda: apply.set_seats(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, seats=table.Seats(here, day, host=host).stored()))
            return ""
        at_table, elsewhere, company, names, sits_at = {}, [], [], {}, host or mine
        for person, role, circle in people:
            names[person["npc_id"]] = person["name"]
            if person["follows"] == self.player_id:
                company.append(person["npc_id"])
            elif role not in ("student", "staff") or not circle:
                continue  # the high table, and those who serve
            elif circle != sits_at and (sits_at is not None or role != "student"):
                if role == "student" and circle in self.content.circles:
                    elsewhere.append(f"{person['name']} ({self.content.circles[circle].name})")
                continue
            at_table[person["npc_id"]] = person["name"]
        seats = table.seat(old, where=here, day=day, table=at_table, company=company, words=said, off=table.told_off(said, names, company), host=host)
        if seats != old:
            self._write(lambda: apply.set_seats(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, seats=seats.stored()))
        if not (places := table.told(seats, at_table)):
            return ""
        apart = [names[key] for key in seats.apart if key in names]
        # "is he in Wardstone?": nobody had told where the Trial had put the one beside them (the author's round, 397)
        fresh = [names[key] for key in at_table if key in cast and cast[key].role == "student" and cast[key].circle == mine] if same and not host and not old.host \
            and mine in self.content.circles and {old.left, old.right, old.across} - {"", *at_table} else []
        return SEATS.format(places=places) + (SAME_CIRCLE.format(who=" and ".join(fresh), circle=self.content.circles[mine].name) if fresh else "") + (MOVED_AWAY.format(who=" and ".join(apart)) if apart else "") + (
            FIRST_BENCH if sits_at is None else OTHER_TABLES.format(who=", ".join(elsewhere)) if elsewhere else "")

    def _spaced(self, changes: tuple, said: str) -> tuple:
        """Whoever the player's words ask to keep away comes along no longer, whatever the reply made of it (397). Somebody whose own day
        has them elsewhere is still here until the character walks on: nobody is gone from one sentence to the next."""
        company = {row["npc_id"]: row["name"] for row in self.conn.execute(
            "SELECT npc_id, name FROM npc WHERE campaign_id = ? AND follows = ?", (self.campaign_id, self.player_id))}
        if not company:
            return changes
        here, status = self._here()[0], self._status()
        off = {key for key in table.told_off(said, here, company) if key in company}
        if any(isinstance(change, MoveTo) for change in changes):
            before = [row["player_input"] for row in self.conn.execute(
                "SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 8", (self.campaign_id, self.player_id))]
            off |= {key for key, name in company.items() if table.still_off(key, name, [said, *before], here, company)}
        else:
            cast = {member.npc_id: member for member in self.content.cast}
            now = status.clock.day, schedule.minute_of(status.clock.time)
            off = {key for key in off if key not in cast or schedule.where(self.content, cast[key], *now) == status.location_id}
        off = {company[key] for key in off}
        if not off:
            return changes
        return (*(Leaves(who=name) for name in sorted(off)),
                *(change for change in changes if not (isinstance(change, (Joins, Leaves)) and any(_named_in(name, change.who) for name in off))))

    def _picked(self, changes: tuple, said: str, story: str) -> tuple:
        """The changes with the trifle the player's words pick up outdoors, where the reply forgot it (measured: one in
        three, decision 348)."""
        if not getattr(self, "_trifle", 0) or any(isinstance(c, Receive) for c in changes):
            return changes
        if self._served:  # "a heel of bread and a twist of honey drops", slipped into a bag that stayed empty (397)
            return (*changes, *(Receive(giver=FOUND, what="item", item=item[:60], reason="from the table") for item in table.pocketed(story)[:2]))
        if self._gathers:
            status = self._status()
            there = gathering.around(self._plants_of(), self.content, status.location_id, status.clock.day)
            got = [page for page in gathering.found(SPEECH.sub(" ", story), self._plants_of())
                   if page.page_id in there and there[page.page_id].frequency in gathering.COMMON]
            wanted = {page.page_id for page in gathering.named(SPEECH.sub(" ", said), self._plants_of())}
            return (*changes, *(Receive(giver=FOUND, what="item", item=page.title, reason="gathered")
                                for page in got if not wanted or page.page_id in wanted))[:len(changes) + gathering.KINDS]
        thing = said_in.picked(SPEECH.sub(" ", said))
        if thing is None or thing.split()[-1].casefold() not in story.casefold():
            return changes
        return (*changes, Receive(giver=FOUND, what="item", item=thing, reason="picked up"))

    def _dared(self, changes: tuple, said: str, story: str) -> tuple:
        """The changes with the duel the player's own words asked for and the story has the other take up, where the reply forgot
        it (measured in two of two plays: he drew his wand, and four rounds were rolled that counted for nothing, 396)."""
        if (not self.content.timetable or not rules.FORMULAS or self._status().duel or not said_in.challenges(said)
                or any(isinstance(change, DuelChange) for change in changes) or not said_in.takes_duel(story)):
            return changes
        here = self._here()[0]
        for text in (said, " ".join(re.findall(r"\[\[([^\]\n]+)\]\]", story)), story):  # who is dared; else who answers; else who is told of
            meant = [name for name in here.values() if _named_in(name, text)]
            if len(meant) == 1:
                return (*changes, DuelChange.model_validate({"type": "duel", "with": meant[0]}))
            if meant:
                break
        return changes

    def _given(self, changes: tuple, said: str, story: str) -> tuple:
        """The changes with the thing of the pack the player's own words give to someone, where the reply forgot it
        (measured: a honey sweet lay on Ida's table and in the pack, in three of three plays, decision 338)."""
        if any(isinstance(change, HandOver) for change in changes):
            return changes
        plain = SPEECH.sub(" ", said)
        gift = said_in.gives(plain, self._pack())
        if gift is None or said_in.DECLINES.search(story):
            return changes
        people = [row["name"] for row in self.conn.execute(
            "SELECT name FROM npc WHERE campaign_id = ? AND gone IS NULL", (self.campaign_id,)) if _named_in(row["name"], plain)]
        if len(people) != 1:
            return changes
        return (*changes, HandOver(item=gift[0], quantity=gift[1], to=people[0]))

    def _pack(self) -> dict[str, tuple[str, int]]:
        title, status = self._title_of(), self._status()
        return {key: (title(key), have) for key, have in status.inventory.items() if have} | (
            {resolve.KEEPSAKE: (status.keepsake, 1)} if status.keepsake else {})

    def _agrees(self, said: str, before: str) -> bool:
        """The player's words take what was offered at a price a moment ago: "Ja, nehme ich", after an order (342)."""
        if not _says(AGREES, said) or _says(REFUSES, said) or not _offer(before)[1]:
            return False
        asked = self._said_before()
        return _says(BUY_WORDS, asked) or _says(SPENDS, asked)

    def _in_town(self, name: str) -> bool:
        """An everyday place every town has, of which the words or the story speak."""
        told = f"{getattr(self, '_said', '') or ''}\n{getattr(self, '_tells', '') or ''}".casefold()
        return _says(TOWN_PLACES, name) and any(word in told for word in re.findall(r"\w{4,}", name.casefold()))

    def _round_town(self, name: str) -> bool:
        """The land that lies round every town, of which the words or the story speak."""
        told = f"{getattr(self, '_said', '') or ''}\n{getattr(self, '_tells', '') or ''}".casefold()
        return any(re.search(rf"\b{re.escape(found.casefold().rstrip('s'))}", told) for found in COUNTRY.findall(name))

    def _known(self, who: str) -> bool:
        return match(who, {row[0]: row[1] for row in self.conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (self.campaign_id,))}) is not None

    def _nameless(self, who: str | None) -> bool:
        """Somebody the story has without the game knowing them ("the man", "the drover")."""
        return bool(who and who.strip()) and not self._known(who) and match(who, {key: place.name for key, place in self.content.locations.items()}) is None

    def _said_before(self) -> str:
        row = self.conn.execute("SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ?"
                                " ORDER BY exchange_id DESC LIMIT 1", (self.campaign_id, self.player_id)).fetchone()
        return SPEECH.sub(" ", row[0]) if row else ""

    def _walks_with(self, said: str, goal: str) -> str:
        """Whom the words take along ("with Fenna", "with her"), and how they feel about it (354)."""
        found = said_in.with_whom(SPEECH.sub(" ", said))
        self._fetch = None
        if found is None:
            return ""
        here = self._here()[0]
        word = found.casefold()
        if word in ("her", "him"):  # the last of them the character had to do with
            wanted = "she" if word == "her" else "he"
            pronouns = {member.npc_id: member.pronouns for member in self.content.cast}
            last = [row[0] for row in self.conn.execute(
                "SELECT npc_id FROM npc_memory WHERE campaign_id = ? AND player_id = ? ORDER BY memory_id DESC LIMIT 5",
                (self.campaign_id, self.player_id)) if row[0] in here and pronouns.get(row[0]) in (wanted, None)]
            npc_id = last[0] if last else None
        else:
            npc_id = next((key for key, name in here.items() if _named_in(name, found)), None)
        if npc_id is None and word not in ("her", "him"):
            return self._fetched(found, goal)
        if npc_id is None:
            return ""
        row = self.conn.execute("SELECT follows FROM npc WHERE campaign_id = ? AND npc_id = ?", (self.campaign_id, npc_id)).fetchone()
        if row["follows"] == self.player_id:
            return ""
        return WALKS_WITH.format(who=here[npc_id], attitude=rules.ATTITUDE_NAMES[self._here()[1].get(npc_id, 0)],
                                 place=self.content.locations[goal].name)

    def _fetched(self, name: str, goal: str) -> str:
        """Someone asked along who is close by: the character passes there first (measured: "mit Wendel in die Übungshalle"
        from the landing; he came along in the story and sat in the hall in the game, 355)."""
        locked = self._locked()
        for row in self.conn.execute("SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL",
                                     (self.campaign_id,)).fetchall():
            if not _named_in(row["name"], name) or row["location_id"] not in self.content.locations:
                continue
            place = self._met_at(row["name"], row["location_id"])
            way = self.content.path_minutes(self._status().location_id, place)
            if way is None or way > CLOSE_BY or place in locked or self._patrolled(place) or place == goal:
                return ""
            self._fetch = row["npc_id"], place
            return (f" {row['name']} is at {self.content.locations[place].name}, close by: the character passes there first and asks"
                    " them along." + WALKS_WITH.format(
                        who=row["name"], place=self.content.locations[goal].name, attitude=rules.ATTITUDE_NAMES[
                            next((r[0] for r in self.conn.execute("SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ?"
                             " AND player_id = ?", (self.campaign_id, row["npc_id"], self.player_id))), 0)]))
        return ""

    def _name_of(self, npc_id: str) -> str:
        return self.conn.execute("SELECT name FROM npc WHERE campaign_id = ? AND npc_id = ?", (self.campaign_id, npc_id)).fetchone()[0]

    def _inn_meant(self, said: str) -> str | None:
        """The inn elsewhere that the player's words want to sleep at (measured: a room rented from the street, the
        innkeeper "not here" and nothing paid, decision 353); or the one down the street that the story has just named, when they
        only say that they sleep (measured: "I sleep", paid and slept in it, and lay in the lane, 412)."""
        inns = {key for price in self.content.prices for key in price.bed_at if key in self.content.locations}
        goal, here = self._heads_for(said), self._status().location_id
        if goal is not None or not self.content.away(here) or _sleeps_out(SPEECH.sub(" ", said)) or OUTSIDE.search(said):
            return goal if goal in inns else None
        rented = self._lodging()
        if rented is not None and rented != here and (way := self.content.path_minutes(here, rented)) is not None and way <= WORD_REACH:
            return rented  # "I sleep in my room", told in it, and they lay at the baker's stall (measured, 413)
        if self.content.anchor(here) in inns:
            return None
        told = (self._memory().last_narration or "").casefold()
        near = [key for key in sorted(inns) if self.content.locations[key].name.casefold().removeprefix("the ") in told
                and (way := self.content.path_minutes(here, key)) is not None and way <= CLOSE_BY]
        return near[0] if len(near) == 1 and _offer(self._memory().last_narration or "")[1] else None

    def _lodging(self) -> str | None:
        """The place where a room is rented and still paid for: a week's rent is asked for once and not again every evening (413)."""
        gone, nights = 0, 0
        for asked, action, effects in self.conn.execute(
                "SELECT request_id, action_json, effects_json FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted'"
                " ORDER BY turn_id DESC", (self.campaign_id, self.player_id)):
            done, effects = json.loads(action), json.loads(effects)
            if nights:  # paid for: where they stood then
                entered = [effect["location_id"] for effect in effects if effect["type"] == "enter_location"]
                if entered:
                    return entered[-1] if entered[-1] in self.content.locations else None
                continue
            paid = sum(effect["pennies"] for effect in effects if effect["type"] == "pay_money")
            if done["type"] == "give_money" and paid:
                words = self.conn.execute("SELECT player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                                          (self.campaign_id, self.player_id, asked.split("/")[0])).fetchone()
                for told in (done.get("reason") or "", *(words or ())):
                    if told and LODGES.search(told) and (found := [
                            NIGHTS[unit.casefold()] * (int(count) if count.isdigit() else NUMBERS.get(count.casefold(), 1)) for count, unit in RENTED_FOR.findall(told)]):
                        nights = max(found)
                        break
                if nights * STRAW > paid or gone >= nights * rules.MINUTES_PER_DAY - 6 * 60:  # rented at eight, the evening after the last night begins before that
                    nights = 0
                if nights and done.get("npc_id"):  # the host's own house
                    row = self.conn.execute("SELECT location_id, home FROM npc WHERE campaign_id = ? AND npc_id = ?", (self.campaign_id, done["npc_id"])).fetchone()
                    house = row and next((key for key in (row["home"], row["location_id"]) if key in self.content.locations and self.content.locations[key].indoors), None)
                    if house:
                        return house
            gone += sum(effect["minutes"] for effect in effects if effect["type"] == "advance_time")
            if gone >= MOST_RENT:
                return None
        return None

    def _room(self, said: str, before: str, inn: str | None = None) -> tuple[str, str] | None:
        """A bed for the night at an inn (measured: slept there for nothing, decision 344): ("ask", hint) when nobody has
        named the price yet, ("take", "") when they lie down after hearing it; None when it is paid or they sleep elsewhere."""
        status = self._status()
        place = inn or self.content.anchor(status.location_id)
        room = next((p for p in self.content.prices if place in p.bed_at), None)
        if room is None or OUTSIDE.search(said) or self._lodging() == place:
            return None
        house = {row[0] for row in self.conn.execute("SELECT npc_id, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL",
                                                     (self.campaign_id,)) if self.content.anchor(row[1]) == place}
        if not house:
            return None
        for action, effects in self.conn.execute(
                "SELECT action_json, effects_json FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted'"
                " AND turn_id > COALESCE((SELECT MAX(turn_id) FROM turn WHERE campaign_id = ? AND player_id = ?"
                " AND effects_json LIKE '%\"type\":\"rest\"%'), 0)",
                (self.campaign_id, self.player_id, self.campaign_id, self.player_id)):
            done = json.loads(action)
            if done["type"] in ("give_money", "buy_item") and (done.get("npc_id") or "") in house | {""} and any(
                    e["type"] == "pay_money" and e["pennies"] * 2 >= room.pennies for e in json.loads(effects)):
                return None  # paid since they last slept
        if _offer(before)[1]:
            return None if _says(REFUSES, said) else ("take", "")
        if self._bedtime(self._said_before()):  # they were told, and lie down all the same
            return None
        return "ask", ROOM.format(price=rules.format_money(room.pennies), what=room.what,
                                  money=rules.format_money(status.money_pennies))

    def _unagreed(self, changes: tuple, said: str, story: str) -> tuple:
        """Without the money for a price somebody names in this very story and the player has not agreed to (measured: two
        Groschen for the post, gone before a word was said, decision 344; "ask first", 342)."""
        plain, (_, words) = SPEECH.sub(" ", said), _offer(story)
        asks = _says(ONLY_ASKS, plain)
        if not words or _says(SPENDS, plain) and not asks or _says(AGREES, said) or _money_said(said) \
                or _says(PAYS_NOW, SPEECH.sub(" ", story)):
            return changes
        price = _first_price(words)[0]
        if asks and not _says(NAP_WORDS, plain):
            changes = tuple(c for c in changes if not isinstance(c, GoToSleep))
        return tuple(c for c in changes if not (isinstance(c, Pay) and c.amount == price))

    def _paid(self, changes: tuple, said: str, story: str, before: str, takes: bool = False) -> tuple:
        """The changes with the price the player's own words pay ("Ich bezahle das Zimmer", "Ja, nehme ich"), named in
        this story or the one before, where the reply forgot it (measured: a room for two Groschen, rented, paid in words
        and never charged, decision 341). What was to be bought is in the pack then (342). Nothing is paid twice, and
        nothing beyond the purse."""
        plain = SPEECH.sub(" ", said)
        pays = said_in.SETTLES.search(plain) and not _says(NOT_NOW, plain)
        agrees = takes or self._agrees(said, before)
        if not (pays or agrees) or any(isinstance(change, (Pay, Buy, HandOver, Receive)) for change in changes):
            return changes
        last = self.conn.execute("SELECT request_id FROM exchange WHERE campaign_id = ? AND player_id = ?"
                                 " ORDER BY exchange_id DESC LIMIT 1", (self.campaign_id, self.player_id)).fetchone()
        settled = last is not None and any(
            effect.get("type") == "pay_money" for (effects,) in self.conn.execute(
                "SELECT effects_json FROM turn WHERE campaign_id = ? AND request_id LIKE ?"
                " AND (action_json LIKE '%\"give_money\"%' OR action_json LIKE '%\"buy_item\"%')",
                (self.campaign_id, f"{last[0]}/%")) for effect in json.loads(effects))
        for told in (story if pays else "", "" if settled else before):
            who, words = _offer(told)
            if not words:
                continue
            price, each = _first_price(words)
            price = _money_said(said) or price
            ware = said_in.ware(self._said_before()) if told is before else None
            if ware is not None:
                count, item = ware
                price = price * count if each and not _money_said(said) else price
            if not 0 < price <= self._status().money_pennies:
                return changes
            if ware is not None:
                return (*changes, Buy(item=item, quantity=count, amount=f"{price} {rules.CURRENCY[-1][0]}", seller=who or None))
            return (*changes, Pay(amount=price, to=who or None, reason=t("as_told")))
        return changes

    def _paid_back(self, changes: tuple, said: str) -> tuple:
        """The changes with the money the player's own words pay back to a lender, where the reply forgot it: the debt
        stood on although the story took the coins (measured, decision 334)."""
        plain = SPEECH.sub(" ", said)
        if any(isinstance(change, (Pay, HandOver)) for change in changes):
            return changes
        clause = next((part for part in re.split(r"[.!?;]", plain) if _says(PAYS_BACK, part)
                       and not _says(NOT_NOW, part)), None)
        if clause is None:
            return changes
        debts = self._status().debts
        named = {debt.npc_id for debt in debts if _named_in(debt.name, plain)}
        here = self._here()[0]
        lenders = named or {debt.npc_id for debt in debts if debt.npc_id in here}
        if len(lenders) != 1:
            return changes
        lender = lenders.pop()
        mine = [debt for debt in debts if debt.npc_id == lender]
        amount = _money_said(clause) or (sum(debt.owed for debt in mine) if _says(OWED_WORDS, clause) else 0)
        if not amount:
            return changes
        return (*changes, Pay(amount=amount, to=mine[0].name, reason=t("as_told")))

    def _bedtime(self, said: str) -> bool:
        """The player's own words end the day: sleep in the evening or at night (decision 320)."""
        plain = SPEECH.sub(" ", said or "")
        if not self.content.timetable or not (_says(NAP_WORDS, plain) or _sleeps_out(plain)):
            return False
        minute = schedule.minute_of(self._status().clock.time)
        return minute >= EARLY_BED or minute < rules.WAKE_MINUTE_OF_DAY

    def _to_bed(self, changes: tuple, walk: bool = True) -> tuple:
        """The changes with the walk to bed and the sleep, where the reply forgot them. Away from the college they sleep
        where they are."""
        kept = tuple(change for change in changes if not isinstance(change, (TimePasses, GoToSleep)))
        bed = self._bed() if walk else None
        if bed is not None and not any(isinstance(change, MoveTo) for change in kept):
            kept = (MoveTo(to=self.content.locations[bed].name), *kept)
        return (*kept, GoToSleep())

    def _purses(self, said: str) -> str:
        """What the people here can give when the player's words are about money, so the story lends no more than there
        is (measured: five Groschen from a boy with twenty Pfennig, decision 320)."""
        spends = _says(SPENDS, SPEECH.sub(" ", said)) or (  # "Ja, das nehme ich": the order was the turn before
            _says(AGREES, said) and _says(SPENDS, self._said_before()))
        plain = SPEECH.sub(" ", said)
        works, sells = said_in.WORKS.search(plain) is not None, said_in.SELLS.search(plain) is not None
        if not (spends or works or sells or _says(MONEY_WORDS, said)):
            return ""
        status = self._status()
        realms = drift.load(self.conn, self.campaign_id)
        dear = drift.food_percent(realms, drift.realm_at(self.content, status.location_id))  # decision 386
        prices, wages = (", ".join(f"{p.what} {rules.format_money(p.pennies * dear // 100 if getattr(p, 'food', False) else p.pennies)}"
                                   for p in listed) for listed in (self.content.prices, self.content.wages))
        if dear > 100:
            prices += DEAR
        here, _ = self._here()
        purses = [f"{here[row['npc_id']]} {rules.format_money(row['money_pennies'])}" for row in self.conn.execute(
            "SELECT npc_id, money_pennies FROM npc WHERE campaign_id = ?", (self.campaign_id,)) if row["npc_id"] in here]
        mine = rules.format_money(self.conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
                                                    (self.campaign_id, self.player_id)).fetchone()[0])
        return (f"Money: the character has {mine}" + (f"; people here have {', '.join(purses)}" if purses else "")
                + ". Nobody pays, gives or lends more than they have; what others have the character does not know."
                + (" " + WAGES.format(wages=wages, prices=prices) if works and wages else
                   " " + PRICES.format(prices=prices) if prices and (spends or sells) else "")
                + (" " + SALE if sells else ""))

    def _handed_over(self, changes: tuple) -> tuple[str, int] | None:
        """The thing out of the pack the turn hands over, and how many."""
        pack = {item_id: title for item_id, (title, _) in self._pack().items()}
        for change in changes:
            if isinstance(change, HandOver) and (item_id := match(change.item, pack)) is not None:
                return item_id, change.quantity
        return None

    def _patrolled(self, goal: str) -> bool:
        """The way there is the patrol's: after curfew, inside the college, not to their own common room (decision 256)."""
        content, status = self.content, self._status()
        circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                   (self.campaign_id, self.player_id)).fetchone()["circle"]
        here = status.location_id
        return (schedule.BINDS and content.patrol is not None and circle in content.circles
                and schedule.curfew(content, schedule.minute_of(status.clock.time))
                and content.anchor(goal) not in (content.circles[circle].common_room, content.anchor(here))
                and not (content.away(here) and content.away(goal)))

    def _nap(self, said: str) -> int | None:
        """The minutes a nap takes when the player's own words mean to sleep by day (up to the next thing on the timetable
        where it binds, 404); None at night, in the evening, or when they mean no sleep (decision 317)."""
        if not said or not self.content.timetable or not _says(NAP_WORDS, SPEECH.sub(" ", said)):
            return None
        clock = self._status().clock
        minute = schedule.minute_of(clock.time)
        if minute >= EARLY_BED or minute < rules.WAKE_MINUTE_OF_DAY:
            return None
        found = schedule.agenda(self.content, clock.day, minute)
        ahead = (schedule.minute_of(found.next.start) - minute
                 if schedule.BINDS and found is not None and found.next is not None and found.next_day is None else MAX_NAP)
        return min(MAX_NAP, ahead) if ahead >= 10 else 10

    def _next_door(self, npc_id: str) -> bool:
        """They are in the same house: the character pays the innkeeper from the room upstairs (measured, 342)."""
        row = self.conn.execute("SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ? AND gone IS NULL",
                                (self.campaign_id, npc_id)).fetchone()
        here = self._status().location_id
        return row is not None and here in self.content.locations and self.content.locations[here].grown \
            and self.content.anchor(here) == self.content.anchor(row[0])

    def _place_named(self, said: str, near: str | None = None) -> str | None:
        """The place a name means: a place's own name, or a common word for it ("the jetty", "the inn";
        decision 316). Common words hold only for places within WORD_REACH of the character: "the hall" said in a
        far town is not the Storm Hall. `near`: where a place the story wants to add lies; elsewhere it is a new one."""
        content = self.content
        places = {key: location.name for key, location in content.locations.items()}
        said = current_names(said)
        found = match(said, places)
        common = words("places")
        here = content.anchor(self._status().location_id)
        plain = PLACE_LEAD.sub("", " ".join(said.casefold().split()))
        if common and found is not None and plain in FAR_WORDS and not self._full_name(found, said):
            minutes = content.path_minutes(here, found)  # "the dungeon" alone is not the one in a far town (339)
            found = found if minutes is not None and minutes <= WORD_REACH else None
        if found is not None and near and _says(ROADS, said) and not _says(ROADS, places[found]):
            found = None  # "Kesselhaven road", new, near Sturmhagen: three hours' walk, and they stood in Kesselhaven (measured, 394)
        if found is not None or not common or placeholder(said):
            return found
        bare = re.sub(r"\s*\([^()]*\)", "", said).strip()
        if bare and bare != said.strip():  # "Old Wing (bricked up)" grew a second Old Wing without a lock (334)
            return self._place_named(bare, near)
        if (exact := next((key for key, name in places.items()
                                                      if PLACE_LEAD.sub("", name.casefold()) == plain), None)) is not None and (
                plain not in FAR_WORDS or self._full_name(exact, said)):
            return exact  # "to Wolfsrode", "into the Rabenforst" were no place at all (345)
        meant = [key for key, names in common.items() if key in places and any(name.casefold() == plain for name in names)]
        beside = match(current_names(near), places) if near else None
        for key in meant:
            if beside is not None and content.anchor(beside) not in (key, here) and key not in self._locked():
                continue
            minutes = 0 if key == here else content.path_minutes(here, key)
            if minutes is not None and minutes <= WORD_REACH:
                return key
        return None

    def _day_named(self, said: str, start: int) -> int | None:
        """The game day a word names (decision 265): today, tomorrow, a weekday (the next one; today if still ahead),
        or "day 12"."""
        clock = self._status().clock
        today, minute = clock.day, schedule.minute_of(clock.time)
        word = said.strip().casefold()
        small = start < rules.WAKE_MINUTE_OF_DAY and start <= minute and minute >= 12 * 60  # "tonight at half past twelve" (394)
        if word in ("today", "tonight", "this evening", "at midnight", "midnight"):
            return today + small
        if word == "tomorrow":
            return today + 1
        ahead = said_in.day_ahead(word)
        if ahead is not None:
            return today + ahead
        found = re.fullmatch(r"day\s+(\d{1,3})", word)
        if found:
            return int(found.group(1))
        names = [name.casefold() for name in self.content.weekdays]
        if word in names:
            for ahead in range(8):
                if schedule.weekday_name(self.content, today + ahead).casefold() == word and (ahead or start > minute):
                    return today + ahead
        return None

    def _appointment(self, said: str) -> tuple[ScheduleEntry, int] | None:
        """A lesson or meal of today that the player's words name ("At lunch I sit with Jorin", "I go to Crystal Lore"),
        with the minutes until it begins (0: it is on now). Not one they mean to miss ("I skip Lifeflow", "back before
        supper"), not one only spoken of in quotes, and at most twelve hours ahead (decision 258)."""
        if not said or not self.content.timetable:
            return None
        plain = SPEECH.sub(" ", said)
        status = self._status()
        if status.standing in hearing.OUT:  # no lesson and no table is laid for them (343); a guest at table is no duty (392)
            return None
        minute = schedule.minute_of(status.clock.time)
        if (called := self._called_to(plain, status.clock.day, minute)) is not None:
            return called
        for entry in schedule.on_day(self.content, status.clock.day):
            start, end = schedule.minute_of(entry.start), schedule.minute_of(entry.end)
            if end <= minute or start - minute > APPOINTMENT_MINUTES or entry.location_id not in self.content.locations:
                continue
            name = entry.what.split(":")[0].strip().lower()
            first = name.split()[0]
            names = {name, *APPOINTMENT_ALIASES.get(name, ())}
            if len(first) > 3 and first not in APPOINTMENT_COMMON:
                names.add(first)
            if said_in.attends(names, plain) and not _says(MORNING_WORDS if minute >= 12 * 60 else NEXT_DAY, plain):
                return entry, max(0, start - minute)
        if said_in.to_class(plain):
            # "I go to class": the next one (measured: it began at 07:10 in an empty room, 335)
            for entry in schedule.on_day(self.content, status.clock.day):
                if entry.kind == "class" and schedule.minute_of(entry.end) > minute and entry.location_id in self.content.locations:
                    if entry.location_id == status.location_id and schedule.minute_of(entry.start) <= minute:
                        return None  # they sit in it: "I sit through the lesson"
                    return entry, max(0, schedule.minute_of(entry.start) - minute)
        if said_in.AFTER_CLASS.search(plain) and said_in.ends(set(), plain) and any(
                e.kind == "meal" and e.location_id == status.location_id
                for e in schedule.active(self.content, status.clock.day, minute)):
            for entry in schedule.on_day(self.content, status.clock.day):  # they sit through the next one first (354)
                start = schedule.minute_of(entry.start)
                if entry.kind == "class" and 0 <= start - minute <= NEXT_CLASS and entry.location_id in self.content.locations:
                    self._sits_through = entry
                    return entry, start - minute
        if _says(MORNING_WORDS, plain):  # "In the morning I go to Formulae", said the evening before (measured, 258)
            for entry in schedule.on_day(self.content, status.clock.day + 1):
                start = schedule.minute_of(entry.start)
                if start >= 12 * 60 or entry.location_id not in self.content.locations:
                    continue
                name = entry.what.split(":")[0].strip().lower()
                first = name.split()[0]
                names = {name, *APPOINTMENT_ALIASES.get(name, ())} | (
                    {first} if len(first) > 3 and first not in APPOINTMENT_COMMON else set())
                if said_in.attends(names, plain):
                    return entry, schedule.DAY_MINUTES - minute + start
        return None

    def _not_now(self, said: str) -> str | None:
        """A lesson the player's words name that is not on today any more: when it comes next, so the story does not
        make one up (decision 258)."""
        if not said or not self.content.timetable:
            return None
        plain = SPEECH.sub(" ", said)
        status = self._status()
        names = {e.what for e in self.content.timetable if e.kind == "class"}
        named = next((name for name in sorted(names, key=len, reverse=True)
                      if said_in.attends({name.lower()}, plain)), None)
        if named is None:
            idle = not any(e.kind == "class" for e in schedule.on_day(self.content, status.clock.day))
            if not (said_in.to_class(plain)
                    or idle and said_in.AFTER_CLASS.search(plain) and said_in.ends(set(), plain)):
                return None
            # "I go to class" after the last one (measured: a full lecture hall at supper time, 353)
            named = next((e.what for ahead in range(1, 8) for e in schedule.on_day(self.content, status.clock.day + ahead)
                          if e.kind == "class"), None)
            if named is None:
                return None
        minute = schedule.minute_of(status.clock.time)
        for ahead in range(8):
            day = status.clock.day + ahead
            for entry in schedule.on_day(self.content, day):
                if entry.what == named and (ahead or schedule.minute_of(entry.start) > minute):
                    when = "later today" if not ahead else ("tomorrow" if ahead == 1 else
                                                            f"on {schedule.weekday_name(self.content, day)}")
                    place = self.content.locations[entry.location_id].name
                    return (f"Timetable: {named} is not on now; next {when}, {entry.start}–{entry.end} ({place}). The"
                            " character knows this; there is no such lesson now.")
        return None

    def _ending(self, said: str) -> ScheduleEntry | None:
        """The lesson or meal on now where the character is, when the player's words wait for its end ("after the
        lesson", "after lunch"; decision 258)."""
        if not said or not self.content.timetable:
            return None
        status = self._status()
        plain = SPEECH.sub(" ", said)
        for entry in schedule.active(self.content, status.clock.day, schedule.minute_of(status.clock.time)):
            if entry.location_id != status.location_id or entry.kind == "event":
                continue
            if entry.kind == "meal" and said_in.AFTER_CLASS.search(plain):
                continue  # at breakfast "after the lesson" means the lesson to come (354)
            name = entry.what.split(":")[0].strip().lower()
            if said_in.ends({"the meal", name, *APPOINTMENT_ALIASES.get(name, ())}, plain):
                return entry
        return None

    def _called_to(self, plain: str, day: int, minute: int) -> tuple[ScheduleEntry, int] | None:
        """The examination, hearing, detention or meeting set for today, where the player's words go to it: in the hall at half past six for
        four in the afternoon, they stood about and showed the empty benches what they can do (measured, 394)."""
        rows = self.conn.execute("SELECT * FROM appointment WHERE campaign_id = ? AND player_id = ? AND status = 'open' AND day = ? AND start > ?"
                                 " AND start - ? <= ? ORDER BY start", (self.campaign_id, self.player_id, day, minute, minute, APPOINTMENT_MINUTES)).fetchall()
        heard = any(row["kind"] == "hearing" for row in rows)
        for row in rows:
            names = SET_NAMES[row["kind"]]
            if row["what"].startswith(SUMMONED) and not heard:  # called before the Rector at half past eight: "I go to the hearing" (400)
                names = names | {"hearing", "summons"}
            if said_in.attends(names, plain) and not _says(PREPARES, plain) and row["location_id"] in self.content.locations:
                clock = [f"{at // 60:02d}:{at % 60:02d}" for at in (row["start"], min(row["start"] + 60, LAST_MINUTE))]
                return ScheduleEntry(what=row["what"], kind="event", day=day, start=clock[0], end=clock[1], location_id=row["location_id"]), row["start"] - minute
        return None

    def _appointment_line(self, entry: ScheduleEntry, wait: int) -> str:
        return self._appointment_text(entry, wait) + self._there(entry.location_id, wait, entry.teacher) + "".join(
            f" It teaches {', '.join(rules.FORMULAS[f].name for f in entry.teaches if f in rules.FORMULAS)} (these"
            " names exactly)." for _ in [0] if any(f in rules.FORMULAS for f in entry.teaches))

    def _appointment_text(self, entry: ScheduleEntry, wait: int) -> str:
        place = self.content.locations[entry.location_id].name
        if self._sits_through is entry:
            return (f"Timetable: the player's words wait for the end of {entry.what} ({place}, {entry.start}–{entry.end}), which has"
                    " not begun yet. The code takes the character there and lets the lesson pass: tell the way and the lesson in"
                    " two or three sentences, then play there what comes after it; propose no move and no time.")
        here = self._status().location_id == entry.location_id
        if self._sleeps_first(wait):
            return (f"Timetable: the player's words name {entry.what} tomorrow ({place}, {entry.start}–{entry.end}). The"
                    " code lets the evening pass, sends the character to bed in their Circle's tower, and takes them to"
                    f" {place} for {entry.start}. Tell the evening and the night in a sentence or two and play from the"
                    " start of it; propose no move, no time and no sleep.")
        status = self._status()
        on = next((e for e in schedule.active(self.content, status.clock.day, schedule.minute_of(status.clock.time))
                   if e.location_id == status.location_id and e is not entry), None)
        stay = f"{on.what} goes on here until then: tell what is left of it in a sentence, then the walk; " if on and wait else ""
        when = (f"it has begun ({entry.start}–{entry.end}): the character comes in late" if wait == 0
                else f"{stay}the clock runs on to {entry.start}, when it begins")
        way = "" if here else f"the code takes the character to {place} and "
        return (f"Timetable: the player's words name {entry.what} ({place}, {entry.start}–{entry.end}). Then {way}{when}."
                " Tell the way or the wait in one sentence and play the scene there; propose no move and no time.")

    def _sleeps_first(self, wait: int) -> bool:
        """A named lesson of tomorrow, or one far off in the night: the character sleeps before it (decision 258)."""
        now = schedule.minute_of(self._status().clock.time)
        return now + wait >= schedule.DAY_MINUTES or now < rules.WAKE_MINUTE_OF_DAY <= now + wait

    def _keep(self, request_id: str, letter: str, out: _Applied, appointment: tuple[ScheduleEntry, int], manifest):
        """Goes to a named lesson or meal and waits for its start: most of the wait first, so the walk is not made in
        the curfew of the early morning, then the way, then the rest (decision 258)."""
        entry, _ = appointment
        start = schedule.minute_of(entry.start)

        def step(suffix: str, action: Action) -> TurnResult | None:
            nonlocal manifest
            try:
                result = self._submit_step(request_id, f"{letter}{suffix}", action, self._status().revision, manifest)
            except RequestIdConflict:
                return None
            manifest = None
            out.steps.append((action, result))
            return result

        if self._sleeps_first(appointment[1]):
            now = schedule.minute_of(self._status().clock.time)
            if now < EVENING and not schedule.curfew(self.content, now):
                step("e", PassTime(minutes=EVENING - now))
            bed = self._bed()
            if bed is not None:
                walked = step("b", Move(destination_id=bed))
                if walked is not None and walked.status == "awaiting_roll":
                    out.opened = walked
                    return manifest
            step("s", Sleep())
        now = schedule.minute_of(self._status().clock.time)
        moving = self._status().location_id != entry.location_id
        early = start - now - (APPOINTMENT_LEAD if moving else 0)
        if early > 0:
            step("t", PassTime(minutes=early))
        if moving:
            move = Move(destination_id=entry.location_id)
            result = step("w", move)
            if result is not None and result.status == "awaiting_roll":
                out.opened = result
                return manifest
            if result is not None and result.status == "rejected" and result.reject_code != "already_there":
                out.corrections.append(t("not_happened", what=self._refusal(move, self._title_of(), result)))
        rest = start - schedule.minute_of(self._status().clock.time)
        if 0 < rest <= APPOINTMENT_LEAD * 4:
            step("u", PassTime(minutes=rest))
        if self._sits_through is entry and self._status().location_id == entry.location_id:
            rest = schedule.minute_of(entry.end) - ENDING_BELL - schedule.minute_of(self._status().clock.time)
            if rest > 0:
                step("v", PassTime(minutes=rest))
        return manifest

    def _lock_instead(self, request_id: str, said: str, reason: str) -> TurnResult | None:
        """A roll the model made up for getting past a lock that the player's words or the roll name (measured: "pick
        the padlock on the grille of the sealed stacks", DC 16): the code moves there and rolls the lock itself."""
        exits = {e.location_id for e in queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id,
                                                      content=self.content, wiki=self.wiki).exits}
        for key, name in self._locked().items():
            # "the padlock on the restricted stacks": the same lock under another name was rolled for twice (measured, 394)
            place = self.content.locations[key]
            names = [re.escape(name), *(re.escape(n) for n in words("places").get(key, ())),
                     *(w for w in re.findall(r"[a-z]{5,}", f"{place.lock.text} {name.split()[-1]}".casefold()) if w not in LOCK_COMMON)]
            if key in exits and re.search(rf"\b(?:{'|'.join(names)})\b", f"{said} {reason}", re.IGNORECASE):
                result = self._submit_step(request_id, "x9", Move(destination_id=key), self._status().revision, None)
                return result if result.status == "awaiting_roll" else None
        return None

    def _bed(self) -> str | None:
        """The common room of the character's Circle when they are elsewhere in the college: where they go to sleep
        (decision 258). Away from the college they sleep where they are (measured: from the inn's bed the code took them
        over the lake, ferry and all, decision 341)."""
        here = self._status().location_id
        if self._lies_here:
            return None
        if self.content.away(here) and not (self._wants_bed and self.content.top(here) == here and not self.content.locations[here].indoors
                                            and self._home_on_foot(here)):
            return None
        circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                   (self.campaign_id, self.player_id)).fetchone()["circle"]
        status = self._status()
        if status.standing in hearing.OUT and not status.schooling.bed_until:  # no bed here any more (343, 392)
            return None
        if circle not in self.content.circles or status.location_id == self.content.circles[circle].common_room:
            return None
        return self.content.circles[circle].common_room

    def _home_on_foot(self, here: str) -> bool:
        """Their own bed is an easy walk from the open land they stand on: "I go to bed" at the lake is not a night on the shingle (404)."""
        return any((minutes := self.content.path_minutes(here, home)) is not None and minutes <= HOME_WALK and not self.content.fare(here, home)
                   for home in self.content.grounds)

    def _locked(self) -> dict[str, str]:
        """Places with a lock that the character has not opened yet: id to name (decision 256)."""
        opened = {row[0] for row in self.conn.execute("SELECT location_id FROM unlocked WHERE campaign_id = ?",
                                                      (self.campaign_id,))}
        return {key: place.name for key, place in self.content.locations.items()
                if place.lock is not None and key not in opened}

    def _pass_time(self, passes: str, at: str | None = None, *, arrived: bool = False) -> tuple[Action | None, str]:
        """Minutes for a "time" change; "until_next" runs to the next thing on the timetable (decision 254).

        Measured: models wait "until next" in the middle of a scene (the Trial skipped to breakfast). So waiting is
        refused while something on the timetable is going on where the character is, and never runs past midnight
        (that is what sleep is for)."""
        moment = max(rules.TURN_MINUTES, 5)
        minutes = {"minutes": moment, "quarter_hour": 15, "hour": 60}.get(passes)
        if minutes is not None:
            return PassTime(minutes=minutes), ""
        if getattr(self, "_gathers", False) and passes in ("until", "until_next") and not _says(ALL_DAY, getattr(self, "_said", "") or ""):
            return PassTime(minutes=60), ""  # mushrooms for supper, picked at noon, and it was supper (measured, 395)
        status = self._status()
        day, minute = status.clock.day, int(status.clock.time[:2]) * 60 + int(status.clock.time[3:])
        found = schedule.agenda(self.content, day, minute)
        # decision 394: a remark skips nothing (measured: a joke about dinner took a hundred minutes in the yard, "lead the
        # way" the whole first night). What the player's words do not let pass stays a moment, without a word about it
        words = getattr(self, "_said", "") or ""
        said = SPEECH.sub(" ", words)
        begins_here = found is not None and found.next is not None and found.next.location_id == status.location_id \
            and schedule.minute_of(found.next.start) - minute <= (BEGINS_SOON if found.next.kind == "event" else 30)
        told = SPEECH.sub(" ", getattr(self, "_tells", "") or "")  # what the story has told is so: it was dawn there and evening on the clock (394)
        if self.content.timetable and minute >= EVENING and passes in ("until", "until_next") and _told_so(NIGHT_TOLD, told) \
                and (at is None or not re.match(r"\d", at) or schedule.minute_of(at) <= 12 * 60):
            return Sleep(), ""
        if self.content.timetable and words.strip() and not begins_here and not _says(said_in.TAKES_TIME, said) and not _says(SLEEP_WORDS, said) \
                and not _told_so(TIME_TOLD, told):
            idle = found is not None and not any(e.location_id == status.location_id for e in found.now) and minute < EVENING and found.next_day is None and found.next is not None
            # with nothing on, talk drifts on a little faster, so the evening comes without a word for it
            if idle:
                return PassTime(minutes=max(moment, min(15, schedule.minute_of(found.next.start) - minute))), ""
            lesson = next((e for e in found.now if e.location_id == status.location_id and e.kind == "class"), None) if found else None
            # and a lesson goes on: at five minutes a remark it stood still for an hour (measured)
            return PassTime(minutes=max(moment, min(15, schedule.minute_of(lesson.end) - minute - ENDING_BELL)) if lesson else moment), ""
        if passes == "until":  # decision 256: "in the evening", "until supper"
            target = schedule.minute_of(at) if at else None
            if target == 0 and minute >= rules.WAKE_MINUTE_OF_DAY:  # midnight ends this day; it is not over (341)
                target = LAST_MINUTE
            if target is not None and target <= minute and arrived:
                return PassTime(minutes=max(rules.TURN_MINUTES, 5)), ""  # the way took until then: no news (338)
            if target is not None and target < rules.WAKE_MINUTE_OF_DAY - 60 and minute >= EVENING and _says(WAIT_WORDS, said):
                return PassTime(minutes=schedule.DAY_MINUTES - minute + target), ""  # "I wait behind the crates until half past twelve" (394)
            if target is None or target <= minute:
                return (None, t("wait_past", at=at or "?")) if _says(WAIT_WORDS, said) else (PassTime(minutes=moment), "")
            event = next((e for e in (found.now if found else ()) if e.location_id == status.location_id
                          and e.kind == "event"), None)
            if event is not None and not self._may_wait():
                return None, t("wait_busy", what=event.what)
            return PassTime(minutes=target - minute), ""
        if found is None or found.next is None:
            return PassTime(minutes=60), ""
        busy = next((e for e in found.now if e.location_id == status.location_id), None)
        if busy is not None and arrived:  # just came in: the scene is played, not sat through (measured at supper)
            return PassTime(minutes=max(rules.TURN_MINUTES, 5)), ""
        if busy is not None and not _says(WAIT_WORDS, getattr(self, "_said", "")):
            # decision 366: only the player's words skip a lesson or meal (measured: "I take a seat in the back" let all
            # of it pass, and the neighbour then spoken to was long gone)
            if busy.kind != "event":
                return PassTime(minutes=max(rules.TURN_MINUTES, 5)), ""
        elif busy is not None and busy.kind != "event":  # sit through it (measured: "after the lesson")
            return PassTime(minutes=max(1, schedule.minute_of(busy.end) - minute)), ""
        if busy is not None and self._may_wait():  # decision 289: the player waits it out, to its end
            return PassTime(minutes=max(1, schedule.minute_of(busy.end) - minute)), ""
        if busy is not None:  # an event is played, not skipped (measured: the Trial skipped to breakfast)
            return (None, t("wait_busy", what=busy.what)) if _says(WAIT_WORDS, said) else (PassTime(minutes=moment), "")
        if found.next_day is not None:
            # waiting for tomorrow in the evening is going to bed, but only when the player says so (measured: "after
            # the feast I go to the common room" slept the night through, 258)
            if (minute >= EVENING or found.curfew) and (
                    _says(SLEEP_WORDS, said) or _to_morning(said)):
                return Sleep(), ""
            if minute >= EVENING or found.curfew:
                return PassTime(minutes=max(rules.TURN_MINUTES, 5)), ""
            return None, t("wait_overnight", what=found.next.what)
        return PassTime(minutes=max(1, schedule.minute_of(found.next.start) - minute)), ""

    def _may_wait(self) -> bool:
        """Decision 289: an event is played, not skipped by the model on its own (measured, 254), but the player may
        wait it out in their own words (measured: "I wait" at the feast was refused, twice). Not before the character
        has a Circle, where the setting has the Trial."""
        if not _says(WAIT_WORDS, getattr(self, "_said", "")):
            return False
        circle = self.conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                                   (self.campaign_id, self.player_id)).fetchone()["circle"]
        return circle is not None or not self.content.circles or not schedule.BINDS

    def _roll_action(self, proposal: RollProposal, said: str = "") -> tuple[Action | None, str]:
        skill_id = match(proposal.skill, {key: skill.name for key, skill in rules.SKILLS.items()})
        formula_id = None
        if proposal.formula and rules.FORMULAS:  # a formula is cast with its effect (decision 255)
            formula_id = match(proposal.formula, {key: f.name for key, f in rules.FORMULAS.items()})
        if formula_id is None and rules.FORMULAS:  # measured: "First attempt to shape Push" with formula null (256)
            magic = self._status().magic
            names = {f.formula_id: f.name for f in magic.formulas} | {
                key: f.name for key, f in rules.FORMULAS.items() if f.name in magic.taught_here}
            # an everyday word in the reason ("to calm him") casts nothing where no magic is rolled (decision 310)
            formula_id = next((key for key, name in names.items() if (
                _names(name, f"{proposal.reason} {said}") if rules.effect_skill(skill_id or "") else _casts(name, said))), None)
        if formula_id is not None:
            skill_id = rules.FORMULAS[formula_id].effect
        if skill_id is None:
            return None, t("no_skill", skill=proposal.skill)
        if said_in.BODILY.search(SPEECH.sub(" ", said)) and not rules.effect_skill(skill_id) and skill_id not in {
                _skill_named(n) for n in (BODY_SKILL, *NIMBLE_SKILLS)}:
            skill_id = _skill_named(BODY_SKILL) or skill_id  # measured: down the wall of a tower on crystal lore (353)
        if formula_id is None and rules.effect_skill(skill_id) and not self._status().duel and not uses_magic(said):
            # "Force" is magic: a table is thrown over with the arms, cards are read in faces (measured, 354)
            plain = SPEECH.sub(" ", said)
            if said_in.PLAYS_CARDS.search(plain):
                skill_id = _skill_named(CARDS_SKILL) or skill_id
            elif said_in.HEAVES.search(plain):
                skill_id = _skill_named(BODY_SKILL) or skill_id
        here, _ = self._here()
        gain = None
        words = f"{said} {proposal.reason}"
        # a roll for a loan wins nothing: the loan is the money (297; measured: three Groschen "found", nothing owed, 326)
        win = proposal.win
        robs = said_in.PURSE.search(said) is not None and _says(ROBS_CHEST, SPEECH.sub(" ", said))
        if win == "nothing" and (robs or said_in.PURSE.search(said) and _says(STEAL_WORDS, said)):
            win = "money"  # measured: the purse was in the hand and nothing in it (352)
        if win != "nothing" and not self._lacks and not (win == "money" and _says(LOAN_WORDS, words)):
            source = FUND if (proposal.source or FOUND).strip().casefold() in (FOUND, FUND) else match(proposal.source, here)
            if source is None and match(proposal.source, {key: place.name for key, place in self.content.locations.items()}) is not None:
                source = FUND  # taken "from the brewing cellar": won, and the pack stayed empty (measured, 355)
            if source is None and win == "money" and not placeholder(proposal.source) and not _says(DEAL_WORDS, words) and self._nameless(proposal.source):
                source = FUND  # dice with "the drover", who has no name: won, and not a Pfennig came (394)
            works = win == "money" and said_in.WORKS.search(SPEECH.sub(" ", said)) is not None and self._nameless(proposal.source)
            if source is None and (works or win == "item" and not placeholder(proposal.source) and not _says(DEAL_WORDS, words) and self._nameless(proposal.source)):
                # a day at the town scribe's desk, well done, and "a thin copper coin" that never came; a loaf from "the baker's" stall, won
                # with a seventeen, and then bought for a Pfennig (measured, 413)
                source = FUND
            if source is None and win == "money" and robs:
                source = FUND  # three Groschen out of Casimir's trunk, told and never had: he was elsewhere (measured, 394)
            if source is not None:
                item = _clean(proposal.item)[:60] if proposal.item and proposal.item.strip() else None
                gain = Gain(kind="geld" if win == "money" or not item else "ware", source=source, item=item,
                            pennies=proposal.worth * _coin_said(proposal.worth, words), wage=works and source == FUND)
        reason = _clean(proposal.reason)[:200]
        # a failure costs coins only where coins are in play (measured: a missed stab paid its victim, decision 341)
        # nobody is paid for a brew that boils over (measured: 15 Pfennig gone, and the story knew nothing of it, 395)
        won_from = gain is not None and (gain.kind == "geld" or gain.source != FUND)
        loss = proposal.loss and not _blow(said) and (won_from or _says(MONEY_WORDS, words)
                                                      or _says(STAKE_WORDS, words))
        against = match(proposal.against, here)
        body = _skill_named(BODY_SKILL)
        if HANDS_TO_BODY and against is not None and body and skill_id in {_skill_named(n) for n in WORD_SKILLS} and body_act(said) \
                and not self._status().duel:
            skill_id = body  # decision 299: a hand on someone is not persuasion (measured: a grope rolled on it)
        if against is not None and skill_id in rules.CONTEST_PAIRS and not rules.effect_skill(skill_id):
            return Contest(skill_id=skill_id, npc_id=against, duration=proposal.duration, reason=reason, gain=gain,
                           loss=loss), ""
        return AttemptAction(skill_id=skill_id, difficulty=DIFFICULTY_WORDS[proposal.difficulty], duration=proposal.duration,
                             reason=reason, gain=gain, loss=loss, formula_id=formula_id), ""

    def _soft(self, request_id: str, action: Action) -> list[TurnResult]:
        if FOREIGN_SCRIPT.search(action.model_dump_json()):  # a note in another script: not kept (decision 258)
            return []
        try:
            result = self._submit(request_id, action, self._status().revision, None)
        except RequestIdConflict:
            return []
        return [] if result.status == "rejected" else [result]

    def _offence(self, request_id: str, letter: str, laid: dict[str, str], hurt: dict[str, str], changes: tuple,
                 here: dict[str, str], out: "_Applied", *, stolen: bool) -> None:
        """What the character did that the school judges (decision 343): the gravest thing of this turn, once."""
        dead = {e.npc_id for _, r in out.steps if r.status == "accepted" for e in r.effects
                if e.type == "set_npc_gone" and e.how == "dead" and e.npc_id in laid}
        serious = {match(c.who, here) for c in changes if isinstance(c, ConditionChange) and c.serious and c.by_character
                   and c.kind == "injury"} & set(hurt)
        armed = {npc_id for npc_id, words in laid.items() if _says(WEAPON, SPEECH.sub(" ", words))}
        kind, whom, text = next(((k, w, t_) for k, w, t_ in (
            ("death", dead, "caused the death of {names}"), ("weapon", armed, "attacked {names} with a blade"),
            ("injury", serious, "injured {names} badly"), ("brawl", set(laid), "laid hands on {names}")) if w), (None, set(), ""))
        if kind is None:
            if not (stolen and getattr(self, "_stolen", False)):
                return
            kind, whom, text = "theft", {getattr(self, "_robbed", None)}, "was caught stealing"
        who = sorted(w for w in whom if w)
        names = ", ".join(self._npc_names().get(w, w) for w in who)
        action = NoteOffence(kind=kind, npc_id=who[0] if who else None, text=u(text, names=names)[:200])
        try:
            result = self._submit_step(request_id, f"{letter}q", action, self._status().revision, None)
        except RequestIdConflict:
            return
        if result.status == "accepted" and any(e.type == "add_appointment" for e in result.effects):
            out.steps.append((action, result))  # the player is told of the summons

    def _session(self, request_id: str, text: str) -> "Session | None":
        """The hearing or the examination that is on here, or the wish for one (decisions 343 and 392)."""
        if self.content.hearing is None or self._status().open_roll is not None:
            return None
        key = (self.conn, self.campaign_id, self.player_id)
        rector = self._npc_names().get(self.content.hearing.npc_id, "the Rector")
        if hearing.in_session(*key, self.content):
            again = hearing.charges(*key, "appeal")
            charge = "; ".join(row["text"] for row in again or hearing.charges(*key, "called"))
            if self._walks_out(text):
                return None
            if _says(PLEADS, text):
                return Session("rolls", PLEADING.format(rector=rector, charge=charge), Plead())
            return Session("opens", (APPEAL_OPENS if again else HEARING_OPENS).format(rector=rector, charge=charge))
        if graduation.in_session(*key, self.content):  # decision 392
            return None if self._walks_out(text) else self._examined(text, rector)
        if self.content.final is not None and self._asks_final(text):
            return self._asks(request_id, AskFinal(), FINAL_SET, FINAL_NOT)
        if self._status().standing != "expelled" or not _says(ASKS_BACK, text):
            return None
        return self._asks(request_id, AskReturn(), RETURN_SET, RETURN_NOT)

    def _asks(self, request_id: str, action: Action, granted: str, refused: str) -> "Session | None":
        """What the character asks of the Rector; the code sets the day or says no."""
        try:
            result = self._submit_step(request_id, "q", action, self._status().revision, None)
        except RequestIdConflict:
            return None
        if result.status == "accepted":
            called = next(e for e in result.effects if e.type == "add_appointment")
            start = f"{called.start // 60:02d}:{called.start % 60:02d}"
            return Session("asked", granted.format(day=called.day, start=start), action, result)
        return Session("refused", refused.format(why=result.message), action, why=self._refusal(action, self._title_of(), result))

    def _asks_final(self, text: str) -> bool:
        """They ask for it now, themselves; not somebody else's, not whether or when one might."""
        found = ASKS_FINAL.search(text)
        if found is None or self._status().standing in hearing.OUT:
            return False
        before = re.split(r"[.!?\n]", text[:found.start()])[-1]
        if NOT.search(before) or SOME_DAY.search(before + text[found.end():]):
            return False
        if not re.search(r"\b(?:I|me|my|we)\b", before) and any(name.split()[-1].casefold() in before.casefold() for name in self._npc_names().values()):
            return False  # somebody else's wish
        before = ASKS_IF.sub("", before)
        wish = WISHES.search(before)  # "After breakfast I ask ...": what stands before the wish is no doubt
        return not WONDERS.search(before[wish.start():] if wish else before)

    def _examined(self, text: str, rector: str) -> "Session":
        """At the final examination (392): the examiners ask first; what the player's words show is what is rolled, and with no word of it
        what the character does best."""
        key = (self.conn, self.campaign_id, self.player_id)
        named = next((k for k, formula in rules.FORMULAS.items() if _casts(formula.name, text)), None)
        cheats = bool(self.content.final.cheats) and _says(graduation.CHEATS, text)
        skill = rules.FORMULAS[named].effect if named else graduation.meant(text, self.content)
        if skill is None and not cheats and not _says(SHOWS, text):
            return Session("opens", FINAL_OPENS.format(rector=rector))
        known = {f.formula_id for f in self._status().magic.formulas} if self._status().magic else set()
        if cheats:
            player = resolve._check_player(*key)
            skill, formula = max(self.content.final.cheats, key=lambda s: resolve.player_bonus(self.conn, self.campaign_id, player, s)), None
        elif skill is None:
            skill, formula, _ = graduation.best(*key, self.content)
        else:
            formula = named if named in known else None if named else graduation._mastered(*key, skill)
        line = FINAL_SITS.format(rector=rector, skill=rules.SKILLS[skill].name) + (FINAL_CHEATS if cheats else "")
        return Session("rolls", line, SitFinal(skill_id=skill, formula_id=formula, cheats=cheats))

    def _walks_out(self, text: str) -> bool:
        goal = self._heads_for(text)
        return goal is not None and goal != self._status().location_id

    def _answer_hands(self, request_id: str, letter: str, laid: dict[str, str], here: dict[str, str],
                      out: "_Applied") -> None:
        """Decision 299: laying hands on someone before those in charge is never left unanswered. If nobody took points
        for it, the one wronged (when in charge), a teacher or a prefect here takes them."""
        if any(isinstance(a, GivePoints) and a.points < 0 and r.status == "accepted" for a, r in out.steps):
            return
        for (effects,) in self.conn.execute("SELECT effects_json FROM turn WHERE campaign_id = ? AND player_id = ?"
                                            " AND status = 'accepted' ORDER BY turn_id DESC LIMIT 8",
                                            (self.campaign_id, self.player_id)):
            if any(e.get("type") == "award_points" and e.get("points", 0) < 0 for e in json.loads(effects)):
                return  # taken already, in the run-up to the roll
        roles = {m.npc_id: m.role for m in self.content.cast if m.role in ("teacher", "staff") and m.npc_id in here}
        if not roles:
            return
        pick = (next((n for n in sorted(laid) if n in roles), None)
                or next((n for n, role in sorted(roles.items()) if role == "teacher"), None) or sorted(roles)[0])
        names = ", ".join(here[n] for n in sorted(laid) if n in here) or "someone"
        action = GivePoints(npc_id=pick, points=-HANDS_POINTS, reason=u("assaulting {names}", names=names)[:120])
        try:
            result = self._submit_step(request_id, f"{letter}k", action, self._status().revision, None)
        except RequestIdConflict:
            return
        if result.status == "accepted":
            out.steps.append((action, result))

    def _why(self, result: TurnResult) -> str:
        return result.message

    def _refusal(self, action: Action, title, result: TurnResult) -> str:
        """What did not happen and why."""
        return f"{self._action_text(action, title)} ({result.message})"

    def _here(self) -> tuple[dict[str, str], dict[str, int]]:
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        return {n.npc_id: n.name for n in seen.npcs}, {n.npc_id: n.attitude for n in seen.npcs}

    def _title_of(self):
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())

        def title(page_id: str) -> str:
            page = world.pages.get(self.content.page_id(page_id))
            return page.title if page else self.content.titles.get(page_id, page_id)

        return title

    # --- the reply form and the record ---

    def _reply_form(self, *, roll: bool, kinds: tuple[type[BaseModel], ...] | None = None, must: str = "", magic: bool = False,
                    grasps: bool = False, speaks: bool = False, die: str = "", said: str = "", told: str = "", check: CheckResult | None = None):
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())
        templates = {p.page_id: p.title for p in world.pages.values() if p.game.template is not None and p.status != "deprecated"}
        skills = tuple(skill.name for skill in rules.SKILLS.values())
        choosing = bool(self.content.circles) and self.conn.execute(
            "SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?", (self.campaign_id, self.player_id)
        ).fetchone()["circle"] is None
        offered = self._realm_kinds(said, check) if kinds is None else ()
        schooling = self._status().schooling
        if kinds is None and (schooling.offers or schooling.service or schooling.owed):  # decision 392
            offered += (OfferChange,)
        explicit = kinds is not None
        if kinds is None:  # the Circle is chosen once (254); no magic: no learn
            kinds = tuple(model for model in Change.__args__
                          if not (model is ChooseCircle and not choosing) and not (model is LearnSpell and not rules.FORMULAS)
                          and not (model is CirclePoints and (choosing or not self.content.circles))  # no Circle yet: no points (394)
                          and not (model is MakeAppointment and not self.content.timetable)
                          and not (model is ThreadChange and not self.content.threads)
                          and not (model is DuelChange and not rules.FORMULAS)
                          and not (model is MilestoneChange and not self._status().milestone_ready)
                          and not (model in (RealmChange, RulerChange, *RULING, OfferChange) and model not in offered))
        adapter = reply_adapter(templates=tuple(templates), skills=skills, roll=roll, kinds=kinds, must=must, speaks=speaks, die=die,
                                learns=check is not None and check.worth > 0, ideas=nexts.ON)
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        people = [n.name + (" (comes along with the character)" if n.follows else "") for n in seen.npcs]
        allowed = {model.model_fields["type"].default for model in kinds} if kinds else None
        words = f"{said}\n{told}"
        due = self._cards_due(check) | ({"circle"} if any(circle.name in words for circle in self.content.circles.values()) else set())
        needed = None if allowed is None else {kind for kind in allowed if explicit or cards.shown(kind, words, due)}
        forms = [line for line in CHANGE_FORMS if needed is None or any(f'"type": "{kind}"' in line for kind in needed) or '"type"' not in line]
        lines = [
            'Answer with {' + (DIE_FORM if roll and die else "") + ('"answer": {"who": "name", "words": "…"}, ' if speaks else "")
            + ('"learned": "step", ' if check is not None and check.worth else "")
            + '"text": "…", "changes": [ … ], "roll": ' + ("{…}" if must and not die else "null or {…}" if roll else "null")
            + (', "ideas": [ … ]' if nexts.ON else "") + "}. " + TEXT_FORM,
            *([nexts.TASK] if nexts.ON else []),  # decision 414
            "Forms in changes:", *forms,
            "People here: " + (", ".join(people) or "nobody"),
        ]
        if allowed is None or "hand_over" in allowed:  # measured: a honey drop handed over from an empty pack (258)
            pack = self._status().inventory
            title = self._title_of()
            keepsake = self._status().keepsake  # shown in the bag, and yet they "did not have it" (397)
            lines.append("The character's pack (nothing else can be handed over; reaching for anything else, they find"
                         " they do not have it): "
                         + (", ".join(f"{q} {title(item)}" for item, q in pack.items() if q) or "empty")
                         + (f"; and on them their keepsake, {keepsake}" if keepsake else ""))
        if (allowed is None or "move" in allowed) and rules.MULTI_HOP_MOVES:  # any place, the code finds the way (254)
            content = self.content
            anchor = content.anchor(seen.location_id)  # decision 289: grown places only of the place one is at
            founded = sorted((minutes, key) for key, l in content.locations.items() if l.founded and (
                minutes := content.path_minutes(seen.location_id, key)) is not None) if any(
                l.founded for l in content.locations.values()) else []
            close = {key for _, key in founded[:MAX_PLACES_LISTED]}
            lines.append("Places: " + ", ".join(l.name for k, l in content.locations.items() if k != seen.location_id
                                                and (not l.grown or l.parent_id == anchor) and (not l.founded or k in close)))
        elif allowed is None or "move" in allowed:
            lines.append("Places from here: " + (", ".join(e.name for e in seen.exits) or "none"))
        locked = self._locked() if (allowed is None or "move" in allowed) and (explicit or cards.shown("locked", said)) else {}
        if locked:  # decision 256: the code rolls for a lock, never the model
            lines.append("Locked: " + ", ".join(f"{name} ({self.content.locations[key].lock.text})"
                                                 for key, name in locked.items())
                         + ": to get in, propose only the move there and narrate only up to the lock; the code rolls"
                         " for it and the die decides whether they get in. Looking at a locked door or listening at it is"
                         " no move.")
        if choosing and (needed is None or "circle" in needed):
            lines.append("Circles: " + ", ".join(f"{c.name} ({c.effect})" for c in self.content.circles.values()))
            lines.append(NO_CIRCLE_YET)
        if templates and (allowed is None or "new_person" in allowed):
            lines.append("Templates for new_person: " + ", ".join(f"{key} = {name}" for key, name in templates.items()))
        status = self._status()
        if status.magic is not None and status.magic.taught_here and (allowed is None or "learn" in allowed):  # decision 255
            lines.append("Taught here now (learn): " + ", ".join(status.magic.taught_here))
        if magic:
            lines.append("The character uses magic in this turn: propose the roll and stop at the run-up.")
        if grasps:
            lines.append(TAKING)
        if roll:
            lines += [
                (ROLL_FORM.replace("roll: null, or {", "roll: {", 1) if must and not die else ROLL_FORM) + (FORMULA_FIELD if rules.FORMULAS else ""),
                "difficulty: " + ", ".join(
                    f"{word} (DC {rules.DIFFICULTIES[key].dc}, {rules.DIFFICULTIES[key].ticks} XP)" for word, key in DIFFICULTY_WORDS.items()
                ),
            ]
        return adapter, lines

    _threads_open = False  # a hidden thread stands in the state

    def _cards_due(self, check: CheckResult | None) -> frozenset[str]:
        """The rule cards the state of the game itself calls for now (decision 400)."""
        status, due = self._status(), set()
        if status.duel is not None:
            due.add("duel")
        if self._at_the_trial():
            due.add("circle")
        if status.magic is not None and status.magic.taught_here:
            due |= {"learn", "growth"}
        if self._threads_open:
            due.add("thread")
        if check is not None and check.die is not None:
            won = check.outcome in SUCCESS
            due |= {"found", *(["milestone"] if check.dc >= rules.DIFFICULTIES["DIFF-05"].dc else [])} if won else {"gone", "sentence"}
        return frozenset(due)

    def _record_story(
        self, request_id: str, text: str, turn_request_id: str | None, narration: str | None, applied: _Applied,
        rolled: list[tuple[Action, TurnResult]],
    ) -> None:
        """The exchange with a chronicle line for every turn (decision 252: talk leaves a trace too)."""
        steps = [(a, r) for a, r in applied.steps + rolled if r.status != "rejected" and not isinstance(a, PassTime)]
        chronicle = self._chronicle_line(steps) if steps else None
        if chronicle is None and text != OPENING_INPUT:
            clock = self._status().clock
            chronicle = t("chronicle_talk", day=clock.day, time=clock.time, text=text[:100])
        self._write(lambda: apply.record_exchange(
            self.conn, campaign_id=self.campaign_id, request_id=request_id, player_id=self.player_id, player_input=text,
            turn_request_id=turn_request_id, narration=narration, chronicle=chronicle,
            corrections=tuple(applied.corrections),
        ))

    def _result(
        self, request_id: str, narration: str, turn: TurnResult | None, applied: _Applied, ideas: tuple,
        budget_warning: bool,
    ) -> GmResult:
        waits = applied.opened is not None or turn is not None and turn.status == "awaiting_roll"  # the die is next, not the player's words
        people = [npc.name for npc in queries.npcs(self.conn, campaign_id=self.campaign_id)] if ideas and not waits else ()
        ideas = nexts.usable(ideas, narration, people) if nexts.ON and not waits else ()
        self._write(lambda: apply.keep_ideas(self.conn, campaign_id=self.campaign_id, request_id=request_id, ideas=nexts.packed(ideas)))
        return GmResult(
            request_id, narration, turn, tuple(applied.notes), budget_warning=budget_warning, npcs=tuple(applied.npcs),
            more=tuple(r for _, r in applied.steps), bonds=tuple(applied.bonds), place=tuple(applied.place), ideas=ideas,
            corrections=tuple(applied.corrections),
        )

    def _replay_story(self, request_id: str, stored: _Exchange) -> GmResult:
        """The same request again: the stored narration and the stored steps, without a model and without effect."""
        rows = self.conn.execute(
            "SELECT request_id FROM turn WHERE campaign_id = ? AND substr(request_id, 1, ?) = ? ORDER BY turn_id",
            (self.campaign_id, len(request_id) + 1, request_id + "/"),
        ).fetchall()
        groups: dict[str, list[TurnResult]] = {}
        for row in rows:
            step_id = row["request_id"]
            result = self._submit(step_id, stored_action(self.conn, self.campaign_id, step_id), 0, None)
            if result.reject_code == "stale_revision":
                continue
            kind = step_id[len(request_id) + 1:].removeprefix("b").rstrip("0123456789")
            groups.setdefault(kind, []).append(result)
        row = self.conn.execute(
            "SELECT corrections FROM exchange WHERE campaign_id = ? AND request_id = ?", (self.campaign_id, request_id)
        ).fetchone()
        soft = lambda kind: tuple(r for r in groups.get(kind, []) if r.status != "rejected")  # noqa: E731
        return GmResult(
            request_id, stored.narration, (groups.get("a") or [None])[-1], soft("n"), replayed=True, npcs=soft("p"),
            more=(*groups.get("lm", []), *groups.get("lp", []), *groups.get("x", []), *groups.get("r", [])), bonds=soft("h"), place=soft("o"),
            corrections=tuple(row["corrections"].splitlines()) if row and row["corrections"] else (),
        )


# decision 256: words that mean magic in a player's input. Formula names that are plain English verbs (push, mend,
# find, …) count only when written with a capital, as a name ("I use Push").
MAGIC_WORDS = re.compile(r"\b(cast|casts|casting|spell|spells|draw raw|draws raw|raw draw|drawing raw|"
                         r"raw magic|(?:with|by|use|using|of) (?:my |the |a little |some )?magic|conjure|conjures|conjuring|enchant|bewitch|"
                         r"draw on the storm|storm energy|my charge)\b", re.IGNORECASE)


DOES_MAGIC = re.compile(r"\bI(?:['’]ll)?\s+(?:(?:\w+ly|then|now|just|try\s+to|want\s+to|start\s+to|begin\s+to)\s+)*(?:cast|draw|conjure|enchant|bewitch|use|shape|practi[sc]e)\b", re.IGNORECASE)
MAGIC_FIRST = re.compile(r"\W*(?:(?:and|then|now|first|again|once\s+more|\w+ly)\W+)*(?:cast|use|draw|conjure|enchant|bewitch|try|shape|practi[sc]e|with|by|my\s+charge)\b", re.IGNORECASE)
ABOUT_MAGIC = re.compile(r"\b(?:about|hear|heard|read|explain\w*|teach\w*|taught|learn\w*|bet|wonder\w*|which|what|whose|hope|wish|whoever|he|she|they|you|the\s+one|magically"
                         r"|not|never|\w+n['’]t|know|think|remember|write|copy|ask|tell|talk|conjures|casts|draws)\b", re.IGNORECASE)


def uses_magic(text: str) -> bool:
    """The character works magic in these words. Talking, asking or reading about it is none (measured: "I'll bet the violet
    Circle magically conjures a snack" was rolled as a raw draw, 394)."""
    if not rules.FORMULAS:
        return False
    if practice.sends_effect(text) is not None:
        return True
    names = [formula.name for formula in rules.FORMULAS.values()]
    for words in SPEECH.findall(text):  # a formula called out loud: "“Flare!” I shout"
        if len(words.split()) <= 3 and "?" not in words and any(_casts(name, words) for name in names):
            return True
    for clause in re.split(r"(?<=[.!?;])\s+", SPEECH.sub(" ", text)):
        found = MAGIC_WORDS.search(clause)
        effect = practice.works_effect(clause) is not None or practice.any_magic(clause)  # "I practice Ember" was no magic at all (400)
        if found is None and not effect and not any(_casts(name, clause) for name in names) or clause.rstrip().endswith("?"):
            continue
        mine = re.search(r"\bI\b", clause) is not None or MAGIC_FIRST.match(clause) is not None or len(clause.split()) <= 3
        if DOES_MAGIC.search(clause) or mine and not ABOUT_MAGIC.search(clause):
            return True
    return False


def _casts(name: str, text: str) -> bool:
    """The words use the formula, not only the everyday word it is named after ("I calm her", "I find Ida")."""
    if " " in name or name.lower() not in PLAIN_VERBS:
        return re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None
    if text.strip(" .!“”\"").lower() == name.lower():
        return True
    if any(found.start() and not re.search(r"[.!?:“”\"]\s*$", text[:found.start()]) for found in re.finditer(rf"\b{re.escape(name)}\b", text)):
        return True  # with a capital in the middle of a sentence, it is a name
    return re.search(rf"\b(?:use|cast|try|practi[sc]e|work|shape|attempt|draw)\s+(?:(?:the|my|a|an|formula|spell)\s+){{0,2}}{re.escape(name)}\b"
                     rf"|\b(?:formula|spell)\s+(?:of\s+)?{re.escape(name)}\b|\b{re.escape(name)}\s+(?:formula|spell)\b", text, re.IGNORECASE) is not None


PLAIN_VERBS = {"push", "snap", "spark", "glow", "warmth", "flare", "seal", "calm", "quicken", "mend", "echo", "find"}


def _skill_named(name: str) -> str | None:
    return next((key for key, skill in rules.SKILLS.items() if skill.name == name), None)


def _named_in(name: str, text: str) -> bool:
    """A person named in the player's words by any part of their name (measured: "grete Sommerfell")."""
    return any(_names(part, text) for part in name.split() if len(part) >= 3 and part.casefold() not in NAME_FILLERS)


def laid_hands(said: str, here: dict[str, str]) -> dict[str, str]:
    """The people here the player's own words lay hands on unasked (decision 299), with those words. A touch that was
    not rolled may be wanted (measured: a hand on a teacher's who had just said "go on, then"); it counts only as a blow
    or a grab at an intimate place."""
    if not said or not unwanted_act(said):
        return {}
    named = {npc_id: said for npc_id, name in here.items() if _named_in(name, said)}
    if not named and len(here) == 1 and PRONOUN.search(said):  # "I punch him", with one person here (decision 313)
        return dict.fromkeys(here, said)
    return named


PRONOUN = re.compile(r"\b(?:him|her|them)\b", re.IGNORECASE)


def _to_morning(said: str) -> bool:
    """The words go on to the next day: "The next morning …", "I wait until tomorrow". Not a promise for it (measured: "I
    promise to help him tomorrow after the lesson", and the night was gone, decision 351)."""
    found = MORNING_WORDS.search(said)
    if found is None:
        return False
    before = re.findall(r"\w+", said[:found.start()].casefold())  # "We meet tomorrow" is a plan
    return _says(WAIT_WORDS, said) or (len(before) <= 2 and not {"i", "we", "you", "he", "she", "they", "let"} & set(before))


def _names(name: str, text: str) -> bool:
    return re.search(rf"\b{re.escape(name)}\b", text, re.IGNORECASE) is not None


def _places_told(changes: tuple) -> list[str]:
    """The places a reply's changes name, as they are written there."""
    return [str(value) for change in changes for value in (getattr(change, field, None) for field in ("to", "near", "place", "name")) if value]


def _things_meant(changes: tuple, told: str) -> tuple:
    """Without the loss of a thing nobody spoke of (measured: "hand over the knife", and the letter from home was gone,
    for it was all the pack held, decision 343). What someone takes is theirs, whatever the story calls it."""
    told = told.casefold()

    def named(item: str) -> bool:
        words = [word for word in re.findall(r"[^\W\d_]{4,}", item.casefold()) if word not in STOPWORDS]
        return not words or any(word in told for word in words)

    return tuple(change for change in changes
                 if not isinstance(change, HandOver) or (change.to and not placeholder(change.to)) or named(change.item))


def _told_and_entered(changes: tuple) -> tuple:
    """A place told of and entered in one turn is one move to a new place (measured: a tavern described, the ale paid, and "there is no such
    place", for the move was looked at before the place was there, 413)."""
    def bare(name: str) -> str:
        return PLACE_LEAD.sub("", " ".join(name.casefold().split()))

    new = {bare(change.name): change for change in changes if isinstance(change, NewPlaceChange)}
    entered = {bare(change.to) for change in changes if isinstance(change, MoveTo) and not change.new_place} & new.keys()
    if not entered:
        return changes
    return tuple(change.model_copy(update={"new_place": place.text, "near": place.near, "away": place.away, "direction": place.direction})
                 if isinstance(change, MoveTo) and not change.new_place and (place := new.get(bare(change.to))) is not None else change
                 for change in changes if not (isinstance(change, NewPlaceChange) and bare(change.name) in entered))


def _as_said(change, said: str, story: str = "", before: str = ""):
    """A bare number of a payment in the coin the player named: "5 Groschen" came back as 5, the smallest coin
    (measured, decision 321)."""
    amount = getattr(change, "amount", 0)
    if isinstance(change, Buy) and len(rules.CURRENCY) > 1:
        small, coin = rules.CURRENCY[-1][0], rules.CURRENCY[-2][1]
        bare = amount // coin  # a price of 2 was read as two Groschen; where the story says "zwei Pfennig", it is that
        # the whole price or that of one piece: "zwei Pfennig das Stück" for two came out at 4 Groschen (measured, 338)
        prices = {bare} | ({bare // change.quantity} if bare % change.quantity == 0 else set())
        words = f"{said} {story}"
        if not _money_said(words):  # the price was named the turn before (342)
            words = before
        if amount % coin == 0 and bare and any(_named_coin(price, small, words) for price in prices) and not any(
                _named_coin(price, rules.CURRENCY[-2][0], words) for price in prices):
            return change.model_copy(update={"amount": bare})
        return change
    if not isinstance(change, (BorrowChange, Pay, Receive)) or not amount:
        return change
    value = _coin_said(amount, said)
    if value == 1 and not _named_coin(amount, rules.CURRENCY[-1][0], f"{said} {story}"):
        value = _coin_said(amount, story)  # "Zwei Groschen", says the seller, and the change says 2 (measured, 335)
        if value == 1 and not _named_coin(amount, rules.CURRENCY[-1][0], before):
            value = _coin_said(amount, before)  # named the turn before: eight Groschen were paid as 8 Pfennig (342)
    if value > 1:
        owed = getattr(change, "owed", None)
        return change.model_copy(update={"amount": amount * value} | (
            {"owed": owed * value} if owed and owed < amount * value else {}))
    return change


def _beyond(changes: tuple, purse: int) -> int:
    """What a reply pays in all, where that is more than the character has and gets in it; else 0 (decision 400)."""
    pays = sum(change.amount for change in changes if isinstance(change, (Pay, Buy)))
    gets = sum(change.amount for change in changes if isinstance(change, BorrowChange) or isinstance(change, Receive) and change.what == "money")
    return pays if pays > purse + gets else 0


def _named_coin(amount: int, coin: str, words: str) -> bool:
    counts = "|".join([str(amount), *(word for word, number in NUMBERS.items() if number == amount)])
    return re.search(rf"\b(?:{counts})\s+{re.escape(coin)}", words, re.IGNORECASE) is not None


def _money_said(said: str) -> int:
    """The money named in the player's words, in the smallest coin: "3 Groschen", "einen Groschen"; else 0."""
    counts = "|".join(sorted(NUMBERS, key=len, reverse=True))
    return sum((int(count) if count.isdigit() else NUMBERS[count.casefold()]) * value for coin, value in rules.CURRENCY
               for count in re.findall(rf"\b(\d{{1,6}}|{counts})\s+{re.escape(coin)}", said, re.IGNORECASE))


def _spoken_lines(story: str) -> list[tuple[str, str]]:
    """Who says what in a story: the name of the mark, or nothing, and the words."""
    return [(found[1] or "", found[2]) for found in
            re.finditer(r"(?:\[\[([^\[\]\n]{1,80})\]\]\s*)?[„“\"]([^„“”\"\n]+)[“”\"]", story)]


def _offer(story: str) -> tuple[str, str]:
    """Who named a price last in a story, and their words; not the ferryman, whom the code pays."""
    offers = [(who, words) for who, words in _spoken_lines(story) if _money_said(words)
              and not re.search(rf"\b{FARE_ROUTE}", who, re.IGNORECASE)]
    return offers[-1] if offers else ("", "")


def _first_price(words: str) -> tuple[int, bool]:
    """The first price in someone's words, in the smallest coin, and whether it is for one piece."""
    counts = "|".join(sorted(NUMBERS, key=len, reverse=True))
    coins = "|".join(re.escape(coin) for coin, _ in rules.CURRENCY)
    found = re.search(rf"\b(?:\d{{1,6}}|{counts})\s+(?:{coins})\w*", words, re.IGNORECASE)
    if found is None:
        return 0, False
    before, after = words[:found.start()], words[found.end():found.end() + 14]
    return _money_said(found[0]), said_in.PIECE.search(f"{before[-14:]} | {after}") is not None


def _coin_said(amount: int, said: str) -> int:
    """What one of these coins is worth where the words name that many of them, in figures or in words; else 1."""
    counts = "|".join([str(amount), *(word for word, number in NUMBERS.items() if number == amount)])
    return next((value for coin, value in rules.CURRENCY
                 if value > 1 and re.search(rf"\b(?:{counts})\s+{coin}", said, re.IGNORECASE)), 1)


def _story(text: str) -> str:
    """The model's story, cleaned; German low quotes become English ones (measured: “For you,
    first-year.“, decision 258)."""
    story = re.sub(r"^[\s{}\[\],:]*[{}\],:][\s{}\],:]*", "", _clean(text))  # left over from broken JSON (measured, 320)
    story = re.sub(r"\[\[([^\[\]]{1,60})\]\]['’]?s\b", r"\1's", story)  # "[[Ida Kessler]]s fingers": nobody speaks (323)
    story = re.sub(r"(?<=[a-zäöüß]{2}) s(?= [a-z])", "'s", story)  # "Ida Kessler s fingers": an apostrophe lost in JSON
    story = re.sub(r"(?<![\w,]),,(?=\w)", "“", story.replace("„", "“").replace("‚", "‘"))
    story = re.sub(r"(?<=[.!?…,])“(?=\s|$)", "”", story)  # a German closing mark behind the words
    return speech.tidy(story)  # decision 312


_SENTENCE = re.compile(r"[^.!?…]+[.!?…]+[\s]*")
MIN_COPIED = 30  # characters: a shorter sentence may come twice
MIN_LEFT = 80  # characters of story that must be left, else the copy stays


def _unrepeated(story: str, earlier: str) -> str:
    """The story without sentences of narration that stand word for word in the last turns (decision 323). Speech is
    never cut: people may say a thing twice."""
    parts = re.split(r"(\[\[[^\[\]]*\]\]\s*|„[^“]*“|“[^”]*”|\"[^\"]*\")", story)
    before = ""  # what stood before this piece: behind half a sentence nothing is cut
    for i in range(0, len(parts), 2):
        def cut(found: re.Match[str], lead: str = before) -> str:
            whole = found.start() > 0 or not lead or re.search(r"[.!?…][“”\"]?$", lead)
            return "" if whole and len(found[0].strip()) >= MIN_COPIED and found[0].strip() in earlier else found[0]
        before = "".join(parts[max(i - 1, 0):i + 2]).rstrip()
        parts[i] = _SENTENCE.sub(cut, parts[i])
    new = re.sub(rf"(?<={speech.CLOSING})(?=\w)", " ", "".join(parts)).strip()
    return new if len(new) >= MIN_LEFT else story


def _only_copied(story: str, earlier: str) -> bool:
    """Nearly all of a story, speech too, stands word for word in what was told before."""
    pieces = [piece.strip() for piece in re.split(r"\[\[[^\[\]]*\]\]|(?<=[.!?…“”])\s+|\n+", story) if piece.strip()]
    copied = sum(len(piece) for piece in pieces if piece in earlier)
    return copied >= MIN_LEFT and sum(len(piece) for piece in pieces) - copied < MIN_LEFT


def _without_announcement(text: str) -> str:
    """The run-up without paragraphs in which the model wrote the code's announcement itself (measured: Gemini copied
    it from the history, so it stood there twice)."""
    kept = [part for part in text.split("\n\n") if not part.strip().startswith((ANNOUNCE, ANNOUNCED_BEFORE))]
    # its last sentence alone, at the end of the run-up (measured: Gemini Flash-Lite, it stood there twice, 353)
    told = re.sub(rf"\s*{re.escape(t('announce_end'))}\s*$", "", "\n\n".join(kept)).strip()
    return told or text


def _describe(change: BaseModel) -> str:
    return ", ".join(f"{key} {value}" for key, value in change.model_dump().items() if value not in (None, "", 0))
