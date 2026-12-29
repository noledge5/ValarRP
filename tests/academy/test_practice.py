"""Practising is an exercise with a die and a price, and the page says what it brought (decision 400).
Runs with VALAR_SETTING=academy."""

import io
import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_magic import magic, put
from tests.helpers import FakeTransport, chat
from valar import cli, practice, queries, rules, turn_pipeline, webview
from valar.content import CONTENT
from valar.models import AttemptAction, Grow, Milestone, SubmitRoll
from valar.turns import stored_result

EMBER, ATHLETICS, SPARK, GLOW = "SKILL-102", "SKILL-401", "FORM-121", "FORM-122"
FREE = 3 * 24 * 60 + 60  # a day without a lesson in the hall at this hour
RUN_UP = "You hold your palm over the sand and wait for the warmth."


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def knows(conn, **formulas):
    for formula_id, mastery in formulas.items():
        conn.execute("INSERT INTO player_formula (campaign_id, player_id, formula_id, mastery, ticks) VALUES (?, ?, ?, ?, 0)",
                     (CAMPAIGN, PLAYER, formula_id.replace("_", "-"), mastery))
    conn.commit()


def lines(conn, result):
    """What stands under the story, as the page shows it."""
    import io
    session = cli.Session.__new__(cli.Session)
    session.conn, session.campaign_id, session.player_id, session.content, session.wiki, session.out = conn, CAMPAIGN, PLAYER, CONTENT, None, io.StringIO()
    session.show_result(result)
    return [webview.hide_numbers(line) for line in session.out.getvalue().splitlines()]


@pytest.mark.parametrize("words, skill, formula", [
    ("I practice Ember.", EMBER, None),
    ("I practice the skill of Amber.", EMBER, None),  # as a phone hears it
    ("I train my ember for an hour", EMBER, None),
    ("I go to the practice hall and practise Ember", EMBER, None),
    ("I spend the evening practising Lifeflow.", "SKILL-104", None),
    ("I want to practice Spark", EMBER, SPARK),
    ("Practice Force", "SKILL-101", None),
    ("I practise Athletics in the hall", ATHLETICS, None),
])
def test_what_is_practised_is_read_from_the_words(words, skill, formula):
    found = practice.meant(practice.heard(words))
    assert found is not None and (found.skill_id, found.formula_id) == (skill, formula)


@pytest.mark.parametrize("words", [
    "I ask Ida to practice Ember with me", "I watch them practicing Ember", "I go to Ember Arts", "“I practice Ember every day,” I say.",
    "I stop practicing Ember", "I don't practice Ember today", "Shall I practice Ember?", "I practice Force on Casimir", "I practise the piano",
    "I will practice Ember tomorrow"])
def test_what_is_no_exercise_of_their_own_is_none(words):
    assert practice.meant(practice.heard(words)) is None


def test_the_piece_of_amber_stays_amber():
    assert practice.heard("I put the amber into my pocket") == "I put the amber into my pocket"
    assert practice.heard("I cast Amber at the candle") == "I cast Ember at the candle"


@pytest.mark.parametrize("words, is_magic", [
    ("I practice Ember", True), ("I train my Ember", True), ("I use Ember on the candle", True), ("I light the candle with Ember", True), ("I practice my magic", True),
    ("I go to Ember Arts", False), ("I look into the embers", False), ("I push with all my force", False), ("I use force to open the crate", False),
    ("I ask Funck about Ember", False), ("I walk back to Emberhold", False)])
def test_the_effects_are_magic_by_their_own_names(words, is_magic):
    assert turn_pipeline.uses_magic(words) is is_magic


def test_practising_an_effect_is_an_exercise_with_a_die_and_a_price(conn):
    put(conn, "practice_hall", FREE)
    knows(conn, FORM_121=20, FORM_122=5)
    transport = FakeTransport(story(RUN_UP), story("A small light stands on your palm."))
    master = teller(conn, transport)
    master.play("t1", "I practice the skill of Amber.")
    assert len(transport.requests) == 1  # the code rolls: nobody has to talk the model into it
    prompt = json.dumps(transport.requests[0]["body"], ensure_ascii=False)
    assert "practises Glow" in prompt and "stop before" in prompt
    roll = status(conn).open_roll
    assert roll.skill_id == EMBER and roll.stakes[-1] == "Draws 1 charge (Glow)"  # the one they master least
    assert rules.ROUTINE_NEEDED < roll.dc - roll.bonus <= 15  # neither routine nor hopeless
    before = status(conn).clock.game_minutes
    assert master.roll("t2", 19).turn.check.drawn == 1  # an hour later one is back already
    assert status(conn).clock.game_minutes == before + rules.ATTEMPT_MINUTES["hour"]
    assert next(s for s in status(conn).skills if s.skill_id == EMBER).ticks > 0


