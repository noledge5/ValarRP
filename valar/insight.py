"""What went back and forth in a turn (decision 347): the player's words, what the storyteller was given to read, what it
proposed, what the engine made of each proposal, and what the engine did on its own. Put together from the save (turn,
exchange) and the journal (model_call); nothing is written, and the turn pipeline knows nothing of it."""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Collection
from dataclasses import dataclass, field

from valar.librarian import NOTHING
from valar.models import TurnResult
from valar.turns import stored_result

PER_PAGE = 8
WHO = re.compile(r"\[((?:Knows it|Hearsay|Never heard|Everybody here|Nobody here|The others here)[^\]]*)\]$")  # knowing.line
# the kind of a proposed change -> the actions the pipeline turns it into (turn_pipeline._apply, _hard_action)
ACTIONS: dict[str, tuple[str, ...]] = {
    "move": ("move", "sneak_move", "open_place"), "joins": ("join_npc",), "leaves": ("leave_npc",), "pay": ("give_money",),
    "receive": ("receive_gift", "pick_up", "earn_wage"), "hand_over": ("give_item",), "sleep": ("sleep",), "new_person": ("introduce_npc", "meet_npc"),
    "bond": ("remember_npc", "keep_secret", "deepen_npc"), "note": ("record_fact",), "time": ("pass_time", "sleep"), "circle": ("join_circle",),
    "learn": ("learn_formula",), "points": ("give_points",), "appointment": ("appoint",), "thread": ("change_thread",),
    "gone": ("lose_npc",), "found": ("find_npc",), "duel": ("duel",), "place": ("note_place",), "lore": ("keep_lore",),
    "new_place": ("open_place",), "story": ("keep_story",),
    "borrow": ("borrow_money",), "buy": ("buy_item",), "sentence": ("sentence",), "condition": ("note_condition",),
    "state": ("note_state",), "deed": ("note_deed",), "realm": ("move_realm",), "ruler": ("move_realm",),
    "decree": ("decree",), "repeal": ("repeal_decree",), "abdicate": ("abdicate",), "offer": ("answer_offer",),
    "growth": ("grow",), "milestone": ("milestone",),
    "roll": ("attempt", "contest", "plead", "sit_final", "duel"),
}


@dataclass
class Step:
    """One action the engine checked."""

    request_id: str
    kind: str
    action: dict
    result: TurnResult
    used: bool = False  # belongs to a proposal


@dataclass
class Proposal:
    kind: str
    values: dict
    step: Step | None = None

    @property
    def fate(self) -> str:
        """taken, dice, refused or nothing (it led to no action: not needed, or already so)."""
        if self.step is None:
            return "nothing"
        return {"accepted": "taken", "awaiting_roll": "dice", "rejected": "refused"}[self.step.result.status]


@dataclass
class Call:
    purpose: str
    model: str
    seconds: float
    input_tokens: int
    output_tokens: int
    outcome: str
    error: str | None
    messages: list[dict]
    reply: str | None
    sections: list[tuple[str, int]] = field(default_factory=list)  # what it read, by heading, in characters
    proposals: list[Proposal] = field(default_factory=list)


@dataclass
class Turn:
    number: int
    request_id: str
    said: str
    clock: str
    narration: str | None
    calls: list[Call]
    own: list[Step]  # what the engine did without a proposal
    corrections: list[str]


def sections(messages: list[dict]) -> list[tuple[str, int]]:
    """The parts of what the model was given, by top heading, with their length in characters."""
    found: list[tuple[str, int]] = []
    for message in messages:
        text = str(message.get("content", ""))
        if message.get("role") == "system":
            found.append(("system", len(text)))
            continue
        for part in re.split(r"(?m)^(?=# )", text):
            if not part.strip():
                continue
            head = part.split("\n", 1)[0]
            name = re.sub(r"\s*\(.*", "", head.removeprefix("# ")).strip() if head.startswith("# ") else "other"
            found.append((name.split(":")[0], len(part)))
    return found


