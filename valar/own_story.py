"""The character's own questline (decision 285): a secret of their own past, written once from family, background and
keepsake, and then kept like the school's secrets (262, 282): traces at places and with people of the world, the truth
only after two noted traces, stakes once the character is on it, no timeline and no ending.

The model writes it once (at the opening, or on the next turn of a character who has none yet); the code checks it
against the world (only known places and people) and keeps it in `own_thread`. It never reaches the player as text.
"""

import sqlite3
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter, ValidationError

from valar import apply, schedule
from valar.content import Content, ThreadDef
from valar.llm import ModelClient, ModelError
from valar.setting import in_language
ATTEMPTS = 3

PROMPT = """You write one hidden questline for a text role-playing game at a school of magic: the personal story of the
player's character, grown from their family, background and keepsake.
- A secret in the character's own past or family that can be uncovered here, at school, through its places and people.
  Backstory, not a plot. Something human and particular: a debt, a lie, a hidden letter, a broken promise, someone here
  who knew a parent, a mistake someone covered up, why the keepsake really came to them. No prophecy, no chosen one, no
  lost heir, no dark lord, no lost memory.
- No timeline and no ending: nothing happens on a date; it waits until the character digs, and may never be found.
- "title": a few words, for the game master only.
- "truth": what really happened and what it means now, at most 600 characters.
- "traces": 3 to 5 things the character could find, notice or be told, one sentence each, concrete; each leads a step on.
- "places": 1 to 3 place ids from the list, where the traces lie.
- "people": 0 to 2 person ids from the list who know a part of it (they need not know that they do).
- "words": 2 to 4 short phrases the player might say that touch it (a name, the keepsake, a place outside school), not
  words of everyday school life.
- "stakes": what it costs when the character meddles and fails, at most 300 characters; it may cost a life.
- The students are adults (first-years eighteen or older).
Answer as JSON: {"title": "...", "truth": "...", "traces": ["..."], "places": ["id"], "people": ["id"],
"words": ["..."], "stakes": "..."}"""


def _cut(limit: int):
    """Over-long text or lists are cut, not failed (decision 298: measured "truth" over 700 and a "title_note")."""
    return BeforeValidator(lambda v: v[:limit] if isinstance(v, (str, list, tuple)) else v)


class OwnThread(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    title: Annotated[str, _cut(80)] = Field(default="", max_length=80)  # measured: Grok leaves it out; the code names it
    truth: Annotated[str, _cut(700)] = Field(min_length=20, max_length=700)
    traces: Annotated[tuple[str, ...], _cut(6)] = Field(min_length=2, max_length=6)
    places: Annotated[tuple[str, ...], _cut(4)] = Field(default=(), max_length=4)
    people: Annotated[tuple[str, ...], _cut(3)] = Field(default=(), max_length=3)
    words: Annotated[tuple[str, ...], _cut(5)] = Field(default=(), max_length=5)
    stakes: Annotated[str, _cut(400)] = Field(min_length=10, max_length=400)


ADAPTER = TypeAdapter(OwnThread)


def load(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> ThreadDef | None:
    row = conn.execute("SELECT data FROM own_thread WHERE campaign_id = ? AND player_id = ? AND data IS NOT NULL",
                       (campaign_id, player_id)).fetchone()
    return ThreadDef.model_validate_json(row[0]) if row else None


def messages(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> list[dict[str, str]]:
    player = conn.execute("SELECT name, background, keepsake, family, circle FROM player WHERE campaign_id = ?"
                          " AND player_id = ?", (campaign_id, player_id)).fetchone()
    family = content.families.get(player["family"])
    circle = content.circles.get(player["circle"]) if player["circle"] else None
    lines = [f"Character: {player['name']}"]
    lines += [f"Family: {family.name}. {family.description}"] if family else []
    lines += [f"Background: {player['background']}"] if player["background"] else []
    lines += [f"Keepsake: {player['keepsake']}"] if player["keepsake"] else []
    lines += [f"Circle: {circle.name}"] if circle else []
    lines += ["", "Places (id: name):", *(f"- {key}: {place.name}" for key, place in content.locations.items()
                                            if not place.grown)]
    lines += ["", "People (id: name, role):",
              *(f"- {m.npc_id}: {m.name}, {m.title or m.role}" for m in content.cast)]
    lines += ["", "The school's own secrets already exist; write none of these again: "
              + "; ".join(t.title for t in content.threads.values())]
    return [{"role": "system", "content": in_language(PROMPT)}, {"role": "user", "content": "\n".join(lines)}]


def check(written: OwnThread, content: Content, year: int = 1) -> ThreadDef | None:
    """The questline as the code keeps it: only places and people of this world; None when nothing ties it to it."""
    cast = {member.npc_id for member in content.cast}
    places = tuple(p for p in written.places if p in content.locations and not content.locations[p].grown)
    people = tuple(p for p in written.people if p in cast)
    words = tuple(w.strip() for w in written.words if 3 <= len(w.strip()) <= 40)
    if not places and not people:
        return None
    title = written.title.strip() or (f"The character's own past: {words[0]}" if words else "The character's own past")
    return ThreadDef(title=title, truth=written.truth.strip()[:700], places=places, people=people,
                     traces=tuple(t.strip() for t in written.traces if t.strip()), words=words,
                     stakes=written.stakes.strip()[:400], year=year)


def ensure(conn: sqlite3.Connection, client: ModelClient, campaign_id: str, player_id: str, content: Content,
           year: int = 1) -> bool:
    """Writes the character's own questline if they have none yet (at most ATTEMPTS tries). True: there is one."""
    if not content.threads:  # a setting without questlines
        return False
    row = conn.execute("SELECT data, attempts FROM own_thread WHERE campaign_id = ? AND player_id = ?",
                       (campaign_id, player_id)).fetchone()
    if row is not None and (row["data"] is not None or row["attempts"] >= ATTEMPTS):
        return row["data"] is not None
    thread = None
    try:
        written = client.request(messages(conn, campaign_id, player_id, content), ADAPTER, schema_name="eigene").value
        thread = check(written, content, year)
    except (ModelError, ValidationError):
        pass
    apply.keep_own_thread(conn, campaign_id, player_id, thread.model_dump_json() if thread else None)
    return thread is not None
