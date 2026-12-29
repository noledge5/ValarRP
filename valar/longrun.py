"""Long-run harness (decision 263): a bot player and a bot model play one campaign for many turns.

The bot model answers every call with a valid reply built from what the request offers (people here, places, what is
taught, the pack, skills): moves, waiting, sleep, notes, memories, points, learning, payments, gifts, companions and
rolls, chosen at random and often wrong on purpose (people who are not here, things not in the pack). The bot player
types school-life inputs and rolls a d20 when a roll is open. After every turn the invariants are checked.

This tests the engine, not the story: crashes, broken invariants, the clock, the database and the context over a
thousand turns and more. Narrative quality needs the real model (`smoke` runs), not this.

    python -m valar.longrun --turns 1000 --seed 1
"""

import argparse
import json
import random
import re
import sqlite3
import tempfile
import time
import traceback
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from valar import apply, context, db, invariants, llm, queries, turn_pipeline
from valar.content import CONTENT, Content

CAMPAIGN = "longrun"

INPUTS = (
    "I look around.", "I go to Formulae.", "I go to Crystal Lore.", "At lunch I sit with Lene Achterberg.",
    "I ask Wendel Pfaff what he thinks of the teachers.", "I go to the library and read.", "I wait until the evening.",
    "I go to bed.", "Tomorrow morning I go to Storm Lore.", "After the lesson I ask the teacher a question.",
    "I sneak to the library.", "I try to open the door of the Old Wing.", "I go to the Beast Yard.",
    "I practise Push.", "I cast Glow in my palm.", "I draw raw storm energy into my hand.", "I skip Brewing.",
    '"Did you see the storm last night?" I ask.', "I give my letter from home to Fenna Lorch.",
    "I take the ferry to Kesselhaven.", "I go back to my common room.", "I follow Moorbeck.",
    "I wait an hour.", "I listen to what the others talk about.", "I learn what is taught here.",
)
TEXTS = (
    "The corridor smells of wax and cold stone, and somewhere above a door bangs in the wind.",
    "Rain runs down the tall windows; a group of older students laughs at something you cannot see.",
    "The lanterns hum softly, and the lake below is the colour of slate.",
    "Footsteps echo on the stair; a prefect hurries past without a glance.",
    "You catch the smell of bread from the kitchens and the sharper smell of the brewing cellar.",
)
LINE = re.compile(r"^(People here|Places|Places from here|Taught here now \(learn\)|Skills): (.*)$", re.M)


def _chat(content: str) -> llm.HttpResponse:
    body = {"choices": [{"message": {"role": "assistant", "content": content}}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 50}}
    return llm.HttpResponse(200, json.dumps(body).encode())


class BotModel:
    """A transport that plays the model: a random but valid reply for every request."""

    def __init__(self, rng: random.Random, content: Content = CONTENT) -> None:
        self.rng = rng
        self.content = content
        self.calls = 0

    def get(self, url, headers, timeout):  # model lists are not used here
        return llm.HttpResponse(200, b'{"data": []}')

    def post(self, url, headers, body, timeout):
        self.calls += 1
        request = json.loads(body)
        prompt = request["messages"][-1]["content"]
        offered = {key: [part.strip() for part in value.split(",") if part.strip()]
                   for key, value in LINE.findall(prompt)}
        people = [p.split(" (")[0] for p in offered.get("People here", []) if p != "nobody"]
        places = offered.get("Places") or offered.get("Places from here") or ["Storm Hall"]
        taught = offered.get("Taught here now (learn)", [])
        skills = offered.get("Skills", [])
        pack = re.search(r"pack \(nothing else.*?\): (.*)$", prompt, re.M)
        items = [re.sub(r"^\d+ ", "", p.strip()) for p in pack.group(1).split(",")] if pack and pack.group(1) != "empty" else []
        rng = self.rng
        anyone = people or ["Lene Achterberg"]
        options = [
            lambda: {"type": "move", "to": rng.choice(places)},
            lambda: {"type": "time", "passes": rng.choice(["minutes", "quarter_hour", "hour", "until_next"]), "at": None},
            lambda: {"type": "time", "passes": "until", "at": rng.choice(["12:00", "19:30", "21:00"])},
            lambda: {"type": "sleep"},
            lambda: {"type": "note", "kind": rng.choice(["fact", "rumor"]), "text": rng.choice(TEXTS)[:120],
                     "subject": rng.choice([None, *self.content.threads]), "source": rng.choice([None, *people])},
            lambda: {"type": "bond", "who": rng.choice(anyone), "memory": "Talked with the character in passing.",
                     "attitude": rng.choice(["better", "worse", "same"])},
            lambda: {"type": "points", "by": rng.choice(anyone), "amount": rng.choice([5, -5, 10, -10, 50]),
                     "reason": "what the character did"},
            lambda: {"type": "pay", "amount": rng.randint(1, 50), "to": rng.choice([None, *people]), "reason": "a sweet"},
            lambda: {"type": "receive", "giver": rng.choice(anyone), "what": rng.choice(["money", "item"]),
                     "item": rng.choice([None, "honey drop", "a crystal shard"]), "amount": rng.randint(0, 30),
                     "reason": "a gift"},
            lambda: {"type": "hand_over", "item": rng.choice(items or ["a silver key"]), "quantity": 1,
                     "to": rng.choice([None, *people])},
            lambda: {"type": "joins", "who": rng.choice(anyone)},
            lambda: {"type": "leaves", "who": rng.choice(anyone)},
            lambda: {"type": "place", "text": "A chair lies tipped over by the window."},
        ]
        if taught:
            options.append(lambda: {"type": "learn", "formula": rng.choice(taught)})
        if rng.random() < 0.05:
            options.append(lambda: {"type": "new_person", "template": "student", "name": f"Bot Person{self.calls}",
                                    "description": "A pale older student.", "wants": "quiet", "fears": "storms"})
        changes = [rng.choice(options)() for _ in range(rng.choice([0, 0, 1, 1, 2, 3]))]
        must_roll = "propose the roll and stop at the run-up" in prompt or '"roll": {…}' in prompt
        allow_roll = "roll: null, or {" in prompt or must_roll
        roll = None
        if skills and allow_roll and (must_roll or rng.random() < 0.25):
            roll = {"skill": rng.choice(skills), "difficulty": rng.choice(["easy", "average", "hard", "very_hard"]),
                    "against": rng.choice([None, None, *people]), "reason": "try it", "duration": "moment",
                    "win": "nothing", "item": None, "source": None, "loss": False}
            if "with magic also" in prompt:
                roll["formula"] = None
        reply = {"text": " ".join(rng.sample(TEXTS, 2)), "changes": changes, "ideas": []}
        if allow_roll:
            reply["roll"] = roll
        return _chat(json.dumps(reply))