def test_without_a_formula_they_practise_raw_and_a_failure_costs_and_teaches_too(conn):
    put(conn, "practice_hall", FREE)
    master = teller(conn, FakeTransport(story(RUN_UP), story("Nothing comes, only the smell of dust.")))
    master.play("t1", "I practice Ember.")
    assert status(conn).open_roll.stakes[-1].startswith(f"Draws {rules.MAGIC.raw_cost} charge (raw")
    master.roll("t2", 2)
    assert magic(conn).charge < magic(conn).cap - 1
    assert next(s for s in status(conn).skills if s.skill_id == EMBER).ticks > 0  # half of what a success brings


def test_the_exercise_is_where_the_words_go(conn):
    put(conn, "storm_hall", FREE)
    teller(conn, FakeTransport(story("You cross the yard and stand in the sand."))).play("t1", "I go to the practice hall and practise Ember.")
    assert status(conn).location_id == "practice_hall" and status(conn).open_roll.skill_id == EMBER


def test_any_other_skill_is_practised_with_a_die_too(conn):
    put(conn, "practice_hall", FREE)
    teller(conn, FakeTransport(story("You walk to the wall bars."))).play("t1", "I practise Athletics.")
    roll = status(conn).open_roll
    assert roll.skill_id == ATHLETICS and not any("charge" in line for line in roll.stakes)


def test_magic_is_rolled_for_even_when_the_model_never_proposes_it(conn):
    """Found with the player's words: after two tries the story was told without a roll and without a price. Now it is asked once."""
    put(conn, "practice_hall", FREE)
    knows(conn, FORM_121=5)
    transport = FakeTransport(story("A flame jumps up and eats the wick."))
    result = teller(conn, transport).play("t1", "I cast Spark at the candle.")
    assert status(conn).open_roll.skill_id == EMBER and status(conn).open_roll.stakes[-1] == "Draws 1 charge (Spark)"
    assert len(transport.requests) == 1 and "jumps up" not in result.narration


def test_every_cast_teaches_in_full_and_other_skills_half_the_second_time(conn):
    put(conn, "practice_hall", FREE)
    knows(conn, FORM_121=5)
    taught = {}
    for skill, formula in ((EMBER, SPARK), (ATHLETICS, None)):
        for number in range(2):
            turn(conn, f"a{skill}{number}", AttemptAction(skill_id=skill, difficulty="DIFF-01", duration="moment", reason="Try it", formula_id=formula, practice=True))
            taught.setdefault(skill, []).append(turn(conn, f"b{skill}{number}", SubmitRoll(value=19)).check.ticks)
    assert taught == {EMBER: [10, 10], ATHLETICS: [10, 5]}  # the charge is the price of magic


def test_the_page_says_what_a_roll_brought_and_what_it_cost(conn):
    put(conn, "practice_hall", FREE)
    knows(conn, FORM_121=5)
    conn.execute("INSERT INTO player_skill (campaign_id, player_id, skill_id, value, ticks) VALUES (?, ?, ?, 12, 40)", (CAMPAIGN, PLAYER, EMBER))
    shown = []
    for number in range(2):
        turn(conn, f"c{number}", AttemptAction(skill_id=EMBER, difficulty="DIFF-01", duration="moment", reason="Light it", formula_id=SPARK, practice=True))
        shown.append(lines(conn, turn(conn, f"r{number}", SubmitRoll(value=20))))
    assert shown[0][0] == "d20 20 -4 = 16 against DC 8: critical success"
    assert "Progress: Ember +10 XP, 50 of 54 to 13" in shown[0] and f"Charge: 1 drawn, {magic(conn).cap - 1} of {magic(conn).cap} left" in shown[0]
    assert "Skill up: Ember rises to 13" in shown[1]
    html = webview.render_consequences(shown[1])
    assert 'class="gewachsen"' in html


# --- the storyteller decides what is learned, the code counts (decision 400) ---


def rolled(conn, request_id="r", die=19, skill=ATHLETICS, difficulty="DIFF-05", hold=True):
    turn(conn, request_id + "o", AttemptAction(skill_id=skill, difficulty=difficulty, duration="moment", reason="Try it"))
    return turn(conn, request_id, SubmitRoll(value=die, hold=hold))


