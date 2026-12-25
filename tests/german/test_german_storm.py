"""Random words of the player against random and broken replies: nothing crashes, and the state stays sound (decision 329)."""

import json
import random

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import llm, queries
from valar.content import CONTENT

CAST = [member.name for member in CONTENT.cast]
FIRST = [name.split()[0] for name in CAST] + [name.split()[-1] for name in CAST]
PLACES = [place.name for place in CONTENT.locations.values()]
TYPES = ("move", "joins", "leaves", "time", "bond", "note", "place", "condition", "state", "deed", "lore", "new_person", "borrow",
         "pay", "money", "duel", "appointment", "points", "learn", "circle", "gone", "found", "sleep", "buy", "receive", "hand_over",
         "nonsense")


def words(r: random.Random) -> str:
    who, where = r.choice(FIRST), r.choice(["zum See", "in die Bibliothek", "zum Alten Flügel", "in mein Zimmer", "nach Kesselhaven", "zum Mond"])
    return r.choice([
        f"Ich gehe {where}.", f"Ich suche {who}.", f"Ich gehe zu {who} und frage: „Was weißt du?“", f"Ich leihe mir von {who} 5 Groschen.",
        f"Ich zahle {who} die 5 Groschen zurück.", "Ich lege mich schlafen.", "Ich mache ein Nickerchen.", f"Ich schlage {who} ins Gesicht.",
        "Ich warte bis zum Abend.", f"Ich verabrede mich mit {who} für morgen um 15 Uhr in der Bibliothek.", "…", "Ich knacke das Schloss.",
        f"Ich stehle {who} die Geldbörse.", "Ich besuche den Unterricht.", "[[Ida Kessler]]„Ja.“", f"Ich gehe mit {who} {where} spazieren.",
        # decisions 335 to 337
        "Ich kaufe zwei Honigbonbons.", f"Ich kaufe {who} eine Laterne.", "Ich warte bis 22 Uhr und schleiche in die Bibliothek.",
        "Ich warte bis 99 Uhr.", f"Ich fordere {who} zu einem Duell heraus.", "Ich greife an.", f"Ich frage {who}, ob wir morgen {where} gehen.",
        f"Ich schenke {who} ein Honigbonbon."])


def change(r: random.Random) -> dict:
    def who():
        return r.choice([*CAST, *FIRST, "", None, "jemand", "x" * 300])

    def amount():
        return r.choice(["5 Groschen", "zwanzig Pfennig", "0", "-5 Groschen", "viel", "9999999 Gulden", None, 3])
    whole = {
        "who": who(), "to": r.choice([*PLACES, "Dachboden", None, ""]), "new_place": r.choice([None, "Ein staubiger Dachboden."]),
        "near": r.choice([None, *PLACES]), "text": r.choice(["Etwas geschah.", "", None, "x" * 2000]), "amount": amount(), "lender": who(),
        "due": r.choice(["in einer Woche", "Tag 12", "", None]), "owed": amount(), "terms": "", "reason": r.choice(["so", None]), "with": who(),
        "passes": r.choice(["minutes", "hour", "until", "until_next", "ewig"]), "at": r.choice(["19:30", "25:99", None]), "memory": "So.",
        "attitude": r.choice(["better", "worse", "verliebt"]), "kind": r.choice(["fact", "injury", "drink"]), "hours": r.choice([1, -3, 99999]),
        "now": "wartet", "about": r.choice(PLACES), "how": r.choice(["dead", "weg"]), "why": "so", "template": r.choice(["student", "kaiser"]),
        "name": r.choice(["Hanna Brot", "Ida Kessler", ""]), "description": "Eine Person.", "wants": "Ruhe", "fears": "Lärm", "by": who(),
        "formula": r.choice(["Schein", "Feuerball", None]), "day": r.choice(["morgen", "Freitag", None]), "time": r.choice(["15:00", "99:00"]),
        "place": r.choice([*PLACES, None]), "what": r.choice(["Treffen", "money", "item"]), "item": r.choice(["Laterne", "Brief von zu Hause", "", None]),
        "quantity": r.choice([1, 0, 500]), "seller": who(), "giver": who()}
    return {"type": r.choice(TYPES), **{key: value for key, value in whole.items() if r.random() < 0.6}}


def reply(r: random.Random) -> str:
    if r.random() < 0.05:
        return r.choice(["", "{", "null", "[]", "Es war einmal.", '{"text": null}'])
    name = r.choice(CAST)
    text = "Der Regen trommelt gegen die hohen Scheiben, und niemand spricht. " + r.choice([
        f"[[{name}]]„Komm schon.“ Es wird still.", f"{name} sagt: [[{name}]]Was willst du?", f"[[{name}]]„Drei Pfennig das Stück.“", ",,Zwei Groschen.[[der Händler]]“", "[[", "]] „", "„“"])
    roll = {"skill": r.choice(["Schleichen", "Überreden", "Kochen"]), "difficulty": "average", "against": r.choice([*CAST, None]),
            "reason": "Test", "duration": "moment", "win": r.choice(["nothing", "money", "item"]), "item": r.choice([None, "Ring"]),
            "source": r.choice([*CAST, "found", None]), "worth": r.choice(["0", "3 Groschen"]), "loss": r.random() < 0.5}
    return json.dumps({"text": text, "changes": [change(r) for _ in range(r.choice([0, 1, 1, 2, 5]))],
                       "roll": roll if r.random() < 0.25 else None,
                       "answer": r.choice([None, "kaputt", {"who": r.choice(CAST), "words": "„Nein.“"}])}, ensure_ascii=False)


@pytest.mark.parametrize("seed", [1, 2])
def test_forty_turns_of_nonsense(conn, seed):
    r = random.Random(seed)
    told = 0
    for turn in range(40):
        game = teller(conn, FakeTransport(*[chat(reply(r)) for _ in range(12)]))
        game._own_story = lambda *args: None
        try:
            if queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll:
                result = game.roll(f"t{turn}", r.randint(1, 20))
            else:
                result = game.play(f"t{turn}", words(r))
            told += result.narration is not None
        except llm.ModelError:  # no story in any of the replies: the turn is lost, the game is not
            pass
        assert not conn.in_transaction
        assert conn.execute("SELECT MIN(money_pennies) FROM player").fetchone()[0] >= 0
        assert conn.execute("SELECT MIN(money_pennies) FROM npc").fetchone()[0] >= 0
        queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert told >= 30
    assert not conn.execute("PRAGMA foreign_key_check").fetchall()
