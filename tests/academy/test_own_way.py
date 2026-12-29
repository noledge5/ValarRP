"""The college has a timetable, the character has none (decision 404). Runs with VALAR_SETTING=academy."""

import io

import pytest

from tests.academy.test_academy import CAMPAIGN, CONTENT, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_places_said import put, status
from tests.helpers import FakeTransport
from valar import cli, night, resolve, scene, sheet, turns
from valar.models import PassTime

TUESDAY = 24 * 60  # day 2 at 18:00; day 3 is a Tuesday with Storm Lore from 10:30 to 12:00 in the Storm Tower
BEFORE_STORM_LORE = TUESDAY + 16 * 60 + 5  # 10:05


def at(conn, place, minutes, circle="farsight"):
    put(conn, place)
    conn.execute("UPDATE player SET circle = ?", (circle,))
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))


def prompt(transport):
    return transport.requests[-1]["body"]["messages"][-1]["content"]


def marks(conn):
    return [row[0] for row in conn.execute("SELECT kind FROM mark")]


@pytest.mark.parametrize("words", [
    "I skip Storm Lore.", "I skip class and go to the lake.", "I don't go to Storm Lore today.",
    "Instead of going to Storm Lore I climb the wall.", "I don't feel like Storm Lore, I'd rather lie in the grass.", "I'm not going to class.",
    "I don't want to go to class today.", "I'd rather stay here than go to class.", "I couldn't care less about Storm Lore.",
    "I ignore the bell for Storm Lore and stay with Ida.", "While the others are at Storm Lore I search their rooms.", "While everyone is in class I sneak into the dormitory.",
    "I let Storm Lore be Storm Lore and look for Ida.", "No Storm Lore for me today. I walk down to the ferry.", "Forget Storm Lore, I go fishing.",
    "To hell with lunch, I practise Ember.", "I'm not hungry, lunch can wait.", "I stay in the library during Storm Lore.",
    "I stay in the library through lunch.", "I have no time for lunch.", "I should be in Storm Lore, but I sit by the lake with Ida.",
    "Everyone hurries to Storm Lore. I stay.", "Ida goes to Storm Lore, I wait for her outside.", "I wait until Ida comes back from Storm Lore.",
    "I hide until Storm Lore is over.", "I watch the others go to lunch.", "I tell Ida to go to Storm Lore without me.",
    "I persuade Ida to skip Storm Lore with me.", "I go to the lake instead of Storm Lore.", "I go to the lake, not to Storm Lore.",
    "I refuse to go to Storm Lore.", "I never go to Storm Lore.", "I avoid going to lunch.",
    "I leave before Storm Lore starts.", "I blow off Storm Lore.", "I ditch Storm Lore with Ida.",
    "I play truant from Storm Lore.", "I sleep through Storm Lore.", "I read my notes from Storm Lore.",
    "I think about Storm Lore.", "I study for Storm Lore in the library.", "I sneak past the Storm Lore class to the tower."])
def test_staying_away_leaves_them_where_they_are(conn, words):
    at(conn, "library", BEFORE_STORM_LORE)
    assert teller(conn, FakeTransport())._appointment(words) is None


@pytest.mark.parametrize("words", [
    "I go to Storm Lore.", "I walk to Storm Lore with Ida.", "At lunch I sit with Ida.",
    "I head to class.", "I go to lunch.", "I attend Storm Lore.",
    "I hurry to my next lesson.", "I sit down in Storm Lore and take notes.", "I have lunch with Ida.",
    "Off to Storm Lore.", "I don't want to, but I go to Storm Lore.", "I eat lunch.",
    "Time for lunch.", "We go to lunch together.", "I show up late to Storm Lore."])
def test_going_there_still_takes_them_there(conn, words):
    at(conn, "library", BEFORE_STORM_LORE)
    assert teller(conn, FakeTransport())._appointment(words) is not None


def test_a_day_without_lessons_leaves_no_trace(conn):
    at(conn, "lake_shore", TUESDAY + 14 * 60)  # 08:00
    for n in range(9):
        turns.submit_turn(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=PassTime(minutes=60), request_id=f"h{n}", expected_revision=status(conn).revision, content=CONTENT)
    seen = status(conn)
    assert seen.clock.time == "17:00" and marks(conn) == [] and seen.grades == [] and seen.expected == []
    assert not any(line.startswith("Curfew") for line in seen.agenda)


def test_old_absences_count_no_more(conn):
    at(conn, "library", BEFORE_STORM_LORE)
    for kind, score in (("absent", 0), ("absent", 0), ("class", 4)):
        conn.execute("INSERT INTO mark (campaign_id, player_id, day, subject, kind, score) VALUES (?, ?, 2, 'Formulae', ?, ?)", (CAMPAIGN, PLAYER, kind, score))
    assert [(g.grade, g.absent) for g in status(conn).grades] == [("Excellent", 0)]


