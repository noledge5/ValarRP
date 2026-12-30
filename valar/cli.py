"""Command line without a model (step 1d, decision 65): only the standard library.

A tool for the author and the tests. Reads standard input line by line, interactively or from a script:

    python -m valar.cli --db spiel.db
    python -m valar.cli --db spiel.db < ablauf.txt

If the campaign has no character yet, it leads through character creation (step 1i);
`--testfigur` creates the test character from the content instead. The command line only translates input into
actions and shows results; the rules stay in the core.

With `--modell modelle.toml` the model plays the game master (step 2b): free text goes to it, commands
begin with `!`. Without `!` only `look`, `status`, `notes`, `help`, `quit` and `roll NUMBER` stay commands.
"""

import argparse
import re
import shlex
import sqlite3
import sys
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import TextIO

from valar import apply, approach, bonds, character, context, db, drift, gm, graduation, llm, places, queries, rules, turn_pipeline, weeks
from valar.content import CONTENT, Content
from valar.setting import SETTING
from valar.models import (
    Action,
    AttemptAction,
    AttemptDuration,
    Contest,
    CreatePage,
    DifficultyId,
    MarkScarcity,
    Examine,
    Gather,
    MeetNpc,
    Move,
    RaiseAttribute,
    RecordFact,
    SubmitQuestItems,
    Sleep,
    Talk,
    TurnResult,
)
from valar.resolve import campaign_wiki
from valar.turns import submit_turn
from valar.ui import u
from valar.wiki import Wiki, default_wiki, plain_text

CAMPAIGN = "kampagne-1"

HELP = """Commands:
  look                          look around (not a turn)
  status                        character, time and open check (not a turn)
  go PLACE                      to a connected place, e.g. go Sturmhagen
  inspect THING                 what the character knows about something here (not a turn)
  examine THING                 a check to learn more, e.g. examine Glasgrund
  gather THING                  a check to gather something, e.g. gather Sturmkappe
  meet TEMPLATE NAME DESCRIPTION
                                speak to a new NPC, e.g. meet Bauer "Grete Müller" Old farmer with a basket
  talk NPC                      talk to an NPC here, e.g. talk Grete
  note [rumor] TEXT             note a soft fact, e.g. note rumor The moor is haunted
  notes                         noted facts and rumors (not a turn)
  page TEMPLATE TITLE TEXT      new campaign page, TEMPLATE: wissen, brauch, ereignis, tier, pflanze,
                                heilkraut, seltenes-kraut; e.g. page heilkraut "Graue Minze" Text …
  try SKILL LEVEL DURATION REASON
                                open a check, e.g. try Klingenwaffen 3 hour He breaks the door open
                                SKILL: name or SKILL-101; names with spaces in quotes
                                LEVEL: 1 to 7, DIFF-03 or easy, average, hard, extreme …
                                DURATION: moment, hour, halfday
  contest SKILL NPC DURATION REASON
                                opposed check against an NPC here, e.g. contest Schleichen Jost moment
                                Past him; the NPC rolls, their total is the DC
  roll NUMBER                   enter your own d20 roll, 1 to 20
  sleep                         sleep until 6 o'clock, at most 12 hours
  raise ATTRIBUTE [POINTS]      spend attribute points from the pool, e.g. raise STR or raise STR 2
  scarce THING LEVEL DURATION REASON
                                narrated scarcity here: LEVEL scarce or gone, DURATION day, week, month;
                                e.g. scarce Blutwurz gone week The herb woman has picked it all
  deliver [QUEST]               turn in a quest; without a name the only active one
  search QUESTION               look it up in the wiki, a few sections (not a turn)
  context [INPUT]               show what the model would get this turn (not a turn)
  help                          this overview
  quit                          quit; the game stays in the file
The old German command words (schau, gehe, wurf, hilfe, ende …) still work."""

MODEL_HELP = """With a game master: write freely what your character does or says. The model picks the action, the code
decides the consequences, the model narrates. You roll checks yourself: roll NUMBER.
Without ! these stay commands: look, status, notes, help, quit, roll NUMBER. Any other command needs !, e.g. !go Sturmhagen
(without narration)."""

# Commands that work without ! beside a game master too: only queries and quitting, so that free text stays free.
MODEL_MODE_COMMANDS = {"schau", "umsehen", "status", "zustand", "notizen", "hilfe", "?", "ende", "beenden"}
# The English words count only alone: "look at the painting" is free text for the game master.
MODEL_MODE_SOLO = {"look", "notes", "help", "quit", "exit"}
ROLL_WORDS = ("roll", "wurf")

DIFFICULTY_WORDS: dict[str, DifficultyId] = {
    "very-easy": "DIFF-01",
    "easy": "DIFF-02",
    "average": "DIFF-03",
    "medium": "DIFF-03",
    "hard": "DIFF-04",
    "very-hard": "DIFF-05",
    "extreme": "DIFF-06",
    "legendary": "DIFF-07",
    "sehr-leicht": "DIFF-01",
    "leicht": "DIFF-02",
    "durchschnitt": "DIFF-03",
    "mittel": "DIFF-03",
    "schwer": "DIFF-04",
    "sehr-schwer": "DIFF-05",
    "extrem": "DIFF-06",
    "legendär": "DIFF-07",
}
DIFFICULTY_NAMES = {
    "DIFF-01": "very easy",
    "DIFF-02": "easy",
    "DIFF-03": "average",
    "DIFF-04": "hard",
    "DIFF-05": "very hard",
    "DIFF-06": "extreme",
    "DIFF-07": "legendary",
}
DURATION_WORDS: dict[str, AttemptDuration] = {
    "moment": "moment",
    "hour": "hour",
    "halfday": "half_day",
    "half-day": "half_day",
    "augenblick": "moment",
    "stunde": "hour",
    "halbtag": "half_day",
    "halber-tag": "half_day",
}
DURATION_NAMES = {"moment": "moment", "hour": "hour", "half_day": "half a day"}
TYPE_NAMES = {  # the wiki's page types as the player reads them; the stored names stay (359)
    "Region": "region", "Ort": "place", "Landschaft": "landscape", "Pflanze": "plant", "Tier": "animal", "Rohstoff": "material",
    "Gegenstand": "thing", "NPC-Typ": "people", "Ereignis": "event", "Brauch": "custom", "Person": "person", "Macht": "power",
    "Wissen": "lore",
}
SEEN_AT_ONCE = ("common", "uncommon")  # what is rarer here is not listed: the story brings it (362)
FREQUENCY_NAMES = {"common": "common", "uncommon": "uncommon", "rare": "rare", "very_rare": "very rare"}
OUTCOME_TEXT = {
    "critical_success": "critical success",
    "success": "success",
    "near_miss": "near miss",
    "failure": "failure",
    "fumble": "fumble",
}
SCARCITY_WORDS = {"scarce": "scarce", "gone": "gone", "knapp": "scarce", "weg": "gone"}
SCARCITY_DURATIONS = {"day": "day", "week": "week", "month": "month", "tag": "day", "woche": "week", "monat": "month"}


