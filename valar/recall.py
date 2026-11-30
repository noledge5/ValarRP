"""Recall (decision 283): older moments the character lived through, found again when the player's words touch them.

The game master always sees the last exchanges word for word, the chronicle since the last day summary, the newest
day summaries and the notes of the scene. Everything older can only come back through here: a full-text search
(SQLite FTS5, BM25, English stems) over exchanges, notes, memories with people, places, the talk of the castle and
day summaries, kept current by triggers (db.RECALL). The hits are ranked as in the Generative Agents paper by
relevance, importance and recency, but importance comes from the code (what kind of record it is), not from a model.

Secrets never come in through here: the index holds only what the character saw, noted or heard. Questline truths
reach the prompt only through their exact gates (context._threads).
"""

import math
import re
import sqlite3
from dataclasses import dataclass

from valar import rules

RECALL_BUDGET = 350  # tokens of recalled lines in a prompt
RECALL_MAX = 4
POOL = 24  # best BM25 hits considered before the ranking
SNIPPET_TOKENS = 40  # a long record comes back as a window around the words that matched
LONG = 300  # characters: longer records come back as a snippet
MAX_TERMS = 12
MIN_TERM = 3
# what kind of record it is says how much it matters (decision 283): the character's own notes and what passed
# between them and a person matter most, the talk of the castle least
IMPORTANCE = {"note": 0.8, "bond": 0.7, "place": 0.6, "day": 0.6, "talk": 0.4, "exchange": 0.3}
LABELS = {"note": "noted", "bond": "with", "place": "at a place", "day": "that day", "talk": "talk", "exchange": "scene"}
W_IMPORTANCE, W_RECENCY = 0.4, 0.2
DECAY = 0.99  # per day
STOPWORDS = frozenset(
    "about above after again against all also and any are because been before being below between both but can"
    " could did does doing down during each few for from further had has have having her here hers herself him"
    " himself his how into its itself just let more most myself nor not now off once only other our ours out over own"
    " same she should some such than that the their theirs them then there these they this those through too under"
    " until very was were what when where which while who whom why will with would you your yours yourself"
    " ask asks tell tells say says said want wants try tries going goes went look looks see sees get gets got"
    " take takes make makes come comes give gives know think back still yes okay".split()
)


@dataclass(frozen=True)
class Recalled:
    source: str  # exchange, note, bond, place, talk, day
    ref: int  # the rowid of the record in its own table
    day: int | None
    text: str
    score: float

    def line(self) -> str:
        when = f"Day {self.day}, " if self.day else ""
        return f"{when}{LABELS[self.source]}: {self.text}"


def terms(text: str) -> list[str]:
    """The words of a player input worth searching for: no filler, no numbers, each once."""
    found: list[str] = []
    for word in re.findall(r"\w+", text.casefold()):
        if len(word) >= MIN_TERM and not word.isdigit() and word not in STOPWORDS and word not in found:
            found.append(word)
    return found[:MAX_TERMS]


def recall(conn: sqlite3.Connection, campaign_id: str, player_id: str, query: str, *, start_minute: int,
           before_exchange: int | None = None, seen: str = "", budget: int = RECALL_BUDGET,
           limit: int = RECALL_MAX) -> list[Recalled]:
    """The older records that best match `query`. `before_exchange`: exchanges from this id on are in the prompt
    word for word already. `seen`: the prompt so far; a record already standing in it is not repeated."""
    words = terms(query)
    if not words or limit <= 0:
        return []
    match = " OR ".join('"' + word + '"' for word in words)  # quoted: FTS5 syntax in the input never acts
    rows = conn.execute(
        "SELECT rowid, source, minutes, day, text, snippet(recall, 0, '', '', '…', ?) AS cut FROM recall"
        " WHERE recall MATCH ? AND campaign_id = ? AND player_id IN (?, '') ORDER BY bm25(recall), rowid DESC LIMIT ?",
        (SNIPPET_TOKENS, match, campaign_id, player_id, POOL),
    ).fetchall()
    now = conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    today = rules.clock(now[0], start_minute)[0] if now else 1
    folded = _fold(seen)
    ranked: list[Recalled] = []
    for position, row in enumerate(rows):
        source, ref = row["source"], row["rowid"] // 8
        if source == "exchange" and before_exchange is not None and ref >= before_exchange:
            continue
        text = row["text"] if len(row["text"]) <= LONG else row["cut"]
        text = " ".join(text.split())
        whole = row["text"].split("\n", 1)[-1] if source == "exchange" else row["text"]  # an exchange: its story
        if _fold(text)[:60] in folded or _fold(whole)[:60] in folded:
            continue
        day = row["day"] if row["day"] is not None else (
            rules.clock(row["minutes"], start_minute)[0] if row["minutes"] is not None else None)
        recency = DECAY ** max(0, today - day) if day is not None else 0.5
        relevance = 1 - position / len(rows)
        score = relevance + W_IMPORTANCE * IMPORTANCE[source] + W_RECENCY * recency
        ranked.append(Recalled(source, ref, day, text, round(score, 4)))
    ranked.sort(key=lambda r: -r.score)
    out, remaining = [], budget
    for item in ranked:
        cost = _tokens(item.line())
        if cost > remaining:
            continue
        out.append(item)
        remaining -= cost
        if len(out) >= limit:
            break
    return out


def _fold(text: str) -> str:
    return " ".join(text.casefold().split())


def _tokens(text: str) -> int:
    return math.ceil(len(text) / 4)  # as context.estimate_tokens
