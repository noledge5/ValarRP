"""Game master loop (step 2b, decisions 34, 35, 141, 142 and 158 to 166).

The player writes freely. Call A: the model chooses one of the allowed actions, with fixed targets. The code
resolves it through `submit_turn`. Call B: the model tells the code's result and may bring up to two new
people and two notes, which are submitted as turns of their own, `introduce_npc` and `record_fact`.
“Only narrate” needs call A alone. A new character gets an opening (decision 218).

Memory: the context builder (state and world knowledge), the last exchanges word for word, older ones as a chronicle
whose lines the code writes from the turn. Every exchange stands in `exchange`. The same request_id does not call the
model again; if only the narration is missing, call B adds it. The model never sets hard values.
"""

import random
import sqlite3
import traceback
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Literal, Union

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, create_model, model_validator

from valar import apply, approach, context, days, drift, graduation, night, places, queries, recall, rules, schedule, speech, vectors
from valar.content import CONTENT, Content
from valar.llm import ModelClient, ModelError
from valar.models import (
    SneakMove,
    Appoint,
    ChangeThread,
    LoseNpc,
    MoveRealm,
    AnswerOffer,
    Decree,
    RepealDecree,
    Abdicate,
    FindNpc,
    Duel,
    GivePoints,
    LearnFormula,
    ACTIONS,
    FUND,
    Action,
    AttemptAction,
    Contest,
    CreatePage,
    Examine,
    Gather,
    Gain,
    GiveItem,
    BorrowMoney,
    BuyItem,
    EarnWage,
    PickUp,
    GiveMoney,
    IntroduceNpc,
    JoinCircle,
    JoinNpc,
    LeaveNpc,
    ReceiveGift,
    DeepenNpc,
    MarkScarcity,
    NotePlace,
    RememberNpc,
    MeetNpc,
    Move,
    RaiseAttribute,
    RecordFact,
    LetPass,
    Grow,
    Milestone,
    Sleep,
    SubmitQuestItems,
    SubmitRoll,
    Talk,
    TurnResult,
)
from valar.resolve import campaign_wiki, encounters, pages_here
from valar.texts import t
from valar.turns import RequestIdConflict, stored_action, submit_turn
from valar.wiki import Wiki, default_wiki, slug

# Numbers for the memory (decision 158).
PROMPT_PATH = Path(__file__).with_name("spielleiter.md")
PROMPT_BUDGET = 800  # tokens for the frame prompt
MAX_INPUT_CHARS = 500
NARRATION_CHARS = 2000
MAX_NOTES = 2
MAX_NPCS = 2  # new people per narration (decision 217)
FOLLOW_UPS = ("b", "c")  # further steps of a turn after `/a` (decision 225)
MAX_BONDS = 2  # memory and attitude per narration (decision 197)
MAX_IDEAS = 3  # suggestions as buttons per narration (decision 201)
SUCCESS = {"success", "critical_success"}
HISTORY_EXCHANGES = 6  # last exchanges word for word
HISTORY_BUDGET = 1500
CHRONICLE_BUDGET = 300

_STRICT = ConfigDict(extra="forbid", frozen=True)


class InputTooLong(ValueError):
    """The input is not taken (empty, too long, or a roll is open); nothing happened."""


class RollFirst(InputTooLong):
    """A roll is open: the player rolls before writing on (decision 254)."""


# --- What the model returns ---


class Note(BaseModel):
    """A note of the narration; becomes the turn `record_fact` (decision 160)."""

    model_config = _STRICT

    kind: Literal["fact", "rumor"]
    text: str = Field(min_length=1, max_length=300)
    subject: str | None = Field(default=None, min_length=1, max_length=80)
    source_npc_id: str | None = Field(default=None, min_length=1)


class NewNpc(BaseModel):
    """A person who appears for the first time in the narration; becomes the turn `introduce_npc` (decision 217)."""

    model_config = _STRICT

    template_id: str = Field(min_length=1)
    name: str = Field(min_length=1, max_length=60)
    description: str = Field(min_length=1, max_length=300)
    wants: str = Field(min_length=1, max_length=200)  # decision 197: at the first meeting, fixed afterwards
    fears: str = Field(min_length=1, max_length=200)


class Bond(BaseModel):
    """What happened between the character and an NPC here, and where their attitude moves (decision 197).
    Whether “better” counts is the code's decision: only after a success or a gift to them."""

    model_config = _STRICT

    npc_id: str = Field(min_length=1)
    memory: str = Field(min_length=1, max_length=200)
    attitude: Literal["besser", "schlechter", "gleich"] = "gleich"


class Idea(BaseModel):
    """A suggestion for the next turn, only a button above the input field (decision 201)."""

    model_config = _STRICT

    kind: Literal["handlung", "rede"]
    text: str = Field(min_length=1, max_length=120)


class Narration(BaseModel):
    """Answer to call B: only text, notes and new people, no hard values."""

    model_config = _STRICT

    text: str = Field(min_length=1, max_length=NARRATION_CHARS)
    notes: tuple[Note, ...] = Field(default=(), max_length=MAX_NOTES)
    npcs: tuple[NewNpc, ...] = Field(default=(), max_length=MAX_NPCS)
    bonds: tuple[Bond, ...] = Field(default=(), max_length=MAX_BONDS)
    place: str | None = Field(default=None, max_length=200)  # place memory (decision 198)
    ideas: tuple[Idea, ...] = Field(default=(), max_length=MAX_IDEAS)


class Narrate(BaseModel):
    """“Only narrate” in call A: no effect on the rules, so the text comes with it (decision 159)."""

    model_config = _STRICT

    type: Literal["narrate"] = "narrate"
    # whom the character speaks to or deals with, before the text: without the choice the model almost never made
    # a new person in an empty room (decision 240); “new” demands a person in npcs
    speaks_with: str = Field(default="niemand", min_length=1)
    text: str = Field(min_length=1, max_length=NARRATION_CHARS)
    # if the character pays in this text, the code takes the amount off (decision 234: else the money stayed where it was)
    paid: int = Field(default=0, ge=0, le=1_000_000)
    notes: tuple[Note, ...] = Field(default=(), max_length=MAX_NOTES)
    npcs: tuple[NewNpc, ...] = Field(default=(), max_length=MAX_NPCS)
    bonds: tuple[Bond, ...] = Field(default=(), max_length=MAX_BONDS)
    place: str | None = Field(default=None, max_length=200)
    ideas: tuple[Idea, ...] = Field(default=(), max_length=MAX_IDEAS)

    @model_validator(mode="after")
    def _new_person_named(self) -> "Narrate":
        if self.speaks_with == "neu" and not self.npcs:
            raise ValueError("speaks_with neu demands the new person in npcs (template, name, a sentence, wants, fears)")
        return self


NARRATION = TypeAdapter(Narration)


def _within(limit: int):
    """Cut, not failed (decision 298: a line too long lost the whole call twice)."""
    return BeforeValidator(lambda v: v.strip()[:limit] if isinstance(v, str) else v)


class Depth(BaseModel):
    """Answer to the call for what a person is like (decision 372)."""

    model_config = ConfigDict(extra="ignore", frozen=True)

    wants: Annotated[str, _within(200)] = Field(min_length=1, max_length=200)
    fears: Annotated[str, _within(200)] = Field(min_length=1, max_length=200)
    lines: Annotated[str, _within(200)] = Field(min_length=1, max_length=200)
    pull: Annotated[str, _within(200)] = Field(min_length=1, max_length=200)


DEPTH = TypeAdapter(Depth)
DEPTH_FROM = 4  # after this many turns with the character a stranger becomes someone in particular (decision 372)

