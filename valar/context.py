"""Context builder (step 1j, decisions 137 to 144): what the model gets to know of the world in a turn.

Small enough for small models: a fixed block of state, and world knowledge in a fixed order of rank up to a
budget. The same save and the same input give the same context. Levels of knowledge the character does not
have never stand in it. The context builder only reads.
"""

import json
import math
import re
import sqlite3
import zlib
from dataclasses import dataclass
from typing import Literal

from valar import bonds, cards, climate, continent, drift, gathering, hearing, knowing, librarian, places, queries, rules, travel
from valar import said as said_in
from valar import schedule
from valar.content import CONTENT, Content, edges_text
from valar.db import npc_attributes
from valar.resolve import THREAD_TRUTH_AFTER, campaign_wiki
from valar.wiki import FREQUENCIES, Page, Wiki, default_wiki, flat_text, proper_names

# The heading over what the librarian brings (decisions 371 and 385)
LIBRARY = ("From the library (true, and for you alone: the character knows of it only what somebody tells or shows them. In brackets, who"
           " here can speak of it: who knows it tells it right, and so does a book in a library; hearsay is told vaguely, and where it is false in one thing they get one"
           " thing wrong and believe it; the others say they never heard of it. Never mention an entry that does not fit the player's words."
           " What the character is told goes into a note with the teller as source, hearsay as kind rumor)")
WORLD_BUDGET = 2000  # tokens for world knowledge per turn (decision 138, proposal)
MAX_OCCURRING = 6  # things at the place, common ones first
MAX_FACTS = 8  # notes are the memory of the story (decision 158)
SUMMARY_CHARS = 240  # stands in when a page has no `description`
# Hidden threads sleep until the character looks into things (decision 373); the truth after TRUTH_AFTER traces; public
# events are talked about for RECENT_DAYS days.
DIGS = re.compile(
    r"\b(?:search|examin|inspect|investigat|explor|snoop|spy|eavesdrop|shadow|sneak|rummag)\w*\b"
    r"|\blook(?:ing|s)?\s+(?:around|into|for|under|behind|inside|through|closer|closely)\b"
    r"|\b(?:listen|follow|watch)(?:ing|s)?\b|\bhid(?:e|es|ing|den)\b", re.IGNORECASE)
TRUTH_AFTER = THREAD_TRUTH_AFTER
RECENT_DAYS = 7
CATCH_UP_MINUTES = 12 * 60  # apart this long: the storyteller tells how a person moved on (decision 294)
LEFT = "Spoke in the last lines but is not here now: {who}. They say and do nothing here."
MAX_HEARD = 2  # what a person has heard said of the character, newest (decision 295)
MAX_SEEN_DEEDS = 3  # what a person saw the character do, newest first (decision 294)
# "I hit him": whoever the last story named may be meant (366)
HIM_OR_HER = re.compile(r"\b(?:he|him|his|she|her|hers|they|them|their)\b", re.IGNORECASE)
CROWD = 5  # more people here than this: a thread's person counts only when named

Level = Literal["full", "summary"]

# The order in which actions are offered (decision 142).
ACTION_ORDER = (
    "narrate",
    "move",
    "examine",
    "gather",
    "meet_npc",
    "talk",
    "contest",
    "attempt",
    "submit_quest_items",
    "give_money",
    "record_fact",
    "mark_scarcity",
    "create_page",
    "sleep",
    "raise_attribute",
)


def estimate_tokens(text: str) -> int:
    """A rough estimate without a tokenizer: four characters per token, rounded up. Good enough for the budget."""
    return math.ceil(len(text) / 4)


@dataclass(frozen=True)
class Item:
    """An entry of world knowledge in the context."""

    section: str  # ort, figur, leute, notizen, genannt, gepaeck, vorkommen
    key: str  # page ID, or figur, npc:ID or fakt:N
    level: Level
    text: str

    @property
    def tokens(self) -> int:
        return estimate_tokens(self.text)


@dataclass(frozen=True)
class TurnContext:
    state: str  # the character's state, always there, does not count against the budget
    items: tuple[Item, ...]
    dropped: tuple[tuple[str, str], ...]  # (key, reason)
    actions: tuple[str, ...]
    budget: int

    @property
    def tokens(self) -> int:
        return sum(item.tokens for item in self.items)

    def manifest(self) -> dict:
        """What went into the model, for the turn (decision 143)."""
        return {
            "pages": [[item.key, item.level] for item in self.items],
            "dropped": [list(entry) for entry in self.dropped],
            "tokens": self.tokens,
            "budget": self.budget,
        }

    def render(self, *, actions: bool = True) -> str:
        titles = {
            "ort": "Place",
            "figur": "The character",
            "leute": "People here",
            "geschehen": "What happened here (true)",
            "geschichten": "Stories under way in the world (true; the character knows only what they saw or heard; these"
                           " go on without them; what stood so for days has moved on when it comes up again)",
            "notizen": "The character's notes",
            "genannt": LIBRARY,
            "gepaeck": "Pack",
            "vorkommen": "Found here",
            "schule": "School roster (these people exist; never introduce them as new)",
            "faeden": "Hidden threads (the character knows only their own notes; follow each thread's last line)",
            "gerede": "Talk of the castle (this happened; mention it only where someone would talk about it)",
        }
        lines = ["# State", self.state]
        section = None
        for item in self.items:
            if item.section != section:
                section = item.section
                lines += ["", f"# {titles[section]}"]
            lines.append(item.text if item.level == "full" else f"- {item.text}")
        if actions:
            lines += ["", "# Possible actions", ", ".join(self.actions)]
        return "\n".join(lines)


