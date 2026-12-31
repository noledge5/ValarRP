"""Weeks that pass at once (decision 393): the player's words, what the time brings, and where it stops."""

import io

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.academy.test_places_said import status
from tests.academy.test_rule import crowned
from tests.academy.test_story_and_state import asked
from tests.academy.test_ways import NIGHT, at
from tests.helpers import FakeTransport, chat
from valar import cli, graduation, invariants, rules, schedule, weeks
from valar.content import CONTENT
from valar.models import EarnWage, LetPass, OfferNow

MORNING = 1440 * 19 - 10 * 60  # day 20, 08:00 (the game begins on day 1 at 18:00)
SHORT = "The days go by with rain and ink. On the morning of the last one you sit in the common room."


@pytest.fixture
def school(conn):  # noqa: F811
    at(conn, "library", MORNING)
    return conn


def said(conn, text, *changes, words=SHORT):  # noqa: F811
    transport = FakeTransport(story(words, changes), story(), night_reply(), night_reply())
    return teller(conn, transport).play("a", text), transport


def passes(conn, until, **how):  # noqa: F811
    return turn(conn, f"w{until}", LetPass(until_day=until, **how))


def kinds(conn):  # noqa: F811
    return {kind: count for kind, count in conn.execute("SELECT kind, count(*) FROM mark GROUP BY kind")}


# --- the words ---


@pytest.mark.parametrize("text, days, effort, skill", [
    ("I study until the holidays.", 65, "study", None),
    ("I go to my lessons until the exams.", 60, "usual", None),
    ("I train wards every evening for the next three weeks.", 21, "study", "SKILL-103"),
    ("For the next three weeks I practise Storm Lore in the library.", 21, "study", "SKILL-203"),
    ("I study hard for the next three weeks until the end-of-term exams.", 21, "study", None),
    ("Skip ahead to the summer holidays.", 261, "usual", None),
    ("Can we skip to the holidays?", 65, "usual", None),
    ("Author's note: //Please jump ahead two months", 56, "usual", None),
    ("Three weeks later I go back to the library.", 21, "usual", None),
    ("I let two weeks pass.", 14, "usual", None),
    ("Let the weeks pass until the holidays.", 65, "usual", None),
    ("I rent a room and stay for two weeks.", 14, "usual", None),
    ("I spend the rest of the term in the library.", 65, "usual", None),
    ("I laze about for a whole week.", 7, "idle", None),
    ("I want to study until next spring.", 149, "study", None),
    ("I try to get to know Lene over the next few weeks.", 21, "usual", None),
    ("I wait until Monday.", 3, "usual", None),
    ("I go on with my lessons until day 60.", 40, "usual", None),
    ("I let the rest of the winter go by, going to lessons and working in the kitchen.", 149, "usual", None),
])
def test_the_players_words_let_time_pass(text, days, effort, skill):
    wish = weeks.meant(text, CONTENT, 20)
    assert wish is not None and (wish.until - 20, wish.effort, wish.skill) == (days, effort, skill) and wish.attends


@pytest.mark.parametrize("text", [
    "I rent the room for two weeks.", "I promise to stay for two weeks.", "I have been here for three weeks.", "I've been waiting for three weeks.",
    "I tell him that I will work for a month.", '"I\'ll study until the holidays", I say to Lene.', "I buy food for three days.",
    "How long until the holidays?", "What happens in the next few weeks?", "I wait until 22:00.", "I wait until she is done.", "I sleep until morning.",
    "I hide the book until the holidays.", "I don't stay for two weeks.", "I skip class.", "I jump over the wall.", "I will pay you back in two weeks.",
    "Lene stays for two weeks.", "I study for the exams.", "I stay until the end of the lesson.", "I study until supper.", "I walk for two days.",
    "I run through the winter night.", "I talk to Lene during the break.", "If I stay for two weeks, will I get better?", "I play cards until midnight.",
    "He stays with me until the holidays.", "I keep the letter for a week.", "I give Lene the book until Monday.",
])
def test_words_that_only_speak_of_time_let_none_pass(text):
    assert weeks.meant(text, CONTENT, 20) is None


def test_what_comes_afterwards_and_what_nothing_shall_stop():
    wish = weeks.meant("I wait for two weeks, then I ask Hartig about the wards.", CONTENT, 20)
    assert wish.until == 34 and wish.tail == "I ask Hartig about the wards." and not wish.through
    assert weeks.meant("Whatever happens, I stay in the library for two weeks.", CONTENT, 20).through
    assert not weeks.meant("I skip all lessons until Friday and laze about.", CONTENT, 20).attends


# --- what the time brings ---