# Call A: description and form of each action. `record_fact` is missing, notes come with the narration.
ACTION_HELP: dict[str, tuple[str, str]] = {
    "narrate": (
        "only narrate, no effect on the rules (talk, looking around, mood); speaks_with: whom the character speaks to or"
        " deals with, an NPC ID from here, neu (a person who does not stand under “People”: then make them in npcs) or"
        " niemand (nobody); if the character pays, the amount in Pfennig in paid, else 0",
        '{"type": "narrate", "speaks_with": "niemand", "text": "…", "paid": 0, "notes": [], "npcs": [], "bonds": [],'
        ' "place": null, "ideas": []}',
    ),
    "move": ("go to a connected place", '{"type": "move", "destination_id": "…"}'),
    "examine": ("examine something here more closely, with a roll", '{"type": "examine", "page_id": "…"}'),
    "gather": ("gather something that occurs here, with a roll", '{"type": "gather", "page_id": "…"}'),
    "meet_npc": (
        "speak to a new NPC; the code rolls their values",
        '{"type": "meet_npc", "template_id": "…", "name": "First Last", "description": "short",'
        ' "wants": "a sentence", "fears": "a sentence"}',
    ),
    "talk": ("talk to an NPC here", '{"type": "talk", "npc_id": "…"}'),
    "contest": (
        "contest against an NPC here",
        '{"type": "contest", "skill_id": "…", "npc_id": "…", "duration": "…", "reason": "short", "gain": {…}, "loss": false}',
    ),
    "attempt": (
        "free attempt with a roll",
        '{"type": "attempt", "skill_id": "…", "difficulty": "…", "duration": "…", "reason": "short", "gain": {…},'
        ' "loss": false}',
    ),
    "submit_quest_items": ("hand in a quest", '{"type": "submit_quest_items", "quest_id": "…"}'),
    "give_money": (
        "give money or pay, amount in Pfennig (1 Groschen = 10, 1 Gulden = 100); npc_id only for an NPC here",
        '{"type": "give_money", "pennies": 10, "npc_id": "…" or null, "reason": "short"}',
    ),
    "sleep": ("sleep until the morning", '{"type": "sleep"}'),
    "raise_attribute": ("spend attribute points", '{"type": "raise_attribute", "attribute": "STR", "points": 1}'),
}
NARRATION_FORMAT = (
    '{"text": "…", "notes": [{"kind": "fact" or "rumor", "text": "a sentence", "subject": "subject" or null,'
    ' "source_npc_id": "NPC ID or name of a new person" or null}],'
    ' "npcs": [{"template_id": "…", "name": "First Last", "description": "a sentence", "wants": "a sentence",'
    ' "fears": "a sentence"}], "bonds": [{"npc_id": "NPC ID or name", "memory": "a sentence",'
    ' "attitude": "besser" or "schlechter" or "gleich"}], "place": "a sentence" or null,'
    ' "ideas": [{"kind": "handlung" or "rede", "text": "short"}]}'
)
HEARING_TEXT = {"note_offence": "what the character did is known to the school", "plead": "the character's defence at the hearing",
                "ask_return": "ask for a new hearing", "ask_final": "ask to sit the final examination",
                "sit_final": "what the character shows at the final examination"}
FINAL_TOLD = {  # decision 392
    "distinction": "THE EXAMINERS: passed, with distinction. The character is a finished drawer now and no student any more; bed and board are"
                   " theirs for two more weeks. Tell the verdict and who is glad of it and who is not.",
    "passed": "THE EXAMINERS: passed. The character is a finished drawer now and no student any more; bed and board are theirs for two more"
              " weeks. Tell the verdict and who is glad of it and who is not.",
    "failed": "THE EXAMINERS: not passed. The character stays a student and may try again later. Tell the verdict as plainly as it is given.",
}
VERDICTS = {  # decision 343: what the Rector decided, for the story
    "acquitted": "THE VERDICT: acquitted. The character stays a student; what people think of it is another matter.",
    "probation": "THE VERDICT: the character may be a student of Sturmfels, on probation: one more grave deed and they are out.",
    "expelled": "THE VERDICT: expelled from Sturmfels. If they were a student until now, tell the verdict, the packing, who"
                " looks away and who does not, the last ferry, and end where they step ashore outside. Their life goes on there.",
}
OFFER_TOLD = {"taken": "The character enters the service of {name}.", "declined": "The character has turned down {name}.",
              "left": "The character leaves the service of {name}.", "settled": "The character owes {name} nothing any more."}
FAILED = {"near_miss", "failure", "fumble"}
OPENING_INPUT = "(Einstieg)"  # stands in the exchange as input; the page does not show it as a player's line
OPENING_SEEDS = ("Ereignis", "NPC-Typ", "Brauch")  # what an opening is made of (decision 218)
DIFFICULTY_WORDS = ("very easy", "easy", "average", "hard", "very hard", "extreme", "legendary")
OUTCOME_TEXT = {
    "critical_success": "critical success",
    "success": "success",
    "near_miss": "near miss (counts as a failure)",
    "failure": "failure",
    "fumble": "fumble",
}


@dataclass(frozen=True)
class GmResult:
    request_id: str
    narration: str | None  # None: the narration failed, `error` says why; the same request_id adds it
    turn: TurnResult | None  # the turn of the action; None for “only narrate”
    notes: tuple[TurnResult, ...] = ()
    error: ModelError | None = None
    npcs: tuple[TurnResult, ...] = ()
    more: tuple[TurnResult, ...] = ()  # weitere Schritte desselben Zugs, in ihrer Reihenfolge
    bonds: tuple[TurnResult, ...] = ()  # memory and attitude of the NPCs (decision 197)
    place: tuple[TurnResult, ...] = ()  # place memory (decision 198)
    ideas: tuple[Idea, ...] = ()  # only shown, not stored (decision 201)
    corrections: tuple[str, ...] = ()  # what the code refused or trimmed (decision 252), shown in small print
    replayed: bool = False
    budget_warning: bool = False


@dataclass(frozen=True)
class _Choices:
    """What call A may choose: models with fixed targets and the lines that explain them."""

    adapter: TypeAdapter
    lines: tuple[str, ...]
    follow_ups: bool = False  # whether further steps are possible in `then`


@dataclass(frozen=True)
class _Exchange:
    player_id: str
    player_input: str
    turn_request_id: str | None
    narration: str | None
    chronicle: str | None


@dataclass
class _Memory:
    history: list[str] = field(default_factory=list)  # exchanges word for word, oldest first
    chronicle: list[str] = field(default_factory=list)
    days: list[str] = field(default_factory=list)  # summaries of earlier days (decision 264)
    lasting: list[str] = field(default_factory=list)
    last_narration: str = ""
    first_verbatim: int | None = None  # the oldest exchange in the history, word for word (decision 283)
    story: str = ""  # what lies before those days, retold (decision 315)
    recalled: list[str] = field(default_factory=list)  # older moments the input touches (decision 283)