def build_context(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    player_id: str,
    content: Content = CONTENT,
    wiki: Wiki | None = None,
    player_input: str = "",
    narration: str = "",
    budget: int = WORLD_BUDGET,
) -> TurnContext:
    """Builds the context of a turn. `player_input` and `narration` (the last one) bring in the pages they name."""
    content = places.grown(conn, campaign_id, content)  # decision 289
    world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
    status = queries.status(conn, campaign_id=campaign_id, player_id=player_id, content=content)
    seen = queries.look(conn, campaign_id=campaign_id, player_id=player_id, content=content, wiki=wiki)
    notes = queries.facts(conn, campaign_id=campaign_id, player_id=player_id)
    player = conn.execute(
        "SELECT * FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()

    def known(page: Page) -> list[str]:
        return queries.known_texts(conn, campaign_id, player, page)  # only levels that are learned or visible without a roll

    candidates: list[tuple[str, str, list[tuple[Level, str]]]] = []

    # decision 289: a place grown in play is its own sentence, off the written place whose page follows; decision 291:
    # a written place too (its page is often the whole castle's), so what the author writes of it reaches the story
    location = content.locations.get(seen.location_id)
    if location is not None and location.grown:
        parent = content.locations[location.parent_id].name
        candidates.append(("ort", f"grown:{location.location_id}", [("full", f"{location.name} (off {parent}):"
                                                                              f" {location.description}")]))
    elif location is not None:
        candidates.append(("ort", f"place:{location.location_id}", [("full", f"{location.name}: {location.description}")]))
    realms = drift.load(conn, campaign_id)  # decision 386: how the realms stand today
    # 1. Place: its whole page, with what the character knows about it.
    place = _place_page(world, content, seen.location_id)
    if place is not None:
        candidates.append(("ort", place.page_id, _levels(place, known(place), full=True)))

    # decision 362: the region round about: whole for whoever travels there, and the lie of the land; the college needs neither
    around = world.surroundings(content, seen.location_id) if location is not None else None
    if around is not None and content.away(seen.location_id):
        candidates += [("ort", page.page_id, _levels(page, known(page), full=True)) for page in around.regions[:1]]
        candidates += [("ort", page.page_id, _levels(page, known(page))) for page in around.landscapes]
        realm = world.pages.get(content.locations[content.top(seen.location_id)].realm or "")  # decision 382
        if realm is not None:
            today = drift.now(realms, realm.page_id, status.clock.day)
            candidates.append(("ort", realm.page_id, [(level, f"{text} {today}".strip()) for level, text in _levels(realm, known(realm), full=True)]))
    now_here = climate.here(content, world, seen.location_id, status.clock.day)
    if now_here is not None:
        candidates.append(("ort", "season", [("full", f"Season: {climate.season_name(content, status.clock.day)}."
                                                      f" {_sentence(now_here.about)}")]))

    # The character's background and personal thing (soft state from creation, decision 151).
    family = content.families.get(status.family)  # decision 280
    rules_there = [drift.reign(realms, realm) for realm in drift.ruled_by(realms, status.name)]  # decisions 388 and 391
    if status.background or status.keepsake or family or status.gender or rules_there:
        parts = [f"The character is a {status.gender}."] if status.gender else []  # decision 293
        parts += [f"Family: {family.name}. {family.description}"] if family else []
        parts += [f"Background: {status.background}"] if status.background else []
        parts += [f"Keepsake: {status.keepsake}"] if status.keepsake else []
        parts += rules_there
        candidates.append(("figur", "figur", [("full", " ".join(parts))]))

    # Place memory: what outcomes changed here, as truth (decision 198).
    if seen.place_memory:
        candidates.append(("geschehen", "ort-gedaechtnis", [("full", " ".join(seen.place_memory))]))
    # decision 289: lore the story set down about this place, the written place it is off, or the people here
    anchor = content.locations.get(content.anchor(seen.location_id))
    lore = places.lore_about(conn, campaign_id, [seen.name, anchor.name if anchor else None,
                                                 *(npc.name for npc in seen.npcs)])
    if lore:
        candidates.append(("geschehen", "lore", [("full", "Set down earlier (true): " + " ".join(
            line if line.endswith((".", "!", "?")) else line + "." for line in lore))]))

    # decision 297: what the character owes, and to whom
    owes = {}
    for debt in status.debts:
        late = f", overdue by {debt.overdue} day{'s' if debt.overdue != 1 else ''}" if debt.overdue else ""
        terms = f" ({debt.terms})" if debt.terms else ""
        owes.setdefault(debt.npc_id, []).append(f"{rules.format_money(debt.owed)} by day {debt.due_day}{late}{terms}")
    if owes:
        names = {d.npc_id: d.name for d in status.debts}
        candidates.append(("figur", "debts", [("full", "The character owes: " + "; ".join(
            f"{names[npc_id]} {', '.join(lines)}" for npc_id, lines in owes.items()) + ".")]))

    # decision 294: what the character's body carries now
    status_minutes = status.clock.game_minutes
    carries = queries.player_body(conn, campaign_id, player_id, status_minutes)
    if carries:
        candidates.append(("figur", "body", [("full", "The character carries: " + ", ".join(carries)
                                               + ". It shows, and it weighs on rolls.")]))
    seen_deeds = deeds_seen(conn, campaign_id, player_id)
    words = conn.execute("SELECT holder, teller_id, text FROM word WHERE campaign_id = ? AND player_id = ?"
                         " ORDER BY word_id DESC", (campaign_id, player_id)).fetchall()  # decision 295
    school = [row[2] for row in words if row[0] == "school"][:MAX_HEARD]
    if school:
        candidates.append(("figur", "word", [("full", "Said of the character around the school (they may not know): "
                                               + " ".join(_sentence(line) for line in reversed(school)))]))
    circles = {row[0]: row[1] for row in conn.execute("SELECT npc_id, circle FROM npc WHERE campaign_id = ?",
                                                      (campaign_id,))}

    strong = strengths(conn, campaign_id, [npc.npc_id for npc in seen.npcs]) if rules.FORMULAS else {}
    # 2. NPCs present, with their template's sentence, what they want and fear, attitude and memory (197).
    present = {npc.npc_id: npc for npc in seen.npcs}
    cast = {member.npc_id: member for member in content.cast}
    # In a crowd (a meal, a lesson) only those the player or the last narration names bring their thread (262).
    spoken = f"{player_input}\n{narration}"
    said = spoken.casefold()
    close = set(present) if len(present) <= CROWD else {
        npc.npc_id for npc in seen.npcs if _name_said(npc.name, spoken)}
    candidates += _threads(campaign_id, content, status, seen.location_id, close, notes, conn, said, content.threads,
                           digs=DIGS.search(player_input) is not None)
    for npc in seen.npcs:
        template = world.pages.get(npc.template_id)
        extra = f" {template.description}" if template and template.description and npc.npc_id not in cast else ""
        soul = "".join(f" {label}: {text}" for label, text in (("Wants", npc.wants), ("Fears", npc.fears)) if text)
        since = rules.clock(npc.tie_since, content.start_minute_of_day)[0] if npc.tie_since is not None else None
        bond = f" Attitude toward the character: {rules.ATTITUDE_NAMES[npc.attitude]}{bonds.told(npc.tie, since)}."
        past = f" So far between them: {' '.join(npc.memories)}" if npc.memories else ""
        # Measured: with the content here, the NPC confessed to mere urging (decision 239).
        if any(note.text == npc.secret for note in notes):
            secret = f" Secret the character knows: {npc.secret}"
        else:
            secret = ""
        member = cast.get(npc.npc_id)
        role = _cast_note(member, content, schedule.year_of(content, status.clock.day)[0], called=status.circle is not None) if member else npc.template_title
        if npc.npc_id not in close:  # decision 281: in a crowd only the named get their whole line
            candidates.append(("leute", f"npc:{npc.npc_id}", [("summary", f"{npc.name} ({role}).{bond}")]))
            continue
        # decision 293: how they meet what is done to them; a game begun before the edges takes them from the cast
        written = edges_text("", member.temperament, member.lines, member.pull) if member and not npc.edges else ""
        edges = f" {npc.edges or written}" if npc.edges or written else ""
        # decision 366: with several here, only who is spoken to or acted on brings what lies beneath; measured: with
        # everyone's wishes, fears and secrets in every turn, all of them played theirs out over the soup
        if len(present) > 1 and not _name_said(npc.name, player_input) and not (
                HIM_OR_HER.search(player_input) and _name_said(npc.name, narration)):
            gender = re.match(r" Gender: [^.]*\.", edges)  # whether it is he or she must always be known
            soul = secret = ""
            edges, extra = "", extra + (gender[0] if gender else "")
        beneath = f" Beneath, never shown unasked:{soul}{edges}{secret}" if soul or edges or secret else ""
        # decision 294: what their body carries, where they stand now, and a catch-up after time apart
        body = f" Carries: {', '.join(npc.body)}." if npc.body else ""
        now_line = f" Now: {npc.state}" if npc.state else ""
        apart = (status_minutes - npc.last_met) if npc.last_met is not None else None
        if apart is not None and apart >= CATCH_UP_MINUTES and (npc.state_at is None or npc.state_at <= npc.last_met):
            catch_up = (f" Last with the character {_ago(apart)}: tell in passing how they moved on since, true to their"
                        " edges and what passed between them, and record it with state.")
        else:
            catch_up = ""
        if npc.npc_id in owes:
            witnessed_debt = (f" The character owes them {'; '.join(owes[npc.npc_id])}: they remember it and collect it"
                              " in their own way.")
        else:
            witnessed_debt = ""
        saw = seen_deeds.get(npc.npc_id, [])
        witnessed = f" Saw the character: {' '.join(saw)}" if saw else ""
        circle = member.circle if member else circles.get(npc.npc_id)
        holders = {npc.npc_id, "school"} | ({f"circle:{circle}"} if circle else set())
        heard = [row[2] for row in words if row[0] in holders and row[1] != npc.npc_id][:MAX_HEARD]
        if heard:
            witnessed += " Has heard said of the character: " + " ".join(_sentence(line) for line in reversed(heard))
        from_where = npc.origin or (member.origin if member else "")  # decision 371; a game begun before it has none written down
        origin = f" From {from_where}." if from_where else ""
        resists = f" On the d20: {strong[npc.npc_id]}." if npc.npc_id in strong and (len(present) <= 3 or _name_said(npc.name, spoken)) else ""
        line = f"{npc.name} ({role}): {npc.description}.{origin}{extra}{resists}{body}{now_line}{bond}{past}{witnessed}{witnessed_debt}{catch_up}{beneath}"
        candidates.append(("leute", f"npc:{npc.npc_id}", [("summary", line)]))

    # decision 398: whoever spoke a moment ago and is not here now has gone, to a lesson or their bed, and the story should know it
    left = [f"{row['name']} (now: {content.locations[row['location_id']].name})" for row in conn.execute(
        "SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL ORDER BY name", (campaign_id,))
        if row["npc_id"] not in present and f"[[{row['name']}]]" in narration and row["location_id"] in content.locations]
    if left:
        candidates.append(("leute", "left", [("full", LEFT.format(who=", ".join(left)))]))

    # decision 361: the game master's own storylines, those of this place and of the words first, then the latest
    stories = _stories(conn, campaign_id, {seen.location_id, content.anchor(seen.location_id), content.top(seen.location_id)},
                       said, status.clock.game_minutes)
    if tidings := _tidings(realms, content, seen.location_id, status.clock.day):
        stories = [tidings, *stories]
    if stories:
        candidates.append(("geschichten", "stories", [("full", "\n".join(stories))]))

    # The written cast who are not here, one line each, so the model uses them and invents no doubles (254).
    # Decision 282: names only, so no doubles are invented; who is named gets their line; the dead and vanished apart.
    school_year = schedule.year_of(content, status.clock.day)[0]
    gone = {row[0]: (row[1], row[2]) for row in conn.execute(
        "SELECT npc_id, gone, gone_why FROM npc WHERE campaign_id = ? AND gone IS NOT NULL", (campaign_id,))}
    away = [m for m in content.cast if m.npc_id not in present and m.npc_id not in gone]
    named = [m for m in away if _name_said(m.name, spoken)]
    parts = [f"{m.name} ({_cast_note(m, content, school_year, called=status.circle is not None)})" for m in named]
    rest = [m.name for m in away if m not in named and m.role != "townsfolk"]
    parts += [f"{m.name} ({_cast_note(m, content, school_year, called=status.circle is not None)})" for m in away if m not in named and m.role == "townsfolk"]
    # decision 284: the people met in play belong to the world too; those with a role at school are named with the cast
    written = {m.npc_id for m in content.cast}
    for row in conn.execute("SELECT npc_id, name, description, role, circle, location_id FROM npc"
                            " WHERE campaign_id = ? AND gone IS NULL ORDER BY name", (campaign_id,)):
        if row["npc_id"] in written or row["npc_id"] in present:
            continue
        if _name_said(row["name"], spoken):
            circle = content.circles.get(row["circle"]) if row["circle"] else None
            where = content.locations.get(row["location_id"])
            note = (f"{row['role']}{', ' + circle.name if circle else ''}" if row["role"]
                    else f"met at {where.name if where else row['location_id']}")
            parts.append(f"{row['name']} ({note}): {row['description']}")
        elif row["role"]:
            rest.append(row["name"])
    if rest:
        parts.append("Also at school: " + ", ".join(rest))
    names = {row[0]: row[1] for row in conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (campaign_id,))}
    for how, label in (("dead", "Dead"), ("vanished", "Vanished, nobody knows where")):
        who = [f"{names.get(n, n)} ({why})" for n, (h, why) in gone.items() if h == how]
        if who:
            parts.append(f"{label}: {'; '.join(who)}")
    if parts:
        candidates.append(("schule", "schule", [("full", "; ".join(parts))]))

    # 3. Notes: first those on the place, on NPCs present and on what is named, then the newest.
    named = mentioned(world, f"{player_input}\n{narration}")
    relevant_keys = {place.page_id if place else None, *present, *(p.page_id for p in named)}
    ordered = sorted(
        enumerate(notes),
        key=lambda pair: (pair[1].subject not in relevant_keys and pair[1].source_npc_id not in present, -pair[0]),
    )
    for index, note in ordered[:MAX_FACTS]:
        kind = "Rumor" if note.kind == "rumor" else "Fact"
        source = f" (from {present[note.source_npc_id].name})" if note.source_npc_id in present else ""
        candidates.append(("notizen", f"fakt:{index + 1}", [("summary", f"{kind}: {note.text}{source}")]))

    # decision 382: a land that is named wakes, and so does a town, with whose it is
    round_here = {page.page_id for page in around.regions} if around is not None else set()
    lands = [page for page in mentioned(world, f"{player_input}\n{narration}", lands=True) if page.page_id not in round_here]
    lands += [world.pages[key] for key in drift.named(realms, player_input) if key in world.pages]
    earth = continent.of(content)
    if earth is not None and location is not None:
        for key in earth.named(player_input, near=location.point)[:MAX_TOWNS_NAMED]:
            town = content.locations.get(key)
            if town is not None and content.top(seen.location_id) != key:
                candidates.append(("genannt", f"place:{key}", [("full", f"{town.name}: {town.description}")]))
                lands += [world.pages[page_id] for page_id in (town.region, town.realm) if page_id in world.pages]
    have = {page.page_id for page in named}
    named += [page for page in {page.page_id: page for page in lands}.values() if page.page_id not in have]

    # 4. The library (decision 385): the pages named and those the player's words mean, the first ones whole, each with who
    # of the people here knows it (371).
    persons = {word for name in (*(m.name for m in content.cast), *(npc.name for npc in seen.npcs), status.name)
               for word in re.findall(r"\w+", name.casefold())} - FILLERS
    here = {place.name for place in content.locations.values()} | {skill.name for skill in rules.SKILLS.values()}  # lessons too
    found = librarian.search(world, player_input, _last_input(conn, campaign_id, player_id), named, persons, here)
    shelf = [page for page in named if page.game.template is None][:MAX_NAMED] + [world.pages[hit.page_id] for hit in found]
    folk = knowing.people(conn, campaign_id, sorted(present, key=lambda n: (not _name_said(present[n].name, player_input), n not in close)),
                          world, content) if shelf else []
    for number, page in enumerate(shelf):
        who = knowing.line([(person.name, knowing.knows(campaign_id, person, page, world, content)) for person in folk])
        levels = _levels(page, known(page), full=number < MAX_WHOLE)
        if number < MAX_WHOLE:  # what it is and where stands in the description: without it nobody can place the entry
            what = flat_text(page.description or "")
            levels[0] = ("full", levels[0][1].replace(f"{page.title}: ", f"{page.title}: {what} " if what else f"{page.title}: ", 1)
                         + _at_home(world, page, content)
                         + (gathering.home(world, content, page, seen.location_id, status.clock.day) if page.type == "Pflanze" and content.timetable else "")
                         + _living(world, page))
        today = drift.now(realms, page.page_id, status.clock.day)
        candidates.append(("genannt", page.page_id, [(level, " ".join(filter(None, (text, today, who)))) for level, text in levels]))
    candidates += [("genannt", page.page_id, _levels(page, known(page), full=True)) for page in named if page.game.template is not None]
    missing = librarian.missing(world, player_input, persons | {npc.name for npc in seen.npcs} | _names(content, world)
                                | drift.names(realms))
    if missing:
        candidates.append(("genannt", "missing", [("full", missing)]))

    # 5. Things in the pack with a page of their own.
    for item_id in status.inventory:
        if (item_page := world.pages.get(content.page_id(item_id))) is not None:
            candidates.append(("gepaeck", item_page.page_id, _levels(item_page, known(item_page))))

    # 6. What occurs at the place: common ones first, a few at most.
    # decision 362: with more than there is room for, another choice every day, the common ones likelier
    things = seen.things if len(seen.things) <= MAX_OCCURRING else sorted(seen.things, key=lambda thing: zlib.crc32(
        f"{status.clock.day}:{seen.location_id}:{thing.page_id}".encode()) * (1 + FREQUENCIES.index(thing.frequency)))
    for thing in things[:MAX_OCCURRING]:
        page = world.pages[thing.page_id]
        candidates.append(("vorkommen", page.page_id, _levels(page, thing.known)))

    items, dropped, used, remaining = [], [], set(), budget
    for section, key, levels in candidates:
        if key in used:
            continue
        for level, text in levels:
            if estimate_tokens(text) <= remaining:
                items.append(Item(section, key, level, text))
                used.add(key)
                remaining -= estimate_tokens(text)
                break
        else:
            dropped.append((key, "budget"))
            used.add(key)

    return TurnContext(
        state=_state(status, seen, content, f"{player_input}\n{narration}" if player_input else ""),
        items=tuple(items),
        dropped=tuple(dropped),
        actions=_actions(status, seen),
        budget=budget,
    )