def test_a_term_brings_marks_formulas_skill_and_the_holidays(school):
    result = passes(school, 85, effort="study", skill="SKILL-103")
    assert result.status == "accepted"
    now, marks = status(school), kinds(school)
    assert now.clock.day == 85 and now.clock.time == "06:30" and now.location_name == CONTENT.locations[CONTENT.circles["wardstone"].common_room].name
    assert marks["exam"] == 12 and marks["class"] > 20 and "absent" not in marks
    assert dict(school.execute("SELECT skill_id, value FROM player_skill"))["SKILL-103"] >= 3
    assert school.execute("SELECT count(*) FROM player_formula").fetchone()[0] >= 5
    assert now.magic.charge == now.magic.cap
    assert {grade.subject for grade in now.grades} >= {"Wardcraft", "Formulae"}
    assert invariants.check(school, CAMPAIGN) == []


def test_the_same_weeks_bring_the_same(school):
    act = LetPass(until_day=60)
    first, second = (weeks.pass_by(school, CAMPAIGN, PLAYER, act, CONTENT) for _ in range(2))
    assert first == second


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_whoever_skips_the_lessons_gets_the_absences(school):
    passes(school, 34, effort="idle", attends=False)
    assert set(kinds(school)) == {"absent"} and kinds(school)["absent"] == 30


def test_diligence_pays_more_than_laziness(conn, tmp_path):  # noqa: F811
    at(conn, "library", MORNING)
    found = {}
    for effort in ("study", "usual", "idle"):
        done = weeks.pass_by(conn, CAMPAIGN, PLAYER, LetPass(until_day=300, effort=effort), CONTENT)
        found[effort] = sum(effect.points for effect in done.effects if effect.type == "adjust_skill")
    assert found["study"] > found["usual"] > found["idle"]


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_away_from_the_college_nobody_learns_and_the_lessons_are_missed(conn):  # noqa: F811
    at(conn, "kesselhaven_inn", MORNING)
    passes(conn, 34)
    assert set(kinds(conn)) == {"absent"} and status(conn).location_name == CONTENT.locations["kesselhaven_inn"].name


# --- where it stops ---


def owe(conn, day):  # noqa: F811
    conn.execute("INSERT INTO debt (campaign_id, player_id, npc_id, lent, owed, due_day, game_minutes) VALUES (?, ?, 'achterberg', 30, 30, ?, 0)",
                 (CAMPAIGN, PLAYER, day))


def meet(conn, day, start=16 * 60):  # noqa: F811
    conn.execute("INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind, status)"
                 " VALUES (?, ?, 'hartig', 'practice_hall', ?, ?, 'Hartig tests your ward', 'meeting', 'open')", (CAMPAIGN, PLAYER, day, start))


def test_an_appointment_stops_it_on_that_morning(school):
    meet(school, 30)
    effect = weeks.passed(passes(school, 85).effects)
    assert effect.day == 30 and effect.asked == 85 and "Hartig tests your ward: today at 16:00" in effect.why
    assert school.execute("SELECT status FROM appointment").fetchone()[0] == "open"


def test_an_appointment_today_stops_it_half_an_hour_before(school):
    meet(school, 20)
    effect = weeks.passed(passes(school, 85).effects)
    assert effect.day == effect.since == 20 and status(school).clock.time == "15:30"
    again = turn(school, "x", LetPass(until_day=85))
    assert again.status == "rejected" and again.reject_code == "no_time_now"


def test_before_the_trial_no_weeks_pass(conn):  # noqa: F811
    effect = weeks.passed(passes(conn, 22).effects)  # day 1, 18:00, the ferry landing, no Circle yet
    assert effect.day == 1 and "Trial of the Circles: today at 20:00" in effect.why and status(conn).clock.time == "19:30"
    at(conn, "library", MORNING, circle=None)  # and whoever missed it has no bed at the college
    held = turn(conn, "x", LetPass(until_day=40))
    assert held.reject_code == "no_time_now" and "no Circle yet" in held.message
    at(conn, "kesselhaven_inn", MORNING, circle=None)
    assert turn(conn, "y", LetPass(until_day=40)).status == "accepted"


def test_whatever_happens_means_it_is_missed(school):
    meet(school, 30)
    passes(school, 85, through=True)
    assert status(school).clock.day == 85 and school.execute("SELECT status FROM appointment").fetchone()[0] == "missed"