def test_the_storyteller_reads_of_a_lesson_elsewhere_only_when_the_talk_is_of_it(conn):
    at(conn, "lake_shore", TUESDAY + 17 * 60)  # 11:00, Storm Lore is on
    transport = FakeTransport(story("The stone skips four times over the dark water and sinks."), story("You count the strokes of the bell on your fingers."))
    game = teller(conn, transport)
    game.play("t1", "I skip a stone over the water.")
    assert "Storm Lore with" not in prompt(transport) and "Next:" not in prompt(transport)
    game.play("t2", "I wonder which lesson is on now.")
    assert "Storm Lore with" in prompt(transport) and "without the character unless the player's words go there" in prompt(transport)


def test_at_night_the_way_is_free(conn):
    at(conn, "farsight_room", TUESDAY + 5 * 60)  # 23:00
    transport = FakeTransport(story("The corridors are dark and still.", [{"type": "move", "to": "Library"}]))
    teller(conn, transport).play("t1", "I walk to the library.")
    seen = status(conn)
    assert seen.location_id == "library" and seen.open_roll is None and "unseen is the die's" not in prompt(transport)


def test_a_night_away_is_nobodys_business(conn):
    at(conn, "kesselhaven", TUESDAY)
    persons = night.people(conn, CAMPAIGN, PLAYER, CONTENT)
    assert night.absence(conn, CAMPAIGN, PLAYER, CONTENT, persons) == (None, None)
    assert "missed classes" not in prompt_of(conn, "I look at the stalls.")


def prompt_of(conn, words):
    transport = FakeTransport(story("Rain drips from the awnings, and nobody buys."))
    teller(conn, transport).play("p", words)
    return prompt(transport)


def test_whoever_leaves_the_lesson_in_the_story_has_left_it(conn):
    """The author's play: a scene painted at another place was the lesson, since the game had never let them out of it."""
    at(conn, "storm_tower", TUESDAY + 17 * 60)
    told = "You push the bench back. Weil goes on talking, and you climb up to the library, where it is quiet."
    teller(conn, FakeTransport(story(told, [{"type": "move", "to": "Library"}]))).play("t1", "Enough of this, my head hurts.")
    assert status(conn).location_id == "library" and scene.place_at(conn, CAMPAIGN, PLAYER, "t1") == "library"


def test_no_bell_ends_a_talk(conn):
    at(conn, "library", BEFORE_STORM_LORE + 20)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'kessler'")
    game = teller(conn, FakeTransport(*[story("[[Ida Kessler]] “And then?”", [{"type": "time", "passes": "quarter_hour"}])] * 2))
    game.play("t1", "I tell Ida about the ferry.")
    game.play("t2", "I tell Ida about the storm.")
    assert status(conn).clock.time >= "10:30"
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'kessler'").fetchone()[0] == "library"


@pytest.mark.parametrize("words, place", [
    ("I curl up under the boat and sleep.", "lake_shore"), ("I lie down on the shingle and fall asleep.", "lake_shore"),
    ("I fall asleep next to Ida by the fire.", "lake_shore"), ("I go to bed.", "farsight_room"), ("I go to sleep in my bed.", "farsight_room"),
])
def test_they_sleep_where_they_say(conn, words, place):
    at(conn, "lake_shore", TUESDAY + 5 * 60)
    teller(conn, FakeTransport(story("The wind drops, and at last your eyes fall shut."))).play("t1", words)
    seen = status(conn)
    assert (seen.location_id, seen.clock.day) == (place, 3)


@pytest.mark.parametrize("words", [
    "I don't want to sleep here.", "I ask Ida whether we can sleep in the stable.", "I watch Ida sleep by the fire.", "I sneak past the guard asleep at the gate.",
    "I look for a place to sleep in the town.", "I lie down in the grass and look at the clouds.", "We could sleep under the boat tomorrow.",
])
def test_talk_of_sleep_ends_no_evening(conn, words):
    at(conn, "lake_shore", TUESDAY + 3 * 60)  # 21:00
    teller(conn, FakeTransport(story("The water laps at the stones, and the lanterns burn on the wall."))).play("t1", words)
    assert status(conn).clock.day == 2


def test_old_demerits_stand_on_no_sheet(conn):
    conn.execute("UPDATE player SET demerits = 2")
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    assert "demerit" not in str(sheet.panels(session, session.status()))


def test_the_opening_feast_can_be_waited_out(conn):
    at(conn, "storm_hall", 90, circle=None)
    teller(conn, FakeTransport(story("The talk grows thin, and one after another the benches empty.", [{"type": "time", "passes": "until_next"}]))).play("t1", "I wait until the feast is over.")
    assert status(conn).clock.time > "19:35" and status(conn).circle is None


def test_the_switch_brings_the_duties_back(conn, binds):
    at(conn, "library", TUESDAY + 16 * 60)
    assert status(conn).expected
    found = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=PassTime(minutes=180), content=CONTENT)
    assert [e.kind for e in found.effects if e.type == "add_mark"] == ["absent"]