def _threads(campaign_id: str, content: Content, status: queries.StatusResult, location_id: str, present: set[str],
             notes: list, conn: sqlite3.Connection | None = None, said: str = "", threads: dict | None = None,
             digs: bool = False) -> list[tuple[str, str, list[tuple[Level, str]]]]:
    """The questlines in this scene. They sleep (decision 373): one wakes when its words are spoken, or when the character
    looks into things (`digs`) or is on it already where its places or people are. No trace is ever shown in passing. The
    truth comes only after the character has noted enough traces, the stakes once they are on it. No timeline: what has
    changed, the character changed."""
    day = status.clock.day
    school_year = schedule.year_of(content, day)[0]
    outcomes = queries.thread_changes(conn, campaign_id) if conn else {}
    deeds = [f"Day {row[0]}: {row[1]}" for row in conn.execute(  # decision 267
        "SELECT day, text FROM talk WHERE campaign_id = ? AND day > ? ORDER BY talk_id DESC LIMIT 6",
        (campaign_id, day - RECENT_DAYS))][::-1] if conn else []
    out: list[tuple[str, str, list[tuple[Level, str]]]] = []
    if deeds:
        out.append(("gerede", "gerede", [("full", " ".join(deeds))]))
    threads = content.threads if threads is None else threads
    remembered = year_remembered(content, day, outcomes, threads)
    if remembered:
        out.append(("gerede", "jahr", [("full", remembered)]))
    for key, thread in threads.items():
        if thread.year > school_year:  # a secret of a later year does not exist yet (decision 282)
            continue
        spoken = any(_said(word, said) for word in thread.words)
        found = sum(1 for note in notes if note.subject == key)
        near = location_id in thread.places or bool(present & set(thread.people))
        if not spoken and not (near and (digs or found)):
            continue
        parts = [f'{thread.title} (note subject "{key}"). Traces, for when the character looks, asks, follows or'
                 f" waits (use these, invent no others): {' '.join(thread.traces)}"]
        if found >= 1 and thread.stakes:
            parts.append(f"At stake when the character meddles and fails (a failed roll, being caught): {thread.stakes}"
                         ' Only after such a failure may someone die or vanish: {"type": "gone", "who": "name", "how":'
                         ' "dead" or "vanished", "why": "one sentence"}.')
        if found >= TRUTH_AFTER:
            parts.append("The truth, which can come out now if the character pushes (a won roll, a confession, a find):"
                         f" {thread.truth}")
        changed = outcomes.get(key)
        if changed is None and found >= TRUTH_AFTER:
            parts.append(f'When the character\'s own deed changes how this goes (they report it, stop it, expose'
                         f' or help someone), add the change {{"type": "thread", "key": "{key}", "outcome": "one'
                         f' sentence"}}.')
        if changed is not None:
            parts.append(f"The character changed this on day {changed[0]}: {changed[1]} What follows comes from that.")
        parts.append(f'A trace the character finds becomes a note with subject "{key}".')
        parts.append("Do not bring it up unless the character does.")
        out.append(("faeden", f"faden:{key}", [("full", " ".join(parts))]))
    return out


