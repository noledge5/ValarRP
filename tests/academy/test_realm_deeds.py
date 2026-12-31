"""What the character does moves the realms (decision 388): the storyteller says what was done, the code reckons how far it goes."""

import io
import json
import random

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_climate import day
from tests.academy.test_drift import YEAR, seen, stand
from tests.academy.test_taking import put
from tests.helpers import chat, FakeTransport, AS_BEFORE
from valar import cli, db, drift, drift_web, queries, turn_pipeline, webview
from valar.models import LoseNpc, MoveRealm
from valar.turns import stored_result

HARD = {"dc": 14, "won": True}
GRANARY = "The character opened the count's granaries to the hungry of Sturmhagen"


def deed(conn, key="d1", **what):
    return turn(conn, key, MoveRealm(**({"realm": "dornhagen", "what": "harvest", "reach": "realm", "why": GRANARY} | what)))


def value(conn, key="dornhagen.harvest"):
    return drift.load(conn, CAMPAIGN).values[key]


# --- how far a deed goes ---


@pytest.mark.parametrize("given, most", [
    ({}, 2),  # no roll: a kindness
    (HARD, 11),
    (HARD | {"dc": 24}, 26),
    (HARD | {"critical": True}, 16),
    (HARD | {"reach": "village"}, 3),
    (HARD | {"dc": 24, "reach": "town"}, 8),
    (HARD | {"near": False}, 3),
    ({"dc": 14, "won": False}, 0),
    ({"dc": 14, "won": False, "better": False}, 5),
    ({"dc": 14, "won": False, "better": False, "critical": True}, 9),
])
def test_the_roll_the_reach_and_the_place_set_the_measure(given, most):
    asked = {"better": True, "reach": "realm", "near": True, "dc": None, "won": False, "critical": False} | given
    assert drift.granted(**asked) == most


def test_a_won_deed_moves_the_realm_and_is_written_down(conn):
    stand(conn)
    put(conn, "sturmhagen")
    result = deed(conn, **HARD)
    assert result.status == "accepted" and value(conn) == 71
    assert [(done.what, done.shift, done.text) for done in drift.load(conn, CAMPAIGN).deeds] == [("harvest", 11, GRANARY)]
    assert deed(conn, "d2", what="treasury", better=False, **HARD).status == "accepted" and value(conn, "dornhagen.treasury") == 49


def test_the_first_deed_of_a_game_writes_the_whole_world_down(conn):
    before = drift.load(conn, CAMPAIGN)
    assert not before.stored
    put(conn, "sturmhagen")
    assert deed(conn, **HARD).status == "accepted"
    after = drift.load(conn, CAMPAIGN)
    assert after.stored and after.values == before.values | {"dornhagen.harvest": before.values["dornhagen.harvest"] + 11}


def test_no_one_moves_a_realm_without_end_in_one_week(conn):
    stand(conn, {"dornhagen.harvest": 30})
    put(conn, "sturmhagen")
    results = [deed(conn, f"d{n}", **HARD).status for n in range(4)]
    assert results == ["accepted"] * 3 + ["rejected"] and value(conn) == 30 + drift.DEED_WEEK
    assert deed(conn, "other", what="order", **HARD).status == "accepted"  # each condition for itself
    day(conn, 9)
    assert deed(conn, "later", **HARD).status == "accepted"


def test_a_failed_attempt_helps_nobody_and_may_harm(conn):
    stand(conn)
    put(conn, "sturmhagen")
    assert deed(conn, dc=14, won=False).reject_code == "no_such_deed" and value(conn) == 60
    assert deed(conn, "d2", dc=14, won=False, better=False).status == "accepted" and value(conn) == 55


def test_from_afar_little_and_a_made_up_realm_not_at_all(conn):
    stand(conn)
    put(conn, "sturmhagen")
    assert deed(conn, realm="skarn", **HARD).status == "accepted" and value(conn, "skarn.harvest") == 63
    assert deed(conn, "d2", realm="narnia").reject_code == "unknown_realm"
    assert deed(conn, "d3", realm="skarn", what="peace", other="qashar").reject_code == "no_such_deed"  # nothing between them


# --- what comes of it ---


def test_a_war_can_be_ended_and_begun(conn):
    pair = "dornhagen/hohenbrueck-margraviate"
    stand(conn, {pair: 14})
    put(conn, "sturmhagen")
    peace = {"what": "peace", "other": "hohenbrueck-margraviate", "why": "The character made the two lords swear peace"}
    assert ("war", *pair.split("/")) in drift.load(conn, CAMPAIGN).going
    result = deed(conn, **peace, dc=24, won=True)
    assert value(conn, pair) == 40 and result.effects[0].said == ("The war between Dornhagen and Hohenbrück is over.",)
    assert ("war", *pair.split("/")) not in drift.load(conn, CAMPAIGN).going
    day(conn, 9)
    assert deed(conn, "d2", **peace | {"better": False, "why": "The character broke the peace"}, dc=24, won=True).effects[0].said == (
        "Dornhagen and Hohenbrück are at war, and the border between them is closed.",)