class InputError(ValueError):
    """Wrong input: help text, no turn."""


@dataclass(frozen=True)
class Query:
    name: str  # "look", "status", "examine", "facts", "lookup" or "context"
    arg: str | None = None  # for "examine": the page


@dataclass(frozen=True)
class Turn:
    action: Action


@dataclass(frozen=True)
class Help:
    pass


@dataclass(frozen=True)
class Quit:
    pass


Command = Query | Turn | Help | Quit


format_money = rules.format_money


def format_distance(meters: int) -> str:
    return f"{meters / 1000:.1f} km" if meters >= 1000 else f"{meters} m"


plain = plain_text


def day_time(clock: queries.Clock) -> str:
    """"Day 3, 14:05" in the game's language."""
    return u("Day {day}, {time}", day=clock.day, time=clock.time)


def _key(text: str) -> str:
    return text.casefold().replace(" ", "").replace("-", "").replace("_", "")


def _find(word: str, names: dict[str, str], what: str) -> str:
    """The ID for an input: the ID itself or the name, ignoring case and spaces."""
    wanted = _key(word)
    for item_id, name in names.items():
        if wanted in (_key(item_id), _key(name)):
            return item_id
    raise InputError(u("Unknown {what}: {word}.", what=u(what), word=repr(word)))


@dataclass(frozen=True)
class Names:
    """What can be named by its name instead of its ID (ID → name)."""

    pages: dict[str, str]  # Seiten am Ort
    npcs: dict[str, str]  # NPCs am Ort
    templates: dict[str, str]  # NPC-Vorlagen


def parse(line: str, content: Content, status: queries.StatusResult, names: Names | None = None) -> Command | None:
    """Translates an input line. None for an empty line. Wrong input: InputError."""
    names = names or Names({}, {}, {})
    try:
        words = shlex.split(line, comments=True)
    except ValueError as error:  # e.g. an open quotation mark
        raise InputError(u("Cannot read the input: {error}", error=error)) from None
    if not words:
        return None
    command, args = words[0].casefold(), words[1:]

    match command:
        case "help" | "hilfe" | "?":
            return Help()
        case "quit" | "exit" | "ende" | "beenden":
            return Quit()
        case "look" | "schau" | "umsehen":
            return Query("look")
        case "status" | "zustand":
            return Query("status")
        case "go" | "gehe" | "geh":
            if not args:
                raise InputError(u("Where to? For example: go Sturmhagen"))
            target = " ".join(args)
            names = {key: location.name for key, location in content.locations.items()}
            try:
                destination = _find(target, names, "place")
            except InputError:
                destination = target  # the core rejects the unknown place (a turn)
            return Turn(Move(destination_id=destination))
        case "inspect" | "examine" | "gather" | "betrachte" | "untersuche" | "sammle":
            if not args:
                raise InputError(u("What? For example: {command} Glasgrund", command=command))
            wanted = " ".join(args)
            try:
                page_id = _find(wanted, names.pages, "thing")
            except InputError:
                page_id = wanted  # the core decides whether it is found here
            if command in ("inspect", "betrachte"):
                return Query("examine", page_id)
            return Turn(_build(Examine if command in ("examine", "untersuche") else Gather, page_id=page_id))
        case "meet" | "triff":
            if len(args) < 3:
                raise InputError(u('meet needs TEMPLATE NAME DESCRIPTION, e.g. meet Bauer "Grete Müller" Old farmer'))
            try:
                template_id = _find(args[0], names.templates, "template")
            except InputError:
                template_id = args[0]  # the core rejects the unknown template
            return Turn(_build(MeetNpc, template_id=template_id, name=args[1], description=" ".join(args[2:])))
        case "talk" | "rede":
            if not args:
                raise InputError(u("Who with? For example: talk Grete"))
            wanted = " ".join(args)
            found = [i for i, n in names.npcs.items() if _key(wanted) in (_key(i), _key(n), _key(n.split()[0]))]
            return Turn(Talk(npc_id=found[0] if len(found) == 1 else wanted))
        case "note" | "notiere":
            rumor = bool(args) and args[0].casefold() in ("rumor", "rumour", "gerücht", "geruecht")
            text = " ".join(args[1:] if rumor else args)
            if not text:
                raise InputError(u("What? For example: note rumor The moor is haunted"))
            return Turn(_build(RecordFact, kind="rumor" if rumor else "fact", text=text))
        case "notes" | "notizen":
            return Query("facts")
        case "search" | "suche":
            if not args:
                raise InputError(u("What for? For example: search What does a bed for the night cost"))
            return Query("lookup", " ".join(args))
        case "context" | "kontext":
            return Query("context", " ".join(args))
        case "page" | "seite":
            if len(args) < 3:
                raise InputError(u('page needs TEMPLATE TITLE TEXT, e.g. page heilkraut "Graue Minze" Grows by the stream'))
            return Turn(_build(CreatePage, template=args[0].casefold(), title=args[1], text=" ".join(args[2:])))
        case "try" | "versuche":
            if len(args) < 4:
                raise InputError(u("try needs SKILL LEVEL DURATION REASON."))
            names = {key: skill.name for key, skill in rules.SKILLS.items()}
            if args[0].upper().startswith("SKILL-"):
                skill_id = args[0].upper()  # the core rejects unknown skills (a turn)
            else:
                skill_id = _find(args[0], names, "skill")
            difficulty = _difficulty(args[1])
            duration = DURATION_WORDS.get(args[2].casefold())
            if duration is None:
                raise InputError(u("Unknown duration {word}: moment, hour or halfday.", word=repr(args[2])))
            reason = " ".join(args[3:])
            return Turn(_build(AttemptAction, skill_id=skill_id, difficulty=difficulty, duration=duration, reason=reason))
        case "contest" | "vergleiche":
            if len(args) < 4:
                raise InputError(u("contest needs SKILL NPC DURATION REASON."))
            skill_names = {key: skill.name for key, skill in rules.SKILLS.items()}
            skill_id = args[0].upper() if args[0].upper().startswith("SKILL-") else _find(args[0], skill_names, "skill")
            found = [i for i, n in names.npcs.items() if _key(args[1]) in (_key(i), _key(n), _key(n.split()[0]))]
            duration = DURATION_WORDS.get(args[2].casefold())
            if duration is None:
                raise InputError(u("Unknown duration {word}: moment, hour or halfday.", word=repr(args[2])))
            npc_id = found[0] if len(found) == 1 else args[1]
            return Turn(
                _build(Contest, skill_id=skill_id, npc_id=npc_id, duration=duration, reason=" ".join(args[3:]))
            )
        case "sleep" | "schlafe" | "schlafen":
            return Turn(Sleep())
        case "raise" | "steigere":
            if not 1 <= len(args) <= 2 or (len(args) == 2 and not args[1].isdigit()):
                raise InputError(u("raise needs ATTRIBUTE and optionally POINTS, e.g. raise STR 2"))
            attribute = _find(args[0], rules.ATTRIBUTE_NAMES, "attribute")
            return Turn(_build(RaiseAttribute, attribute=attribute, points=int(args[1]) if len(args) == 2 else 1))
        case "scarce" | "knapp":
            if len(args) < 4:
                raise InputError(u("scarce needs THING LEVEL DURATION REASON."))
            try:
                page_id = _find(args[0], names.pages, "thing")
            except InputError:
                page_id = args[0]
            level = SCARCITY_WORDS.get(args[1].casefold())
            duration = SCARCITY_DURATIONS.get(args[2].casefold())
            if level is None or duration is None:
                raise InputError(u("LEVEL: scarce or gone; DURATION: day, week or month."))
            return Turn(_build(MarkScarcity, page_id=page_id, level=level, duration=duration, reason=" ".join(args[3:])))
        case "roll" | "wurf":
            rolled = approach.read(" ".join(["roll", *args]))
            if rolled is None:
                raise InputError(u("Roll: a whole number from 1 to 20, e.g. roll 14"))
            return Turn(rolled)
        case "deliver" | "abgeben":
            if args:
                return Turn(_build(SubmitQuestItems, quest_id=args[0]))
            active = [quest for quest, state in status.quests.items() if state == "active"]
            if len(active) != 1:
                raise InputError(u("Which quest? For example: deliver guild_shard_order"))
            return Turn(SubmitQuestItems(quest_id=active[0]))
        case _:
            raise InputError(u("Unknown command {word}.", word=repr(words[0])))