def test_a_check_waits_for_the_storytellers_word_and_teaches_only_once(conn):
    put(conn, "practice_hall", FREE)
    assert rolled(conn, die=20).check.worth == 50 and not any(s.skill_id == ATHLETICS and s.ticks for s in status(conn).skills)
    grown = turn(conn, "g1", Grow(skill_id=ATHLETICS, much="leap", roll="r", why="It clicked"))
    assert grown.status == "accepted" and next(e for e in grown.effects if e.type == "adjust_skill").gained == 100
    assert turn(conn, "g2", Grow(skill_id=ATHLETICS, much="step", roll="r", why="again")).reject_code == "nothing_to_learn"
    assert turn(conn, "g3", Grow(skill_id=EMBER, much="step", roll="r", why="another skill")).reject_code == "nothing_to_learn"
    assert turn(conn, "g4", Grow(skill_id=ATHLETICS, much="step", roll="nothing", why="no such roll")).reject_code == "nothing_to_learn"


@pytest.mark.parametrize("learned, xp", [("leap", 100), ("step", 50), ("none", 0), (None, 50)])
def test_the_outcome_says_how_much_was_learned(conn, learned, xp):
    put(conn, "practice_hall", FREE)
    turn(conn, "o", AttemptAction(skill_id=ATHLETICS, difficulty="DIFF-05", duration="moment", reason="The wall bars"))
    told = {"text": "Your hands find the last bar.", "changes": [], "roll": None} | ({"learned": learned} if learned else {})
    transport = FakeTransport(chat(json.dumps(told)))
    result = teller(conn, transport).roll("t1", 20)
    task = transport.requests[0]["body"]["messages"][-1]["content"]
    assert "(step: 50" in task or "50 XP" in task and "100 XP" in task
    assert sum(e.gained for r in (result.turn, *result.more) for e in r.effects if e.type == "adjust_skill") == xp
    row = conn.execute("SELECT value * 1000 + ticks FROM player_skill WHERE skill_id = ?", (ATHLETICS,)).fetchone()
    assert (row is None or row[0] == 0) if not xp else row[0] > 0
    session = cli.Session(conn, io.StringIO(), campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT)
    shown = webview.history_lines(session, "t1", stored_result(conn, CAMPAIGN, "t1/a"))
    assert ("Progress: Athletics, nothing new this time" in shown) == (not xp)  # silence after a roll looked like a fault


def test_what_was_learned_still_stands_there_when_the_story_goes_on(conn):
    """Found while playing with a real model: the line was gone from the story window as soon as the next turn was told."""
    put(conn, "practice_hall", FREE)
    turn(conn, "o", AttemptAction(skill_id=ATHLETICS, difficulty="DIFF-05", duration="moment", reason="The wall bars"))
    place = {"type": "new_place", "name": "Rope Loft", "text": "A loft full of old climbing ropes."}
    growth = {"type": "growth", "skill": "Beast Lore", "much": "step", "why": "the mouse in the ropes"}
    transport = FakeTransport(chat(json.dumps({"text": "Your hands find the last bar, and above it a hatch.", "changes": [place, growth], "roll": None, "learned": "step"})),
                              story("The ropes smell of tar and dust."))
    master = teller(conn, transport)
    master.roll("t1", 20)
    master.play("t2", "I look around the loft.")
    session = cli.Session(conn, io.StringIO(), campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT)
    shown = webview.history_lines(session, "t1", stored_result(conn, CAMPAIGN, "t1/a"))
    assert any(line.startswith("Skill up: Athletics") for line in shown) and any(line.startswith("Progress: Athletics +50 XP") for line in shown)
    assert any(line.startswith("Progress: Beast Lore +") for line in shown)


def test_nothing_is_lost_when_the_story_of_the_outcome_fails(conn):
    put(conn, "practice_hall", FREE)
    turn(conn, "o", AttemptAction(skill_id=ATHLETICS, difficulty="DIFF-05", duration="moment", reason="The wall bars"))
    result = teller(conn, FakeTransport(*[chat("no story") for _ in range(6)])).roll("t1", 20)
    assert result.narration is None and conn.execute("SELECT value FROM player_skill WHERE skill_id = ?", (ATHLETICS,)).fetchone()[0] == 1


