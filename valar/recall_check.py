"""Measuring recall on a save (decision 283): does the search find an older scene when the player asks about it?

For a sample of older exchanges (outside the verbatim history), a model writes two questions a player might ask about
that moment: one as a player would say it, one in other words (no names, no distinctive nouns of the scene). Recall
counts a hit when the scene, or a record of the same day, comes back. The second number shows what a vector search
could still add; it is the reason for or against one.

    python -m valar.recall_check daten/spiel.db --models daten/modelle.toml [--player ID] [--n 30]
"""

import argparse
import random
import sqlite3
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from valar import db, gm, keys, llm, recall
from valar.content import CONTENT

PROMPT = """You help to test the memory of a text role-playing game. Below is one older scene.
Write two questions the player might ask later, whose answer is in this scene:
- "plain": as a player would ask it, in a few words, names allowed.
- "other": the same question in other words: no names, none of the scene's distinctive nouns; describe instead.
Answer as JSON: {"plain": "...", "other": "..."}"""


class Questions(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    plain: str = Field(min_length=3, max_length=200)
    other: str = Field(min_length=3, max_length=200)


ADAPTER = TypeAdapter(Questions)


def measure(conn: sqlite3.Connection, client: llm.ModelClient, campaign_id: str, player_id: str, *, n: int = 30,
            seed: int = 1, start_minute: int = CONTENT.start_minute_of_day) -> dict:
    rows = conn.execute(
        "SELECT exchange_id, player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ?"
        " AND narration IS NOT NULL ORDER BY exchange_id", (campaign_id, player_id)).fetchall()
    older = rows[:-gm.HISTORY_EXCHANGES]
    if not older:
        return {"scenes": 0}
    first_verbatim = rows[-gm.HISTORY_EXCHANGES]["exchange_id"]
    sample = random.Random(seed).sample(older, min(n, len(older)))
    result = {"scenes": 0, "plain": 0, "other": 0, "misses": []}
    for row in sample:
        scene = f"Player: {row['player_input']}\nGame master: {row['narration']}"
        asked = client.request([{"role": "system", "content": PROMPT}, {"role": "user", "content": scene}], ADAPTER,
                               schema_name="fragen").value
        result["scenes"] += 1
        for kind in ("plain", "other"):
            question = getattr(asked, kind)
            hits = recall.recall(conn, campaign_id, player_id, question, start_minute=start_minute,
                                 before_exchange=first_verbatim)
            if any(h.source == "exchange" and h.ref == row["exchange_id"] for h in hits):
                result[kind] += 1
            else:
                result["misses"].append((kind, question, row["narration"][:120]))
    return result


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("save", type=Path)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--player")
    parser.add_argument("--n", type=int, default=30)
    args = parser.parse_args(argv)
    conn = db.connect(args.save)
    db.init_schema(conn)
    data_dir = args.models.parent
    settings = keys.effective_settings(llm.load_settings(args.models), data_dir)
    client = llm.ModelClient(settings, llm.Ledger(conn), environ=keys.KeyStore(data_dir).environ({}))
    players = conn.execute("SELECT campaign_id, player_id FROM player" + (" WHERE player_id = ?" if args.player else ""),
                           (args.player,) if args.player else ()).fetchall()
    for campaign_id, player_id in players:
        found = measure(conn, client, campaign_id, player_id, n=args.n)
        if not found["scenes"]:
            print(f"{player_id}: too few older scenes")
            continue
        print(f"{player_id}: {found['scenes']} scenes · as asked {found['plain']}/{found['scenes']}"
              f" · in other words {found['other']}/{found['scenes']}")
        for kind, question, scene in found["misses"]:
            print(f"  missed ({kind}): {question}  →  {scene}")


if __name__ == "__main__":
    main()