@dataclass
class Report:
    turns: int = 0
    days: int = 0
    crashes: list[tuple[int, str]] = field(default_factory=list)
    breaches: list[tuple[int, list[str]]] = field(default_factory=list)
    seconds: list[float] = field(default_factory=list)
    context_tokens: list[int] = field(default_factory=list)
    outcomes: Counter = field(default_factory=Counter)
    db_bytes: int = 0

    def summary(self) -> str:
        slow = sorted(self.seconds)[-1] if self.seconds else 0
        mean = sum(self.seconds) / len(self.seconds) if self.seconds else 0
        tokens = max(self.context_tokens, default=0)
        lines = [
            f"turns {self.turns}, game days {self.days}, database {self.db_bytes // 1024} KiB",
            f"seconds per turn: mean {mean:.3f}, max {slow:.3f}; context tokens max {tokens}"
            f" (first {self.context_tokens[0] if self.context_tokens else 0}, last {self.context_tokens[-1] if self.context_tokens else 0})",
            f"outcomes: {dict(self.outcomes)}",
            f"crashes: {len(self.crashes)}; invariant breaches: {len(self.breaches)}",
        ]
        lines += [f"  crash at turn {n}: {text.strip().splitlines()[-1]}" for n, text in self.crashes[:10]]
        lines += [f"  breach at turn {n}: {'; '.join(p)}" for n, p in self.breaches[:10]]
        return "\n".join(lines)


def run(turns: int, seed: int, db_path: Path, content: Content = CONTENT) -> Report:
    rng = random.Random(seed)
    conn = db.connect(db_path)
    db.init_schema(conn)
    apply.create_campaign_from_content(conn, CAMPAIGN, content, seed=seed)
    player = content.start_player.player_id
    if content.circles:  # the bot skips the Trial: a Circle from the start
        conn.execute("UPDATE player SET circle = ? WHERE campaign_id = ?", (rng.choice(list(content.circles)), CAMPAIGN))
        conn.commit()
    settings = llm.ModelSettings(provider=(llm.ProviderSettings(name="bot", base_url="https://bot.invalid/v1",
                                                                model="bot", key_env="BOT_KEY"),))
    client = llm.ModelClient(settings, llm.Ledger(conn), transport=BotModel(rng, content), environ={"BOT_KEY": "k"},
                             now=lambda: datetime(2026, 11, 29, tzinfo=UTC))
    teller = turn_pipeline.Storyteller(conn, client, campaign_id=CAMPAIGN, player_id=player, content=content)
    report = Report()
    for number in range(turns):
        status = queries.status(conn, campaign_id=CAMPAIGN, player_id=player, content=content)
        started = time.perf_counter()
        try:
            if status.open_roll:
                result = teller.roll(f"r{number}", rng.randint(1, 20))
                report.outcomes["roll"] += 1
            else:
                result = teller.play(f"t{number}", rng.choice(INPUTS))
                report.outcomes["play"] += 1
            if getattr(result, "error", None):
                report.outcomes["model_error"] += 1
        except Exception:
            conn.rollback() if conn.in_transaction else None
            report.crashes.append((number, traceback.format_exc()))
        report.seconds.append(time.perf_counter() - started)
        if number % 25 == 0:  # what the model would get to read now: world knowledge and the whole prompt
            built = context.build_context(conn, campaign_id=CAMPAIGN, player_id=player, content=content)
            report.context_tokens.append(context.estimate_tokens(built.render()))
        problems = invariants.check(conn, CAMPAIGN, content)
        if problems:
            report.breaches.append((number, problems))
        report.turns += 1
    report.days = queries.status(conn, campaign_id=CAMPAIGN, player_id=player, content=content).clock.day
    conn.close()
    report.db_bytes = Path(db_path).stat().st_size
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m valar.longrun")
    parser.add_argument("--turns", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--db", type=Path, help="keep the campaign in this file (default: a temporary one)")
    args = parser.parse_args(argv)
    path = args.db or Path(tempfile.mkdtemp()) / "longrun.db"
    path.unlink(missing_ok=True)
    report = run(args.turns, args.seed, path)
    print(report.summary())
    for number, text in report.crashes[:3]:
        print(f"\n--- crash at turn {number}\n{text}")


if __name__ == "__main__":
    main()