def test_a_debt_a_letter_and_the_last_day_of_bed_and_board_stop_it(school):
    owe(school, 40)
    assert weeks.passed(passes(school, 85).effects).day == 40
    school.execute("UPDATE debt SET owed = 0")
    offer = OfferNow(power="league", name="the League", place="Meerwacht", post="a place", asks="years", why="", claim=0, day=45, until_day=73)
    fields = offer.model_dump() | {"campaign_id": CAMPAIGN, "player_id": PLAYER}
    school.execute(f"INSERT INTO offer ({', '.join(fields)}) VALUES ({', '.join('?' * len(fields))})", tuple(fields.values()))
    first = weeks.passed(turn(school, "l1", LetPass(until_day=85)).effects)
    second = weeks.passed(turn(school, "l2", LetPass(until_day=85)).effects)
    assert (first.day, second.day) == (45, 73) and "a letter from the League" in first.why and "last day to answer" in second.why


def test_no_more_than_a_year_at_once(school):
    assert weeks.passed(passes(school, 2000, through=True).effects).day == 20 + weeks.MOST


def test_a_ruler_is_called_when_something_begins_in_their_realm(conn):  # noqa: F811
    crowned(conn, {"dornhagen.order": 30, "dornhagen.harvest": 30})
    first = status(conn).clock.day
    effect = weeks.passed(passes(conn, first + 200).effects)
    assert effect.day < first + 200 and "Dornhagen" in effect.why


# --- the turn ---


def test_the_storyteller_sums_up_what_the_code_has_settled(school):
    result, transport = said(school, "I practise wards until the exams.")
    text = asked(transport)
    assert status(school).clock.day == 80 and result.narration == SHORT
    assert "about nine weeks, up to the morning of a Tuesday in late autumn" in text and "In the lessons:" in text and "Better now at Shield" in text
    assert '"type": "move"' not in text and '"type": "sleep"' not in text
    assert "let the time pass until day 80, practising Shield" in school.execute("SELECT chronicle FROM exchange").fetchone()[0]


def test_the_player_reads_weeks_and_not_every_midnight(school):
    out = io.StringIO()
    session = cli.Session(school, out, player_id=PLAYER, campaign_id=CAMPAIGN)
    meet(school, 41)
    result, _ = said(school, "I study until the holidays.")
    for step in result.more:
        session.show_result(step)
    text = out.getvalue()
    assert "Midnight" not in text and "Three weeks pass: from day 20 to day 41." in text and "In the lessons: " in text
    assert text.count("It stops here: Hartig tests your ward: today at 16:00") == 1 and "Now: Day 41, 06:30" in text
    assert len(text.splitlines()) < 14


def test_without_the_storyteller_the_time_still_passes_once(school):
    result = teller(school, FakeTransport(*[chat("no reply at all")] * 6)).play("a", "I study until the holidays.")
    assert result.narration.startswith("Nine weeks pass") or "pass: from day 20 to day 85" in result.narration
    assert status(school).clock.day == 85 and result.error is not None
    again = teller(school, FakeTransport()).play("a", "I study until the holidays.")
    assert again.replayed and status(school).clock.day == 85
    assert any(weeks.passed(step.effects) for step in again.more)


def test_work_over_weeks_is_paid_for_all_of_it(conn):  # noqa: F811
    at(conn, "kesselhaven_inn", MORNING)
    conn.execute("UPDATE player SET money_pennies = 5 WHERE campaign_id = ?", (CAMPAIGN,))
    before = status(conn).money_pennies
    result, transport = said(conn, "I stay at the inn and work at the harbour for two weeks.",
                             {"type": "pay", "amount": "4 Groschen", "to": None, "reason": "bed and food"},
                             {"type": "receive", "giver": "the foreman", "what": "money", "item": None, "amount": "9 Groschen", "reason": "two weeks of work"})
    text = asked(transport)  # the code multiplies: a Pfennig a day came of a small model's sums (measured)
    assert "They worked: 12 days. That brings altogether, as examples: a hired hand in field or harbour 1 Gulden, 2 Groschen" in text
    assert "14 days of living cost altogether: 1 Gulden, 2 Groschen, 6 Pfennig for whoever lives as working people do" in text and result.corrections == ()
    earned = [e.pennies for step in result.more for e in step.effects if e.type == "add_money"]
    paid = [e.pennies for step in result.more for e in step.effects if e.type == "pay_money"]
    assert len(earned) == len(paid) == 1 and earned[0] > paid[0] and status(conn).money_pennies == before + earned[0] - paid[0]


def test_whom_the_weeks_were_spent_with_remembers_it(school):
    remembers = {"type": "bond", "who": "Lene Achterberg", "memory": "We read together every evening", "attitude": "better"}
    _, transport = said(school, "I try to get to know Lene over the next few weeks.", remembers, remembers | {"who": "Ida Kessler"})
    assert "With them in this time, though not here now: Lene Achterberg." in asked(transport)
    assert [tuple(row) for row in school.execute("SELECT npc_id, attitude FROM npc_bond")] == [("achterberg", 1)]
    school.execute("UPDATE npc_bond SET attitude = 2")
    teller(school, FakeTransport(story(SHORT, [remembers]), night_reply(), night_reply())).play("b", "I spend two weeks with Lene.")
    assert school.execute("SELECT attitude FROM npc_bond").fetchone()[0] == 2  # talk alone lifts nobody further (252)