def test_the_people_speak_of_it_first_and_know_whose_doing_it_was(conn):
    stand(conn, {"dornhagen.order": 20})
    put(conn, "sturmhagen")
    deed(conn, **HARD)
    text = seen(conn)
    assert f"{GRANARY}. People know whose doing it was." in text and text.index(GRANARY) < text.index("The roads of Dornhagen are unsafe")
    deed(conn, "d2", what="treasury", better=False, known=False, why="Somebody emptied the count's treasury", **HARD)
    assert "Somebody emptied the count's treasury. Nobody knows whose doing it was." in seen(conn)
    day(conn, 60)
    assert GRANARY not in seen(conn) and GRANARY in seen(conn, "I ask what Dornhagen is like.")  # old news, but it has happened


def test_word_of_it_needs_its_time_and_a_small_deed_stays_in_the_village(conn):
    stand(conn)
    day(conn, 20)
    put(conn, "sturmhagen")
    deed(conn, reach="village", why="The character mended a well")
    assert "mended a well" not in seen(conn)
    deed(conn, "d2", realm="qashar", reach="realm", why="The character's letter was read out in Qashar")
    assert "read out in Qashar" not in seen(conn)
    day(conn, 45)
    assert "read out in Qashar" in seen(conn)


# --- a ruler falls ---


def fall(conn, key="f1", **what):
    return deed(conn, key, **({"what": "ruler", "fate": "driven_out", "why": "The character drove the count out", "dc": 16, "won": True} | what))


def test_a_ruler_falls_only_to_a_very_hard_roll_won_there(conn):
    stand(conn)
    put(conn, "sturmhagen")
    for key, given in {"a": {"dc": 14}, "b": {"won": False}, "c": {"dc": None}, "d": {"realm": "skarn"}}.items():
        assert fall(conn, key, **given).reject_code == "no_such_deed", given
    old = drift.load(conn, CAMPAIGN).rulers["dornhagen"].name
    result = fall(conn)
    new = drift.load(conn, CAMPAIGN).rulers["dornhagen"].name
    assert new != old and result.effects[0].said == (f"{old} has been driven out; {new} now rules Dornhagen.",)


def test_where_there_is_unrest_it_takes_less(conn):
    stand(conn, {"dornhagen.hold": 20})
    put(conn, "sturmhagen")
    assert fall(conn, dc=14).status == "accepted"


def test_the_character_may_rule_and_no_dice_of_the_week_kill_them(conn):
    stand(conn)
    put(conn, "sturmhagen")
    name = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).name
    assert fall(conn, fate="dead", next=name).status == "accepted"
    world = drift.load(conn, CAMPAIGN)
    assert world.rulers["dornhagen"].name == name and world.values["dornhagen.hold"] == drift.USURPER
    assert ("quarrel", "dornhagen", "") in world.going  # not everybody bows
    text = seen(conn, "I ask who rules Dornhagen.")
    assert "The character rules Dornhagen since day" in text and f"{name} now rules Dornhagen" in text
    for number in range(400):
        later = drift.week(world, 8, "summer", YEAR, random.Random(number))
        assert not any(past.kind == "death" and past.realm == "dornhagen" and past.day == 8 for past in later.past)


def test_a_ruler_met_as_a_person_dies_in_both_books(conn):
    stand(conn)
    put(conn, "sturmhagen")
    ruler = drift.load(conn, CAMPAIGN).rulers["dornhagen"].name
    conn.execute("UPDATE npc SET name = ?, location_id = 'sturmhagen' WHERE npc_id = 'kessler'", (ruler,))
    result = turn(conn, "g1", LoseNpc(npc_id="kessler", how="dead", why="fell from the wall"))
    world = drift.load(conn, CAMPAIGN)
    assert result.status == "accepted" and world.rulers["dornhagen"].name != ruler
    assert world.past[-1].kind == "death" and world.past[-1].who == ruler
    heir = world.rulers["dornhagen"].name
    conn.execute("UPDATE npc SET name = ? WHERE npc_id = 'funck'", (heir,))
    fall(conn, fate="dead")
    assert conn.execute("SELECT gone FROM npc WHERE npc_id = 'funck'").fetchone()[0] == "dead"


# --- in the turn ---


def reply(text="The bailiff turns the key, and the first sacks go out to the street.", changes=(), roll=None):
    return chat(json.dumps({"text": text, "changes": list(changes), "roll": roll}))


ROLL = {"skill": "Persuasion", "difficulty": "hard", "against": None, "reason": "talking the bailiff into opening the granary"}
OPENED = {"type": "realm", "realm": "Dornhagen", "what": "harvest", "other": None, "better": True, "reach": "realm", "why": GRANARY, "known": True}


def played(conn, text, die, *changes, first=()):
    stand(conn)
    put(conn, "sturmhagen")
    transport = FakeTransport(reply("You step up to the bailiff.", first, ROLL), reply(changes=changes))
    master = teller(conn, transport)
    master.play("t1", text)
    before = value(conn)
    result = master.roll("r1", die)
    return result, transport, before