def _said(word: str, text: str) -> re.Match[str] | None:
    """Where a trigger word stands in the casefolded text, as a whole word or phrase (decision 282)."""
    if not word:
        return None
    return re.search(rf"(?<!\w){re.escape(word.casefold())}(?!\w)", text)


FILLERS = {"von", "van", "der", "the", "brother", "mother"}  # "my mother" is not Mother Holm (340)


def _name_said(name: str, text: str) -> bool:
    """A part of a person's name stands in the text as a word of its own, also "Idas" (decision 310: "Kehr" stood in
    every "zurückkehren", and "weil" is no magister). Short names ("Ida") count too: whole words are safe."""
    return any(said_in.names(part, text) for part in name.split() if len(part) >= 3 and part.casefold() not in FILLERS
               and part.casefold() not in TITLES)


TITLES = {"magister", "magistra", "mother", "brother", "sister", "rector", "father"}


def year_remembered(content: Content, day: int, outcomes: dict[str, tuple[int, str]],
                    threads: dict | None = None) -> str | None:
    """On the day of the end-of-year feast (decisions 279, 282): what the character changed this year, as the castle
    saw it. Nothing scripted: a year in which the character changed nothing is not summed up."""
    if content.year is None or not content.threads or schedule.term_of(content, day) is None:
        return None
    year, day_of_year = schedule.year_of(content, day)
    if day_of_year != content.year.terms[-1].last:
        return None
    threads = content.threads if threads is None else threads
    lines = [f"{threads[key].title}: {text}" for key, (when, text) in outcomes.items()
             if key in threads and schedule.year_of(content, when)[0] == year]
    if not lines:
        return None
    return ("Tonight is the end-of-year feast. What the character changed this year, known as far as others saw it,"
            " for the speeches and the talk at the tables: " + " ".join(lines))


