"""Day summaries (decision 264): when a day ends, the model sums it up; the game master then remembers weeks back.

The last few exchanges stay word for word (gm.HISTORY_EXCHANGES), the chronicle covers what came since the last
summary, and before that come the summaries of earlier days, newest kept first. What the model marks as lasting (a
promise, an enemy, a secret learned) stays in view for good, within its own budget.

What no longer fits would be gone but for recall. So once CHAPTER_DAYS summaries lie outside a prompt, the model retells
the story so far with them in it, and says which lasting facts still hold (decision 315): the memory keeps its size,
however long the game goes on.
"""

import sqlite3
from dataclasses import dataclass, field
from typing import Annotated

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, TypeAdapter

from valar import apply, context
from valar.llm import ModelClient
from valar.setting import in_language

SUMMARY_BUDGET = 700  # tokens of earlier days in a prompt
LASTING_BUDGET = 400  # tokens of lasting facts
CHAPTER_DAYS = 5  # so many day summaries out of view are retold into the story so far (decision 315)
MAX_CHAPTER_DAYS = 14  # of an older save: more are retold on the next evenings
MAX_INPUT = 14000  # tokens of one day's exchanges sent for its summary; older ones of the day shrink to the chronicle
NARRATION_CHARS = 900

PROMPT = """You keep the diary of a text role-playing game set at a school of magic.
Sum up the character's day for the game master who tells the story, so that they remember it later.
- "text": 3 to 6 sentences, past tense, third person, plain and concrete: where the character went, whom they met,
  what was said, agreed or promised, what they found out, what changed between them and others. Use names.
- Only what the exchanges say happened. Lines under "Corrections" did not happen. Invent nothing, judge nothing.
- "lasting": at most 3 short facts that will still matter in weeks (a promise or appointment, an enemy or friend made,
  a secret learned, an injury, a debt), each one sentence. Leave out what is already kept. Usually empty.
Answer as JSON: {"text": "...", "lasting": ["..."]}"""


CHAPTER_PROMPT = """You keep the long memory of a text role-playing game set at a school of magic, for the game master who
tells the story. You get the story so far, the days that came after it, and the facts kept until now.
- "text": the story so far, retold with these days in it: at most 220 words, past tense, third person, plain and
  concrete. What shaped the character and their relations: who became a friend, an enemy, a lover, and why; what was
  begun, won, lost, found out; what is still open. Use names. Older things get shorter, turning points stay. Leave out
  meals, lessons and errands that led to nothing.
- "lasting": the facts that still hold, at most 12, each one short sentence with a name in it: promises and debts not yet
  settled, enmities and bonds, secrets the character knows, wounds that stay, things they own that matter. Merge what
  belongs together. Drop what is settled, broken, past its day or replaced by a newer fact.
- Only what you are given. Invent nothing, judge nothing. Write in the language of the days.
Answer as JSON: {"text": "...", "lasting": ["..."]}"""