def test_the_die_first_then_the_deed(conn):
    result, transport, before = played(conn, "I talk the bailiff into opening the granary.", 20, OPENED, first=[OPENED])
    assert before == 60 and value(conn) == 60 + 16  # nothing before the die; a natural 20 goes a step further
    forms = [request["body"]["messages"][-1]["content"] for request in transport.requests]
    assert all('"type": "realm"' in form for form in forms) and not result.corrections


def test_the_player_reads_that_it_counts_and_never_how_much(conn):
    played(conn, "I talk the bailiff into opening the granary.", 20, OPENED, OPENED | {"what": "treasury", "better": False, "reach": "village"})
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    row = conn.execute("SELECT request_id, turn_request_id FROM exchange ORDER BY exchange_id DESC LIMIT 1").fetchone()
    lines = webview.history_lines(session, row[0], stored_result(conn, CAMPAIGN, row[1]))
    assert lines.count("Dornhagen will remember this.") == 1 and not any("16" in line for line in lines)  # not for a village


def test_lost_is_lost(conn):
    result, _, _ = played(conn, "I talk the bailiff into opening the granary.", 1, OPENED)
    assert value(conn) == 60 and any(GRANARY in line for line in result.corrections)


def test_a_town_stands_for_its_realm_and_nonsense_costs_no_turn(conn):
    played(conn, "I talk the bailiff into opening the granary.", 20, OPENED | {"realm": "Sturmhagen", "reach": "everywhere", "known": None, "extra": 1},
           OPENED | {"what": "mood"})
    assert value(conn) == 63  # an unknown reach counts as a village
    assert len(drift.load(conn, CAMPAIGN).deeds) == 1


def test_the_form_comes_only_where_it_belongs(conn):
    def form(text, place):
        put(conn, place)
        transport = FakeTransport(reply("Ida looks up from her book and nods to you."))
        teller(conn, transport).play(f"t{len(text)}{place}", text)
        return transport.requests[0]["body"]["messages"][-1]["content"]
    assert '"type": "realm"' not in form("I sit down beside the window and read.", "library")
    assert '"type": "realm"' in form("I write to the Count of Dornhagen.", "library")
    assert '"type": "realm"' not in form("I sit down on the well.", "sturmhagen")
    assert '"type": "realm"' in form("I give bread to the hungry.", "sturmhagen")
    assert '"type": "ruler"' not in form("I look at the castle of the count.", "sturmhagen")


# --- on the pages ---


def test_the_engine_room_lists_the_deeds_and_the_switch_turns_them_off(conn, monkeypatch):
    stand(conn)
    put(conn, "sturmhagen")
    deed(conn, known=False, **HARD)
    page = drift_web.page(drift.load(conn, CAMPAIGN), 1, PLAYER, {PLAYER: "x"})
    assert "What the character changed" in page and "opened the count&#x27;s granaries" in page and "harvest +11, nobody knows" in page
    monkeypatch.setattr(drift, "DEED_WEEK", 0)
    assert deed(conn, "d2", **HARD).status == "rejected"


def test_an_older_save_gets_the_table(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    old.executescript(AS_BEFORE + "DROP TABLE realm_deed;")
    old.execute("PRAGMA user_version = 43")
    db.init_schema(old)
    assert old.execute("SELECT count(*) FROM realm_deed").fetchone()[0] == 0


def test_after_a_roll_that_touches_the_realm_the_storyteller_is_asked_for_it(conn):
    _, transport, _ = played(conn, "I talk the bailiff into opening the granary.", 20)
    assert transport.requests[-1]["body"]["messages"][-1]["content"].endswith(turn_pipeline.REALM_ASKED)
    assert turn_pipeline.REALM_ASKED not in transport.requests[0]["body"]["messages"][-1]["content"]  # not before the die


def test_a_roll_for_a_knife_asks_nothing_about_the_realm(conn, monkeypatch):
    monkeypatch.setitem(ROLL, "reason", "getting the knife cheaper")
    _, transport, _ = played(conn, "I try to talk the smith down over his knife.", 20)
    assert turn_pipeline.REALM_ASKED not in transport.requests[-1]["body"]["messages"][-1]["content"]


@pytest.mark.parametrize("said, meant", [
    ({"what": "bread"}, "harvest"), ({"what": "safe roads"}, "order"), ({"what": "taxes"}, "treasury"), ({"what": "the ruler's power"}, "hold"),
    ({"what": "peace", "why": "The robbers on the road were beaten."}, "order"),  # peace, but with no other realm: the roads
])
def test_a_model_may_name_what_changes_in_its_own_words(conn, said, meant):
    result, _, _ = played(conn, "I talk the bailiff into opening the granary.", 20, OPENED | said)
    assert not result.corrections and [done.what for done in drift.load(conn, CAMPAIGN).deeds] == [meant]


def test_peace_between_lords_needs_to_be_with_somebody(conn):
    played(conn, "I talk the bailiff into opening the granary.", 20, OPENED | {"what": "peace", "why": "The two lords swore a truce."})
    assert drift.load(conn, CAMPAIGN).deeds == []