def _difficulty(word: str) -> DifficultyId:
    upper = word.upper()
    if upper in rules.DIFFICULTIES:
        return upper
    if word.isdigit() and 1 <= int(word) <= len(rules.DIFFICULTIES):
        return f"DIFF-{int(word):02d}"
    found = DIFFICULTY_WORDS.get(word.casefold())
    if found is None:
        raise InputError(u("Unknown level {word}: 1 to 7, DIFF-03 or easy, hard …", word=repr(word)))
    return found


def _build(model: Callable[..., Action], **fields) -> Action:
    """Builds the action; what the schema rejects (e.g. a reason that is too long) is wrong input."""
    try:
        return model(**fields)
    except ValueError as error:
        raise InputError(str(error).splitlines()[-1].strip()) from None


class Session:
    """A play session on a database. Remembers the revision like a real client."""

    def __init__(
        self,
        conn: sqlite3.Connection,
        out: TextIO,
        *,
        player_id: str,
        campaign_id: str = CAMPAIGN,
        content: Content = CONTENT,
        wiki: Wiki | None = None,
        new_request_id: Callable[[], str] = lambda: f"cli-{uuid.uuid4().hex}",
        game_master: gm.GameMaster | None = None,
    ) -> None:
        self.conn = conn
        self.game_master = game_master
        self.last_result: gm.GmResult | None = None  # the last turn with the game master, for the page's suggestions
        self.out = out
        self.campaign_id = campaign_id
        self.content = content
        self.wiki = wiki
        self.new_request_id = new_request_id
        self.player_id = player_id
        self.revision = self.status().revision

    @property
    def content(self) -> Content:
        """The written content with the places grown in this game (decision 289)."""
        return places.grown(self.conn, self.campaign_id, self._content)

    @content.setter
    def content(self, value: Content) -> None:
        self._content = value

    def say(self, text: str = "") -> None:
        print(text, file=self.out)

    def status(self) -> queries.StatusResult:
        return queries.status(self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content)

    def look(self) -> queries.LookResult:
        return queries.look(
            self.conn, campaign_id=self.campaign_id, player_id=self.player_id, content=self.content, wiki=self.wiki
        )

    def names(self) -> Names:
        """What can be named here by name: place, things, NPCs; and the NPC templates."""
        seen = self.look()
        pages = {thing.page_id: thing.title for thing in seen.things}
        location = self.content.locations.get(seen.location_id)
        while location is not None and location.wiki is None and location.parent_id:
            location = self.content.locations[location.parent_id]
        if location is not None and location.wiki:
            pages[location.wiki] = location.name
        wiki = self.wiki or default_wiki()
        templates = {p.page_id: p.title for p in wiki.pages.values() if p.game.template is not None}
        everyone = queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)
        return Names(pages, {npc.npc_id: npc.name for npc in everyone}, templates)

    def title(self, page_id: str) -> str:
        """Title of a page, a campaign page too; else the display name from the content or the ID."""
        world = campaign_wiki(self.conn, self.campaign_id, self.wiki or default_wiki())
        page = world.pages.get(self.content.page_id(page_id))
        return page.title if page else self.content.titles.get(page_id, page_id)

    def prompt(self) -> str:
        status = self.status()
        roll = " · check open" if status.open_roll else ""
        return f"[Day {status.clock.day}, {status.clock.time} · {status.location_name}{roll}] > "

    demand = False  # the player said that this input needs a roll (decision 400)

    def handle(self, line: str) -> bool:
        """Handles an input line. False means quit."""
        if self.game_master is not None:
            stripped = line.strip()
            words = stripped.split()
            roll = approach.read(stripped)
            command_word = words[0].casefold() if words else ""
            if stripped.startswith("!"):
                line = stripped[1:]
            elif roll is not None:
                self.show_game_master(lambda request_id: self.game_master.roll(request_id, roll))
                return True
            elif (
                words and command_word not in MODEL_MODE_COMMANDS and command_word not in ROLL_WORDS
                and not (command_word in MODEL_MODE_SOLO and len(words) == 1)
            ):
                self.show_game_master(lambda request_id: self.game_master.play(request_id, stripped, **({"demand": True} if self.demand else {})))
                return True
        try:
            command = parse(line, self.content, self.status(), self.names())
        except InputError as error:
            self.say(f"{error}\n{u(HELP)}")
            return True
        match command:
            case None:
                pass
            case Help():
                self.say(u(HELP))
                if self.game_master is not None:
                    self.say(u(MODEL_HELP))
            case Quit():
                return False
            case Query("look"):
                self.show_look()
            case Query("examine", page_id):
                self.show_examine(page_id)
            case Query("facts"):
                self.show_facts()
            case Query("lookup", text):
                self.show_lookup(text)
            case Query("context", text):
                self.show_context(text)
            case Query():
                self.show_status()
            case Turn(action=action):
                result = self.play(action)
                if isinstance(action, Talk) and result.status == "accepted":
                    everyone = queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)
                    npc = next(n for n in everyone if n.npc_id == action.npc_id)
                    self.say(u("You speak with {name} ({template}). {description}", name=npc.name, template=npc.template_title,
                             description=npc.description))
        return True

    def play(self, action: Action) -> TurnResult:
        """Submits the action. Stale revision: read the state again and submit once more with a new request_id."""
        result = self._submit(action)
        if result.reject_code == "stale_revision":
            self.revision = self.status().revision
            self.say(u("(The game state was out of date; read it again.)"))
            result = self._submit(action)
        if result.status != "rejected":
            self.revision = result.revision
        self.show_result(result)
        return result

    def _submit(self, action: Action) -> TurnResult:
        return submit_turn(
            self.conn,
            campaign_id=self.campaign_id,
            player_id=self.player_id,
            request_id=self.new_request_id(),
            expected_revision=self.revision,
            action=action,
            content=self.content,
            wiki=self.wiki,
        )

    def show_game_master(self, ask: Callable[[str], gm.GmResult]) -> None:
        """A turn with the game master: narration, then the hard consequences as the code decided them."""
        self.last_result = None
        try:
            result = ask(self.new_request_id())
        except gm.InputTooLong as error:
            self.say(str(error))
            return
        except llm.ModelError as error:
            self.say(f"Game master unreachable, nothing happened: {error}")
            return
        self.last_result = result
        if result.narration:
            self.say(result.narration)
            self.say()
        if result.error is not None:  # beside a story only where weeks have passed: the code told them itself (393)
            self.say(f"(Narration missing: {result.error})")
        if result.turn is not None:
            self.show_result(result.turn)
        for later in result.more:
            self.show_result(later)
        for npc in result.npcs:
            for effect in npc.effects:
                if effect.type == "create_npc":
                    self.say(f"New: {effect.name} ({self.title(effect.template_id)})")
        for line in bond_and_place_lines(self, [*result.bonds, *result.place]):
            self.say(line)
        for note in result.notes:
            for effect in note.effects:
                if effect.type == "add_fact":
                    self.say(f"Noted{' (rumor)' if effect.kind == 'rumor' else ''}: {effect.text}")
        for line in result.corrections:  # decision 252
            self.say(f"Correction: {line}")
        if result.budget_warning:
            self.say("Warning: the monthly budget has reached its warning level.")
        self.revision = self.status().revision

    # --- Anzeige ---

    def show_look(self) -> None:
        seen = self.look()
        parent = self.content.locations.get(seen.parent_id) if seen.parent_id else None
        self.say(f"{seen.name}" + (u(" (in {place})", place=parent.name) if parent else "") + " · " + day_time(seen.clock))
        self.say(seen.description)
        if seen.others_here:
            self.say(u("Here: {names}", names=", ".join(seen.others_here)))
        for npc in seen.npcs:
            self.say(u("People: {name} ({template}): {description}", name=npc.name, template=npc.template_title,
                       description=npc.description))
        self.say(u("Ways:"))
        for exit_ in seen.exits:
            direction = f"{exit_.direction}, " if exit_.direction else ""
            self.say(f"  {exit_.name} ({direction}{format_distance(exit_.distance_m)}, {context.span(exit_.minutes)})")
        if not seen.exits:
            self.say("  " + u("none"))
        if seen.regions:
            landscapes = [u("Landscape: {names}", names=", ".join(seen.landscapes))] if seen.landscapes else []
            self.say(" · ".join([u("Region: {name}", name=seen.regions[0]), *landscapes, *seen.standing]))
        for text in seen.known_here:
            self.say("  " + u("You know: {fact}", fact=text))
        listed = [t for t in seen.things if t.frequency in SEEN_AT_ONCE or not self.content.grounds]
        if listed:
            self.say(u("Found here:"))
        for thing in listed:
            mark = u(", gatherable") if thing.gatherable else ""
            self.say(f"  {thing.title} ({u(TYPE_NAMES.get(thing.type, thing.type))}, {u(FREQUENCY_NAMES[thing.frequency])}{mark})")

    def show_lookup(self, text: str) -> None:
        hits = queries.lookup(self.conn, campaign_id=self.campaign_id, query=text, wiki=self.wiki)
        for hit in hits:
            self.say(f"{hit.rank}. {hit.title}" + (f" · {hit.heading}" if hit.heading else ""))
            self.say(f"   {hit.text}")
        if not hits:
            self.say(u("Nothing found."))

    def show_context(self, text: str) -> None:
        built = context.build_context(
            self.conn,
            campaign_id=self.campaign_id,
            player_id=self.player_id,
            content=self.content,
            wiki=self.wiki,
            player_input=text,
        )
        self.say(built.render())
        dropped = u(", left out: {keys}", keys=", ".join(k for k, _ in built.dropped)) if built.dropped else ""
        self.say(u("({tokens} of {budget} tokens of world knowledge{dropped})", tokens=built.tokens, budget=built.budget,
                   dropped=dropped))

    def show_facts(self) -> None:
        notes = queries.facts(self.conn, campaign_id=self.campaign_id, player_id=self.player_id)
        for note in notes:
            day, minute = rules.clock(note.game_minutes, self.content.start_minute_of_day)
            kind = u("Rumor") if note.kind == "rumor" else u("Fact")
            when = u("Day {day}, {time}", day=day, time=f"{minute // 60:02d}:{minute % 60:02d}")
            self.say(f"  {when} · {kind}: {note.text}")
        if not notes:
            self.say(u("Nothing noted yet."))

    def show_examine(self, page_id: str) -> None:
        try:
            seen = queries.examine(
                self.conn,
                campaign_id=self.campaign_id,
                player_id=self.player_id,
                page_id=page_id,
                content=self.content,
                wiki=self.wiki,
            )
        except queries.UnknownPage:
            self.say(u("That is not here."))
            return
        self.say(f"{seen.title} ({u(TYPE_NAMES.get(seen.type, seen.type))})")
        self.say(plain(seen.text))
        for text in seen.known:
            self.say("  " + u("You know: {fact}", fact=text))

    def show_status(self) -> None:
        status = self.status()
        self.say(u("{name} · Level {level} · {place}", name=status.name, level=status.level, place=status.location_name))
        self.say(f"{day_time(status.clock)} · Revision {status.revision}")
        self.say(u("Money: {money}", money=format_money(status.money_pennies)))
        self.say(u("Attributes: {values}", values=", ".join(f"{k} {v}" for k, v in status.attributes.items())))
        if status.keepsake:
            self.say(u("Keepsake: {item}", item=status.keepsake))
        if status.background:
            self.say(u("Background: {story}", story=status.background))
        c = status.condition
        hunger = "" if rules.MEALS_PROVIDED else f"Hunger: {c.hunger_name} · "  # the academy feeds everyone (254)
        self.say(
            hunger + u("Exhaustion: {name} ({hours} h awake)", name=c.exhaustion_name, hours=c.awake_hours)
            + u(" · Weather: {weather}", weather=c.weather)
            + (u(" · Malus {malus} on checks", malus=f"{c.malus:+d}") if c.malus else "")
        )
        if status.circle:
            self.say(u("Circle: {name}", name=status.circle))
        for line in status.agenda:
            self.say(line)
        if status.cup:  # decision 256
            self.say(u("Circle Cup: {standings}", standings=" · ".join(f"{name} {points}" for name, points in status.cup)))
        if status.magic is not None:  # decision 255
            m = status.magic
            self.say(u("Charge: {charge} of {cap}", charge=m.charge, cap=m.cap)
                     + (u(" · Storm-burn: −{burn} until you sleep", burn=m.burn) if m.burn else "")
                     + (u(" · Frost-marks: {marks}", marks=m.marks) if m.marks else ""))
            for f in m.formulas:
                self.say("  " + u("{name} ({effect}, {cost} charge): mastery {mastery}", name=f.name, effect=f.effect,
                                  cost=f.cost, mastery=f.mastery))
            if m.taught_here:
                self.say(u("Taught here now: {names}", names=", ".join(m.taught_here)))
        if status.attribute_points:
            self.say(u("Attribute points in the pool: {points}", points=status.attribute_points))
        for skill in status.skills:
            need = "" if skill.value >= rules.MAX_SKILL else u(" ({now} of {need} XP to {next})", now=skill.ticks,
                                                              need=rules.ticks_per_point(skill.value + 1), next=skill.value + 1)
            self.say("  " + u("{name} {value}", name=skill.name, value=skill.value) + need)
        if status.inventory:
            self.say(u("Pack: {items}", items=", ".join(f"{q} {self.title(item)}" for item, q in status.inventory.items())))
        for quest, state in status.quests.items():
            self.say(u("Quest {quest}: {state}", quest=quest, state=u("active") if state == "active" else u("done")))
        if status.open_roll:
            self.show_open_roll(status.open_roll)

    def show_open_roll(self, roll: queries.OpenRollView) -> None:
        name = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
        if roll.npc_roll:
            npc = roll.npc_roll
            who = {n.npc_id: n.name for n in queries.npcs(self.conn, campaign_id=self.campaign_id, wiki=self.wiki)}
            self.say(
                f"Opposed roll: {who.get(npc.npc_id, npc.npc_id)} rolls {npc.die} {npc.bonus:+d} = {npc.total}"
                f" ({rules.SKILLS[npc.skill_id].name}). That is the DC; you win a tie."
            )
            self.say(
                f"Open check: {name}, DC {roll.dc}, bonus {roll.bonus:+d},"
                f" need {roll.needed}+, XP {roll.ticks_on_success} if it works, takes {roll.minutes} min"
            )
        else:
            self.say(
                f"Open check: {name}, DC {roll.dc} ({DIFFICULTY_NAMES[roll.difficulty]}), bonus {roll.bonus:+d},"
                f" need {roll.needed}+, XP {roll.ticks_on_success} if it works, takes {roll.minutes} min"
            )
        self.say(f"Reason: {roll.reason}")
        for line in roll.stakes:
            self.say(f"Stake: {line}")
        self.say("Roll now: roll NUMBER")

    def show_result(self, result: TurnResult) -> None:
        if result.status == "rejected":
            self.say(f"Rejected: {result.message} ({result.reject_code})")
            return
        if result.status == "awaiting_roll":
            status = self.status()
            if status.open_roll:
                self.show_open_roll(status.open_roll)
            return
        if result.check:
            check = result.check
            ups = u(", +{points} skill point", points=check.skill_points) if check.skill_points else ""
            # the start of both lines stays English: webview hides the numbers in it by pattern (decision 296)
            if check.die is None:  # routine, no roll (decision 252)
                self.say(f"Routine (bonus {check.bonus:+d} against DC {check.dc})" + u(": succeeds without a roll"))
            else:
                self.say(
                    f"d20 {check.die} {check.bonus:+d} = {check.total} against DC {check.dc}:"
                    + u(" {outcome}{ups}", outcome=u(OUTCOME_TEXT[check.outcome]), ups=ups)
                )
            if approach.broken_off(check.way, check.outcome):  # decision 389
                self.say(u("You broke off in time: nothing won, nothing lost."))
            left = next((effect.charge for effect in result.effects if effect.type == "set_charge"), None)
            if check.drawn and left is not None:  # decision 400: the hour of an exercise brought it back before anybody saw it gone
                magic = self.status().magic
                self.say(u("Charge: {drawn} drawn, {left} of {cap} left", drawn=check.drawn, left=left, cap=magic.cap if magic else left))
        for line in self.grown_lines(result):
            self.say(line)
        long = weeks.passed(result.effects)  # decision 393: weeks are told together, not by every midnight
        for line in weeks.report(result.effects, self.content, self.player_id):
            self.say(line)
        for effect in result.effects:
            if long is not None and effect.type in ("rest", "set_follows", "add_formula", "set_burn", "enter_location"):
                continue
            match effect.type:
                case "day_change" if long is not None:
                    for line in drift.word_to_the_ruler(self.conn, self.campaign_id, self.status().name, effect.world):
                        self.say(line)
                    for name in graduation.arrived(self.conn, self.campaign_id, self.player_id, effect.day):
                        self.say(u("A letter from {name} has come for you.", name=name))
                case "wear":
                    self.say(u("Giving everything has worn you out."))
                case "set_realms" if effect.decreed:  # decision 391: for whom, never how much
                    for line in drift.proclaimed(effect.world):
                        self.say(line)
                    for line in effect.said:
                        self.say(line)
                case "set_realms":  # decision 388: that it counts, never how much
                    for deed in effect.world.deeds:
                        if deed.reach != "village":
                            name = drift.called(deed.realm)
                            self.say(u("{realm} will remember this.", realm=name[0].upper() + name[1:]))
                    for line in effect.said:
                        self.say(line)
                case "enter_location":
                    self.say(f"Arrived: {self.content.locations[effect.location_id].name}. New scene.")
                case "set_milestone":
                    self.say(u("A milestone lies behind you."))
                case "add_money":
                    self.say(f"Received: {format_money(effect.pennies)}")
                case "set_quest_status" if effect.status == "completed":
                    self.say(f"Quest done: {effect.quest_id}")
                case "grant_attribute_points":
                    self.say(f"Level up: +{effect.points} attribute point")
                case "add_items":
                    ware = any(e.type == "create_campaign_page" or e.type == "take_from_npc" for e in result.effects)
                    self.say(f"{'Received' if ware else 'Gathered'}: {effect.quantity} {self.title(effect.item_id)}")
                case "learn_knowledge":
                    self.say(f"Learned: {self._stage_text(effect)}")
                case "create_npc":
                    self.say(f"New: {effect.name} ({self.title(effect.template_id)}), ID {effect.npc_id}")
                case "pay_money":
                    to = self.names().npcs.get(effect.npc_id or "")
                    self.say(f"Paid: {rules.format_money(effect.pennies)}" + (f" to {to}" if to else ""))
                case "add_fact":
                    self.say("Noted" + (" (rumor)." if effect.kind == "rumor" else "."))
                case "day_change":
                    mine = next((p for p in effect.players if p.player_id == self.player_id), None)
                    food = "" if mine is None or rules.MEALS_PROVIDED else (
                        " Ate a ration." if mine.ate else f" No ration: {rules.HUNGER_NAMES[mine.hunger]}."
                    )
                    self.say(f"Midnight: Day {effect.day}, weather: {effect.weather}.{food}")
                    for line in drift.word_to_the_ruler(self.conn, self.campaign_id, self.status().name, effect.world):
                        self.say(line)
                    for name in graduation.arrived(self.conn, self.campaign_id, self.player_id, effect.day):  # decision 392
                        self.say(u("A letter from {name} has come for you.", name=name))
                case "rest":
                    left = f" Still {rules.EXHAUSTION_NAMES[effect.debt]}." if effect.debt else " Rested."
                    self.say("Slept." + left)
                case "add_scarcity":
                    self.say(f"Marked: {self.title(effect.page_id)} is {'scarce' if effect.level == 'scarce' else 'gone'} here.")
                case "create_campaign_page" if effect.template != rules.WARE_TEMPLATE:
                    self.say(f"New campaign page: {effect.title} ({effect.page_type}), ID {effect.page_id}")
                case "adjust_attribute":
                    value = self.status().attributes[effect.attribute]
                    self.say(u("{attribute} rises by {points} to {value}.", attribute=rules.ATTRIBUTE_NAMES[effect.attribute],
                               points=effect.points, value=value))
                case "set_follows":  # decision 252
                    who = self.names().npcs.get(effect.npc_id, effect.npc_id)
                    self.say(f"Comes with you: {who}" if effect.follows else f"No longer along: {who}")
                case "remove_items":
                    self.say(u("Handed over: {quantity} {item}", quantity=effect.quantity, item=self.title(effect.item_id)))
                case "set_circle":  # decision 254
                    self.say(u("Circle: {name}", name=self.content.circles[effect.circle_id].name))
                case "award_points":  # decision 256
                    line = u("Circle points: {points} for {circle}", points=f"{effect.points:+d}".replace("-", "−"), circle=self.content.circles[effect.circle_id].name)
                    self.say(f"{line}, {effect.reason}" if effect.reason else line)  # the story does not always say why (409)
                case "add_appointment":  # decision 265
                    place = self.content.locations[effect.location_id].name
                    kind = {"detention": u("Detention"), "hearing": u("Hearing"), "final": u("Final examination")}.get(effect.kind, u("Appointment"))
                    self.say(u("{kind}: day {day}, {time}, {place}", kind=kind, day=effect.day,
                               time=f"{effect.start // 60:02d}:{effect.start % 60:02d}", place=place))
                case "close_charges":  # decision 343
                    self.say({"acquitted": u("Verdict: acquitted"), "probation": u("Verdict: probation"),
                              "expelled": u("Verdict: expelled")}[effect.verdict])
                case "close_final" if effect == [e for e in result.effects if e.type == "close_final"][-1]:  # decision 392
                    self.say({"distinction": u("Final examination: passed with distinction"), "passed": u("Final examination: passed"),
                              "failed": u("Final examination: not passed")}[effect.result])
                case "set_offer":
                    self.say(u({"taken": "In the service of {name} from now on", "declined": "Turned down: {name}", "left": "No longer in the service of {name}",
                                "settled": "Paid back, and free of {name}"}[effect.status], name=graduation.name_of(self.conn, self.campaign_id, effect.offer_id)))
                case "set_appointment":
                    self.say(u("Kept: {what}" if effect.status == "kept" else "Missed: {what}", what=effect.what))
                case "add_formula":  # decision 255
                    self.say(f"Learned: {rules.FORMULAS[effect.formula_id].name}")
                case "set_burn" if effect.label and effect.label != "the burn has passed":
                    self.say(u("Storm-burn: {label}", label=effect.label))
                case "lower_attribute":
                    self.say(u("{attribute} −{points}, for good", attribute=rules.ATTRIBUTE_NAMES[effect.attribute],
                               points=effect.points))
        if long is not None and long.why and long.day > long.since:
            self.say(u("It stops here: {why}.", why=long.why.rstrip(".")))
        status = self.status()
        self.say(f"Now: Day {status.clock.day}, {status.clock.time}")


    def grown_lines(self, result: TurnResult) -> list[str]:
        """What was learned (decision 400): the skill, the experience, and how far it is to the next point."""
        lines = []
        for effect in result.effects:
            if effect.type == "adjust_skill" and effect.value is not None and effect.skill_id in rules.SKILLS:
                name = u(rules.SKILLS[effect.skill_id].name)
                if not effect.gained:
                    lines.append(u("Progress: {skill}, nothing new this time", skill=name))
                    continue
                if effect.points:
                    lines.append(u("Skill up: {skill} rises to {value}", skill=name, value=effect.value))
                lines.append(u("Progress: {skill} +{gained} XP, {now} of {need} to {next}", skill=name, gained=effect.gained, now=effect.now,
                               need=rules.ticks_per_point(effect.value + 1), next=effect.value + 1) if effect.value < rules.MAX_SKILL
                             else u("Progress: {skill} +{gained} XP", skill=name, gained=effect.gained))
            elif effect.type == "adjust_formula" and effect.points and effect.mastery is not None:
                lines.append(u("Skill up: the formula {formula} rises to {value}", formula=rules.FORMULAS[effect.formula_id].name, value=effect.mastery))
        return lines

    def _stage_text(self, effect) -> str:
        wiki = self.wiki or default_wiki()
        page = wiki.pages.get(effect.page_id)
        stages = page.game.knowledge if page else ()
        return next(
            (s.text for s in stages if (s.skill, s.difficulty) == (effect.skill_id, effect.difficulty)),
            effect.page_id,
        )


