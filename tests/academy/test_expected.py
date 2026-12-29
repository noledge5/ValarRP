"""The side note of what is expected (decision 296), and the roll dialog without numbers."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from valar import queries, rules, schedule, webview
from valar.content import CONTENT


def at(conn, day, minute):
    conn.execute("UPDATE campaign SET game_minutes = ?",
                 ((day - 1) * rules.MINUTES_PER_DAY + minute - CONTENT.start_minute_of_day,))


def first_class():
    for day in range(1, 15):
        lessons = [e for e in schedule.on_day(CONTENT, day) if e.kind == "class"]
        if lessons:
            return day, lessons[0]
    raise AssertionError("no lesson in two weeks")


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_a_lesson_soon_is_expected_with_a_way_to_go_there(conn):
    day, lesson = first_class()
    at(conn, day, schedule.minute_of(lesson.start) - 25)
    conn.execute("UPDATE player SET location_id = 'library'")
    expected = [x for x in status(conn).expected if x.what == lesson.what]
    assert expected and expected[0].when == "in 25 min" and not expected[0].now and not expected[0].here
    html = webview.render_expected(status(conn), "/spiel/x", "web-" + "0" * 32, True)
    place = CONTENT.locations[lesson.location_id].name
    assert "Go now" in html and f'value="I go to the {place}."' in html


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_when_the_character_is_there_no_button_and_once_it_is_over_it_is_gone(conn):
    day, lesson = first_class()
    at(conn, day, schedule.minute_of(lesson.start) + 5)
    conn.execute("UPDATE player SET location_id = ?", (lesson.location_id,))
    expected = [x for x in status(conn).expected if x.what == lesson.what]
    assert expected[0].now and expected[0].here and expected[0].when.startswith("now, since")
    at(conn, day, schedule.minute_of(lesson.end) + 1)
    assert not [x for x in status(conn).expected if x.what == lesson.what]


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_the_curfew_is_expected_in_the_common_room(conn):
    conn.execute("UPDATE player SET circle = 'wardstone', location_id = 'library'")
    start = schedule.minute_of(CONTENT.curfew[0])
    at(conn, 2, start - 30)
    curfew = [x for x in status(conn).expected if x.what.startswith("Curfew")]
    assert curfew and curfew[0].when == "in 30 min"
    assert curfew[0].location_id == CONTENT.circles["wardstone"].common_room


def test_the_roll_dialog_shows_what_and_why_and_the_number_it_takes():  # decision 400, before that the numbers were hidden (296)
    roll = queries.OpenRollView(player_id=PLAYER, skill_id="SKILL-401", difficulty="DIFF-03", dc=12, bonus=3,
                                ticks_on_success=30, parts=(("Strength", 1), ("Athletics", 3), ("how things stand", -1)), reason="a punch at a standing man", minutes=5)

    class Session:
        conn = None

    html = webview.render_roll(Session(), roll, "/spiel/x", "web-" + "0" * 32)
    assert "data-wurf" in html and html.count('name="wurf"') == 20 and "a punch at a standing man" in html
    assert "You need <b>9 or more</b>." in html and "target 12, Strength +1, Athletics +3, how things stand −1" in html
    assert "30 XP if it works, 15 if not" in html


def test_results_show_their_numbers_and_memories_do_not():
    assert webview.hide_numbers("d20 15 +5 = 20 against DC 12: success") == "d20 15 +5 = 20 against DC 12: success"  # decision 400
    assert webview.hide_numbers("Remembered by Wendel: hit him (attitude: hostile)") == "Remembered by Wendel: hit him"
