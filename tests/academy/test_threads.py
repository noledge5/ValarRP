"""Hidden threads of the year (decision 262): no quest, no marker, traces at their places, the truth after two traces,
events on their day. Runs with VALAR_SETTING=academy."""

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, turn  # noqa: F401 (fixture)
from valar import context
from valar.content import CONTENT, Content
from valar.models import RecordFact


def at(day, hour, minute=0):
    return (day - 1) * 24 * 60 + hour * 60 + minute - 18 * 60  # game minute 0 is day 1, 18:00


def setup(conn, location_id, minutes):
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))
    conn.execute("UPDATE player SET location_id = ?, circle = 'farsight'", (location_id,))
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")  # nobody of a thread stands about by chance


def seen(conn):
    return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER).render()


def quiet_minute(day, key, falls=False):
    return next(m for m in range(9 * 60, 20 * 60, 30) if context.hint_falls(CAMPAIGN, key, day, m) == falls)


def test_a_thread_shows_its_traces_only_at_its_places_and_hides_its_truth(conn):
    minute = quiet_minute(3, "stall")
    setup(conn, "beast_yard", at(3, 0) + minute)
    text = seen(conn)
    assert "What breathes in the dark stall" in text and "Scorch marks and rime" in text
    assert "Do not bring it up unless the character does." in text
    assert "storm-cat" not in text  # the truth stays hidden
    setup(conn, "library", at(3, 0) + minute)
    assert "dark stall" not in seen(conn)


def test_a_person_of_the_thread_brings_it_into_the_scene_but_in_a_crowd_only_when_named(conn):
    setup(conn, "library", at(3, 10))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'lorch'")
    assert "Fenna's stories" in seen(conn)
    setup(conn, "storm_hall", at(3, 12, 10))  # lunch: everyone is here
    assert "Fenna's stories" not in seen(conn)
    named = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I sit with Fenna.")
    assert "Fenna's stories" in named.render()


def test_the_truth_comes_after_two_noted_traces(conn):
    setup(conn, "beast_yard", at(3, 10))
    turn(conn, "f1", RecordFact(text="The bars of the dark stall are scorched.", subject="stall"))
    assert "The truth, which can come out now" not in seen(conn)
    turn(conn, "f2", RecordFact(text="Moorbeck buys too much meat.", subject="stall"))
    assert "The truth, which can come out now" in seen(conn) and "storm-cat" in seen(conn)


def test_a_trace_in_passing_only_when_the_hint_falls_and_never_for_two_threads(conn):
    day = 3
    minute = quiet_minute(day, "old_wing", falls=True)
    setup(conn, "old_wing", at(day, 0) + minute)
    conn.execute("UPDATE npc SET location_id = 'old_wing' WHERE npc_id IN ('hagedorn', 'lorch')")
    text = seen(conn)
    assert text.count("This scene may show one trace in passing") == 1
    falls = sum(context.hint_falls(CAMPAIGN, "stall", d, m) for d in range(1, 41) for m in range(0, 24 * 60, 30))
    assert 0.15 < falls / (40 * 48) < 0.25  # about one scene in five


def test_public_events_are_talk_for_a_week_and_hidden_ones_stay_at_the_thread(conn):
    setup(conn, "storm_hall", at(6, 12))
    text = seen(conn)
    assert "Day 5: After the storm night a crystal hunter was found dead" in text
    assert "doubled the bars" not in text  # not public
    setup(conn, "beast_yard", at(6, 12))
    assert "Has happened, unknown around the school: Moorbeck knows the beast got out" in seen(conn)
    setup(conn, "storm_hall", at(13, 12))
    assert "crystal hunter" not in seen(conn)
    setup(conn, "storm_hall", at(4, 12))
    assert "crystal hunter" not in seen(conn)  # not before its day


def test_talk_of_a_thread_the_character_followed_leaves_room_for_what_they_did(conn):
    setup(conn, "beast_yard", at(4, 10))
    turn(conn, "f1", RecordFact(text="Something lives in the dark stall.", subject="stall"))
    setup(conn, "storm_hall", at(6, 12))
    assert "if their notes show they acted, it went as their actions make likely" in seen(conn)


def test_a_thread_at_an_unknown_place_is_refused():
    data = CONTENT.model_dump()
    data["threads"] = {"x": {"title": "X", "truth": "t", "places": ["nowhere"], "traces": ["a"]}}
    with pytest.raises(ValueError, match="unknown place"):
        Content.model_validate(data)


def test_every_thread_comes_to_an_end_before_the_feast_unless_the_character_changes_it(conn):  # decision 279
    feast = CONTENT.year.terms[-1].last
    late = {key: max((e.day for e in t.events if e.public), default=0) for key, t in CONTENT.threads.items()}
    assert all(day < feast for day in late.values())
    assert late["old_wing"] > 250  # the great turn comes late in the year
    setup(conn, "storm_hall", at(feast, 19))
    text = seen(conn)
    assert "Tonight is the end-of-year feast" in text
    assert "Eye of the Storm cracked" not in text or "board has taken the Old Wing" in text  # the last word of each
    assert "Fenna Lorch left on the morning ferry" in text and "Konrad Asmus was caught" in text
    conn.execute("INSERT INTO thread_outcome (campaign_id, thread, day, text) VALUES (?, 'crystals', 25, ?)",
                 (CAMPAIGN, "The character showed Magister Weil the Saturday bag; Asmus confessed."))
    text = seen(conn)
    assert "Asmus confessed" in text and "Konrad Asmus was caught" not in text


def test_the_year_is_remembered_only_on_the_feast(conn):
    feast = CONTENT.year.terms[-1].last
    setup(conn, "storm_hall", at(feast - 1, 19))
    assert "Tonight is the end-of-year feast" not in seen(conn)
    setup(conn, "storm_hall", at(feast + CONTENT.year.days, 19))  # the second year remembers its own (decision 281)
    assert "Fenna Lorch left" not in seen(conn)