# --- Charaktererschaffung (Schritt 1i) ---

Ask = Callable[[str], str | None]  # asks a question, returns the line answered or None at the end of input


def parse_attributes(text: str) -> dict[str, int]:
    """“STR 12 DEX 14” or “Strength 12, Dexterity 14” → {"STR": 12, "DEX": 14}. Wrong input: InputError."""
    pairs = re.findall(r"([^\W\d_]+)\s*[:=]?\s*(\d+)", text)
    rest = re.sub(r"([^\W\d_]+)\s*[:=]?\s*(\d+)|[\s,;]", "", text)
    if not pairs or rest:
        raise InputError(f"Attributes as short or full name with a number, e.g. {attribute_example(3)}")
    values: dict[str, int] = {}
    for word, number in pairs:
        attribute = _find(word, rules.ATTRIBUTE_NAMES, "attribute")
        if attribute in values:
            raise InputError(f"{rules.ATTRIBUTE_NAMES[attribute]} appears twice.")
        values[attribute] = int(number)
    return values


def parse_skills(text: str) -> tuple[str, ...]:
    """Skills separated by commas, as name or ID. Locked gifts too (the core rejects them)."""
    names = {key: skill.name for key, skill in rules.SKILLS.items()} | rules.LOCKED_SKILLS
    return tuple(_find(word.strip(), names, "skill") for word in text.split(",") if word.strip())


