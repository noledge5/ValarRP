"""The night (decision 295): when a new day begins, the world takes one turn for what spreads on its own.

Only what has a live reason to move, moves: the character's deeds nobody has carried on yet, and debts that have
fallen due unpaid (decision 297: the lender acts in their own way). The model says who of
the witnesses talks, to whom and what they say; the code decides what is plausible (only a witness talks; to a person,
their Circle, or the whole school only after something many saw) and keeps it as reputation. People in charge who saw
it may summon the character. People are not run every night: they are caught up when met (decision 294).
"""

import json
import re
import sqlite3
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from valar import rules
from valar.content import Content
from valar.llm import ModelClient
from valar.models import Appoint, CloseNight, NoteState, SpreadWord

MAX_TALK = 4  # word passed on per night
MAX_STATES = 4
MAX_SUMMONS = 1
PUBLIC_WITNESSES = 4  # a deed this many saw may reach the whole school in one night
SCHOOL_WORDS = ("the school", "school", "everyone", "the college", "college", "all")
IN_CHARGE = ("teacher", "staff")  # prefects are staff (content), decision 295

PROMPT = """You run the night in a living world: a college of magic and the lake towns around it. While the character
sleeps, the world takes one turn for what spreads on its own. Below are the things the character did that others saw
and that nobody has carried on yet, with who saw them, what those people are like and how they stand to the character.

Below may also be debts the character has not paid back in time; the lender knows and acts as they would: a
reminder, a threat, telling others the character does not pay, going to someone in charge, or collecting by other
means. They may talk ("talk", as the teller) and change ("states") like the witnesses.

Decide, true to each person and in proportion to the deed:
- "talk": who of the witnesses tells someone, to whom, and what is now said about the character. "teller" is a
  witness by name; "to" is a person they plausibly talk to (by name), their Circle (by name) or "the school" (only
  for something shocking or that many saw). "says" is the version going round, in one sentence, as people tell it:
  not necessarily fair, often worse or better than the truth. A scared or loyal witness may keep quiet; a gossip will
  not. Petty things travel little. Kind deeds travel too.
- "states": for a witness whose night changed because of it (a grudge, a plan, fear, a report written), where they
  stand now, one sentence.
- "summons": someone in charge (a teacher, a prefect, staff) who saw it or would hear of it and whose office demands
  it calls the character in tomorrow: "who" by name, "place" by name, "at" as HH:MM, "what" in a few words.
  Only for something that truly calls for it.
Everything may be empty. Invent no deed and no witness.
Answer as JSON: {"talk": [{"teller": "...", "to": "...", "says": "..."}], "states": [{"who": "...", "now": "..."}],
"summons": [{"who": "...", "place": "...", "at": "08:00", "what": "..."}]}"""


