"""Magic (decision 255): formulas learned in lessons and from books, charge, casting, storm-burn, sleep.

Runs with VALAR_SETTING=academy. Content here is the academy's own data."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import queries, rules
from valar.models import AttemptAction, Cast, LearnFormula, Sleep, SubmitRoll

MONDAY_FORMULAE = 14 * 60 + 30  # day 2, 08:30: Formulae teaches Push and Featherlift
PUSH, FEATHERLIFT, SPARK, GLOW = "FORM-111", "FORM-112", "FORM-121", "FORM-122"


def magic(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).magic


def put(conn, location_id, minutes=MONDAY_FORMULAE):
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))
    conn.execute("UPDATE player SET location_id = ?, charge_at = ?", (location_id, minutes))


def cast_push(conn, request_id="cast", difficulty="DIFF-03", formula_id=PUSH):
    return turn(conn, request_id, AttemptAction(skill_id="SKILL-101", difficulty=difficulty, duration="moment",
                                                reason="Push the chair", formula_id=formula_id))


def test_a_student_arrives_with_a_full_charge_and_no_formulas(conn):
    m = magic(conn)
    assert m.cap == rules.MAGIC.charge_base + 1 == m.charge  # CON 13
    assert m.formulas == [] and m.burn == 0 and m.marks == 0


def test_a_formula_is_learned_in_its_lesson_and_only_there(conn):
    put(conn, "formulae_room")
    assert magic(conn).taught_here == ["Push", "Featherlift"]
    assert turn(conn, "l1", LearnFormula(formula_id=SPARK)).reject_code == "not_taught_here"
    assert turn(conn, "l2", LearnFormula(formula_id=PUSH)).status == "accepted"
    assert turn(conn, "l3", LearnFormula(formula_id=PUSH)).reject_code == "formula_known"
    m = magic(conn)
    assert [(f.name, f.mastery, f.cost) for f in m.formulas] == [("Push", rules.MAGIC.learned_mastery, 1)]
    assert m.taught_here == ["Featherlift"]
    put(conn, "formulae_room", MONDAY_FORMULAE + 120)  # the lesson is over
    assert turn(conn, "l4", LearnFormula(formula_id=FEATHERLIFT)).reject_code == "not_taught_here"


def test_a_book_in_the_library_teaches_at_any_hour(conn):
    put(conn, "library", 23 * 60)
    assert turn(conn, "l1", LearnFormula(formula_id=GLOW)).status == "accepted"


def test_casting_a_known_formula_draws_its_charge_and_trains_it(conn):
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    opened = cast_push(conn)
    assert opened.status == "awaiting_roll"
    roll = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll
    assert roll.dc == 12 and roll.stakes[-1] == "Draws 1 charge (Push)"
    result = turn(conn, "r1", SubmitRoll(value=19))
    assert result.check.outcome in ("success", "critical_success")
    assert magic(conn).charge == magic(conn).cap - 1
    mastery, ticks = conn.execute("SELECT mastery, ticks FROM player_formula WHERE formula_id = ?", (PUSH,)).fetchone()
    assert (mastery, ticks) != (rules.MAGIC.learned_mastery, 0)


def test_drawing_raw_is_harder_and_dearer(conn):
    put(conn, "formulae_room")
    cast_push(conn, formula_id=PUSH)  # not learned: raw
    roll = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll
    assert roll.dc == 14 and roll.stakes[-1].startswith(f"Draws {rules.MAGIC.raw_cost} charge (raw")
    turn(conn, "r1", SubmitRoll(value=2))  # a failure draws all the same
    assert magic(conn).charge == magic(conn).cap - rules.MAGIC.raw_cost


def test_overdrawing_throws_on_the_storm_burn_table(conn):
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    conn.execute("UPDATE player SET charge = 0")
    cast_push(conn)
    burn, lasting = rules.burn_risk(1, attributes := queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).attributes)
    assert 0 < lasting < burn < 100 and rules.burn_risk(3, attributes)[1] > lasting  # decision 400: the number before the roll
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.stakes[-1] == (
        f"Draws 1 charge (Push); you hold 0. Storm-burn: {burn} %, and {lasting} % that you collapse, weaker for good")
    die = Cast.model_validate_json(conn.execute("SELECT cast_json FROM open_roll").fetchone()[0]).burn_die
    result = turn(conn, "r1", SubmitRoll(value=12))
    row = rules.burn_row(die + 1 - rules.MAGIC.overdraw_penalty)
    assert magic(conn).burn == (row.malus if row else 0)
    assert any(e.type == "set_burn" for e in result.effects)


def test_burning_out_collapses_the_drawer_into_the_infirmary_for_good(conn):
    put(conn, "formulae_room")
    conn.execute("UPDATE player SET charge = 0")
    cast_push(conn, formula_id=None)
    conn.execute("UPDATE open_roll SET cast_json = ?", (Cast(cost=5, burn_die=1).model_dump_json(),))
    turn(conn, "r1", SubmitRoll(value=10))
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    assert status.location_id == "infirmary" and status.attributes["CON"] == 12
    assert (status.magic.burn, status.magic.marks) == (3, 1)
    assert status.clock.game_minutes == MONDAY_FORMULAE + 5 + rules.MAGIC.collapse_minutes


def test_storm_burn_weighs_on_every_check_until_a_night_s_sleep_ends_it(conn):
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    cast_push(conn, "c1")
    clean = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.bonus
    turn(conn, "r1", SubmitRoll(value=1))
    conn.execute("UPDATE player SET burn = 2, charge = 0")
    cast_push(conn, "c2")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.bonus == clean - 2
    turn(conn, "r2", SubmitRoll(value=10))
    conn.execute("UPDATE player SET burn = 2")
    put(conn, "wellspring_room", 1 * 24 * 60 + 3 * 60)  # day 2, 21:00
    assert turn(conn, "s1", Sleep()).status == "accepted"
    m = magic(conn)
    assert m.burn == 0 and m.charge == m.cap


def test_routine_magic_needs_no_roll_but_still_draws(conn):
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    conn.execute("UPDATE player_skill SET value = 50 WHERE skill_id = 'SKILL-105'")
    conn.execute("INSERT INTO player_skill (campaign_id, player_id, skill_id, value) VALUES (?, ?, 'SKILL-101', 50)",
                 (CAMPAIGN, PLAYER))
    result = cast_push(conn, difficulty="DIFF-01")
    assert result.status == "accepted" and result.check.die is None
    assert magic(conn).charge == magic(conn).cap - 1


def test_the_timetable_names_what_a_lesson_teaches_and_learning_waits_for_it(conn):
    put(conn, "formulae_room", MONDAY_FORMULAE - 60)  # 07:30, before the lesson
    agenda = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).agenda
    assert any(line.startswith("Next: 08:30–10:00 Formulae") and line.endswith("teaches Push, Featherlift)")
               for line in agenda)
    transport = FakeTransport(story("You wait on the bench until Kaltenbach sweeps in and chalks the shape.",
                                    [{"type": "learn", "formula": "Featherlift"}, {"type": "time", "passes": "until_next"}]))
    result = teller(conn, transport).play("t1", "I wait for the lesson and learn what he teaches.")
    assert result.corrections == ()
    assert [f.name for f in magic(conn).formulas] == ["Featherlift"]


def test_the_storyteller_learns_in_class_and_casts_with_a_formula(conn):
    put(conn, "formulae_room")
    transport = FakeTransport(
        story("Kaltenbach chalks the Push formula on the slate and makes you trace it.",
              [{"type": "learn", "formula": "push"}]),
        story("You raise your palm toward the chair and feel the storm gather.",
              roll={"skill": "Magic Theory", "formula": "Push", "difficulty": "average", "reason": "Push the chair",
                    "against": None}),
        story("The chair skids across the floor and Kaltenbach nods once."),
    )
    master = teller(conn, transport)
    master.play("t1", "I copy the formula and try to feel it.")
    assert "Taught here now (learn): Push, Featherlift" in json.dumps(transport.requests[0])
    assert [f.name for f in magic(conn).formulas] == ["Push"]
    master.play("t2", "I push the chair.")
    roll = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll
    assert roll.skill_id == "SKILL-101" and roll.stakes[-1] == "Draws 1 charge (Push)"
    master.roll("t3", 18)
    assert "Charge left:" in json.dumps(transport.requests[2])
    assert magic(conn).charge == magic(conn).cap - 1


def test_a_turn_with_magic_must_propose_its_roll_and_a_named_formula_is_found(conn):
    """Measured (decision 256): models told a draw without its roll, and left the formula out of a roll on Push. The code fills in
    both, and nothing is asked twice (decision 400)."""
    put(conn, "formulae_room")
    turn(conn, "l1", LearnFormula(formula_id=PUSH))
    transport = FakeTransport(
        story("The chair skids away before you even think."),  # told without its roll: that did not happen
        story("You raise your palm toward the chair.", roll={"skill": "Force", "formula": None, "difficulty": "average",
                                                              "reason": "First real Push at the chair", "against": None}),
    )
    result = teller(conn, transport).play("t1", "I use Push on the chair.")
    assert len(transport.requests) == 1 and "skids" not in result.narration
    roll = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll
    assert roll.dc == 12 and roll.stakes[-1] == "Draws 1 charge (Push)"
    conn.execute("DELETE FROM open_roll")
    result = teller(conn, transport).play("t2", "I use Push on the chair.")
    assert len(transport.requests) == 2 and result.narration.startswith("You raise your palm toward the chair.")
    roll = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll
    assert roll.dc == 12 and roll.stakes[-1] == "Draws 1 charge (Push)"


def test_plain_words_are_no_magic_but_names_and_magic_words_are():
    from valar.turn_pipeline import uses_magic

    assert not uses_magic("I push the door open and find a seat.")
    assert uses_magic("I use Push on the door.") and uses_magic("I cast something at him")
    assert uses_magic("I try featherlift on my inkpot") and uses_magic("I draw raw at the table")


def test_practising_what_the_lesson_teaches_learns_it_and_asking_to_learn_is_enough(conn):
    """Measured (decision 256): practising Featherlift in the lesson that teaches it was charged as a raw draw, and
    "I learn what Kaltenbach teaches" came without a learn change."""
    put(conn, "formulae_room")
    transport = FakeTransport(
        story("You fix your eyes on the inkpot and breathe the shape in.",
              roll={"skill": "Force", "formula": None, "difficulty": "easy", "reason": "Featherlift the inkpot",
                    "against": None}),
        story("Kaltenbach chalks both shapes on the slate and you copy them line by line."),
    )
    master = teller(conn, transport)
    master.play("t1", "I practise Featherlift on my inkpot.")
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.stakes[-1] == "Draws 1 charge (Featherlift)"
    conn.execute("DELETE FROM open_roll")
    master.play("t2", "I learn what Kaltenbach teaches.")
    assert {f.name for f in magic(conn).formulas} == {"Push", "Featherlift"}


# --- decision 277: one formula known from home ---

def new_student(conn, formula_id):
    import random

    from valar import apply, character
    from valar.content import CONTENT

    sheet = character.random_sheet(CONTENT, random.Random(7)).model_copy(update={"name": "Ada Fenn", "formula_id": formula_id})
    return apply.create_character(conn, CAMPAIGN, sheet, CONTENT)


def test_a_new_student_may_know_one_taught_formula_from_home(conn):
    from valar import character
    from valar.content import CONTENT

    taught = character.starting_formulas(CONTENT)
    assert PUSH in taught and "FORM-124" not in taught  # lessons yes; Flare from the sealed stacks no
    player_id = new_student(conn, PUSH)
    known = queries.status(conn, campaign_id=CAMPAIGN, player_id=player_id).magic.formulas
    assert [(f.name, f.mastery) for f in known] == [("Push", rules.MAGIC.learned_mastery)]


def test_a_formula_no_lesson_teaches_is_refused_and_nothing_is_made(conn):
    import pytest

    from valar.character import CharacterError

    with pytest.raises(CharacterError) as error:
        new_student(conn, "FORM-124")  # Flare: only the sealed stacks hold it
    assert error.value.code == "unknown_formula"
    assert conn.execute("SELECT COUNT(*) FROM player WHERE player_id = 'ada-fenn'").fetchone()[0] == 0


def test_the_form_reads_the_formula_or_none():
    from valar import web

    base = {"name": ["Ada Fenn"], "ausruestung": ["x"], "gegenstand": ["A button"]}
    assert web.sheet_from(web.Form(base | {"formel": [PUSH]})).formula_id == PUSH
    assert web.sheet_from(web.Form(base | {"formel": [""]})).formula_id is None
