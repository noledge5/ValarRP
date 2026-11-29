"""Day summaries (decision 264): when a day ends, the model sums it up; the game master then remembers weeks back.

The last few exchanges stay word for word (gm.HISTORY_EXCHANGES), the chronicle covers what came since the last
summary, and before that come the summaries of earlier days, newest kept first. What the model marks as lasting (a
promise, an enemy, a secret learned) stays in view for good, within its own budget.
"""

import sqlite3
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from valar import apply, context
from valar.llm import ModelClient

SUMMARY_BUDGET = 700  # tokens of earlier days in a prompt
LASTING_BUDGET = 400  # tokens of lasting facts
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


def recall(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> Recall:
    rows = conn.execute(
        "SELECT day, upto, text, lasting FROM day_summary WHERE campaign_id = ? AND player_id = ? ORDER BY upto DESC",
        (campaign_id, player_id),
    ).fetchall()
    out = Recall(upto=rows[0]["upto"] if rows else 0)
    remaining = SUMMARY_BUDGET
    for row in rows:
        line = f"Day {row['day']}: {row['text']}"
        if context.estimate_tokens(line) > remaining:
            break
        out.days.insert(0, line)
        remaining -= context.estimate_tokens(line)
    remaining = LASTING_BUDGET
    for row in rows:
        for line in reversed([x for x in row["lasting"].splitlines() if x.strip()]):
            if context.estimate_tokens(line) > remaining:
                return out
            out.lasting.insert(0, f"(day {row['day']}) {line}")
            remaining -= context.estimate_tokens(line)
    return out


def pending(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[sqlite3.Row]:
    """The exchanges no summary covers yet, oldest first."""
    return conn.execute(
        "SELECT exchange_id, player_input, narration, chronicle, corrections FROM exchange"
        " WHERE campaign_id = ? AND player_id = ? AND exchange_id > ? ORDER BY exchange_id",
        (campaign_id, player_id, recall(conn, campaign_id, player_id).upto),
    ).fetchall()


def messages(rows: list[sqlite3.Row], day: int, kept: list[str]) -> list[dict[str, str]]:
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
    parts = [f"# Day {day}"]
    if kept:
        parts += ["# Already kept", *(f"- {line}" for line in kept), ""]
    if skipped:
        parts += ["# Earlier that day (short)", *skipped, ""]
    parts += ["# The exchanges", "\n\n".join(entries[start:])]
    return [{"role": "system", "content": PROMPT}, {"role": "user", "content": "\n".join(parts)}]


def summarize(conn: sqlite3.Connection, client: ModelClient, campaign_id: str, player_id: str, day: int) -> bool:
    """Sums up what no summary covers yet as `day`. False when there is nothing to sum up. Raises ModelError."""
    rows = pending(conn, campaign_id, player_id)
    if not any(row["narration"] for row in rows):
        return False
    reply = client.request(messages(rows, day, recall(conn, campaign_id, player_id).lasting), ADAPTER,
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


def journal(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> list[tuple[int, str]]:
    """All summaries for the player's diary, newest first."""
    return [(row[0], row[1]) for row in conn.execute(
        "SELECT day, text FROM day_summary WHERE campaign_id = ? AND player_id = ? ORDER BY upto DESC",
        (campaign_id, player_id))]
