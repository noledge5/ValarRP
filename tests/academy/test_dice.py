"""Whether the die is asked for is settled before the story is told (decision 377). Runs with VALAR_SETTING=academy."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import dice, queries
from valar.dice_check import CASES

ROLL = {"skill": "Persuasion", "difficulty": "average", "against": "Ida Kessler", "reason": "talking her round"}


@pytest.mark.parametrize("text, asked", [(text, asked) for text, asked, _ in CASES])
def test_the_code_never_rules_against_the_right_answer(text, asked):
    assert dice.ruling(text).answer in ("open", "yes" if asked else "no")


def test_the_code_settles_most_of_the_plain_ones():
    settled = [dice.ruling(text).answer != "open" for text, _, _ in CASES]
    assert sum(settled) >= len(settled) * 0.6


@pytest.mark.parametrize("text, answer", [
    ("I tell Ida that the Rector sent me.", "open"),  # it may be a lie: the storyteller knows
    ("I ask Ida to lend me a Gulden.", "open"),
    ("If Ida refuses, I threaten her.", "open"),
    ("I open the locked chest.", "open"),
    ("Author's note: I sneak past everybody from now on.", "no"),
    ("“Good morning.”", "no"),
    ("", "open"),
    ("Ich setze mich.", "open"),
    ("I open the castle gate for the rebels at night.", "open"),  # a realm may hang on it (388)
    ("I speak before the margrave for peace with Dornhagen.", "open"),  # so may a word before a lord (390)
    ("I ask the count to have mercy on the boy.", "open"),
    ("I stand before the library and wait.", "no"),
    ("I open the gate.", "no"),
])
def test_rulings_at_the_edge(text, answer):
    assert dice.ruling(text).answer == answer


def told(text="Ida looks up from her book and puts it aside.", die=None, roll=None):
    return chat(json.dumps({"text": text, "changes": [], "roll": roll} | ({"die": die} if die else {})))


def beside_ida(conn):
    conn.execute("UPDATE campaign SET game_minutes = ?", (2 * 24 * 60 - 2 * 60,))  # day 3, 16:00
    conn.execute("UPDATE player SET location_id = 'library', circle = 'farsight'")
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")


def play(conn, text, *replies):
    beside_ida(conn)
    transport = FakeTransport(*replies)
    master = teller(conn, transport)
    result = master.play("t1", text)
    task = transport.requests[0]["body"]["messages"][-1]["content"]
    schema = json.dumps(transport.requests[0]["body"].get("response_format", {}))
    return result, transport, task, schema, queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll, master


def test_everyday_doings_leave_no_room_for_a_roll(conn):
    result, transport, task, schema, roll, master = play(conn, "I ask Ida where she comes from.", told())
    assert "No roll in this turn" in task and '"roll": null' in task and "RollProposal" not in schema
    assert result.narration and roll is None and master.die_note["ruling"] == "no"


def test_a_plain_dare_is_rolled_even_when_the_first_reply_forgets_it(conn):
    result, transport, task, _, roll, _ = play(conn, "I try to convince Ida to give me her essay.",
                                               told("She hands it over at once."), told("You lean closer to her.", roll=ROLL))
    assert "The die decides this (convince)" in task
    assert len(transport.requests) == 2 and roll is not None


def test_what_cannot_fail_is_told_without_a_roll_if_the_storyteller_says_why(conn):
    sleeping = {"open": False, "costs": False, "why": "she is fast asleep"}
    result, transport, _, _, roll, master = play(conn, "I sneak past Ida.", told("She does not stir as you pass her chair.", die=sleeping))
    assert len(transport.requests) == 1 and roll is None and master.die_note["why"] == "she is fast asleep"


def test_what_the_code_cannot_tell_the_storyteller_settles_first_and_keeps_to_it(conn):
    asks = {"open": True, "costs": True, "why": "it is a lie and she knows the Rector"}
    result, transport, task, schema, roll, master = play(conn, "I tell Ida that the Rector sent me.",
                                                         told("She believes every word of it.", die=asks), told("She frowns and lowers her book.", die=asks, roll=ROLL))
    assert 'Settle first, in "die"' in task and '"costs"' in schema
    assert len(transport.requests) == 2 and roll is not None and master.die_note["rolled"]


def test_a_weighed_turn_without_need_is_told_to_its_end(conn):
    calm = {"open": False, "costs": False, "why": "a friendly request"}
    result, transport, _, _, roll, _ = play(conn, "I ask Ida to pass me the ink.", told("She passes you the ink without a word.", die=calm))
    assert len(transport.requests) == 1 and roll is None and result.narration == "She passes you the ink without a word."


def test_the_reason_is_kept_with_the_turn(conn):
    play(conn, "I tell Ida that the Rector sent me.",
         told("She frowns and lowers her book.", die={"open": True, "costs": True, "why": "it is a lie"}, roll=ROLL))
    kept = [json.loads(row[0]) for row in conn.execute("SELECT context_json FROM turn WHERE context_json IS NOT NULL")]
    assert any(one.get("die", {}).get("why") == "it is a lie" for one in kept)


def test_picking_up_ones_own_quill_is_no_theft():  # measured: the die for a theft from the desk
    from valar.turn_pipeline import TAKE_WORDS
    assert not TAKE_WORDS.search("I pick up my quill and take notes.") and TAKE_WORDS.search("I pick up the brass globe.")
    assert dice.ruling("I leaf through a book on herbs.").answer == "no"