def _cast_note(member, content: Content, year: int = 1, *, called: bool = True) -> str:
    """"she; first-year, storm-born; Wellspring" for the written cast (decision 254); the year moves on (281). Before
    the Trial has called them a first-year has no Circle (397; measured: a place at "the Wardstone bench" an hour before it)."""
    circle = content.circles[member.circle].name if member.circle in content.circles else None
    if circle and not called and member.role == "student" and "first-year" in member.title:
        circle = f"no Circle yet, the Trial will say {circle}"
    title = schedule.title_in_year(member.title, year) if member.title else member.role
    return "; ".join(part for part in (member.pronouns, title, circle) if part)


# decisions 364 and 386: the heading over what people speak of; it must not pull a scene toward politics
TIDINGS = ("Of the realms (far from most scenes; people hear of it as news and rumour, nobody brings it up without a reason; what the"
           " character or a story here has changed goes first): {news}")


def _tidings(realms: drift.World, content: Content, location_id: str, day: int) -> str:
    """What people here speak of the realms (374): how it stands with them, and news from elsewhere."""
    news = drift.news(realms, content, location_id, day)
    return TIDINGS.replace("{news}", " ".join(news)) if news else ""


def _stories(conn: sqlite3.Connection, campaign_id: str, here: set[str], said: str, now: int) -> list[str]:
    rows = conn.execute("SELECT title, now, location_id, touched FROM storyline WHERE campaign_id = ? AND over = 0"
                        " ORDER BY touched DESC, rowid DESC", (campaign_id,)).fetchall()
    rows.sort(key=lambda row: not (row[2] in here or any(
        len(word) > 4 and word in said for word in re.findall(r"\w+", row[0].casefold()))))
    return [f"{row[0]}: {_sentence(row[1])}" + (f" (as of {_ago(now - row[3])})" if now - row[3] >= rules.MINUTES_PER_DAY else "")
            for row in rows[:MAX_STORIES_SHOWN]]


