"""The second year (decision 281): threads belong to a school year, people leave the school, classmates move up.

Runs with VALAR_SETTING=academy."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, quiet_minute, seen, setup
from valar import resolve, schedule
from valar.content import CONTENT
from valar.models import AdvanceTime

YEAR = CONTENT.year.days


def moves(conn, minutes=30):
    return {m.npc_id: m.location_id for m in resolve._cast_moves(conn, CAMPAIGN, CONTENT, [AdvanceTime(minutes=minutes)])}


def test_a_thread_of_the_second_year_stays_out_of_the_first():
    assert {k for k, t in CONTENT.threads.items() if t.year == 2} >= {"inquiry", "readings", "amulet", "chaplain"}
    for thread in CONTENT.threads.values():
        assert all(event.day < CONTENT.year.terms[-1].last + (60 if thread.year == 1 else 0) for event in thread.events)


def test_threads_show_only_in_their_year_unless_the_character_is_on_them(conn):
    minute = quiet_minute(3, "inquiry")
    setup(conn, "infirmary", at(3, 0) + minute)
    assert "The girl who burned out" not in seen(conn)
    setup(conn, "infirmary", at(YEAR + 20, 0) + quiet_minute(YEAR + 20, "inquiry"))
    assert "The girl who burned out" in seen(conn)
    setup(conn, "beast_yard", at(YEAR + 20, 0) + quiet_minute(YEAR + 20, "stall"))
    assert "What breathes in the dark stall" not in seen(conn)  # year one's thread is over
    conn.execute("INSERT INTO fact (campaign_id, player_id, kind, text, subject, game_minutes) VALUES (?, ?, 'fact', ?,"
                 " 'stall', 0)", (CAMPAIGN, PLAYER, "Scorch marks and rime on the bars."))
    assert "What breathes in the dark stall" in seen(conn)  # but the character may follow it on


def test_events_of_the_second_year_fall_on_its_days(conn):
    setup(conn, "storm_hall", at(YEAR + 13, 19))
    text = seen(conn)
    assert f"Day {YEAR + 12}: A new clerk has taken over the post office" in text
    setup(conn, "storm_hall", at(13, 19))
    assert "A new clerk has taken over the post office" not in seen(conn)


def test_who_leaves_the_school_is_gone_and_the_roster_says_so(conn):
    setup(conn, "storm_hall", at(41, 9))
    assert moves(conn).get("kessler") == schedule.AWAY
    assert "Gone from the school (never place them here): Ida Kessler" in seen(conn)
    setup(conn, "storm_hall", at(39, 9))
    assert moves(conn).get("kessler") != schedule.AWAY


def test_a_thread_the_character_changed_keeps_its_people(conn):
    conn.execute("INSERT INTO thread_outcome (campaign_id, thread, day, text) VALUES (?, 'crystals', 20, ?)",
                 (CAMPAIGN, "The character cleared Ida's name before the board."))
    setup(conn, "storm_hall", at(41, 9))
    assert moves(conn).get("kessler") != schedule.AWAY
    assert "Ida Kessler" not in seen(conn).split("Gone from the school")[-1] or "Gone from the school" not in seen(conn)


def test_classmates_are_second_years_in_the_second_year(conn):
    setup(conn, "library", at(YEAR + 5, 10))
    text = seen(conn)
    assert "second-year, storm-born" in text and "first-year, storm-born" not in text


def test_the_feast_of_the_second_year_remembers_its_own_threads(conn):
    feast = YEAR + CONTENT.year.terms[-1].last
    setup(conn, "storm_hall", at(feast, 19))
    text = seen(conn)
    assert "Tonight is the end-of-year feast" in text
    assert "The board opened the Old Wing" in text and "Fenna Lorch left" not in text