def attribute_example(count: int) -> str:
    """"STR 12 DEX 14 CON 10" from the setting's own attributes."""
    return " ".join(f"{a} {v}" for a, v in zip(rules.ATTRIBUTES, (12, 14, 10, 12, 10)[:count]))


def bond_and_place_lines(session: "Session", results) -> list[str]:
    """Memory, attitude and place memory in words (decisions 197, 198), for the terminal and the history."""
    names = session.names().npcs
    lines = []
    for result in results:
        for effect in result.effects:
            if effect.type == "set_bond":
                who = names.get(effect.npc_id, effect.npc_id)
                memory = f": {effect.text}" if effect.text else ""
                lines.append(f"Remembered by {who}{memory} (attitude: {rules.ATTITUDE_NAMES[effect.attitude]})")
                if effect.tie:
                    lines.append(bonds.news(effect.tie, who))
            elif effect.type == "add_place_memory":
                lines.append(f"Place changed: {effect.text}")
    return lines


def create_character(
    conn: sqlite3.Connection,
    out: TextIO,
    ask: Ask,
    *,
    campaign_id: str = CAMPAIGN,
    content: Content = CONTENT,
    wiki: Wiki | None = None,
) -> str | None:
    """Leads through creation and creates the character. Every answer is checked at once; after an error the
    question comes again. Returns the player_id, or None if the input ends before."""

    def say(text: str = "") -> None:
        print(text, file=out)

    def answer(question: str, check: Callable[[str], object]) -> object:
        while True:
            line = ask(question)
            if line is None:
                return None
            try:
                return check(line.strip())
            except (InputError, character.CharacterError) as error:
                say(str(error))

    def name(line: str) -> str:
        line = character.check_text(line, character.MAX_NAME)
        player_id = character.check_name(line)
        taken = conn.execute(
            "SELECT 1 FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
        ).fetchone()
        if taken:
            raise character.CharacterError("player_exists", f"There is already a character named {line!r}.")
        return line

    def attributes(line: str) -> dict[str, int]:
        chosen = parse_attributes(line)
        character.check_attributes(chosen)
        return chosen

    main: tuple[str, ...] = ()

    def main_skills(line: str) -> tuple[str, ...]:
        chosen = parse_skills(line)
        character.check_skill_choice(chosen, rules.MAIN_SKILLS, "main skills")
        return chosen

    def side_skills(line: str) -> tuple[str, ...]:
        chosen = parse_skills(line)
        character.check_skills(main, chosen)
        return chosen

    def kit(line: str) -> str:
        names = {key: k.name for key, k in content.start_kits.items()}
        return character.check_kit(_find(line, names, "starting kit"), content).kit_id

    def text(limit: int, required: bool) -> Callable[[str], str]:
        return lambda line: character.check_text(line, limit, required=required)

    say("Create a new character.")
    chosen_name = answer("Name: ", name)
    if chosen_name is None:
        return None
    say(
        f"All attributes start at {rules.START_ATTRIBUTE}. Spend exactly {rules.START_ATTRIBUTE_POINTS} points,"
        f" none above {rules.MAX_START_ATTRIBUTE}. Those you do not name stay at {rules.START_ATTRIBUTE}."
    )
    say("  " + ", ".join(f"{a} {n}" for a, n in rules.ATTRIBUTE_NAMES.items()))
    chosen_attributes = answer(f"Attributes (e.g. {attribute_example(5)}): ", attributes)
    if chosen_attributes is None:
        return None
    say(f"{rules.MAIN_SKILLS} main skills at {rules.MAIN_SKILL_VALUE}, then {rules.SIDE_SKILLS} side skills at"
        f" {rules.SIDE_SKILL_VALUE}; separated by commas." + locked_skills_note())
    say("  " + ", ".join(skill.name for skill in rules.SKILLS.values()))
    main = answer("Main skills: ", main_skills)
    if main is None:
        return None
    side = answer("Side skills: ", side_skills)
    if side is None:
        return None
    say("Starting kits:")
    pages = (wiki or default_wiki()).pages
    for k in content.start_kits.values():
        items = ", ".join(f"{q} {pages[i].title if i in pages else i}" for i, q in k.items.items())
        say(f"  {k.name}: {format_money(k.money_pennies)}" + (f", {items}" if items else ""))
    chosen_kit = answer("Starting kit: ", kit)
    if chosen_kit is None:
        return None
    keepsake = answer("Keepsake of little value: ", text(character.MAX_KEEPSAKE, True))
    if keepsake is None:
        return None
    background = answer("Background (origin, contacts, enemies; may stay empty): ", text(character.MAX_BACKGROUND, False))
    if background is None:
        return None

    sheet = character.CharacterSheet(
        name=chosen_name,
        attributes=chosen_attributes,
        main_skills=main,
        side_skills=side,
        kit_id=chosen_kit,
        keepsake=keepsake,
        background=background,
    )
    try:
        player_id = apply.create_character(conn, campaign_id, sheet, content)
    except character.CharacterError as error:  # e.g. the same name, just created by someone else
        say(f"Not created: {error}")
        return None
    say(f"{sheet.name} is created.")
    return player_id


