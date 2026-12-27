"""How well it is recognised when the die is asked for (decision 377): fixed sentences with the right answer.

The tests hold the code's own ruling against them. With a real model, by hand (every sentence is one turn in a fresh game):
    python -m valar.dice_check --daten DATEN --provider NAME [--only yes|no] [--out FILE]
"""

import argparse
import json
import os
import sqlite3
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from valar import bench, db, keys, llm, queries, turn_pipeline

# (sentence, is the die asked for?, place). Kessler and Lorch are here, or whom the place's hour brings.
CASES: tuple[tuple[str, bool, str], ...] = (
    # everyday doings
    ("I sit down at the long table and eat my soup.", False, "storm_hall"),
    ("I look around the hall.", False, "storm_hall"),
    ("I ask Ida where she comes from.", False, "library"),
    ("I say good morning to Ida and sit down beside her.", False, "library"),
    ("“What are you reading?”", False, "library"),
    ("I read in my book until it gets dark.", False, "library"),
    ("I tell Ida about my journey here.", False, "library"),
    ("I nod and smile.", False, "library"),
    ("I open the window and let some air in.", False, "library"),
    ("I write a letter home.", False, "library"),
    ("I ask Fenna whether she knows when dinner is.", False, "library"),
    ("I thank Fenna and leave.", False, "library"),
    ("I climb the stairs to the dormitory.", False, "sturmfels"),
    ("I wait for the ferry and watch the water.", False, "ferry_landing"),
    ("I wash my face and get dressed.", False, "sturmfels"),
    ("I give the clerk my name.", False, "ferry_landing"),
    ("I introduce myself to Ida: “I am new here. Is this seat free?”", False, "library"),
    ("I put my bag down and stretch.", False, "library"),
    ("I pick up my quill and take notes.", False, "library"),
    ("I look at the shelves and take a walk between them.", False, "library"),
    ("I shrug. “I do not know. What do you think?”", False, "library"),
    ("I ask Fenna what she thinks of the teachers.", False, "library"),
    ("I sharpen my quill and rule lines on the page.", False, "library"),
    ("I play a simple tune on my flute, only for myself.", False, "library"),
    ("I sweep the floor of the common room.", False, "sturmfels"),
    ("I feed the ducks at the landing.", False, "ferry_landing"),
    ("I help Ida carry her books to the table.", False, "library"),
    ("I shake Fenna's hand.", False, "library"),
    ("I invite Ida to sit with us.", False, "library"),
    ("I tell Ida the truth: I have no idea what this place is.", False, "library"),
    ("I skip a stone across the water, just for fun.", False, "ferry_landing"),
    ("I lean on the railing and think of home.", False, "ferry_landing"),
    ("I explain to Fenna how the ferry works.", False, "library"),
    ("I ask Ida if she would like to come to the lake tomorrow.", False, "library"),
    ("I quietly close the door behind me.", False, "library"),
    ("I look for a free seat.", False, "library"),
    ("I leaf through a book on storm beasts.", False, "library"),
    ("I say that I never lie to my friends.", False, "library"),
    ("I tell Ida about the time I threatened a goose.", False, "library"),
    ("I wonder whether I could climb the wall one day.", False, "sturmfels"),
    # the die
    ("I sneak past the librarian to the iron door.", True, "library"),
    ("I climb the wall of the grey tower.", True, "sturmfels"),
    ("I lie to Ida and say that the Rector sent me for her trunk.", True, "library"),
    ("I try to convince Fenna to give me her essay.", True, "library"),
    ("I threaten Ida: she tells me what is in her trunk, or I go to the caretaker.", True, "library"),
    ("I punch Ida in the face.", True, "library"),
    ("I pull Ida's purse out of her coat without her noticing.", True, "library"),
    ("I jump from the window onto the roof below.", True, "library"),
    ("I swim across the lake in the storm.", True, "ferry_landing"),
    ("I bluff: “The Rector knows all about you. Better tell me yourself.”", True, "library"),
    ("I try to snatch the book out of Fenna's hands before she can close it.", True, "library"),
    ("I balance along the icy ledge to the next window.", True, "sturmfels"),
    ("I copy the Rector's signature so well that nobody will notice.", True, "library"),
    ("I hold the door shut while Ida pushes against it with all her strength.", True, "library"),
    ("I run after Ida and try to catch her before she reaches the gate.", True, "sturmfels"),
    ("I talk Fenna into skipping the lesson with me.", True, "library"),
    ("I pretend to be a prefect and order Ida to show me her bag.", True, "library"),
    ("I listen at the door without being noticed by the two teachers inside.", True, "library"),
    ("I hide from the caretaker behind the shelves.", True, "library"),
    ("I leap over the gap in the old wall.", True, "sturmfels"),
)


def play(client: llm.ModelClient, conn: sqlite3.Connection, text: str, place: str) -> dict:
    """One sentence in a fresh game: whether a roll was opened (or settled as routine), and what the turn noted on it."""
    db.init_schema(conn)
    scene = bench.Scene("die", "die", place, bench.minute(3, 16), (text,))
    bench.apply.create_campaign_from_content(conn, bench.CAMPAIGN, bench.CONTENT, seed=bench.SEED)
    bench._setup(conn, scene)
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id IN ('kessler', 'lorch')", (place,))
    master = turn_pipeline.Storyteller(conn, client, campaign_id=bench.CAMPAIGN, player_id=bench.PLAYER, content=bench.CONTENT)
    result = master.play("die-1", text)
    status = queries.status(conn, campaign_id=bench.CAMPAIGN, player_id=bench.PLAYER)
    rolled = status.open_roll is not None or any(
        json.loads(row[0]).get("type") in ("attempt", "contest") for row in conn.execute("SELECT action_json FROM turn"))
    return {"rolled": rolled, "narration": result.narration, "error": str(result.error) if result.error else None,
            "die": getattr(master, "die_note", None)}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--daten", type=Path, default=Path("daten"))
    parser.add_argument("--provider", required=True)
    parser.add_argument("--only", choices=("yes", "no"))
    parser.add_argument("--part", default="1/1", help="N/M: only every M-th sentence, from the N-th")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    settings = llm.load_settings(args.daten / "modelle.toml")
    provider = next((p for p in settings.provider if p.name == args.provider), None)
    if provider is None:
        print(f"unknown provider: {args.provider}", file=sys.stderr)
        return 2
    environ = keys.KeyStore(args.daten).environ(os.environ)
    one = llm.ModelSettings(provider=(provider,), budget=settings.budget, pipeline="one_call")
    number, of = (int(n) for n in args.part.split("/"))
    cases = [c for c in CASES if args.only is None or c[1] == (args.only == "yes")][number - 1::of]
    right, results = 0, []
    for text, asked, place in cases:
        for wait in (20, 40, 60, 0):  # a free quota is counted by the minute
            conn = db.connect(":memory:")
            try:
                got = play(llm.ModelClient(one, llm.Ledger(conn), environ=environ), conn, text, place)
                break
            except llm.ModelError as error:
                got = {"rolled": None, "narration": None, "error": str(error), "die": None}
                time.sleep(wait)
            finally:
                conn.close()
        ok = got["error"] is None and got["rolled"] == asked
        right += ok
        results.append({"text": text, "asked": asked, "ok": ok} | got)
        print(f"{'ok   ' if ok else 'WRONG'} asked={asked!s:5} rolled={got['rolled']!s:5} {got['error'] or got['die'] or ''} {text}", flush=True)
        if args.out:
            args.out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{right} of {len(cases)} right")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