def library(messages: list[dict], titles: Collection[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """What the librarian brought for the turn (decision 385): the entries by title, each with who can speak of it, and the
    moments from memory. A last line may say what nothing is written about."""
    entries: list[tuple[str, str]] = []
    memories: list[str] = []
    for message in messages:
        if message.get("role") == "system":
            continue
        for part in re.split(r"(?m)^(?=# )", str(message.get("content", ""))):
            head, _, body = part.partition("\n")
            if head.startswith("# Remembered"):
                memories += [line[2:] for line in body.splitlines() if line.startswith("- ")]
            elif head.startswith("# From the library"):
                for line in body.splitlines():
                    title = line.removeprefix("- ").split(":", 1)[0]
                    if title in titles or line.startswith(NOTHING):
                        entries.append((title, line.split(". ", 1)[0].removeprefix(NOTHING).strip() if line.startswith(NOTHING) else ""))
                    if entries and (who := WHO.search(line)):
                        entries[-1] = (entries[-1][0], who[1])
    return entries, memories


def _read_reply(reply: str | None) -> list[Proposal]:
    try:
        data = json.loads(reply or "")
    except ValueError:
        return []
    if not isinstance(data, dict):
        return []
    proposals = [Proposal(str(change.get("type", "?")), {k: v for k, v in change.items() if k != "type"})
                 for change in data.get("changes") or [] if isinstance(change, dict)]
    if isinstance(data.get("roll"), dict):
        proposals.append(Proposal("roll", data["roll"]))
    return proposals


def _words(value: object) -> set[str]:
    return set(re.findall(r"\w{3,}", json.dumps(value, ensure_ascii=False).casefold()))


def _pair(proposals: list[Proposal], steps: list[Step]) -> None:
    """Which action came of which proposal: of the right kind, still free, the most words in common."""
    for proposal in proposals:
        fitting = [step for step in steps if not step.used and step.kind in ACTIONS.get(proposal.kind, ())]
        if fitting:
            wanted = _words(proposal.values)
            proposal.step = max(fitting, key=lambda step: len(wanted & _words(step.action)))
            proposal.step.used = True


def last_played(conn: sqlite3.Connection) -> str | None:
    row = conn.execute("SELECT player_id FROM exchange ORDER BY exchange_id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def turns(conn: sqlite3.Connection, journal: sqlite3.Connection | None, campaign_id: str, player_id: str, *,
          before: int | None = None, limit: int = PER_PAGE) -> tuple[list[Turn], int | None]:
    """The latest turns, newest first, and where the next page begins."""
    rows = conn.execute(
        "SELECT exchange_id, request_id, player_input, narration, chronicle, corrections FROM exchange"
        " WHERE campaign_id = ? AND player_id = ? AND (? IS NULL OR exchange_id < ?) ORDER BY exchange_id DESC LIMIT ?",
        (campaign_id, player_id, before, before, limit + 1)).fetchall()
    found = []
    for row in rows[:limit]:
        key = row["request_id"]
        steps = []
        for stored in conn.execute(
                "SELECT request_id, action_json FROM turn WHERE campaign_id = ? AND player_id = ?"
                " AND (request_id = ? OR substr(request_id, 1, ?) = ?) ORDER BY turn_id",
                (campaign_id, player_id, key, len(key) + 1, key + "/")).fetchall():
            action = json.loads(stored["action_json"])
            result = stored_result(conn, campaign_id, stored["request_id"])
            if result is not None:
                steps.append(Step(stored["request_id"], action.pop("type", "?"), action, result))
        calls = []
        for call in journal.execute(
                "SELECT purpose, model, duration_ms, input_tokens, output_tokens, outcome, error, messages, reply FROM model_call"
                " WHERE player_id = ? AND request_id = ? ORDER BY call_id", (player_id, key)).fetchall() if journal else ():
            try:
                messages = json.loads(call["messages"])
            except ValueError:
                messages = []
            messages = [m for m in messages if isinstance(m, dict)] if isinstance(messages, list) else []
            proposals = _read_reply(call["reply"]) if call["outcome"] == "ok" else []
            _pair(proposals, steps)
            calls.append(Call(call["purpose"], call["model"], call["duration_ms"] / 1000, call["input_tokens"],
                              call["output_tokens"], call["outcome"], call["error"], messages, call["reply"],
                              sections(messages), proposals))
        found.append(Turn(row["exchange_id"], key, row["player_input"], (row["chronicle"] or "").split(": ", 1)[0],
                          row["narration"], calls, [step for step in steps if not step.used],
                          (row["corrections"] or "").splitlines()))
    return found, rows[limit - 1]["exchange_id"] if len(rows) > limit else None