def test_a_lesson_teaches_without_a_roll_once_in_a_scene(conn):
    put(conn, "library", FREE)
    change = {"type": "growth", "skill": "Beast Lore", "much": "step", "why": "an hour over the book of marsh beasts"}
    result = teller(conn, FakeTransport(story("You read until your eyes burn.", [change]))).play("t1", "I read the book about marsh beasts.")
    assert result.corrections == () and conn.execute("SELECT ticks FROM player_skill WHERE skill_id = 'SKILL-207' OR ticks = ?", (rules.XP_LESSON,)).fetchone()[0] == rules.XP_LESSON
    teller(conn, FakeTransport(story("You read on until the lamp smokes.", [change]))).play("t2", "I read on in it.")
    assert conn.execute("SELECT SUM(ticks) FROM player_skill").fetchone()[0] == rules.XP_LESSON


def test_the_story_gives_a_level_at_most_once_a_week(conn):
    put(conn, "practice_hall", FREE)
    before = (status(conn).level, status(conn).attribute_points)
    given = turn(conn, "m1", Milestone(why="The first year is behind them"))
    assert given.status == "accepted" and (status(conn).level, status(conn).attribute_points) == (before[0] + 1, before[1] + 1)
    assert not status(conn).milestone_ready and turn(conn, "m2", Milestone(why="And another")).reject_code == "too_soon"
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + ?", (rules.MILESTONE_DAYS * 24 * 60,))
    assert status(conn).milestone_ready and turn(conn, "m3", Milestone(why="The beast of the marsh is dead")).status == "accepted"


def test_the_time_stands_once_and_what_was_learned_names_itself():
    html = webview.render_consequences(["d20 17 -1 = 16 against DC 12: success", "Now: Day 3, 16:15", "Skill up: Ember rises to 1", "Progress: Ember +30 XP, 0 of 32 to 2", "Now: Day 3, 16:15"])
    assert html.count("Now:") == 1 and html.index("Now:") > html.index("Ember rises")
    assert "<b>Skill up</b> Ember rises to 1" in html and "<b>Progress</b> Ember +30 XP, 0 of 32 to 2" in html


# --- the story and the purse agree (decision 400) ---

GIFT = {"type": "pay", "to": "Ida Kessler", "amount": "5 Gulden", "reason": "a gift"}
FALLS_SHORT = "You dig through your purse. Eight Groschen, no more; Ida looks at them and says nothing."


def test_words_that_name_more_than_the_purse_holds_are_told_to_the_storyteller(conn):
    put(conn, "library", FREE)
    transport = FakeTransport(story(FALLS_SHORT))
    result = teller(conn, transport).play("t1", "I give Ida five Gulden.")
    assert "The character has 8 Groschen, no more: 5 Gulden cannot be paid." in transport.requests[0]["body"]["messages"][-1]["content"]
    assert result.narration == FALLS_SHORT and result.corrections == ()


def test_a_payment_beyond_the_purse_is_told_once_more(conn):
    put(conn, "library", FREE)
    told = story("You press five Gulden into Ida's hand, and she closes her fingers.", [GIFT])
    transport = FakeTransport(told, story(FALLS_SHORT))
    result = teller(conn, transport).play("t1", "I give Ida everything she asks for.")
    assert len(transport.requests) == 2 and "5 Gulden cannot be paid" in transport.requests[1]["body"]["messages"][-1]["content"]
    assert "cannot be paid" not in transport.requests[0]["body"]["messages"][-1]["content"]
    assert result.narration == FALLS_SHORT and result.corrections == () and status(conn).money_pennies == 8 * dict(rules.CURRENCY)["Groschen"]


def test_told_wrong_twice_the_purse_still_holds(conn):
    put(conn, "library", FREE)
    told = story("You press five Gulden into Ida's hand, and she closes her fingers.", [GIFT])
    transport = FakeTransport(told, told)
    result = teller(conn, transport).play("t1", "I give Ida everything she asks for.")
    assert len(transport.requests) == 2 and result.corrections and status(conn).money_pennies == 8 * dict(rules.CURRENCY)["Groschen"]


def test_a_price_that_is_only_named_is_not_asked_twice(conn):
    put(conn, "library", FREE)
    transport = FakeTransport(story("Ida shakes her head at your open purse. “Not for that,” she says.", [GIFT]))
    teller(conn, transport).play("t1", "I show Ida what I have.")
    assert len(transport.requests) == 1


def test_what_is_borrowed_in_the_same_breath_can_be_spent(conn):
    put(conn, "library", FREE)
    loan = {"type": "borrow", "lender": "Ida Kessler", "amount": "5 Gulden", "owed": None, "due": "in a week", "terms": "none"}
    transport = FakeTransport(story("Ida counts out five Gulden, and you pass them on.", [loan, GIFT | {"to": None}]))
    teller(conn, transport).play("t1", "I borrow what I need and pass it on.")
    assert len(transport.requests) == 1