class GameMaster:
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
        self.conn = conn
        self.client = client
        self.campaign_id = campaign_id
        self.player_id = player_id
        self.content = content
        self.wiki = wiki
        self.prompt = prompt if prompt is not None else load_prompt()

    @property
    def content(self) -> Content:
        """The content as it holds in this game: the written places and those grown in play (decision 289)."""
        return places.grown(self.conn, self.campaign_id, self._content)

    @content.setter
    def content(self, value: Content) -> None:
        self._content = value

    # --- opening ---

    # decision 311: what the player need not wait for (what a person is like, the day summary, the night, new
    # vectors). None: done before the reply returns, as before. A list: the jobs are left in it for `catch_up`, which
    # the web server runs beside the player's reading, before the next turn may begin.
    on_check: Callable | None = None  # decision 408: hears how a roll came out, before the story is told
    later: list[tuple[str, tuple]] | None = None  # (method, its arguments): another game master may do them

    def _aside(self, job: str, *args) -> None:
        if self.later is None:
            getattr(self, job)(*args)
        else:
            self.later.append((job, args))

    def catch_up(self) -> None:
        """Does what was left for later, in order. One failed job costs only itself: each is tried again by a later
        turn, as when its model call fails (decisions 239, 264, 285, 295)."""
        jobs, self.later = self.later or [], None
        for job, args in jobs:
            try:
                getattr(self, job)(*args)
            except Exception:
                traceback.print_exc()
        self._sync_vectors()

    def _sync_vectors(self) -> None:
        """Embeds what the turn added, so the next turn only has to embed the player's words (decision 311)."""
        embedder = self._vectors()
        if embedder is None:
            return
        try:
            vectors.sync(self.conn, embedder, self.campaign_id)
        except vectors.EmbedError:
            pass

    demanded = False  # the player said that this turn needs a roll (decision 400)

    def play(self, request_id: str, player_input: str, *, demand: bool = False) -> GmResult:
        """A free turn. Errors in call A (ModelError) change nothing; if B fails, the action stands. `demand`: the die has to fall."""
        self.demanded = demand
        day = self._status().clock.day
        result = self._play(request_id, player_input)
        self._after_turn(request_id, day, result)
        return result

    def _after_turn(self, request_id: str, day: int, result: GmResult) -> None:
        if result.replayed:
            return
        if result.narration is not None:  # decision 251: not after a failed narration
            self._aside("_deepen", request_id)
        self._aside("_end_of_day", day)

    def _end_of_day(self, day: int) -> None:
        """When a new day has begun, the one before is summed up (decision 264). A failed summary costs nothing: the
        next day's summary covers both."""
        if self._status().clock.day <= day:
            return
        try:
            days.summarize(self.conn, self.client, self.campaign_id, self.player_id, day)
            days.retell(self.conn, self.client, self.campaign_id, self.player_id)  # decision 315
        except ModelError:
            pass
        self._night()

    def _night(self) -> None:
        """Decision 295: the world takes one turn for what spreads on its own. A failed night costs nothing: the deeds
        stay unspread and the next night carries them."""
        today = self._status().clock.day
        try:
            actions = night.ask(self.conn, self.client, self.campaign_id, self.player_id, self.content, today)
        except ModelError:
            return
        for number, action in enumerate(actions or [], start=1):
            try:
                self._submit(f"night-{self.player_id}-{today}-{action.type}-{number}", action, self._status().revision, None)
            except RequestIdConflict:
                continue

    def _vector_hits(self, text: str) -> dict[int, int] | None:
        """Decision 288: the records closest in meaning to the input, after embedding what is new; None without
        vectors (no key, an error), and recall goes on with words alone. Asked once per input."""
        if text == OPENING_INPUT or not text.strip():
            return None
        cached = getattr(self, "_vector_cache", None)
        if cached is not None and cached[0] == text:
            return cached[1]
        hits = None
        if self._vectors() is not None:
            try:
                # a long backlog (an older save) is embedded beside the reading, not before the turn (decision 311)
                vectors.sync(self.conn, self._embedder, self.campaign_id,
                             vectors.PER_TURN if self.later is None else vectors.BATCH)
                hits = vectors.rank(self.conn, self._embedder, self.campaign_id, self.player_id, text)
            except vectors.EmbedError:
                hits = None
        self._vector_cache = (text, hits)
        return hits

    def _vectors(self) -> vectors.Embedder | None:
        if not hasattr(self, "_embedder"):
            self._embedder = vectors.embedder_for(self.client)
        return self._embedder

    def roll(self, request_id: str, value: int | SubmitRoll) -> GmResult:
        """The player enters their d20, and how they go about it (decision 389); without call A. A rejected roll is not narrated."""
        day = self._status().clock.day
        result = self._roll(request_id, value if isinstance(value, SubmitRoll) else SubmitRoll(value=value))
        self._after_turn(request_id, day, result)
        return result

    def _deepen(self, request_id: str) -> None:
        """Whoever the character keeps having to do with stops being a stranger (decision 372): wishes, fears, lines and
        pull in a small call of its own, from what they are and what happened between them, as the turn `<id>/g1`. At most
        one person per turn; if the call fails, the next turn tries."""
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        npc = next((n for n in seen.npcs if not n.wants and not n.fears
                    and encounters(self.conn, self.campaign_id, n.npc_id) >= DEPTH_FROM), None)
        if npc is None:
            return
        past = f" So far between them and the character: {' '.join(npc.memories)}" if npc.memories else ""
        origin = f" From {npc.origin}." if npc.origin else ""
        task = (
            f"# Task depth\n{npc.name} ({npc.template_title}) in {seen.name}: {npc.description}.{origin} {npc.edges}{past}\n"
            "The character has met this person a few times. Say in plain words what this ordinary person is like, fitting"
            " their trade, where they come from and what happened. Everyday things: money, family, work, rest, being taken"
            " seriously. No secret, no destiny, nothing that is about the character unless it grew from what happened."
            ' Answer with {"wants": "one short sentence", "fears": "one short sentence", "lines": "what they will not stand'
            ' for, and what they do then", "pull": "what they like in people and what puts them off"}'
        )
        try:  # the turn stands already; an error here must never break it
            reply = self.client.request([{"role": "system", "content": self.prompt}, {"role": "user", "content": task}],
                                        DEPTH, schema_name="depth")
            depth = reply.value
            self._submit(f"{request_id}/g1", DeepenNpc(
                npc_id=npc.npc_id, wants=_clean(depth.wants)[:200], fears=_clean(depth.fears)[:200],
                lines=_clean(depth.lines)[:200], pull=_clean(depth.pull)[:200]), self._status().revision, None)
        except ModelError:
            return
        except Exception:  # ponytail: only to the server's output; an entry in the log of its own, should it happen more often
            traceback.print_exc()

    def _play(self, request_id: str, player_input: str) -> GmResult:
        text = _check_input(player_input)
        stored = self._stored(request_id, text)
        if stored is not None and stored.narration is not None:
            return self._replay(request_id, stored)
        if stored is not None:
            turn = self._replay_turn(stored.turn_request_id)
            return self._narrate(request_id, text, turn, recorded=True, more=self._follow_ups(request_id))

        action, more, skipped = self._earlier_action(request_id), [], []
        if action is None:
            memory = self._memory()
            built = self._context(text, memory.last_narration)
            revision = self._status().revision
            choices = self._choices(built)
            reply = self.client.request(self._messages_a(built, memory, choices, text), choices.adapter, schema_name="aktion")
            choice, then = reply.value.action, list(getattr(reply.value, "then", ()))
            if isinstance(choice, Narrate) and then:
                choice, then = then[0], then[1:]  # call B narrates anyway, the steps count
            if isinstance(choice, Narrate):
                narration = _clean(choice.text)
                self._record(request_id, text, None, narration, None)
                paid = ()
                if choice.paid:  # as a further step `/b`, so that a repeat and the history know it
                    payment = GiveMoney(pennies=choice.paid, reason="as narrated")
                    paid = (self._submit_step(request_id, FOLLOW_UPS[0], payment, self._status().revision, None),)
                    if paid[0].status == "rejected":  # decision 251: the story must not claim a payment that failed
                        narration = self._amend(request_id, f"(Not paid: {paid[0].message})")
                npcs, names = self._submit_npcs(request_id, choice.npcs)
                notes = self._submit_notes(request_id, choice.notes, names)
                bonds = self._submit_bonds(request_id, choice.bonds, [], names)
                place = self._submit_place(request_id, choice.place)
                return GmResult(
                    request_id, narration, None, notes, budget_warning=reply.budget_warning, npcs=npcs, bonds=bonds,
                    place=place, ideas=_ideas(choice.ideas), more=paid,
                )
            action = ACTIONS.validate_python(choice.model_dump())
            manifest = built.manifest() | {"history": len(memory.history), "chronicle": len(memory.chronicle),
                                           "recalled": len(memory.recalled)}
            turn = self._submit_step(request_id, "a", action, revision, manifest)
            more, skipped = self._submit_more(request_id, turn, [ACTIONS.validate_python(t.model_dump()) for t in then])
        else:
            # repeat after a crash: the first step stands; further ones that stood count, the rest is dropped
            turn = self._submit_step(request_id, "a", action, self._status().revision, None)
            more = self._follow_ups(request_id)
        return self._narrate(request_id, text, turn, recorded=False, action=action, more=more, skipped=skipped)

    def _roll(self, request_id: str, action: SubmitRoll) -> GmResult:
        text = approach.line(action)
        stored = self._stored(request_id, text)
        if stored is not None and stored.narration is not None:
            return self._replay(request_id, stored)
        if stored is not None:
            return self._narrate(request_id, text, self._replay_turn(stored.turn_request_id), recorded=True)
        status = self._status()
        probe = status.open_roll.reason if status.open_roll else None
        against = status.open_roll.npc_roll.npc_id if status.open_roll and status.open_roll.npc_roll else None
        turn = self._submit_step(request_id, "a", action, status.revision, None)
        if turn.status == "rejected":
            return GmResult(request_id, None, turn)
        confession = self._confess(request_id, against) if turn.check and turn.check.outcome in SUCCESS else None
        return self._narrate(request_id, text, turn, recorded=False, action=action, probe=probe, confession=confession)

    def _confess(self, request_id: str, npc_id: str | None) -> str | None:
        """After a contest won against an NPC with a secret they confess it (decision 239): the code records
        it as a fact of the character (`<id>/s1`) and hands it to call B. If the character knows it already, nothing."""
        row = self.conn.execute(
            "SELECT name, secret FROM npc WHERE campaign_id = ? AND npc_id = ?", (self.campaign_id, npc_id or "")
        ).fetchone()
        if row is None or not row["secret"]:
            return None
        if any(fact.text == row["secret"] for fact in queries.facts(self.conn, campaign_id=self.campaign_id, player_id=self.player_id)):
            return None
        note = RecordFact(kind="fact", text=row["secret"], subject=npc_id, source_npc_id=npc_id)
        try:
            self._submit(f"{request_id}/s1", note, self._status().revision, None)
        except RequestIdConflict:
            pass
        return f"{row['name']} now gives away the secret: {row['secret']} Tell how it comes out."

    # --- Aufruf B ---

    def _narrate(
        self,
        request_id: str,
        text: str,
        turn: TurnResult,
        *,
        recorded: bool,
        action: Action | None = None,
        more: list[tuple[Action, TurnResult]] = (),
        skipped: list[Action] = (),
        probe: str | None = None,
        confession: str | None = None,
    ) -> GmResult:
        action = action or stored_action(self.conn, self.campaign_id, turn.request_id)
        steps = [(action, turn), *more]
        if not recorded:
            self._record(request_id, text, turn.request_id, None, self._chronicle_line(steps))
        later = tuple(result for _, result in more)
        opened = next((e for e in steps[-1][1].effects if e.type == "open_roll"), None)
        if steps[-1][1].status == "awaiting_roll" and opened is not None:
            # Before the roll the code narrates, not the model: it gave the outcome away in spite of rule 8 (decision 233).
            narration = f"{t('announce')} {opened.reason}. {t('announce_end')}"
            self._write(lambda: apply.set_narration(
                self.conn, campaign_id=self.campaign_id, request_id=request_id, narration=narration
            ))
            return GmResult(request_id, narration, turn, more=later)
        memory = self._memory(exclude=request_id)
        built = self._context(text, memory.last_narration)
        result = self.describe(action, turn, more=more, skipped=skipped)
        if isinstance(action, SubmitRoll) and probe:
            result = [f"Roll for: {probe}. Tell the run-up and the outcome together.", *result]
        result += [confession] if confession else []
        messages = self._messages_b(built, memory, text, result)
        try:
            reply = self.client.request(messages, NARRATION, schema_name="erzaehlung")
        except ModelError as error:
            return GmResult(request_id, None, turn, error=error, more=later)
        narration = _clean(reply.value.text)
        self._write(lambda: apply.set_narration(
            self.conn, campaign_id=self.campaign_id, request_id=request_id, narration=narration
        ))
        npcs, names = self._submit_npcs(request_id, reply.value.npcs)
        # After a failure the character learns nothing about it (rule 9, decision 219): no notes.
        failed = any(result.check is not None and result.check.outcome in FAILED for _, result in steps)
        notes = () if failed else self._submit_notes(request_id, reply.value.notes, names)
        bonds = self._submit_bonds(request_id, reply.value.bonds, steps, names)
        place = self._submit_place(request_id, reply.value.place)
        return GmResult(
            request_id, narration, turn, notes, budget_warning=reply.budget_warning, npcs=npcs, more=later, bonds=bonds,
            place=place, ideas=_ideas(reply.value.ideas),
        )

    # --- opening ---

    def opening(self, request_id: str, rng: random.Random | None = None) -> GmResult:
        """Opening for a new character (decision 218): a scene from what occurs here that demands a
        decision at once. Only narration, notes and new people; no action, no time."""
        stored = self._stored(request_id, OPENING_INPUT)
        if stored is not None and stored.narration is not None:
            return self._replay(request_id, stored)
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        rng = rng or random.Random()
        seeds = [t.title for t in seen.things if t.type in OPENING_SEEDS]
        seed = ", and ".join(rng.sample(seeds, min(2, len(seeds)))) or seen.name
        built = self._context(OPENING_INPUT, "")
        task = [
            "# Task: opening",
            f"The character has just arrived; the game begins. The scene is set exactly here: {seen.name}"
            f"{' (indoors)' if self.content.locations[seen.location_id].indoors else ''}, not outside it and not"
            f" elsewhere. Open around: {seed}.",
            "Put the character at once into a situation that demands a decision now: someone asks, threatens, offers"
            " or something happens before their eyes. Name no options; end with the situation open.",
            "Answer with " + NARRATION_FORMAT,
            *self._npc_lines(built),
        ]
        reply = self.client.request(self._messages(built, _Memory(), OPENING_INPUT, task), NARRATION, schema_name="einstieg")
        narration = _clean(reply.value.text)
        self._record(request_id, OPENING_INPUT, None, narration, None)
        npcs, names = self._submit_npcs(request_id, reply.value.npcs)
        notes = self._submit_notes(request_id, reply.value.notes, names)
        return GmResult(
            request_id, narration, None, notes, budget_warning=reply.budget_warning, npcs=npcs, ideas=_ideas(reply.value.ideas)
        )

    # --- turns ---

    def _submit_step(self, request_id: str, letter: str, action: Action, revision: int, manifest: dict | None) -> TurnResult:
        """One step as the turn `<id>/a` (`/b`, `/c`). Stale revision: once more as `<id>/a2`, without the model."""
        result = self._submit(f"{request_id}/{letter}", action, revision, manifest)
        if result.reject_code == "stale_revision":
            result = self._submit(f"{request_id}/{letter}2", action, self._status().revision, manifest)
        return result

    def _submit_more(
        self, request_id: str, previous: TurnResult, actions: list[Action]
    ) -> tuple[list[tuple[Action, TurnResult]], list[Action]]:
        """Further steps one after the other (decision 225). After a rejection or an open roll the rest is dropped;
        returns the steps carried out and the actions dropped."""
        steps = []
        for letter, action in zip(FOLLOW_UPS, actions):
            if previous.status != "accepted":
                break
            previous = self._submit_step(request_id, letter, action, self._status().revision, None)
            steps.append((action, previous))
        return steps, actions[len(steps):]

    def _follow_ups(self, request_id: str) -> list[tuple[Action, TurnResult]]:
        """The further steps stored for this turn already, as a repeat without new effect."""
        steps = []
        for turn_id in follow_up_ids(self.conn, self.campaign_id, request_id):
            action = stored_action(self.conn, self.campaign_id, turn_id)
            steps.append((action, self._submit(turn_id, action, self._status().revision, None)))
        return steps

    def _submit_npcs(self, request_id: str, npcs: tuple[NewNpc, ...]) -> tuple[tuple[TurnResult, ...], dict[str, str]]:
        """One turn `introduce_npc` per new person, before the notes; a rejected one is dropped alone.
        Also returns which name became which NPC ID, so that notes can name them as a source."""
        results, names = [], {}
        for number, npc in enumerate(npcs, start=1):
            action = IntroduceNpc(
                template_id=npc.template_id, name=_clean(npc.name), description=_clean(npc.description),
                wants=_clean(npc.wants), fears=_clean(npc.fears),
            )
            try:
                result = self._submit(f"{request_id}/p{number}", action, self._status().revision, None)
            except RequestIdConflict:
                continue  # after a crash another person came under this ID; the stored one counts
            if result.status == "rejected":
                continue
            results.append(result)
            for effect in result.effects:
                if effect.type == "create_npc":
                    names |= {npc.name: effect.npc_id, slug(npc.name): effect.npc_id}
        return tuple(results), names

    def _submit_bonds(
        self, request_id: str, bonds: tuple[Bond, ...], steps: list[tuple[Action, TurnResult]], names: dict[str, str]
    ) -> tuple[TurnResult, ...]:
        """Memory and attitude per NPC as the turn `<id>/h1` (decision 197). Better only after a roll won
        in this turn or a gift to this very NPC; worse always works; one step at most."""
        accepted = [result for _, result in steps if result.status == "accepted"]
        succeeded = any(result.check is not None and result.check.outcome in SUCCESS for result in accepted)
        results = []
        for number, bond in enumerate(bonds, start=1):
            npc_id = self._npc_id(bond.npc_id, names)
            gift = any(e.type == "pay_money" and e.npc_id == npc_id for result in accepted for e in result.effects)
            step = {"besser": 1 if succeeded or gift else 0, "schlechter": -1}.get(bond.attitude, 0)
            action = RememberNpc(npc_id=npc_id, text=_clean(bond.memory)[:200], step=step)
            try:
                result = self._submit(f"{request_id}/h{number}", action, self._status().revision, None)
            except RequestIdConflict:
                continue
            if result.status != "rejected":
                results.append(result)
        return tuple(results)

    def _submit_place(self, request_id: str, text: str | None) -> tuple[TurnResult, ...]:
        """A sentence into the place memory as `<id>/o1` (decision 198). After “only narrate” too: a table
        kicked over needs no roll. While a roll is open the code rejects it, the outcome is still to come."""
        if not text or not text.strip():
            return ()
        try:
            result = self._submit(f"{request_id}/o1", NotePlace(text=_clean(text)[:200]), self._status().revision, None)
        except RequestIdConflict:
            return ()
        return () if result.status == "rejected" else (result,)

    def _submit_notes(
        self, request_id: str, notes: tuple[Note, ...], names: dict[str, str] | None = None
    ) -> tuple[TurnResult, ...]:
        """One turn per note after the main turn; a rejected one is dropped alone."""
        results = []
        for number, note in enumerate(notes, start=1):
            if self._status().open_roll:
                break  # while a roll is open the player rolls, notes do not wait
            subject = _clean(note.subject) if note.subject else None
            source = self._npc_id(note.source_npc_id, names or {}) if note.source_npc_id else None
            action = RecordFact(kind=note.kind, text=_clean(note.text), subject=subject or None, source_npc_id=source)
            try:
                results.append(self._submit(f"{request_id}/n{number}", action, self._status().revision, None))
            except RequestIdConflict:
                continue  # after a crash another note came under this ID; the stored one counts
        return tuple(r for r in results if r.status != "rejected")

    def _submit(self, request_id: str, action: Action, revision: int, manifest: dict | None) -> TurnResult:
        return submit_turn(
            self.conn,
            campaign_id=self.campaign_id,
            player_id=self.player_id,
            request_id=request_id,
            expected_revision=revision,
            action=action,
            content=self.content,
            wiki=self.wiki,
            context=manifest,
        )

    def _earlier_action(self, request_id: str) -> Action | None:
        """If the turn for this request_id stands already (a crash before the exchange), its action counts, without the model."""
        for suffix in ("/a2", "/a"):
            action = stored_action(self.conn, self.campaign_id, request_id + suffix)
            if action is not None:
                return action
        return None

    def _replay_turn(self, turn_request_id: str | None) -> TurnResult:
        action = stored_action(self.conn, self.campaign_id, turn_request_id or "")
        if action is None:
            raise RuntimeError(f"Spielzug {turn_request_id!r} fehlt")
        return self._submit(turn_request_id, action, self._status().revision, None)

    def _replay(self, request_id: str, stored: _Exchange) -> GmResult:
        turn = self._replay_turn(stored.turn_request_id) if stored.turn_request_id else None
        notes = []
        for number in range(1, MAX_NOTES + 1):
            note = stored_action(self.conn, self.campaign_id, f"{request_id}/n{number}")
            if note is not None:
                notes.append(self._submit(f"{request_id}/n{number}", note, 0, None))
        accepted = tuple(n for n in notes if n.status != "rejected")
        npcs = []
        for number in range(1, MAX_NPCS + 1):
            npc = stored_action(self.conn, self.campaign_id, f"{request_id}/p{number}")
            if npc is not None:
                npcs.append(self._submit(f"{request_id}/p{number}", npc, 0, None))
        known = tuple(n for n in npcs if n.status != "rejected")
        later = tuple(result for _, result in self._follow_ups(request_id))
        extra = {}
        for field_name, ids in (("bonds", [f"h{n}" for n in range(1, MAX_BONDS + 1)]), ("place", ["o1"])):
            found = []
            for suffix in ids:
                stored_step = stored_action(self.conn, self.campaign_id, f"{request_id}/{suffix}")
                if stored_step is not None:
                    found.append(self._submit(f"{request_id}/{suffix}", stored_step, 0, None))
            extra[field_name] = tuple(r for r in found if r.status != "rejected")
        return GmResult(request_id, stored.narration, turn, accepted, replayed=True, npcs=known, more=later, **extra)

    # --- memory ---

    def _stored(self, request_id: str, text: str) -> _Exchange | None:
        row = self.conn.execute(
            "SELECT player_id, player_input, turn_request_id, narration, chronicle FROM exchange"
            " WHERE campaign_id = ? AND request_id = ?",
            (self.campaign_id, request_id),
        ).fetchone()
        if row is None:
            return None
        stored = _Exchange(*row)
        if stored.player_id != self.player_id or stored.player_input != text:
            raise RequestIdConflict(request_id)
        return stored

    def _record(self, request_id: str, text: str, turn_request_id: str | None, narration: str | None, chronicle: str | None) -> None:
        self._write(lambda: apply.record_exchange(
            self.conn,
            campaign_id=self.campaign_id,
            request_id=request_id,
            player_id=self.player_id,
            player_input=text,
            turn_request_id=turn_request_id,
            narration=narration,
            chronicle=chronicle,
        ))

    def _amend(self, request_id: str, note: str) -> str:
        """Appends a code-written correction to a stored narration; returns the new narration."""
        self._write(lambda: apply.amend_narration(self.conn, campaign_id=self.campaign_id, request_id=request_id, note=note))
        row = self.conn.execute(
            "SELECT narration FROM exchange WHERE campaign_id = ? AND request_id = ?", (self.campaign_id, request_id)
        ).fetchone()
        return row["narration"]

    def _write(self, write: Callable[[], None]) -> None:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            write()
            self.conn.execute("COMMIT")
        except BaseException:
            self.conn.execute("ROLLBACK")
            raise

    def _memory(self, exclude: str | None = None) -> _Memory:
        """The last exchanges word for word (at most HISTORY_EXCHANGES and HISTORY_BUDGET), before them the chronicle."""
        summed = days.recall(self.conn, self.campaign_id, self.player_id)
        rows = self.conn.execute(
            "SELECT exchange_id, request_id, player_input, narration, chronicle, corrections FROM exchange"
            " WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC",
            (self.campaign_id, self.player_id),
        ).fetchall()
        rows = [row for row in rows if row["request_id"] != exclude]
        memory = _Memory(days=summed.days, lasting=summed.lasting, story=summed.story)
        remaining, verbatim = HISTORY_BUDGET, 0
        older = []
        for index, row in enumerate(rows):
            if row["narration"] is None:
                older.append(row)
                continue
            # an older story teaches no bad form of speech (decision 312)
            entry = f"Player: {row['player_input']}\nGame master: {speech.tidy(row['narration'])}"
            if row["corrections"]:  # decision 252: what did not happen stays next to the story that claimed it
                entry += "\nCorrections (did not happen): " + " / ".join(row["corrections"].splitlines())
            if verbatim < HISTORY_EXCHANGES and context.estimate_tokens(entry) <= remaining:
                memory.history.insert(0, entry)
                memory.first_verbatim = row["exchange_id"]
                remaining -= context.estimate_tokens(entry)
                verbatim += 1
                if not memory.last_narration:
                    memory.last_narration = row["narration"]
            else:
                older += rows[index:]
                break
        remaining = CHRONICLE_BUDGET
        for row in older:
            line = row["chronicle"]
            if not line:
                continue
            if row["exchange_id"] <= summed.upto:  # a day summary covers it (decision 264)
                break
            if context.estimate_tokens(line) > remaining:
                break
            memory.chronicle.insert(0, line)
            remaining -= context.estimate_tokens(line)
        return memory

    # --- context and messages ---

    def _status(self) -> queries.StatusResult:
        return queries.status(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content)

    def _context(self, text: str, narration: str) -> context.TurnContext:
        return context.build_context(
            self.conn,
            campaign_id=self.campaign_id,
            player_id=self.player_id,
            content=self.content,
            wiki=self.wiki,
            player_input=text,
            narration=narration,
        )

    def _messages_a(self, built: context.TurnContext, memory: _Memory, choices: _Choices, text: str) -> list[dict[str, str]]:
        # Playtest: if the history told the character outside already, “go” was only narrated (decision 222).
        here = self._status().location_name
        task = [
            "# Task A",
            f"By the code the character is here now: {here}. What the narration says so far counts only if it fits the"
            " code. If they want to go to another place, choose move.",
            "Choose exactly one action. Answer with {\"action\": …}, the inside in the form given under “Actions”.",
        ]
        if choices.follow_ups:
            task.append(
                f"If the input has several steps (first go, then talk), the further ones stand in \"then\", at most"
                f" {len(FOLLOW_UPS)}, in their order and in the same form; else \"then\": []."
            )
        return self._messages(built, memory, text, ["# Actions", *choices.lines, "", *task])

    def _messages_b(self, built: context.TurnContext, memory: _Memory, text: str, result: list[str]) -> list[dict[str, str]]:
        task = [
            "# Task B",
            "Tell the result. Answer with " + NARRATION_FORMAT,
            *self._npc_lines(built),
        ]
        return self._messages(built, memory, text, ["# The code's result", *result, "", *task])

    def _npc_lines(self, built: context.TurnContext) -> list[str]:
        """NPCs known here and the templates for new people (decision 217)."""
        npcs = [item.key.removeprefix("npc:") for item in built.items if item.section == "leute"]
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())
        templates = [
            f"{p.page_id} = {p.title}" for p in world.pages.values() if p.game.template is not None and p.status != "deprecated"
        ]
        lines = ["NPC IDs here: " + ", ".join(npcs)] if npcs else []
        return lines + ["Templates for npcs: " + ", ".join(templates)]

    def _messages(self, built: context.TurnContext, memory: _Memory, text: str, tail: list[str]) -> list[dict[str, str]]:
        parts = []
        if memory.lasting:
            parts += ["# What stays with the character", *(f"- {line}" for line in memory.lasting), ""]
        if memory.story:  # decision 315
            parts += ["# The story so far, in short", memory.story, ""]
        if memory.days:
            parts += ["# Earlier days", *(f"- {line}" for line in memory.days), ""]
        if memory.chronicle:
            parts += ["# Chronicle", *(f"- {line}" for line in memory.chronicle), ""]
        rendered = built.render(actions=False)
        memory.recalled = [hit.line() for hit in recall.recall(
            self.conn, self.campaign_id, self.player_id, text, start_minute=self.content.start_minute_of_day,
            before_exchange=memory.first_verbatim, seen="\n".join([*parts, *memory.history, rendered]),
            vector=self._vector_hits(text))]
        if memory.recalled:  # decision 283
            parts += ["# Remembered (older moments the player's words touch; they happened as written)",
                      *(f"- {line}" for line in memory.recalled), ""]
        if memory.history:
            parts += ["# So far", "\n\n".join(memory.history), ""]
        parts += [rendered, "", "# Player input", text, "", *tail]
        return [{"role": "system", "content": self.prompt}, {"role": "user", "content": "\n".join(parts)}]

    def _choices(self, built: context.TurnContext) -> _Choices:
        """The allowed actions with fixed targets (decision 142): a wrong target is an invalid answer."""
        status = self._status()
        seen = queries.look(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki)
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())
        exits = {e.location_id: e.name for e in seen.exits}
        npcs = {n.npc_id: n.name for n in seen.npcs}
        here = {page_id: page.title for page_id, page in pages_here(world, self.content, seen.location_id).items()}
        gatherable = {t.page_id: t.title for t in seen.things if t.gatherable}
        templates = {p.page_id: p.title for p in world.pages.values() if p.game.template is not None and p.status != "deprecated"}
        skills = {key: skill.name for key, skill in rules.SKILLS.items()}
        countered = {key: skills[key] for key in rules.CONTEST_PAIRS if key in skills}
        quests = {q: q for q, state in status.quests.items() if state == "active"}

        plans: dict[str, tuple[type[BaseModel], dict[str, dict[str, str]]]] = {
            "narrate": (Narrate, {"speaks_with": {"niemand": "niemand", "neu": "neu"} | npcs}),
            "move": (Move, {"destination_id": exits}),
            "examine": (Examine, {"page_id": here}),
            "gather": (Gather, {"page_id": gatherable}),
            "meet_npc": (MeetNpc, {"template_id": templates}),
            "talk": (Talk, {"npc_id": npcs}),
            "contest": (Contest, {"skill_id": countered, "npc_id": npcs}),
            "attempt": (AttemptAction, {"skill_id": skills}),
            "submit_quest_items": (SubmitQuestItems, {"quest_id": quests}),
            "sleep": (Sleep, {}),
            "raise_attribute": (RaiseAttribute, {}),
            "give_money": (GiveMoney, {}),
        }
        models, lines = [], []
        for name in built.actions:
            if name not in plans:
                continue  # record_fact comes with the narration; the model never chose pages and scarcity (237)
            model, targets = plans[name]
            if any(not values for values in targets.values()):
                continue
            if name == "give_money":  # the NPC is optional: only one from here or none
                model = create_model(model.__name__, __base__=model, npc_id=(Literal[tuple(npcs)] | None if npcs else None, None))
            if name in ("attempt", "contest"):  # stake (decision 231): the source is only an NPC here or a find
                gain = create_model("Gain", __base__=Gain, source=(Literal[(*npcs, FUND)], ...))
                # required in the schema and without null: with null the model never chose a win (measured, decision 231)
                model = create_model(model.__name__, __base__=model, gain=(gain, None))
            models.append(_narrow(model, {key: tuple(values) for key, values in targets.items()}))
            text, form = ACTION_HELP[name]
            lines.append(f"- {name}: {text}. {form}")
            if name == "give_money" and npcs:
                lines.append("  npc_id: " + ", ".join(f"{k} = {v}" for k, v in npcs.items()))
            for key, values in targets.items():
                lines.append(f"  {key}: " + ", ".join(v if k == v else f"{k} = {v}" for k, v in values.items()))
        used = {m.model_fields["type"].default for m in models}
        if used & {"attempt", "contest"}:
            lines += [
                "Values:", "  duration: moment, hour, half_day",
                '  gain: what success brings, {"kind": "nichts", "geld" or "ware", "source": "NPC ID here" or "fund"'
                ' (ownerless), "item": null or "ware", "pennies": 0}. The code sets the amount by tier and'
                " source; pennies is only an upper limit. loss: true if a failure costs money.",
            ]
        if "attempt" in used:
            lines.append("  difficulty: " + ", ".join(
                f"{key} {word} (DC {d.dc})" for (key, d), word in zip(rules.DIFFICULTIES.items(), DIFFICULTY_WORDS)
            ))
        union = models[0] if len(models) == 1 else Annotated[Union[tuple(models)], Field(discriminator="type")]
        # Further steps (decision 225): the same actions without narrate; going may name any place of the content,
        # the code checks whether it is connected then. ponytail: all places in the schema; with many places only the known ones.
        places = {key: location.name for key, location in self.content.locations.items()}
        later = [
            _narrow(Move, {"destination_id": tuple(places)}) if m.model_fields["type"].default == "move" else m
            for m in models if m.model_fields["type"].default != "narrate"
        ]
        fields: dict = {"action": (union, ...)}
        if later:
            step = later[0] if len(later) == 1 else Annotated[Union[tuple(later)], Field(discriminator="type")]
            fields["then"] = (list[step], Field(default_factory=list, max_length=len(FOLLOW_UPS)))
            if "move" in used:
                lines.append("  then.move.destination_id: " + ", ".join(f"{k} = {v}" for k, v in places.items()))
        decision = create_model("Entscheidung", __config__=_STRICT, **fields)
        return _Choices(TypeAdapter(decision), tuple(lines), follow_ups=bool(later))

    # --- the result in words ---

    def describe(
        self,
        action: Action | None,
        turn: TurnResult,
        *,
        more: list[tuple[Action, TurnResult]] = (),
        skipped: list[Action] = (),
    ) -> list[str]:
        """The code's result for call B, step by step. Only what the character sees: no values of NPCs,
        no levels of knowledge they have not learned."""
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())

        def title(page_id: str) -> str:
            page = world.pages.get(self.content.page_id(page_id))
            return page.title if page else self.content.titles.get(page_id, page_id)

        lines: list[str] = []
        minutes = 0
        for number, (step_action, step) in enumerate([(action, turn), *more]):
            label = "Chosen action" if number == 0 else "Then"
            lines += [f"{label}: {self._action_text(step_action, title)}"] if step_action else []
            if step.status == "rejected":
                lines.append(f"Rejected: {step.message}")
                break
            lines += self._effect_lines(step, title, world)
            minutes += sum(e.minutes for e in step.effects if e.type == "advance_time")
        lines += [f"Not carried out: {self._action_text(a, title)}" for a in skipped]
        if any(result.status == "rejected" for result in [turn, *(r for _, r in more)]):
            return lines  # as before: no time line after a rejection
        clock = self._status().clock
        lines.append((f"Took {minutes} min. " if minutes else "") + f"Now: Day {clock.day}, {clock.time}")
        return lines

    def _effect_lines(self, turn: TurnResult, title: Callable[[str], str], world: Wiki) -> list[str]:
        """Roll and consequences of an accepted turn in words."""
        lines: list[str] = []
        if turn.check:
            c = turn.check
            if c.die is None:  # decision 252
                lines.append(f"Routine, no roll: {OUTCOME_TEXT[c.outcome]}")
            else:
                lines.append(f"Roll: d20 {c.die} {c.bonus:+d} = {c.total} against DC {c.dc}: {OUTCOME_TEXT[c.outcome]}")
            lines += approach.told(c.way, c.outcome, c.charge)
            if c.outcome in FAILED:
                lines.append("The character gains nothing by it; no notes.")
        for effect in turn.effects:
            match effect.type:
                case "set_realms":  # decision 388
                    lines += effect.said
                case "enter_location":
                    lines.append(f"Arrived: {self.content.locations[effect.location_id].name}")
                case "add_items":
                    lines.append(f"Gained: {effect.quantity} {title(effect.item_id)}")
                case "remove_items":
                    lines.append(f"Handed over: {effect.quantity} {title(effect.item_id)}")
                case "lose_keepsake":  # decision 397
                    lines.append(f"Handed over: {effect.item}")
                case "set_follows":  # decision 252
                    who = self._npc_names().get(effect.npc_id, effect.npc_id)
                    lines.append(f"Now with the character: {who}" if effect.follows else f"No longer along: {who}")
                case "move_npc" if any(e.type == "enter_location" for e in turn.effects):  # a companion, not the timetable
                    lines.append(f"Comes along: {self._npc_names().get(effect.npc_id, effect.npc_id)}")
                case "set_circle":  # decision 254
                    lines.append(f"Circle: {self.content.circles[effect.circle_id].name}")
                case "add_money" if not any(line.startswith("Received: ") for line in lines):
                    # a critical success brings money in two parts; the sum is narrated (decision 231)
                    total = sum(e.pennies for e in turn.effects if e.type == "add_money")
                    lines.append(f"Received: {rules.format_money(total)}")
                case "pay_money":
                    to = self._npc_names().get(effect.npc_id or "")
                    lines.append(f"Paid: {rules.format_money(effect.pennies)}" + (f" to {to}" if to else ""))
                case "take_from_npc" if not any(line.startswith("It comes from") for line in lines):
                    lines.append(f"It comes from {self._npc_names().get(effect.npc_id, effect.npc_id)}.")
                case "set_quest_status" if effect.status == "completed":
                    lines.append(f"Quest done: {effect.quest_id}")
                case "learn_knowledge":
                    page = world.pages.get(effect.page_id)
                    stage = next((s.text for s in (page.game.knowledge if page else ())
                                  if (s.skill, s.difficulty) == (effect.skill_id, effect.difficulty)), None)
                    if stage:
                        lines.append(f"The character learns about {title(effect.page_id)}: {stage}")
                case "create_npc":
                    lines.append(f"New: {effect.name} ({title(effect.template_id)}), {effect.description}")
                case "day_change":
                    mine = next((p for p in effect.players if p.player_id == self.player_id), None)
                    food = "" if mine is None else (
                        " Ate a ration." if mine.ate else f" No ration: {rules.HUNGER_NAMES[mine.hunger]}."
                    )
                    lines.append(f"Midnight: Day {effect.day}, weather: {effect.weather}.{food}")
                    lines += drift.word_to_the_ruler(self.conn, self.campaign_id, self._status().name, effect.world)
                    lines += [f"A letter from {name} has come for the character."  # decision 392
                              for name in graduation.arrived(self.conn, self.campaign_id, self.player_id, effect.day)]
                case "wear":  # decision 389
                    lines.append("Giving everything has worn the character out.")
                case "rest":
                    lines.append("Slept." + (f" Still {rules.EXHAUSTION_NAMES[effect.debt]}." if effect.debt else " Rested."))
                case "add_scarcity":
                    lines.append(f"{title(effect.page_id)} is {'scarce' if effect.level == 'scarce' else 'gone'} here.")
                case "create_campaign_page" if effect.template != rules.WARE_TEMPLATE:
                    lines.append(f"New knowledge: {effect.title}")
                case "adjust_skill" if effect.points:
                    lines.append(f"{rules.SKILLS[effect.skill_id].name} rises by {effect.points}.")
                case "grant_attribute_points":
                    lines.append(f"Level up: +{effect.points} attribute point")
                case "adjust_attribute":
                    lines.append(f"{rules.ATTRIBUTE_NAMES[effect.attribute]} rises by {effect.points}.")
                case "set_charge" if turn.check is not None or any(e.type == "set_burn" for e in turn.effects):
                    lines.append(f"Charge left: {effect.charge}")  # decision 255; a night's refill needs no line
                case "set_burn" if effect.label and effect.label != "the burn has passed":
                    lines.append(f"Storm-burn: {effect.label}")
                case "lower_attribute":
                    lines.append(f"{rules.ATTRIBUTE_NAMES[effect.attribute]} falls by {effect.points}, for good.")
                case "add_formula":
                    lines.append(f"Learned the formula {rules.FORMULAS[effect.formula_id].name}.")
                case "award_points":  # decision 256
                    circle = self.content.circles[effect.circle_id].name
                    lines.append(f"Circle points: {effect.points:+d} for {circle}" + (f", {effect.reason}" if effect.reason else ""))
                case "unlock":
                    lines.append(f"Open now: {self.content.locations[effect.location_id].name}")
                case "add_appointment":  # decision 265
                    place = self.content.locations[effect.location_id].name
                    lines.append(f"{effect.kind.capitalize() if effect.kind != 'meeting' else 'Appointment'}: day {effect.day},"
                                 f" {effect.start // 60:02d}:{effect.start % 60:02d}, {place}")
                case "set_appointment":
                    lines.append(f"{'Kept' if effect.status == 'kept' else 'Missed'}: {effect.what}")
                case "close_charges":  # decision 343
                    lines.append(VERDICTS[effect.verdict])
                case "close_final" if effect == [e for e in turn.effects if e.type == "close_final"][-1]:  # decision 392: the last one counts
                    lines.append(FINAL_TOLD[effect.result])
                case "set_offer":
                    lines.append(OFFER_TOLD[effect.status].format(name=graduation.name_of(self.conn, self.campaign_id, effect.offer_id)))
                case "set_duel":  # decision 268
                    who = self._npc_names().get(effect.npc_id, effect.npc_id)
                    lines.append(self._duel_told(effect, who, turn.check))
                case "set_demerits" if effect.demerits and self.content.detention is not None:
                    lines.append(f"Demerits: {effect.demerits} of {self.content.detention.demerits}")
                case "adjust_formula" if effect.points:
                    lines.append(f"{rules.FORMULAS[effect.formula_id].name} mastery rises by {effect.points}.")
        return lines

    def _duel_told(self, effect, who: str, check) -> str:
        """The duel's score as the storyteller hears it: who took the exchange, and at the end that it is over and who won. With
        the bare numbers the story read them out, and the beaten character fought on (measured, 396)."""
        if effect.over:
            if not effect.wins and not effect.losses:
                return f"Duel with {who} over"
            won = effect.wins > effect.losses
            return (f"The duel is decided, {effect.wins} to {effect.losses}: {'the character' if won else who} wins it,"
                    f" {who if won else 'the character'} is beaten. It ends here: tell how, and nobody strikes again. How the beaten one takes it is their nature: a proud one"
                    " is bitter, a sporting one may think better of whoever won. Leave the numbers out of the story.")
        score = f"the duel stands {effect.wins} to {effect.losses} (the character first; two win it)"
        if check is None or check.die is None:
            return f"Duel with {who}: {score}"
        won = check.outcome in ("success", "critical_success")
        return (f"This exchange goes to {'the character' if won else who}; {score} and goes on. Leave the numbers out of the story.")

    def _npc_id(self, given: str, names: dict[str, str]) -> str:
        """An NPC ID from what the model names: the ID itself or the name of a new or known person."""
        known = {key: npc_id for npc_id, name in self._npc_names().items() for key in (name, slug(name))}
        return (known | names).get(given, given)

    def _npc_names(self) -> dict[str, str]:
        return {n.npc_id: n.name for n in queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)}

    def _action_text(self, action: Action, title: Callable[[str], str]) -> str:
        npcs = self._npc_names()
        match action:
            case Move() | SneakMove():
                location = self.content.locations.get(action.destination_id)
                return f"go to {location.name if location else action.destination_id}"
            case Examine() | Gather():
                return f"{'examine' if isinstance(action, Examine) else 'gather'}: {title(action.page_id)}"
            case MeetNpc():
                return f"speak to a new NPC: {action.name}"
            case Talk():
                return f"talk with {npcs.get(action.npc_id, action.npc_id)}"
            case Contest() | AttemptAction():
                skill = rules.SKILLS[action.skill_id].name if action.skill_id in rules.SKILLS else action.skill_id
                target = f" against {npcs.get(action.npc_id, action.npc_id)}" if isinstance(action, Contest) else ""
                return f"check {skill}{target}: {action.reason}"
            case SubmitRoll():
                return f"roll entered: {action.value}" + ("" if action.way == "plain" else f", {action.way.replace('_', ' ')}")
            case JoinNpc():  # decision 252
                return f"{npcs.get(action.npc_id, action.npc_id)} comes along"
            case LeaveNpc():
                return f"{npcs.get(action.npc_id, action.npc_id)} stays behind"
            case ReceiveGift():
                what = action.item if action.kind == "item" and action.item else "money"
                return f"{what} from {npcs.get(action.npc_id, action.npc_id)}: {action.reason}"
            case GiveItem():
                to = f" to {npcs.get(action.npc_id, action.npc_id)}" if action.npc_id else ""
                return f"hand over {action.quantity} {title(action.item_id)}{to}"
            case GivePoints():  # decision 256
                return f"{action.points:+d} Circle points from {npcs.get(action.npc_id, action.npc_id)}"
            case Duel():  # decision 268
                return f"duel with {npcs.get(action.npc_id, action.npc_id)}" if action.npc_id else "yield the duel"
            case ChangeThread():  # decision 267
                return f"change how it goes: {action.text}"
            case FindNpc():  # decision 284
                return f"find {npcs.get(action.npc_id, action.npc_id)} again: {action.why}"
            case MoveRealm():  # decision 388
                return action.why.rstrip(".")
            case Decree():  # decision 391
                return f"decree in {drift.called(action.realm)}: {action.text.rstrip('.')}"
            case RepealDecree():
                return f"take back decree {action.number} in {drift.called(action.realm)}"
            case Abdicate():
                return f"give up the rule over {drift.called(action.realm)}"
            case LoseNpc():  # decision 282
                return f"{npcs.get(action.npc_id, action.npc_id)} {'dies' if action.how == 'dead' else 'vanishes'}: {action.why}"
            case Appoint():  # decision 265
                return f"appointment on day {action.day}, {action.start // 60:02d}:{action.start % 60:02d}: {action.what}"
            case GiveMoney():
                return f"pay {rules.format_money(action.pennies)}"
            case BuyItem():  # decision 335
                return f"buy {action.item} for {rules.format_money(action.pennies)}"
            case EarnWage():  # decision 355
                return f"earn {rules.format_money(action.pennies)}"
            case PickUp():  # decision 348
                return f"pick up {action.item}"
            case BorrowMoney():  # decision 320
                return f"borrow {rules.format_money(action.pennies)} from {npcs.get(action.npc_id, action.npc_id)}"
            case LearnFormula():  # decision 255
                formula = rules.FORMULAS.get(action.formula_id)
                return f"learn the formula {formula.name if formula else action.formula_id}"
            case JoinCircle():  # decision 254
                circle = self.content.circles.get(action.circle_id)
                return f"join {circle.name if circle else action.circle_id}"
            case SubmitQuestItems():
                return f"turn in quest: {action.quest_id}"
            case MarkScarcity():
                return f"mark {title(action.page_id)} as {'scarce' if action.level == 'scarce' else 'gone'}"
            case CreatePage():
                return f"create page: {action.title}"
            case Sleep():
                return "sleep"
            case Grow():  # decision 400
                return f"learned: {rules.SKILLS[action.skill_id].name if action.skill_id in rules.SKILLS else action.skill_id}"
            case Milestone():
                return f"a milestone: {action.why.rstrip('.')}"
            case LetPass():  # decision 393
                return f"let the time pass until day {action.until_day}" + (
                    f", practising {rules.SKILLS[action.skill].name}" if action.skill in rules.SKILLS else "") + ("" if action.attends else ", without the lessons")
            case RaiseAttribute():
                return f"raise {rules.ATTRIBUTE_NAMES[action.attribute]}"
            case GiveMoney():
                to = f" to {npcs.get(action.npc_id, action.npc_id)}" if action.npc_id else ""
                return f"give {rules.format_money(action.pennies)}{to}: {action.reason}"
            case AnswerOffer():  # decision 392
                return f"{action.answer} the offer of {graduation.name_of(self.conn, self.campaign_id, action.offer_id)}"
            case _ if action.type in HEARING_TEXT:  # decision 343
                return HEARING_TEXT[action.type]
            case _:
                return action.type

    def _chronicle_line(self, steps: list[tuple[Action | None, TurnResult]]) -> str | None:
        """One line per turn, written by the code (decision 161), with all steps. What was rejected does not go
        into the chronicle."""
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())
        texts = []
        for action, turn in steps:
            if action is None or turn.status == "rejected":
                continue
            text = self._action_text(action, lambda p: world.pages[p].title if p in world.pages else p)
            if turn.check:
                text += f" → {OUTCOME_TEXT[turn.check.outcome]}"
            gained = [f"{e.quantity} {world.pages[e.item_id].title if e.item_id in world.pages else e.item_id}"
                      for e in turn.effects if e.type == "add_items"]
            if gained:
                text += f" (+{', '.join(gained)})"
            texts.append(text)
        if not texts:
            return None
        clock = self._status().clock
        return f"Day {clock.day}, {clock.time}: {'; '.join(texts)}"