class Chapter(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    text: Annotated[str, BeforeValidator(lambda v: v[:2500] if isinstance(v, str) else v)] = Field(min_length=40)
    lasting: Annotated[tuple[str, ...], BeforeValidator(
        lambda v: [x[:200] for x in v[:12]] if isinstance(v, list) and all(isinstance(x, str) for x in v) else v)] = ()


CHAPTER_ADAPTER = TypeAdapter(Chapter)


class DaySummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    text: str = Field(min_length=20, max_length=1500)
    lasting: tuple[str, ...] = Field(default=(), max_length=3)


ADAPTER = TypeAdapter(DaySummary)


@dataclass
class Recall:
    days: list[str] = field(default_factory=list)  # "Day 3: …", oldest first
    lasting: list[str] = field(default_factory=list)  # oldest first
    upto: int = 0  # the last exchange_id a summary covers
    story: str = ""  # everything before those days, retold (decision 315)
    hidden: list[sqlite3.Row] = field(default_factory=list)  # summaries neither in view nor retold yet, oldest first


def recall(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> Recall:
    rows = conn.execute(
        "SELECT day, upto, text, lasting FROM day_summary WHERE campaign_id = ? AND player_id = ? ORDER BY upto DESC",
        (campaign_id, player_id),
    ).fetchall()
    out = Recall(upto=rows[0]["upto"] if rows else 0)
    chapter = conn.execute("SELECT upto, day, text, lasting FROM chapter WHERE campaign_id = ? AND player_id = ?"
                           " ORDER BY upto DESC LIMIT 1", (campaign_id, player_id)).fetchone()
    retold = chapter["upto"] if chapter else 0
    out.story = f"Until day {chapter['day']}: {chapter['text']}" if chapter else ""
    remaining, full = SUMMARY_BUDGET, False
    for row in rows:
        if row["upto"] <= retold:
            break
        line = f"Day {row['day']}: {row['text']}"
        full = full or context.estimate_tokens(line) > remaining
        if full:
            out.hidden.insert(0, row)
            continue
        out.days.insert(0, line)
        remaining -= context.estimate_tokens(line)
    remaining = LASTING_BUDGET
    kept = chapter["lasting"].splitlines() if chapter else []
    if kept:  # the newer facts get at least half of the room; the retold ones come sorted, the first matter most
        newer = sum(context.estimate_tokens(x) for row in rows if row["upto"] > retold for x in row["lasting"].splitlines())
        room = max(LASTING_BUDGET // 2, LASTING_BUDGET - newer)
        for line in kept:
            if context.estimate_tokens(line) > room:
                break
            out.lasting.append(line)
            room -= context.estimate_tokens(line)
            remaining -= context.estimate_tokens(line)
    first = len(out.lasting)
    for row in rows:
        if row["upto"] <= retold:
            break
        for line in reversed([x for x in row["lasting"].splitlines() if x.strip()]):
            if context.estimate_tokens(line) > remaining:
                return out
            out.lasting.insert(first, f"(day {row['day']}) {line}")
            remaining -= context.estimate_tokens(line)
    return out


def pending(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[sqlite3.Row]:
    """The exchanges no summary covers yet, oldest first."""
    return conn.execute(
        "SELECT exchange_id, player_input, narration, chronicle, corrections FROM exchange"
        " WHERE campaign_id = ? AND player_id = ? AND exchange_id > ? ORDER BY exchange_id",
        (campaign_id, player_id, recall(conn, campaign_id, player_id).upto),
    ).fetchall()


def messages(rows: list[sqlite3.Row], day: int, kept: list[str], name: str = "") -> list[dict[str, str]]:
    entries = []
    for row in rows:
        if row["narration"] is None:
            if row["chronicle"]:
                entries.append(f"- {row['chronicle']}")
            continue
        entry = f"Player: {row['player_input']}\nGame master: {row['narration'][:NARRATION_CHARS]}"
        if row["corrections"]:
            entry += "\nCorrections (did not happen): " + " / ".join(row["corrections"].splitlines())
        entries.append(entry)
    total, start = 0, len(entries)
    while start > 0 and total + context.estimate_tokens(entries[start - 1]) <= MAX_INPUT:
        start -= 1
        total += context.estimate_tokens(entries[start])
    skipped = [f"- {row['chronicle']}" for row in rows[:start] if row["chronicle"]]
    parts = [f"# Day {day}", *([f"The character (the player) is {name}; call them by name."] if name else [])]
    if kept:
        parts += ["# Already kept", *(f"- {line}" for line in kept), ""]
    if skipped:
        parts += ["# Earlier that day (short)", *skipped, ""]
    parts += ["# The exchanges", "\n\n".join(entries[start:])]
    return [{"role": "system", "content": in_language(PROMPT)}, {"role": "user", "content": "\n".join(parts)}]


def summarize(conn: sqlite3.Connection, client: ModelClient, campaign_id: str, player_id: str, day: int) -> bool:
    """Sums up what no summary covers yet as `day`. False when there is nothing to sum up. Raises ModelError."""
    rows = pending(conn, campaign_id, player_id)
    if not any(row["narration"] for row in rows):
        return False
    name = conn.execute("SELECT name FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    reply = client.request(messages(rows, day, recall(conn, campaign_id, player_id).lasting, name), ADAPTER,
                           schema_name="tag")
    conn.execute("BEGIN IMMEDIATE")
    try:
        apply.record_day_summary(conn, campaign_id=campaign_id, player_id=player_id, day=day,
                                 upto=rows[-1]["exchange_id"], text=reply.value.text, lasting=reply.value.lasting)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return True


def retell(conn: sqlite3.Connection, client: ModelClient, campaign_id: str, player_id: str) -> bool:
    """Retells the story so far with the days that have left the prompt (decision 315). False when there is nothing to
    do yet. Raises ModelError; the days then wait for the next evening."""
    memory = recall(conn, campaign_id, player_id)
    if len(memory.hidden) < CHAPTER_DAYS:
        return False
    rows = memory.hidden[:MAX_CHAPTER_DAYS]
    before = conn.execute("SELECT text, lasting FROM chapter WHERE campaign_id = ? AND player_id = ? ORDER BY upto DESC"
                          " LIMIT 1", (campaign_id, player_id)).fetchone()
    facts = [line for line in (before["lasting"].splitlines() if before else [])]
    facts += [f"(day {row['day']}) {line}" for row in rows for line in row["lasting"].splitlines() if line.strip()]
    name = conn.execute("SELECT name FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    parts = [f"The character is {name}.", "", "# The story so far", before["text"] if before else "Nothing yet: the game begins with these days.", "",
             "# The days after it", *(f"Day {row['day']}: {row['text']}" for row in rows)]
    if facts:
        parts += ["", "# Facts kept until now, oldest first", *(f"- {line}" for line in facts)]
    parts += ["", f"# Today is day {rows[-1]['day']}"]
    told = client.request([{"role": "system", "content": in_language(CHAPTER_PROMPT)}, {"role": "user", "content": "\n".join(parts)}],
                          CHAPTER_ADAPTER, schema_name="kapitel").value
    conn.execute("BEGIN IMMEDIATE")
    try:
        apply.record_chapter(conn, campaign_id=campaign_id, player_id=player_id, upto=rows[-1]["upto"], day=rows[-1]["day"],
                             text=told.text, lasting=told.lasting)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return True


def journal(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[tuple[int, str]]:
    """All summaries for the player's diary, newest first."""
    return [(row[0], row[1]) for row in conn.execute(
        "SELECT day, text FROM day_summary WHERE campaign_id = ? AND player_id = ? ORDER BY upto DESC",
        (campaign_id, player_id))]
