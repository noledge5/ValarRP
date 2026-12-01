"""The backstop (decision 294): what bodies carry, what the character did and who saw it, where people stand now."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with, seen
from tests.helpers import FakeTransport
from valar import queries, resolve, rules


def play(conn, text, changes, request="t1", said="I do it."):
    return teller(conn, FakeTransport(story(text, changes))).play(request, said)


def attitude(conn, npc_id):
    row = conn.execute("SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ?", (CAMPAIGN, npc_id)).fetchone()
    return row[0] if row else 0


def now(conn):
    return conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]


def test_an_injury_the_character_did_shows_and_costs_attitude_even_unsaid(conn):
    alone_with(conn, "pfaff")
    play(conn, "Your fist splits his lip.", [{"type": "condition", "who": "Wendel", "kind": "injury",
                                             "text": "split lip", "serious": False, "hours": 72, "by_character": True}])
    assert attitude(conn, "pfaff") == -1  # no bond was proposed; the code took the step itself
    assert "Carries: split lip." in seen(conn)


def test_a_wound_is_not_counted_twice_when_the_bond_was_proposed(conn):
    alone_with(conn, "pfaff")
    play(conn, "Your fist splits his lip.", [
        {"type": "bond", "who": "Wendel", "attitude": "worse", "memory": "Hit me in the face."},
        {"type": "condition", "who": "Wendel", "kind": "injury", "text": "split lip", "hours": 72, "by_character": True}])
    assert attitude(conn, "pfaff") == -1


def test_whoever_takes_points_thinks_worse_even_when_the_bond_says_the_same(conn):
    alone_with(conn, "kaltenbach")
    conn.execute("UPDATE player SET circle = 'wardstone'")
    play(conn, "Five from Wardstone, he says, and laughs.", [
        {"type": "points", "by": "Kaltenbach", "amount": -5, "reason": "cheek in class"},
        {"type": "bond", "who": "Kaltenbach", "attitude": "same", "memory": "Was told to fuck off."}])
    assert attitude(conn, "kaltenbach") == -1


def test_the_characters_condition_weighs_on_rolls_and_passes(conn):
    alone_with(conn)
    play(conn, "You drink the whole bottle.", [{"type": "condition", "who": "the character", "kind": "drink",
                                               "text": "drunk", "serious": True, "hours": 6}])
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert queries.player_body(conn, CAMPAIGN, PLAYER, status.clock.game_minutes) == ["drunk (serious)"]
    assert resolve.body_conditions(conn, CAMPAIGN, PLAYER, now(conn)) == [("drink", True)]
    assert "The character carries: drunk (serious)" in seen(conn)
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 7 * 60")
    assert resolve.body_conditions(conn, CAMPAIGN, PLAYER, now(conn)) == []
    assert "The character carries" not in seen(conn)


def test_body_malus_is_capped():
    assert rules.body_malus([]) == 0
    assert rules.body_malus([("injury", False)]) == 0 and rules.body_malus([("injury", True)]) == 2
    assert rules.body_malus([("injury", True)] * 5) == rules.BODY_MALUS_MAX


def test_a_condition_for_someone_not_here_is_refused(conn):
    alone_with(conn)
    play(conn, "Somewhere Wendel nurses his nose.", [{"type": "condition", "who": "Wendel", "kind": "injury",
                                                     "text": "broken nose", "hours": 72}])
    assert conn.execute("SELECT COUNT(*) FROM body_condition").fetchone()[0] == 0


def test_a_deed_is_seen_by_those_here_and_they_remember_it(conn):
    alone_with(conn, "pfaff", "grimm")
    play(conn, "You kick over the bench.", [{"type": "deed", "text": "Kicked over a bench in the library in a rage"}])
    witnesses = conn.execute("SELECT witnesses FROM deed").fetchone()[0]
    assert '"grimm"' in witnesses and '"pfaff"' in witnesses
    assert "Saw the character: Kicked over a bench in the library in a rage." in seen(conn)


def test_after_time_apart_the_storyteller_is_asked_how_they_moved_on(conn):
    alone_with(conn, "pfaff")
    play(conn, "He flinches and steps back.", [{"type": "bond", "who": "Wendel", "attitude": "worse", "memory": "Was shoved."}])
    assert "Last with the character" not in seen(conn)
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 2 * 24 * 60")
    text = seen(conn)
    assert "Last with the character 2 days ago" in text
    play(conn, "Wendel has found other friends.", [{"type": "state", "who": "Wendel",
                                                     "now": "Keeps to the Ironwind boys now and avoids the character"}],
         request="t2")
    text = seen(conn)
    assert "Now: Keeps to the Ironwind boys now" in text and "Last with the character" not in text