# --- Hilfen ---


def follow_up_ids(conn: sqlite3.Connection, campaign_id: str, request_id: str) -> list[str]:
    """The turns of a turn's further steps (`/b`, `/c`; after a stale revision `/b2`, `/c2`)."""
    ids = []
    for letter in FOLLOW_UPS:
        found = next((f"{request_id}/{letter}{suffix}" for suffix in ("2", "")
                      if stored_action(conn, campaign_id, f"{request_id}/{letter}{suffix}") is not None), None)
        if found is None:
            break
        ids.append(found)
    return ids


def load_prompt(path: Path = PROMPT_PATH) -> str:
    return path.read_text(encoding="utf-8").strip()


def _check_input(text: str) -> str:
    text = " ".join(text.split())
    if not text or len(text) > MAX_INPUT_CHARS:
        raise InputTooLong(f"Input empty or longer than {MAX_INPUT_CHARS} characters.")
    return text


def _ideas(ideas: tuple[Idea, ...]) -> tuple[Idea, ...]:
    """Suggestions without empty and double ones; only the page puts quotation marks around speech."""
    seen, result = set(), []
    for idea in ideas:
        text = " ".join(_clean(idea.text).split()).strip("„“”\"' –")
        if text and text.casefold() not in seen:
            seen.add(text.casefold())
            result.append(Idea(kind=idea.kind, text=text))
    return tuple(result)


def _clean(text: str) -> str:
    """Removes control characters from the model's text (except line breaks) before it is stored or shown:
    an answer could change the terminal, for one. If nothing is left, a dash stands there."""
    kept = "".join(c for c in text if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf"))
    return kept.strip() or "–"


def _narrow(model: type[BaseModel], targets: dict[str, tuple[str, ...]]) -> type[BaseModel]:
    """The same action, but targets only from the list (an enum in the JSON schema)."""
    if not targets:
        return model
    # a field with a default keeps it when checked; in the schema sent to the provider every field is required
    fields = {
        key: (Literal[values], ... if model.model_fields[key].is_required() else model.model_fields[key].default)
        for key, values in targets.items()
    }
    return create_model(model.__name__, __base__=model, **fields)
