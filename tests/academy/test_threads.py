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


def seen(conn, said="I look around."):
    return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input=said).render()


def test_a_thread_sleeps_until_the_character_looks_into_things_at_its_place(conn):  # decision 373
    setup(conn, "beast_yard", at(3, 10))
    assert "What breathes in the dark stall" not in seen(conn, "I sit down and eat my bread.")
    text = seen(conn)
    assert "What breathes in the dark stall" in text and "Scorch marks and rime" in text
    assert "Do not bring it up unless the character does." in text
    assert "storm-cat" not in text  # the truth stays hidden
    setup(conn, "library", at(3, 10))
    assert "What breathes in the dark stall" not in seen(conn)


def test_nothing_is_ever_shown_in_passing(conn):  # decision 373
    for day in range(2, 9):
        for hour in range(8, 21, 2):
            setup(conn, "old_wing", at(day, hour))
            assert "Traces, for when" not in seen(conn, "I say good morning.")


def test_a_person_of_the_thread_wakes_it_when_watched_but_not_by_small_talk(conn):
    setup(conn, "library", at(3, 10))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'lorch'")
    assert "Fenna's stories" not in seen(conn, "I ask Fenna how she slept.")
    assert "Fenna's stories" in seen(conn, "I watch Fenna for a while.")
    setup(conn, "storm_hall", at(3, 12, 10))  # lunch: everyone is here
    assert "Fenna's stories" not in seen(conn)


def test_no_sheet_says_that_someone_keeps_a_secret(conn):  # decision 373
    setup(conn, "library", at(3, 10))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'lorch'")
    text = seen(conn, "I ask Fenna how she slept.")
    lorch = next(m for m in CONTENT.cast if m.npc_id == "lorch")
    assert lorch.name in text and "Keeps a secret" not in text and "you do not know what it is" not in text
    assert lorch.secret and lorch.secret not in text


def test_the_truth_comes_after_two_noted_traces(conn):
    setup(conn, "beast_yard", at(3, 10))
    turn(conn, "f1", RecordFact(text="The bars of the dark stall are scorched.", subject="stall"))
    assert "The truth, which can come out now" not in seen(conn)
    turn(conn, "f2", RecordFact(text="Moorbeck buys too much meat.", subject="stall"))
    text = seen(conn, "I sit down.")  # who is on it already need not search again
    assert "The truth, which can come out now" in text and "storm-cat" in text


def test_there_is_no_timeline_nothing_happens_by_the_calendar(conn):  # decision 282
    assert all(not hasattr(t, "events") for t in CONTENT.threads.values())
    setup(conn, "storm_hall", at(6, 12))
    assert "Talk of the castle" not in seen(conn)
    setup(conn, "storm_hall", at(300, 12))
    assert "Talk of the castle" not in seen(conn)


def test_talking_about_a_questline_brings_it_into_the_scene(conn):
    setup(conn, "library", at(3, 10))
    assert "What breathes in the dark stall" not in seen(conn)
    said = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="What is in the dark stall?")
    assert "What breathes in the dark stall" in said.render()
    other = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I stall for time.")
    assert "What breathes in the dark stall" not in other.render()  # a whole phrase, not a word inside another


def test_the_stakes_come_once_the_character_is_on_it(conn):
    setup(conn, "beast_yard", at(3, 10))
    assert "At stake when the character meddles and fails" not in seen(conn)
    turn(conn, "f1", RecordFact(text="The bars of the dark stall are scorched.", subject="stall"))
    text = seen(conn)
    assert "At stake when the character meddles and fails" in text and '"type": "gone"' in text


def test_a_thread_at_an_unknown_place_is_refused():
    data = CONTENT.model_dump()
    data["threads"] = {"x": {"title": "X", "truth": "t", "places": ["nowhere"], "traces": ["a"]}}
    with pytest.raises(ValueError, match="unknown place"):
        Content.model_validate(data)


def test_the_feast_remembers_only_what_the_character_changed(conn):  # decisions 279, 282
    feast = CONTENT.year.terms[-1].last
    setup(conn, "storm_hall", at(feast, 19))
    assert "Tonight is the end-of-year feast" not in seen(conn)  # nothing changed, nothing scripted
    conn.execute("INSERT INTO thread_outcome (campaign_id, thread, day, text) VALUES (?, 'crystals', 25, ?)",
                 (CAMPAIGN, "The character showed Magister Weil the Saturday bag; Asmus confessed."))
    text = seen(conn)
    assert "Tonight is the end-of-year feast" in text and "Asmus confessed" in text
    setup(conn, "storm_hall", at(feast + CONTENT.year.days, 19))
    assert "Asmus confessed" not in seen(conn)  # a year later it is last year's