class Talk(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    teller: str = Field(min_length=1, max_length=80)
    to: str = Field(min_length=1, max_length=80)
    says: str = Field(min_length=1, max_length=200)


class State(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    who: str = Field(min_length=1, max_length=80)
    now: str = Field(min_length=1, max_length=200)


class Summons(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    who: str = Field(min_length=1, max_length=80)
    place: str = Field(min_length=1, max_length=80)
    at: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    what: str = Field(min_length=1, max_length=120)


class Night(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    talk: tuple[Talk, ...] = Field(default=(), max_length=8)
    states: tuple[State, ...] = Field(default=(), max_length=8)
    summons: tuple[Summons, ...] = Field(default=(), max_length=3)


ADAPTER = TypeAdapter(Night)


@dataclass(frozen=True)
class Person:
    npc_id: str
    name: str
    role: str | None
    circle: str | None
    edges: str
    attitude: int


@dataclass(frozen=True)
class Overdue:
    debt_id: int
    npc_id: str
    owed: int
    due_day: int
    terms: str


def overdue(conn: sqlite3.Connection, campaign_id: str, player_id: str, today: int) -> list[Overdue]:
    """Debts past their day that no night has pressed yet (decision 297)."""
    return [Overdue(*row) for row in conn.execute(
        "SELECT debt_id, npc_id, owed, due_day, terms FROM debt WHERE campaign_id = ? AND player_id = ? AND owed > 0"
        " AND due_day < ? AND pressed = 0 ORDER BY debt_id", (campaign_id, player_id, today))]


@dataclass(frozen=True)
class Deed:
    deed_id: int
    text: str
    place: str
    witnesses: tuple[str, ...]


def unspread(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> list[Deed]:
    """The character's deeds nobody has carried on yet, with witnesses, oldest first."""
    return [Deed(row[0], row[1], content.locations[row[2]].name if row[2] in content.locations else row[2],
                 tuple(json.loads(row[3])))
            for row in conn.execute("SELECT deed_id, text, location_id, witnesses FROM deed WHERE campaign_id = ?"
                                    " AND player_id = ? AND spread = 0 ORDER BY deed_id", (campaign_id, player_id))]


def people(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> dict[str, Person]:
    """Everyone not gone, with role and Circle from the written cast or the save (decision 284)."""
    cast = {member.npc_id: member for member in content.cast}
    bonds = {row[0]: row[1] for row in conn.execute(
        "SELECT npc_id, attitude FROM npc_bond WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id))}
    out = {}
    for row in conn.execute("SELECT npc_id, name, role, circle, edges FROM npc WHERE campaign_id = ? AND gone IS NULL",
                            (campaign_id,)):
        member = cast.get(row[0])
        out[row[0]] = Person(row[0], row[1], member.role if member else row[2], member.circle if member else row[3],
                             row[4], bonds.get(row[0], 0))
    return out


def _key(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text.casefold()).split())


def find(said: str, persons: dict[str, Person], among: set[str] | None = None) -> str | None:
    """A person by full name, or by a part of it when only one fits."""
    key = _key(said)
    pool = [p for p in persons.values() if among is None or p.npc_id in among]
    exact = [p.npc_id for p in pool if _key(p.name) == key]
    if exact:
        return exact[0]
    parts = [p.npc_id for p in pool if key and (key in _key(p.name).split() or _key(p.name) in key)]
    return parts[0] if len(parts) == 1 else None


def messages(deeds: list[Deed], persons: dict[str, Person], content: Content,
             debts: list[Overdue] = ()) -> list[dict[str, str]]:
    seen: list[str] = []
    lines = ["# What the character did, and who saw it"] if deeds else []
    for deed in deeds:
        names = [persons[w].name for w in deed.witnesses if w in persons]
        lines.append(f"- {deed.text} ({deed.place}). Seen by: {', '.join(names) or 'nobody known'}.")
        seen += [w for w in deed.witnesses if w in persons and w not in seen]
    if debts:
        lines += ([""] if lines else []) + ["# Debts not paid back in time"]
    for debt in debts:
        if debt.npc_id not in persons:
            continue
        terms = f" Terms: {debt.terms}." if debt.terms else ""
        lines.append(f"- The character owes {persons[debt.npc_id].name} {rules.format_money(debt.owed)}, due on day"
                     f" {debt.due_day}.{terms}")
        seen += [debt.npc_id] if debt.npc_id not in seen else []
    lines += ["", "# The witnesses and lenders"]
    for npc_id in seen:
        p = persons[npc_id]
        circle = content.circles[p.circle].name if p.circle in content.circles else None
        role = ", ".join(x for x in (p.role, circle and f"{circle} Circle") if x)
        lines.append(f"- {p.name} ({role or 'no post'}). {p.edges} Attitude toward the character: "
                     f"{rules.ATTITUDE_NAMES[p.attitude]}.")
    lines += ["", "# Circles", ", ".join(c.name for c in content.circles.values())]
    staff = [p.name for p in persons.values() if p.role in IN_CHARGE]
    lines += ["", "# People in charge", ", ".join(staff) or "none"]
    return [{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(lines)}]


def plan(reply: Night, deeds: list[Deed], persons: dict[str, Person], content: Content, day: int,
         debts: list[Overdue] = ()) -> list:
    """What the code keeps of the model's night: actions, the closing one last."""
    witnesses = {w for deed in deeds for w in deed.witnesses if w in persons} | {d.npc_id for d in debts if d.npc_id in persons}
    public = any(len(deed.witnesses) >= PUBLIC_WITNESSES for deed in deeds)
    circles = {_key(c.name): circle_id for circle_id, c in content.circles.items()}
    actions: list = []
    told = 0
    for talk in reply.talk:
        if told >= MAX_TALK:
            break
        teller = find(talk.teller, persons, witnesses)
        if teller is None:
            continue  # only someone who saw it talks
        to = _key(talk.to).removesuffix(" circle").removeprefix("the ")
        if _key(talk.to) in SCHOOL_WORDS or to in SCHOOL_WORDS:
            holder = "school" if public else (f"circle:{persons[teller].circle}" if persons[teller].circle else None)
        elif to in circles:
            holder = f"circle:{circles[to]}"
        else:
            listener = find(talk.to, persons)
            holder = listener if listener not in (None, teller) else None
        if holder is None:
            continue
        actions.append(SpreadWord(holder=holder, teller_id=teller, text=" ".join(talk.says.split())[:200]))
        told += 1
    for state in reply.states[:MAX_STATES]:
        npc_id = find(state.who, persons, witnesses)
        if npc_id is not None:
            actions.append(NoteState(npc_id=npc_id, text=" ".join(state.now.split())[:200]))
    places = {_key(loc.name): loc_id for loc_id, loc in content.locations.items()}
    for summons in reply.summons[:MAX_SUMMONS]:
        npc_id = find(summons.who, {k: p for k, p in persons.items() if p.role in IN_CHARGE})
        location_id = places.get(_key(summons.place).removeprefix("the ")) or places.get(_key(summons.place))
        if npc_id is None or location_id is None:
            continue
        hour, minute = (int(x) for x in summons.at.split(":"))
        actions.append(Appoint(npc_id=npc_id, location_id=location_id, day=day, start=hour * 60 + minute,
                               what=f"summoned: {summons.what}"[:120]))
    actions.append(CloseNight(upto_deed=deeds[-1].deed_id if deeds else 0, pressed=tuple(d.debt_id for d in debts)))
    return actions


def ask(conn: sqlite3.Connection, client: ModelClient, campaign_id: str, player_id: str, content: Content,
        day: int) -> list | None:
    """The night's actions, or None when nothing has a live reason to move. Raises ModelError."""
    deeds = unspread(conn, campaign_id, player_id, content)
    debts = overdue(conn, campaign_id, player_id, day)
    if not deeds and not debts:
        return None
    persons = people(conn, campaign_id, player_id, content)
    reply = client.request(messages(deeds, persons, content, debts), ADAPTER, schema_name="night")
    return plan(reply.value, deeds, persons, content, day, debts)
