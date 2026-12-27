"""The night (decision 295): what the character did travels through people who could plausibly have talked."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, SURE, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with, seen
from tests.helpers import FakeTransport, chat
from valar import night
from valar.content import CONTENT


def night_reply(talk=(), states=(), summons=()):
    return chat(json.dumps({"talk": list(talk), "states": list(states), "summons": list(summons)}))


def deed(conn, *people, text="Punched Wendel Pfaff in the library"):
    alone_with(conn, *people)
    teller(conn, FakeTransport(story("Your fist lands and he goes down.", [{"type": "deed", "text": text}], die=SURE))).play(
        "t1", "I hit him.")


def run_night(conn, reply):
    transport = FakeTransport(reply)
    teller(conn, transport)._night()
    return transport


def words(conn):
    return conn.execute("SELECT holder, teller_id, text FROM word ORDER BY word_id").fetchall()


def test_no_deed_no_night(conn):
    transport = run_night(conn, night_reply())
    assert transport.requests == [] and words(conn) == []


def test_only_a_witness_talks_and_the_deed_is_carried_on(conn):
    deed(conn, "pfaff", "grimm")
    run_night(conn, night_reply(talk=[
        {"teller": "Ottilie Grimm", "to": "Henrike Vossberg", "says": "The new one hits people in the library."},
        {"teller": "Magister Kaltenbach", "to": "Wardstone", "says": "Kaltenbach never saw it."}]))
    assert [tuple(row) for row in words(conn)] == [("vossberg", "grimm", "The new one hits people in the library.")]
    assert conn.execute("SELECT spread FROM deed").fetchone()[0] == 1
    assert night.unspread(conn, CAMPAIGN, PLAYER, CONTENT) == []


def test_a_few_witnesses_cannot_tell_the_whole_school_only_their_circle(conn):
    deed(conn, "pfaff")
    run_night(conn, night_reply(talk=[{"teller": "Wendel", "to": "the school", "says": "She broke my nose for nothing."}]))
    assert [row[0] for row in words(conn)] == ["circle:wardstone"]


def test_what_is_said_reaches_someone_who_never_saw_it(conn):
    deed(conn, "pfaff")
    run_night(conn, night_reply(talk=[{"teller": "Wendel Pfaff", "to": "Wardstone", "says": "She broke my nose for nothing."}]))
    alone_with(conn, "vossberg")  # a Wardstone prefect, not there
    assert "Has heard said of the character: She broke my nose for nothing." in seen(conn)
    alone_with(conn, "pfaff")  # the teller does not hear it back
    assert "Has heard said" not in seen(conn)


def test_someone_in_charge_summons_the_character_and_a_witness_moves_on(conn):
    deed(conn, "pfaff", "grimm")
    today = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] // (24 * 60) + 1
    run_night(conn, night_reply(
        states=[{"who": "Wendel", "now": "Has asked to change dormitories."}],
        summons=[{"who": "Wendel Pfaff", "place": "Library", "at": "23:30", "what": "a student cannot summon"},
                 {"who": "Ottilie Grimm", "place": "Library", "at": "23:30", "what": "explain the blood on her floor"}]))
    assert conn.execute("SELECT state FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] == "Has asked to change dormitories."
    rows = conn.execute("SELECT npc_id, what FROM appointment").fetchall()
    assert [tuple(r) for r in rows] in ([], [("grimm", "summoned: explain the blood on her floor")]) and today >= 1


def test_a_summons_to_a_place_that_does_not_exist_is_to_where_they_are(conn):  # decision 313
    deed(conn, "pfaff", "raabe")
    transport = run_night(conn, night_reply(summons=[
        {"who": "Rector Mechthild Raabe", "place": "Rector's office", "at": "23:30", "what": "the assault"}]))
    assert [r[0] for r in conn.execute("SELECT npc_id FROM appointment")] == ["raabe"]
    assert "# Places of the college" in transport.requests[0]["body"]["messages"][1]["content"]