def _place_page(world: Wiki, content: Content, location_id: str) -> Page | None:
    if location_id not in content.locations:
        return None
    return world.surroundings(content, location_id).location


def _summary(page: Page) -> str:
    if page.description:
        return f"{page.title}: {page.description}"
    text = " ".join(flat_text(page.body).split())
    return f"{page.title}: {text[:SUMMARY_CHARS].rstrip()}{'…' if len(text) > SUMMARY_CHARS else ''}"


def _sentence(line: str) -> str:
    return line if line.endswith((".", "!", "?", '"')) else line + "."


def _ago(minutes: int) -> str:
    """"two days ago", "a few hours ago" (decision 294)."""
    days = minutes // (24 * 60)
    if days >= 2:
        return f"{days} days ago"
    return "a day ago" if days == 1 else "half a day ago"


def deeds_seen(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> dict[str, list[str]]:
    """What each person saw the character do (decision 294): npc_id -> deeds, oldest first, at most MAX_SEEN_DEEDS."""
    out: dict[str, list[str]] = {}
    for text, witnesses in conn.execute("SELECT text, witnesses FROM deed WHERE campaign_id = ? AND player_id = ?"
                                        " ORDER BY deed_id DESC", (campaign_id, player_id)):
        line = text if text.endswith((".", "!", "?")) else text + "."
        for npc_id in json.loads(witnesses):
            if len(out.setdefault(npc_id, [])) < MAX_SEEN_DEEDS:
                out[npc_id].insert(0, line)
    return out


def _levels(page: Page, known: list[str], *, full: bool = False) -> list[tuple[Level, str]]:
    """The possible levels of an entry, the most detailed first. What is known always comes along."""
    knowledge = "".join(f" The character knows: {text}" for text in known)
    levels: list[tuple[Level, str]] = []
    if full:
        levels.append(("full", f"{page.title}: {flat_text(page.body)}{knowledge}"))
    levels.append(("summary", _summary(page) + knowledge))
    return levels


MAX_LIVING = 5  # beasts and plants each named with a land


def _at_home(world: Wiki, page: Page, content: Content) -> str:
    """In which countries a beast, a plant or a thing is found: the player asks for "the south", not for its swamp."""
    if page.type not in ("Tier", "Pflanze", "Gegenstand"):
        return ""
    lands = sorted(world.pages[region].title for region in knowing.spread(page, world, content) if region in world.pages)
    return f" Found in: {', '.join(lands[:MAX_LIVING])}{' and elsewhere' if len(lands) > MAX_LIVING else ''}." if lands else ""


def _living(world: Wiki, page: Page) -> str:
    """What lives and grows in a land that was asked about, the common first: else the storyteller makes beasts up."""
    if page.type not in ("Region", "Landschaft"):
        return ""
    found: dict[str, list[tuple[int, str]]] = {"Tier": [], "Pflanze": []}
    for other in world.pages.values():
        rarity = [FREQUENCIES.index(occurs.frequency) for occurs in other.game.occurs if occurs.where == page.page_id]
        if other.type in found and rarity:
            found[other.type].append((min(rarity), other.title))
    return "".join(f" {label}: {', '.join(title for _, title in sorted(found[kind])[:MAX_LIVING])}."
                   for kind, label in (("Tier", "Beasts there"), ("Pflanze", "Plants there")) if found[kind])


def _last_input(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> str:
    row = conn.execute("SELECT player_input FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 1",
                       (campaign_id, player_id)).fetchone()
    return row[0] if row else ""


def _names(content: Content, world: Wiki) -> set[str]:
    """Every name the game knows."""
    earth = continent.of(content)
    return {*(place.name for place in content.locations.values()), *(m.name for m in content.cast), *(c.name for c in content.circles.values()),
            *([site.name for site in earth.sites.values()] if earth else []),
            *(name for page in world.pages.values() for name in (page.title, *page.game.aliases))}


def mentioned(world: Wiki, text: str, lands: bool = False) -> list[Page]:
    """Pages whose title, ID or alias stands in the text as a whole word, in the order they appear. `lands`: the regions
    instead, by their own names only ("the Southlands", not "the south")."""
    if not text.strip():
        return []
    lowered = text.casefold()
    found: list[tuple[int, str, Page]] = []
    for page in world.pages.values():
        if page.status == "deprecated" or page.type == "Landschaft" or (page.type == "Region") != lands:
            continue
        for name in proper_names(page) if lands else (page.title, page.page_id.replace("-", " "), *page.game.aliases):
            match = _said(name, lowered)
            if match:
                found.append((match.start(), page.page_id, page))
                break
    return [page for _, _, page in sorted(found)]


MAX_NAMED, MAX_WHOLE = 6, 3  # entries named that a turn brings, and how many entries come whole (385)
MAX_STORIES_SHOWN = 6  # storylines in the state (decision 361)
MAX_TOWNS_NAMED = 3  # towns of the continent whose line a turn's words bring (382)
MAX_FOUNDED_AFIELD = 8  # founded places among the far ones, the nearest first (361)
AFIELD_DAYS = 10  # what lies farther off on foot is no neighbourhood: it is told when somebody speaks of it (382)
MAX_AFIELD = 24  # decision 298: the far places named in the state (the whole written map, nearest first)


def span(minutes: int) -> str:
    """A travel time as people say it: "25 min", "4 h 35 min"."""
    if minutes < 120:
        return f"{minutes} min"
    if nights := travel.nights(minutes, travel.day_minutes("foot")):  # decision 364
        return f"{nights + 1} days"
    return f"{minutes // 60} h" + (f" {minutes % 60} min" if minutes % 60 else "")


NEAR_M = 100  # metres: closer by, the way needs no distance


def _close(minutes: int) -> bool:
    return travel.nights(minutes, travel.day_minutes("foot")) < AFIELD_DAYS


def _way(e: queries.Exit) -> str:
    extra = [span(e.minutes)] + ([f"{travel.far(e.distance_m)} {e.direction or ''}".strip()] if e.distance_m >= NEAR_M else []) + ([rules.format_money(e.fare_pennies)] if e.fare_pennies else [])
    return f"{e.name} ({', '.join(extra)}" + (f"; {e.danger})" if e.danger else ")")


def _wider(seen: queries.LookResult, content: Content, student: bool = True, words: str = "") -> list[str]:
    """Decision 298: the law where the character is, being away from the college, and the big map beyond the ways."""
    lines = []
    law = content.law_at(seen.location_id)
    if law is not None:
        lines.append(f"Law here: {law.watch} (a fine, the stocks, the cell). Caught by the watch (a roll lost or given"
                     " up), the character is sentenced.")
    elif content.away(seen.location_id):
        lines.append("Law here: no watch; whoever is wronged settles it themselves.")
    if student and schedule.BINDS and content.away(seen.location_id):
        lines.append("Away from the college: missed classes count as absence, and a night away is noticed.")
    here = content.top(seen.location_id)
    at = content.locations[here]
    lines.append(f"Position on the map (metres east and north of the ferry landing): {content.locations[seen.location_id].x},"
                 f" {content.locations[seen.location_id].y}")
    if words and content.locations[seen.location_id].indoors and not cards.shown("afield", words):  # the long list only when it is about the way (400)
        return lines
    earth = continent.of(content)
    if earth is not None and content.away(seen.location_id):  # decision 382: what sleeps round about, and how names sound there
        towns = [(far, site) for far, site in earth.near(at.x, at.y) if site.site_id != here]
        if towns:
            lines.append("Round about, as the crow flies: " + ", ".join(
                f"{site.name} ({site.kind}, {travel.far(far)} {rules.compass(at.point, (site.x, site.y)) or ''}".rstrip() + ")" for far, site in towns) + ".")
        if sounds := earth.sounds(at.x, at.y):
            lines.append(f"How names sound here: places like {', '.join(sounds['places'])}; people like {', '.join(sounds['people'][:6])}.")
    near = {e.location_id for e in seen.exits} | {here}
    far, founded = [], []
    for location_id, location in content.locations.items():
        if location.parent_id or location.grown or location_id in near:
            continue
        minutes = content.path_minutes(here, location_id)
        if minutes is not None and (_close(minutes) or location_id == content.start_location_id):
            where = f"{travel.far(round(math.dist(at.point, location.point)))} {rules.compass(at.point, location.point) or ''}".strip()
            (founded if location.founded else far).append((minutes, location.name, where))
    if far := sorted(far)[:MAX_AFIELD] + sorted(founded)[:MAX_FOUNDED_AFIELD]:
        lines.append("Further afield (on foot, by the roads; distance as the crow flies): " + ", ".join(
            f"{name} ({span(minutes)}, {where})" for minutes, name, where in sorted(far)))
        lines.append(f"A day's travel: on foot or by cart {travel.FOOT_KM} km, on horseback {travel.HORSE_KM}, by mail coach"
                     f" {travel.COACH_KM}, by ship {travel.SHIP_KM}.")
    return lines


def sheet_lines(status: queries.StatusResult) -> list[str]:
    """The character sheet in numbers (decision 400): the storyteller decides about checks and growth, so it has to see where the
    character stands. The bonus of a skill already holds the attribute, the skill and what weighs on every check now."""
    values = {skill.skill_id: skill for skill in status.skills}
    weighs = status.condition.malus - (status.magic.burn if status.magic else 0) - status.wounds
    trained, rest = [], []
    for skill_id, skill in rules.SKILLS.items():
        own = values.get(skill_id)
        value = own.value if own else 0
        bonus = f"{skill.name} {rules.check_bonus(skill_id, value, status.attributes) + weighs:+d}"
        if value or own and own.ticks:
            need = "" if value >= rules.MAX_SKILL else f", {own.ticks} of {rules.ticks_per_point(value + 1)} XP"
            trained.append((-value, f"{bonus} ({value}{need})"))
        else:
            rest.append(bonus)
    lines = [f"Level {status.level} · " + ", ".join(
        f"{rules.ATTRIBUTE_NAMES[key]} {value} ({rules.attribute_modifier(value):+d})" for key, value in status.attributes.items())]
    if trained:
        lines.append("Skills, bonus on the d20 (skill value, XP to the next point): " + ", ".join(text for _, text in sorted(trained)))
    if rest:
        lines.append("Untrained: " + ", ".join(rest))
    if weighs:
        lines.append(f"In every bonus above already: {weighs:+d} for exhaustion, weather, wounds and storm-burn")
    if status.magic is not None:
        lines.append("Formulas: " + (", ".join(
            f"{f.name} ({f.effect} {rules.formula_bonus(f.mastery):+d} more, costs {f.cost} charge, mastery {f.mastery})"
            for f in status.magic.formulas) or "none") + f". Without a formula: {rules.MAGIC.raw_cost} charge and one step harder")
    return lines


def strengths(conn: sqlite3.Connection, campaign_id: str, npc_ids: list[str]) -> dict[str, str]:
    """What people set against the character: their bonus in the skills that answer another's (decision 400)."""
    against = sorted(set(rules.CONTEST_PAIRS.values()))
    found = {}
    for npc_id in npc_ids:
        own = dict(conn.execute("SELECT skill_id, value FROM npc_skill WHERE campaign_id = ? AND npc_id = ?", (campaign_id, npc_id)).fetchall())
        attributes = npc_attributes(conn, campaign_id, npc_id)
        bonus = {skill_id: rules.check_bonus(skill_id, own.get(skill_id, 0), attributes) for skill_id in against}
        found[npc_id] = ", ".join(f"{rules.SKILLS[skill_id].name} {bonus[skill_id]:+d}" for skill_id in against if skill_id in RESISTS)
    return found


# what a character runs into most: held, seen through, noticed
RESISTS = tuple(key for key, skill in rules.SKILLS.items() if skill.name in ("Athletics", "Insight", "Perception") and key in rules.CONTEST_PAIRS.values())


def _agenda(status: queries.StatusResult, seen: queries.LookResult, content: Content, words: str) -> list[str]:
    """What the storyteller reads of the timetable. A lesson or meal without the character stands there only when the talk is of such
    things, and then as something that goes on without them (decision 404): what stood there was told, wherever the character was."""
    asked = schedule.BINDS or cards.shown("timetable", words) or any(e.what.casefold() in words.casefold() for e in content.timetable)
    events = tuple(e.what for e in content.timetable if e.kind == "event")
    lines = []
    for line in status.agenda:
        if line.startswith(("Now:", "Next:", "Curfew")):
            here = line.startswith("Now:") and f"({seen.name}" in line
            if not travel.near_home(content, seen.location_id) or not (asked or here or any(what in line for what in events)):
                continue
            line += "" if here or schedule.BINDS else ", without the character unless the player's words go there"
        lines.append(line)
    return lines


def _state(status: queries.StatusResult, seen: queries.LookResult, content: Content = CONTENT, words: str = "") -> str:
    """The character's state as a short, fixed block (decision 141)."""
    c = status.condition
    hunger = "" if rules.MEALS_PROVIDED else f" · Hunger: {c.hunger_name}"
    lines = [
        " · ".join([f"Place: {seen.name}", *seen.standing, f"Day {status.clock.day}, {status.clock.time}", f"Weather: {c.weather}"]),
        f"Character: {status.name}{hunger} · Exhaustion: {c.exhaustion_name}"
        f" · Money: {rules.format_money(status.money_pennies)}",
    ]
    lines += sheet_lines(status)
    if status.agenda:  # the academy (decision 254)
        circle = status.circle or "none yet (the Trial of the Circles decides; the player chooses)"
        lines += [f"Circle: {circle}", *_agenda(status, seen, content, words)]
    lines += status.school  # decision 343
    lines += status.calendar  # decision 266
    if status.cup:  # decision 256
        lines.append("Circle Cup: " + " · ".join(f"{name} {points}" for name, points in status.cup))
    if status.points_lately:  # decision 409: a deed costs once (measured: five for boots on the desk, and five more for taking them down)
        lines.append("Circle points of the last turns, settled: " + "; ".join(status.points_lately)
                     + ". Nobody takes or gives any for these again, only for something new the character does now.")
    if status.cup_winners:
        lines.append("Cup won before: " + ", ".join(f"year {year} {name}" for year, name in status.cup_winners))
    if status.grades:  # decision 266: teachers know how the character is doing
        lines.append("Grades this term: " + ", ".join(
            f"{g.subject} {g.grade}" + (f" (absent {g.absent}x)" if g.absent else "") for g in status.grades))
    if status.duel:  # decision 268
        lines.append(f"DUEL on with {status.duel} (best of three exchanges). Each turn they fight in is one exchange, words and a"
                     " breath between two are none: tell the"
                     " character's move, stop before it reaches the opponent (whether it hits, the die decides) and"
                     " propose the roll against the opponent, on a"
                     f" magic effect with the formula used (or Athletics to dodge); the code counts the score.")
    if status.demerits:  # decision 265
        lines.append(f"Demerits: {status.demerits} (three bring a detention)")
    if status.magic is not None:  # decision 255
        m = status.magic
        line = f"Charge: {m.charge} of {m.cap} (one back every {m.regen_minutes} min; a night's sleep fills it)"
        if m.burn:
            line += f" · Storm-burn: −{m.burn} on all checks until sleep"
        if m.marks:
            line += f" · Frost-marks: {m.marks}"
        lines.append(line)
    if status.inventory:
        lines.append("Pack: " + ", ".join(f"{q} {item}" for item, q in status.inventory.items()))
    active = [quest for quest, state in status.quests.items() if state == "active"]
    if active:
        lines.append("Quests: " + ", ".join(active))
    if seen.exits:
        close = [e for e in seen.exits if _close(e.minutes)] or sorted(seen.exits, key=lambda e: e.minutes)[:3]
        lines.append("Ways: " + ", ".join(_way(e) for e in close))
    lines += _wider(seen, content, student=status.standing not in hearing.OUT, words=words)
    if status.open_roll:
        roll = status.open_roll
        lines.append(
            f"Open check: {rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id},"
            f" DC {roll.dc}, bonus {roll.bonus:+d}, reason: {roll.reason}. The player rolls."
        )
    return "\n".join(lines)


def _actions(status: queries.StatusResult, seen: queries.LookResult) -> tuple[str, ...]:
    """Only what is allowed now (decision 142). While a roll is open the player rolls; the model narrates."""
    if status.open_roll:
        return ("narrate",)
    allowed = {"narrate", "attempt", "record_fact", "sleep", "meet_npc", "create_page"}
    if seen.exits:
        allowed.add("move")
    if seen.things or seen.known_here or seen.regions:
        allowed.update({"examine", "mark_scarcity"})
    if any(thing.gatherable for thing in seen.things):
        allowed.add("gather")
    if seen.npcs:
        allowed.update({"talk", "contest"})
    if any(state == "active" for state in status.quests.values()):
        allowed.add("submit_quest_items")
    if status.attribute_points:
        allowed.add("raise_attribute")
    if status.money_pennies:
        allowed.add("give_money")
    return tuple(action for action in ACTION_ORDER if action in allowed)