def test_a_day_comes_out_of_the_purse_and_weeks_out_of_the_trade(conn):  # noqa: F811
    """Decision 413, which replaces the purse that fills again week by week (393)."""
    at(conn, "kesselhaven_inn", MORNING)
    host = next(member for member in CONTENT.cast if member.home == "kesselhaven_inn" and member.money_pennies)
    conn.execute("UPDATE npc SET location_id = 'kesselhaven_inn', money_pennies = 50 WHERE npc_id = ?", (host.npc_id,))
    day = turn(conn, "d", EarnWage(pennies=200, minutes=480, npc_id=host.npc_id))
    conn.execute("UPDATE npc SET money_pennies = 50 WHERE npc_id = ?", (host.npc_id,))
    long = turn(conn, "l", EarnWage(pennies=200, minutes=3 * 6 * 480, npc_id=host.npc_id))
    assert [e.pennies for r in (day, long) for e in r.effects if e.type == "add_money"] == [50, 200]
    assert conn.execute("SELECT money_pennies FROM npc WHERE npc_id = ?", (host.npc_id,)).fetchone()[0] == 50


def test_the_words_go_somewhere_first(school):
    school.execute("UPDATE player SET money_pennies = 200 WHERE campaign_id = ?", (CAMPAIGN,))
    said(school, "I go to the Drowned Bell and work there for two weeks.")
    assert status(school).clock.day == 34 and status(school).location_id == "kesselhaven_inn"


def test_a_student_in_town_goes_back_for_the_lessons(conn):  # noqa: F811
    at(conn, "kesselhaven_inn", MORNING)
    conn.execute("UPDATE player SET money_pennies = 200 WHERE campaign_id = ?", (CAMPAIGN,))
    said(conn, "I go to my lessons until the exams.")
    assert not CONTENT.away(status(conn).location_id) and kinds(conn)["class"] > 5


def test_what_comes_after_is_begun_and_may_lead_elsewhere(school):
    result, transport = said(school, "I wait for two weeks, then I go to the library.", {"type": "move", "to": "Library"})
    text = asked(transport)
    assert 'the player\'s words go on: "I go to the library."' in text and '"type": "move"' in text
    assert status(school).location_id == "library" and status(school).clock.day == 34


def test_something_that_is_on_holds_the_time(school):
    meet(school, 20, 8 * 60 + 10)
    result, transport = said(school, "I study until the holidays.")
    assert status(school).clock.day == 20 and "the code holds the time: Hartig tests your ward: today at 08:10" in asked(transport)


def test_whoever_is_held_back_is_not_sent_off(school):
    meet(school, 20, 8 * 60 + 10)
    said(school, "I study until the holidays.", {"type": "move", "to": "Practice Hall"})
    assert status(school).location_id == "library"


def test_ordinary_turns_read_as_before(school):
    _, transport = said(school, "I look around.")
    assert "The time that has passed" not in asked(transport) and status(school).clock.day == 20


def test_after_school_the_weeks_bring_no_lessons(school):
    school.execute("INSERT INTO standing (campaign_id, player_id, standing, since_day, until_day) VALUES (?, ?, 'graduate', 19, 26)", (CAMPAIGN, PLAYER))
    school.execute("INSERT INTO final_exam (campaign_id, player_id, day, result) VALUES (?, ?, 19, 'passed')", (CAMPAIGN, PLAYER))
    effect = weeks.passed(passes(school, 85).effects)
    assert effect.day == 26 and "bed and board" in effect.why and kinds(school) == {}
    assert graduation.schooling(school, CAMPAIGN, PLAYER, CONTENT, 26).result == "passed"


def test_every_lesson_has_its_skill():
    assert all(entry.skill in rules.SKILLS for entry in CONTENT.timetable if entry.kind == "class")
    assert {schedule.subject(entry) for entry in CONTENT.timetable if entry.kind == "class"} == {
        "Formulae", "History of the Realms", "Brewing", "Wardcraft", "Storm Lore", "Beast Lore", "Lifeflow and Healing", "Crystal Lore", "Ember Arts"}


def test_the_evening_counts_too(conn):  # noqa: F811
    at(conn, "wardstone_room", NIGHT)
    assert weeks.passed(passes(conn, 9).effects).day == 9 and status(conn).clock.time == "06:30"
