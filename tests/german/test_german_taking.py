"""What the first look at the engine room's page of turns turned up (decision 348)."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import queries


def put(conn, place, **people):
    conn.execute("UPDATE player SET location_id = ? WHERE campaign_id = ? AND player_id = ?", (place, CAMPAIGN, PLAYER))
    for npc_id, where in people.items():
        conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = ?", (where, npc_id))


@pytest.mark.parametrize("said, takes", [
    ("Ich nehme das älteste Buch aus dem Regal und stecke es ein.", True), ("Ich hebe die Münze auf.", True),
    ("Ich packe die Kerze ein.", True), ("Ich nehme den Kristall mit.", True), ("Ich nehme das Glas vom Tisch.", True),
    ("Ich nehme Fenna mit.", False), ("Ich nehme die Fähre nach Kesselhaven.", False), ("Ich nehme Platz.", False),
    ("Ich stecke den Brief von zu Hause wieder ein.", False), ("Ich stehe auf.", False), ("Ich nehme den Kuchen, hier sind die Münzen.", False),
    ("Ich kaufe das Buch und stecke es ein.", False), ("Ich hebe die Hand und stehe auf.", False), ("Ich gebe nicht auf.", False),
])
def test_taking_a_thing_that_lies_there(conn, said, takes):
    put(conn, "storm_hall", lorch="storm_hall")
    assert teller(conn, FakeTransport())._takes(said) is takes


def test_in_a_house_the_die_decides_about_taking(conn):
    put(conn, "library")
    transport = FakeTransport(story("Du nimmst das Buch und schiebst es unter den Mantel.", [
        {"type": "receive", "giver": "found", "what": "item", "item": "Buch der Stürme", "amount": "0", "reason": "genommen"}],
        roll={"skill": "Schleichen", "difficulty": "easy", "against": None, "reason": "ungesehen einstecken", "win": "item",
              "item": "Buch der Stürme", "source": "found", "duration": "moment", "loss": False}))
    result = teller(conn, transport).play("t1", "Ich nehme das Buch aus dem Regal und stecke es ein.")
    assert "take something in a house" in json.dumps(transport.requests[-1]["body"]["messages"])
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert status.open_roll is not None and "buch-der-sturme" not in status.inventory and result.narration


def test_a_trifle_outdoors_is_simply_picked_up(conn):
    put(conn, "lake_shore")
    stone = {"type": "receive", "giver": "found", "what": "item", "item": "Glatter Kiesel", "amount": "0", "reason": "aufgehoben"}
    result = teller(conn, FakeTransport(story("Du hebst den Kiesel auf und steckst ihn in den Mantel.", [stone]))).play(
        "t1", "Ich hebe einen glatten Stein vom Ufer auf und stecke ihn ein.")
    pack = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).inventory
    assert pack["glatter-kiesel"] == 1 and not result.corrections


def test_nobody_agrees_to_meet_who_is_not_there(conn):
    put(conn, "kesselhaven", lorch="library", harms="kesselhaven")
    meeting = {"type": "appointment", "who": "Fenna Lorch", "place": "Kiesufer", "day": "tomorrow", "at": "18:00", "what": "Treffen"}
    result = teller(conn, FakeTransport(story("Fenna ist nirgends zu sehen.", [meeting]))).play(
        "t1", "Ich verabrede mich mit Fenna morgen um 18 Uhr am Kiesufer.")
    assert conn.execute("SELECT count(*) FROM appointment WHERE npc_id = 'lorch'").fetchone()[0] == 0
    assert any("Fenna Lorch" in line for line in result.corrections)
    put(conn, "library", lorch="library")
    teller(conn, FakeTransport(story("Fenna nickt, ohne aufzusehen, und lächelt.", [meeting]))).play(
        "t2", "Ich verabrede mich mit Fenna morgen um 18 Uhr am Kiesufer.")
    assert conn.execute("SELECT count(*) FROM appointment WHERE npc_id = 'lorch'").fetchone()[0] == 1


@pytest.mark.parametrize("said, who", [
    ("Magister Weil, was wisst Ihr über die Wächter?", "weil"), ("Guten Abend, Lene!", "achterberg"), ("Fenna Lorch? Bist du das?", "lorch"),
    ("Ich habe Weil gesehen, gestern.", None), ("Ja, gern.", None), ("Casimir, komm her.", None),
])
def test_who_is_called_by_name_as_the_words_begin(conn, said, who):
    put(conn, "sealed_stacks", weil="library", achterberg="library", lorch="storm_hall", dornhagen="sealed_stacks")
    called = teller(conn, FakeTransport())._called(f"I say: “{said}”")
    name = conn.execute("SELECT name FROM npc WHERE npc_id = ?", (who,)).fetchone()[0] if who else None
    assert (called[0] if called else None) == name


def test_who_is_only_called_to_does_not_answer_from_next_door(conn):
    put(conn, "sealed_stacks", weil="library")
    transport = FakeTransport(story("Deine Stimme verhallt zwischen den Regalen, niemand antwortet."))
    teller(conn, transport).play("t1", "I say: “Magister Weil, was wisst Ihr über die Wächter?”")
    assert "Konstantin Weil is not here now" in json.dumps(transport.requests[-1]["body"]["messages"])
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).location_id == "sealed_stacks"


def test_a_forgotten_trifle_is_in_the_pack_all_the_same(conn):
    put(conn, "lake_shore")
    teller(conn, FakeTransport(story("Du hebst den Stein auf und steckst ihn in den Mantel."))).play(
        "t1", "Ich hebe einen glatten Stein vom Ufer auf und stecke ihn ein.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).inventory["stein"] == 1