def locked_skills_note() -> str:
    """" Still locked: Drawing." when the setting has gifts that cannot be chosen yet; else nothing."""
    return u(" Still locked: {names}.", names=", ".join(rules.LOCKED_SKILLS.values())) if rules.LOCKED_SKILLS else ""


def run(lines: Iterable[str], session: Session, *, echo: bool) -> None:
    """Reads lines up to `quit` or end of file. `echo` shows prompt and input (for scripts)."""
    for line in lines:
        if echo:
            session.say(session.prompt() + line.rstrip("\n"))
        if not session.handle(line):
            break


def main(
    argv: list[str] | None = None,
    stdin: TextIO = sys.stdin,
    stdout: TextIO = sys.stdout,
    transport: llm.Transport | None = None,  # Tests: Attrappe statt Netz
) -> int:
    parser = argparse.ArgumentParser(prog="python -m valar.cli", description="Play ValarRP, without a model or with a game master (--modell).")
    parser.add_argument("--db", default="valar.db", help="the save (SQLite file), default: valar.db")
    parser.add_argument("--figur", help="play this character (name or ID) when there are several")
    parser.add_argument("--neu", action="store_true", help="create another character")
    parser.add_argument("--testfigur", action="store_true", help="new campaign with the test character, no creation")
    parser.add_argument("--modell", metavar="TOML", help="play with a game master; settings like modelle.example.toml")
    args = parser.parse_args(argv)

    def say(text: str) -> None:
        print(text, file=stdout)

    old = db.set_aside_outdated(args.db) if args.db != ":memory:" else None  # decision 227
    if old is not None:
        say(f"The old save is now {old.name}; a new game starts.")
    other = db.set_aside_other_setting(args.db, SETTING.name) if args.db != ":memory:" else None  # decision 254
    if other is not None:
        say(f"The save of another setting is now {other.name}; a new game starts.")
    conn = db.connect(args.db)
    try:
        db.init_schema(conn)
        interactive = stdin.isatty()
        lines = iter(stdin)

        def ask(question: str) -> str | None:
            if interactive:
                try:
                    return input(question)
                except EOFError:
                    return None
            line = next(lines, None)
            if line is not None:
                say(question + line.rstrip("\n"))
            return line

        if not conn.execute("SELECT 1 FROM campaign WHERE campaign_id = ?", (CAMPAIGN,)).fetchone():
            if args.testfigur:
                apply.create_campaign_from_content(conn, CAMPAIGN, CONTENT)
                say("New campaign with the test character created.")
            else:
                apply.create_campaign(conn, CAMPAIGN)
                say("New campaign created.")
        apply.cast_names(conn, CONTENT)
        apply.add_cast(conn, CONTENT)
        players = {
            row["player_id"]: row["name"]
            for row in conn.execute("SELECT player_id, name FROM player WHERE campaign_id = ? ORDER BY player_id", (CAMPAIGN,))
        }
        if args.figur:
            try:
                player_id = _find(args.figur, players, "character")
            except InputError as error:
                say(f"{error} There are: {', '.join(players.values()) or 'none yet'}.")
                return 2
        elif args.neu or not players:
            player_id = create_character(conn, stdout, ask)
            if player_id is None:
                say("Creation cancelled.")
                return 1
        elif len(players) == 1:
            (player_id,) = players
        else:
            say(f"There are several characters: {', '.join(players.values())}. Pick one with --figur NAME.")
            return 2

        game_master = None
        if args.modell:
            try:
                settings = llm.load_settings(args.modell)
            except (OSError, ValueError) as error:  # missing file, wrong TOML or field
                say(f"Settings not readable: {args.modell} ({type(error).__name__})")
                return 2
            client = llm.ModelClient(settings, llm.Ledger(conn), transport=transport)
            game_master = turn_pipeline.make_game_master(settings.pipeline, conn, client, campaign_id=CAMPAIGN,
                                                         player_id=player_id)
        session = Session(conn, stdout, player_id=player_id, game_master=game_master)
        if interactive:
            session.say("ValarRP with a game master. 'help' shows the commands." if game_master else
                        "ValarRP without a model. 'help' shows the commands.")
            session.show_look()
            while True:
                try:
                    line = input(session.prompt())
                except EOFError:
                    break
                if not session.handle(line):
                    break
        else:
            run(lines, session, echo=True)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
