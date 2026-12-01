"""Secrets of the second year, and the price of failure (decisions 281, 282).

Runs with VALAR_SETTING=academy."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, where  # noqa: F401 (fixture)
from tests.academy.test_threads import at, quiet_minute, seen, setup
from tests.helpers import FakeTransport
from valar import context, queries, resolve, schedule, webview
from valar.content import CONTENT
from valar.models import AdvanceTime, LoseNpc, RecordFact

from tests.academy.test_academy import turn

YEAR = CONTENT.year.days


def test_a_secret_of_the_second_year_does_not_exist_in_the_first(conn):
    setup(conn, "infirmary", at(3, 0) + quiet_minute(3, "inquiry"))
    assert "The student who burned out" not in seen(conn)
    setup(conn, "infirmary", at(YEAR + 20, 0) + quiet_minute(YEAR + 20, "inquiry"))
    assert "The student who burned out" in seen(conn)


def test_the_secrets_of_the_first_year_stay_until_someone_digs(conn):
    setup(conn, "beast_yard", at(YEAR + 20, 0) + quiet_minute(YEAR + 20, "stall"))
    assert "What breathes in the dark stall" in seen(conn)


def test_classmates_are_second_years_in_the_second_year(conn):
    setup(conn, "library", at(YEAR + 5, 10))
    text = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I look for Lene.").render()
    assert "second-year, storm-born" in text and "first-year, storm-born" not in text


def test_someone_at_stake_can_die_and_is_gone_from_then_on(conn):
    setup(conn, "beast_yard", at(4, 10))
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")
    turn(conn, "f1", RecordFact(text="The bars of the dark stall are scorched.", subject="stall"))
    assert turn(conn, "x1", LoseNpc(npc_id="pfaff", how="dead", why="x")).reject_code == "not_at_stake"
    died = turn(conn, "x2", LoseNpc(npc_id="moorbeck", how="dead", why="The storm-cat broke out and tore him open."))
    assert died.status == "accepted"
    assert where(conn, "moorbeck") == schedule.GONE
    moves = resolve._cast_moves(conn, CAMPAIGN, CONTENT, [AdvanceTime(minutes=600)])
    assert "moorbeck" not in {m.npc_id for m in moves}  # the timetable no longer moves him
    text = seen(conn)
    assert "Dead: Jost Moorbeck (The storm-cat broke out and tore him open.)" in text
    assert "Jost Moorbeck is dead" in text  # talk of the castle
    assert turn(conn, "x3", LoseNpc(npc_id="moorbeck", how="vanished", why="x")).reject_code == "already_gone"


def test_nobody_dies_without_a_failure(conn):
    setup(conn, "beast_yard", at(4, 10))
    conn.execute("UPDATE npc SET location_id = 'beast_yard' WHERE npc_id = 'moorbeck'")
    transport = FakeTransport(story("Moorbeck stumbles into the stall and is gone.",
                                    [{"type": "gone", "who": "Moorbeck", "how": "dead", "why": "He fell."}]))
    result = teller(conn, transport).play("r1", "I watch Moorbeck feed the beasts.")
    assert where(conn, "moorbeck") == "beast_yard"
    assert any("only as the price of a failed roll" in c for c in result.corrections)


def test_the_people_tab_shows_the_dead_apart(conn):
    import io

    from valar import cli

    setup(conn, "beast_yard", at(4, 10))
    conn.execute("UPDATE npc SET gone = 'dead', gone_why = 'x', location_id = 'gone' WHERE npc_id = 'moorbeck'")
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'moorbeck', ?, 1)",
                 (CAMPAIGN, PLAYER))
    s = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    page = webview.render_people(s, queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER))
    assert "Dead or vanished" in page and "dead · " in page
