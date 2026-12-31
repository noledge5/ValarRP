"""School life (decision 256): the Circle Cup, locked places, the curfew patrol.

Runs with VALAR_SETTING=academy. Content here is the academy's own data."""

import json

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, clock, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import queries
from valar.content import CONTENT
from valar.models import GivePoints, Move, Sleep, SubmitRoll

NIGHT = 5 * 60  # day 1, 23:00


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def setup(conn, location_id, minutes, circle="farsight"):
    conn.execute("UPDATE campaign SET game_minutes = ?", (minutes,))
    conn.execute("UPDATE player SET location_id = ?, circle = ?", (location_id, circle))


def test_a_teacher_here_gives_and_takes_points_for_the_character_s_circle(conn):
    setup(conn, "formulae_room", 14 * 60 + 40)  # Monday 08:40: Kaltenbach teaches here
    conn.execute("UPDATE npc SET location_id = 'formulae_room' WHERE npc_id IN ('kaltenbach', 'kessler')")
    assert turn(conn, "p1", GivePoints(npc_id="kaltenbach", points=5, reason="a good answer")).status == "accepted"
    assert turn(conn, "p2", GivePoints(npc_id="kaltenbach", points=-50, reason="a raw draw in class")).status == "accepted"
    assert dict(status(conn).cup)["Farsight"] == 5 - 20  # at most 20 at once
    assert turn(conn, "p3", GivePoints(npc_id="kessler", points=10, reason="friendship")).reject_code == "no_teacher_here"
    assert turn(conn, "p4", GivePoints(npc_id="raabe", points=10, reason="far away")).reject_code == "no_teacher_here"


def test_the_other_students_win_points_every_night(conn):
    setup(conn, "farsight_room", 3 * 60 + 30)  # day 1, 21:30
    assert all(points == 0 for _, points in status(conn).cup)
    turn(conn, "s1", Sleep())
    assert any(points for _, points in status(conn).cup) and len(status(conn).cup) == 5


def test_a_locked_place_takes_a_roll_and_stays_open_after_a_success(conn):
    setup(conn, "library", 14 * 60 + 40)
    opened = turn(conn, "m1", Move(destination_id="sealed_stacks"))
    assert opened.status == "awaiting_roll"
    roll = status(conn).open_roll
    assert roll.skill_id in ("SKILL-406", "SKILL-405") and roll.reason == "Get past the brass padlock on the iron grille"
    turn(conn, "r1", SubmitRoll(value=2))
    assert status(conn).location_id == "library"
    turn(conn, "m2", Move(destination_id="sealed_stacks"))
    turn(conn, "r2", SubmitRoll(value=20))
    assert status(conn).location_id == "sealed_stacks"
    turn(conn, "m3", Move(destination_id="library"))
    assert turn(conn, "m4", Move(destination_id="sealed_stacks")).status == "accepted"  # open for good


@pytest.mark.usefixtures("binds")  # with the switch of decision 404 on
def test_the_curfew_patrol_catches_a_student_and_sends_them_to_bed(conn):
    setup(conn, "farsight_room", NIGHT)
    assert turn(conn, "m1", Move(destination_id="library")).status == "awaiting_roll"
    assert status(conn).open_roll.stakes[-1].startswith("On failure: Ottilie Grimm, the caretaker catches you")
    turn(conn, "r1", SubmitRoll(value=1))
    assert status(conn).location_id == "farsight_room" and dict(status(conn).cup)["Farsight"] == -10
    turn(conn, "m2", Move(destination_id="library"))
    turn(conn, "r2", SubmitRoll(value=19))
    assert status(conn).location_id == "library"
    assert turn(conn, "m3", Move(destination_id="farsight_room")).status == "accepted"  # back to bed needs no roll


def test_without_a_circle_or_by_day_there_is_no_patrol(conn):
    setup(conn, "storm_hall", NIGHT, circle=None)
    assert turn(conn, "m1", Move(destination_id="library")).status == "accepted"
    setup(conn, "storm_hall", 14 * 60 + 40)
    assert turn(conn, "m2", Move(destination_id="library")).status == "accepted"


def test_the_storyteller_announces_the_lock_and_drops_its_own_roll(conn):
    setup(conn, "library", 14 * 60 + 40)
    transport = FakeTransport(story(
        "You slip between the shelves toward the grille at the back of the library.",
        [{"type": "move", "to": "Sealed Stacks"}, {"type": "move", "to": "Old Wing"}],
        roll={"skill": "Stealth", "difficulty": "average", "reason": "Not be seen", "against": None},
    ))
    result = teller(conn, transport).play("t1", "I sneak into the sealed stacks.")
    assert result.narration.endswith("Get past the brass padlock on the iron grille. Now the die decides.")
    assert status(conn).open_roll.reason == "Get past the brass padlock on the iron grille"
    assert result.corrections == ()
    assert clock(conn).time == "08:40"


def test_named_meals_and_lessons_are_waited_for_and_arriving_is_not_sitting_through(conn):
    """Measured (decision 256): "At lunch I sit with Jorin" at 10:30 walked into an empty hall; "I go to supper"
    sat through supper to its end and the talk happened as everyone left."""
    setup(conn, "lecture_hall", 14 * 60 + 40 + 120)  # day 2, 10:40
    transport = FakeTransport(
        story("You make your way down to the Storm Hall and find the bench by the window.", [{"type": "move", "to": "Storm Hall"}]),
        story("You slide onto the bench beside Lene with your plate.", [{"type": "move", "to": "Lecture Hall"},
                                                                       {"type": "move", "to": "Storm Hall"},
                                                                       {"type": "time", "passes": "until_next"}]),
    )
    master = teller(conn, transport)
    master.play("t1", "At lunch I sit with Jorin.")
    assert clock(conn).time == "12:00"
    master.play("t2", "I go out and come back in.")
    assert clock(conn).time < "12:30"  # arrived: the meal is played, not sat through


def test_a_sneak_that_succeeded_is_not_rolled_again_by_the_patrol(conn):
    setup(conn, "farsight_room", NIGHT)
    transport = FakeTransport(
        story("You wait until the breathing around you is slow and even.",
              roll={"skill": "Stealth", "difficulty": "average", "reason": "Get out unheard", "against": None}),
        story("You slip down the stair and along the dark corridor to the library.", [{"type": "move", "to": "Library"}]),
    )
    master = teller(conn, transport)
    master.play("t1", "I sneak out to the library.")
    master.roll("t2", 18)
    assert status(conn).location_id == "library" and status(conn).open_roll is None


def test_a_roll_the_model_makes_up_for_a_lock_becomes_the_code_s_lock_roll(conn):
    """Measured (decision 256): "pick the padlock on the grille of the sealed stacks" came as the model's own roll."""
    setup(conn, "library", 14 * 60 + 40)
    transport = FakeTransport(story("You kneel at the grille and work a hairpin into the brass padlock.",
                                    roll={"skill": "Sleight of Hand", "difficulty": "hard",
                                          "reason": "Pick the padlock of the sealed stacks", "against": None}))
    master = teller(conn, transport)
    master.play("t1", "I try to get past the grille into the sealed stacks.")
    assert "Locked: Sealed Stacks (the brass padlock on the iron grille), Old Wing" in str(transport.requests[0])
    assert status(conn).open_roll.reason == "Get past the brass padlock on the iron grille"


def test_lunch_named_during_a_lesson_is_waited_for_in_the_hall(conn):
    """Measured (decision 256): "At lunch I sit with Jorin" at 08:45 told lunch in an empty hall at 10:30."""
    setup(conn, "formulae_room", 14 * 60 + 45)
    transport = FakeTransport(story("You slip out of Formulae and down to the Storm Hall.",
                                    [{"type": "move", "to": "Storm Hall"}]))
    teller(conn, transport).play("t1", "At lunch I sit with Jorin and ask about his family.")
    assert (status(conn).location_id, clock(conn).time) == ("storm_hall", "12:00")


def test_the_cup_shows_on_the_web_page(conn):
    from types import SimpleNamespace

    from valar import webview

    setup(conn, "farsight_room", 14 * 60 + 40)
    conn.execute("INSERT INTO circle_points (campaign_id, circle_id, points) VALUES (?, 'farsight', 15)", (CAMPAIGN,))
    s = status(conn)
    page = webview.render_status(SimpleNamespace(title=str, content=CONTENT, conn=conn, campaign_id=CAMPAIGN, player_id=s.player_id), s)
    assert "<h3>Circle Cup</h3>" in page
    # decision 261: the whole day, what is over pale, the lesson on now marked
    assert '<li data-k="plan-0" class="vorbei"><b class="zeit">07:00–08:00</b> <span>Breakfast <small>(Storm Hall)</small></span></li>' in page
    assert 'class="jetzt"><b class="zeit">08:30–10:00</b> <span>Formulae with Magister Ruprecht Kaltenbach' in page
    assert "Farsight" in page.split("<h3>Circle Cup</h3>")[1] and "15" in page.split("<h3>Circle Cup</h3>")[1]


def prompt(transport, number=0):
    import json
    return json.dumps(transport.requests[number], ensure_ascii=False)


WEDNESDAY_0700 = 2 * 24 * 60 + 13 * 60  # day 4, 07:00: Lifeflow 08:30, Crystal Lore 10:30 in the vault, lunch 12:00


def test_a_named_lesson_elsewhere_is_walked_to_and_waited_for(conn):
    """Measured (decision 258): "I go to Crystal Lore" at 07:18 put the character in the empty lecture hall."""
    setup(conn, "wellspring_room", WEDNESDAY_0700, circle="wellspring")
    transport = FakeTransport(story("You climb to the lecture hall.", [{"type": "move", "to": "Lecture Hall"}]))
    teller(conn, transport).play("t1", "I go to Crystal Lore and slip in at the back.")
    assert "Timetable: the player's words name Crystal Lore (Crystal Vault, 10:30–12:00)" in prompt(transport)
    assert (status(conn).location_id, clock(conn).time) == ("crystal_vault", "10:30")


def test_the_next_lesson_named_during_a_lesson_waits_for_the_bell(conn):
    """Measured (decision 261): "I go to Crystal Lore" at 08:35 in Lifeflow was told as leaving Mother Holm early."""
    setup(conn, "infirmary", WEDNESDAY_0700 + 95, circle="wardstone")
    transport = FakeTransport(story("You go down to the vault after the bell.", [{"type": "move", "to": "Crystal Vault"}]))
    teller(conn, transport).play("t1", "I go to Crystal Lore.")
    assert "Lifeflow and Healing goes on here until then: tell what is left of it in a sentence, then the walk" in prompt(transport)
    assert (status(conn).location_id, clock(conn).time) == ("crystal_vault", "10:30")


def test_lunch_named_at_breakfast_is_waited_for_and_speech_and_skipping_are_not(conn):
    """Measured (decision 258): "At lunch I ask Lene" at 07:35 was told as lunch at breakfast; "I skip Lifeflow" and
    a question in quotes must not wait."""
    setup(conn, "wellspring_room", WEDNESDAY_0700 + 35, circle="wellspring")
    transport = FakeTransport(story("You find Lene at the Wellspring table."),
                              story(), story())
    master = teller(conn, transport)
    master.play("t1", "At lunch I ask Lene Achterberg if Mother Holm noticed.")
    assert (status(conn).location_id, clock(conn).time) == ("storm_hall", "12:00")
    setup(conn, "wellspring_room", WEDNESDAY_0700, circle="wellspring")
    master.play("t2", "I skip Lifeflow and Healing and go down to the beast yard instead.")
    assert clock(conn).time < "07:30"
    master.play("t3", '"Did you have lunch yet?" I ask.')
    assert clock(conn).time < "07:30"


def test_back_before_supper_does_not_wait_for_supper(conn):
    setup(conn, "storm_hall", 14 * 60 + 40)  # Monday 08:40
    transport = FakeTransport(story())
    teller(conn, transport).play("t1", "I'll be back before supper, I look around the hall.")
    assert clock(conn).time < "09:30"


def test_a_lesson_named_in_the_curfew_morning_is_waited_for_before_the_walk(conn):
    """Measured (decision 258): "In the morning I go to Formulae" at 06:00 walked into the patrol."""
    setup(conn, "farsight_room", 3 * 24 * 60 + 12 * 60)  # day 5, Thursday 06:00, curfew until 06:30
    transport = FakeTransport(story("You wait for the light.", [{"type": "move", "to": "Formulae Room"}]))
    teller(conn, transport).play("t1", "In the morning I go to Formulae and learn what Kaltenbach teaches.")
    assert status(conn).open_roll is None
    assert (status(conn).location_id, clock(conn).time) == ("formulae_room", "08:30")
    assert status(conn).magic.formulas  # learned in the lesson


def test_the_dormitory_is_the_circle_s_common_room_and_the_pack_is_named(conn):
    """Measured (decision 258): "go to the dormitory" was no place; a honey drop was handed over from an empty pack."""
    setup(conn, "library", 14 * 60 + 40, circle="wellspring")
    transport = FakeTransport(story("You climb to the dormitory.", [{"type": "move", "to": "Dormitory"}]))
    result = teller(conn, transport).play("t1", "I go up to bed.")
    assert status(conn).location_id == "wellspring_room" and result.corrections == ()
    assert "The character's pack (nothing else can be handed over" in prompt(transport)


def test_going_to_bed_early_sleeps_in_the_circle_s_tower(conn):
    """Measured (decision 258): "I go to bed early" at 18:05 in the library was refused as day sleep and left the
    character among the shelves past curfew."""
    setup(conn, "library", WEDNESDAY_0700 + 11 * 60 + 5, circle="wellspring")  # 18:05
    transport = FakeTransport(story("You climb to the Wellspring tower and draw the curtain round your bed.",
                                    [{"type": "sleep"}]))
    result = teller(conn, transport).play("t1", "I go to bed early.")
    assert result.corrections == ()
    assert status(conn).location_id == "wellspring_room" and clock(conn).day == 5


def test_a_lesson_of_tomorrow_named_in_the_afternoon_sleeps_first(conn):
    """Measured (decision 258): "In the morning I go to Formulae" at 14:11 told a night that never came and put the
    character in the empty Formulae Room at 18:30."""
    setup(conn, "library", WEDNESDAY_0700 + 7 * 60 + 11, circle="wellspring")  # Wednesday 14:11; Formulae is Thursday
    transport = FakeTransport(story("The evening passes over your books; you sleep in the Wellspring tower.",
                                    [{"type": "sleep"}, {"type": "move", "to": "Formulae Room"}]))
    result = teller(conn, transport).play("t1", "In the morning I go to Formulae and learn what Kaltenbach teaches.")
    assert "Formulae tomorrow" in prompt(transport)
    assert result.corrections == () and status(conn).open_roll is None
    assert (status(conn).location_id, clock(conn).day, clock(conn).time) == ("formulae_room", 5, "08:30")


def test_after_the_lesson_waits_for_its_end_and_english_keeps_its_quotes(conn):
    """Measured (decision 258): "After the lesson I ask Magistra Funck" at 08:45 asked her in the middle of Ember Arts;
    an English story came with German low quotes."""
    setup(conn, "formulae_room", 14 * 60 + 45)  # Monday 08:45, Formulae until 10:00
    transport = FakeTransport(story("When the bell goes you stay behind. „Yes?“ he asks.", [{"type": "time", "passes": "hour"}]))
    result = teller(conn, transport).play("t1", "After the lesson I ask Kaltenbach about the homework.")
    assert "wait for the end of Formulae (10:00)" in prompt(transport)
    assert clock(conn).time == "09:55" and "“Yes?”" in result.narration


def test_a_made_up_formula_name_in_a_lesson_learns_what_is_taught(conn):
    """Measured (decision 258): Wardcraft "taught" a Ward of Still Air; nothing was learned."""
    setup(conn, "farsight_room", 24 * 60 + 12 * 60)  # Tuesday, day 3, 06:00
    transport = FakeTransport(story("Brother Hartig draws a chalk circle: the Ward of Still Air.",
                                    [{"type": "learn", "formula": "Ward of Still Air"}]))
    result = teller(conn, transport).play("t1", "In the morning I go to Wardcraft and learn what Brother Hartig teaches.")
    assert "It teaches Ward Palm (these names exactly)" in prompt(transport)
    assert status(conn).location_id == "practice_hall" and result.corrections == ()
    assert [f.name for f in status(conn).magic.formulas] == ["Ward Palm"]


def test_a_failed_lock_is_not_tried_again_by_the_outcome_and_a_found_thing_says_why(conn):
    """Measured (decision 258): the outcome of a failed lock roll walked through the grille anyway and opened the
    same roll again; a notebook "received" from the sealed stacks was "not here and gives nothing"."""
    setup(conn, "library", 14 * 60 + 40)
    transport = FakeTransport(
        story("You kneel at the grille.", [{"type": "move", "to": "Sealed Stacks"}]),
        story("The bolt gives after all and you slip through.", [{"type": "move", "to": "Sealed Stacks"}]),
        story("You pick up a notebook from the reading desk.",
              [{"type": "receive", "giver": "Library", "what": "item", "item": "notebook", "amount": 0,
                "reason": "found it"}]),
    )
    master = teller(conn, transport)
    master.play("t1", "I try to get through the grille into the sealed stacks.")
    master.roll("t2", 1)
    assert status(conn).open_roll is None and status(conn).location_id == "library"
    result = master.play("t3", "I look around the reading desk.")
    assert result.corrections == ("Did not happen: “notebook” into the pack (found things come into the pack only as"
                                  " the win of a roll)",)


def test_a_lesson_that_is_over_is_named_with_its_next_time_and_staff_eat_in_the_hall(conn):
    """Measured (decision 258): "I go to Storm Lore" at 12:20, after it ended, sent the character to Weil's table at
    lunch; the prefect who handed over a note at lunch was "not here"."""
    setup(conn, "storm_hall", 24 * 60 + 18 * 60 + 20)  # Tuesday, day 3, 12:20; Storm Lore ran 10:30-12:00
    transport = FakeTransport(story())
    teller(conn, transport).play("t1", "I go to Storm Lore and learn what Magister Weil teaches.")
    assert "Timetable: Storm Lore is not on now; next on Friday, 14:00–15:30 (Storm Tower)" in prompt(transport)
    assert "Henrike Vossberg" in [n.name for n in queries.look(conn, campaign_id=CAMPAIGN, player_id=PLAYER).npcs]


def test_waiting_with_a_roll_waits_for_the_roll(conn):
    """Measured (decision 258): at 22:41 in the library a reply waited "until next" (a night's sleep, there) and then
    rolled the lock in the morning."""
    setup(conn, "library", NIGHT - 19, circle="ironwind")  # day 1, 22:41
    transport = FakeTransport(story(
        "You kneel at the grille.",
        [{"type": "time", "passes": "until_next"}],
        roll={"skill": "Sleight of Hand", "difficulty": "average", "reason": "Pick the padlock of the sealed stacks",
              "against": None}))
    teller(conn, transport).play("t1", "I try to get through the grille into the sealed stacks.")
    assert clock(conn).day == 1 and status(conn).open_roll.reason == "Get past the brass padlock on the iron grille"


def test_after_the_feast_the_common_room_is_not_a_night_s_sleep_and_six_is_no_bedtime(conn):
    """Measured (decision 258): "After the feast I go to the Ironwind common room" at 20:10 waited "until next" and
    slept through the night; "then sleep" at 06:00 slept a whole day."""
    setup(conn, "storm_hall", 2 * 60 + 10, circle="ironwind")  # day 1, 20:10, the feast runs to 22:30
    transport = FakeTransport(
        story("The feast winds down and Konrad Asmus leads you up the south tower.",
              [{"type": "move", "to": "Ironwind Common Room"}, {"type": "time", "passes": "until_next"}]),
        story("You lie back and listen to the wind.", [{"type": "sleep"}]),
    )
    master = teller(conn, transport)
    master.play("t1", "After the feast I go to the Ironwind common room.")
    assert status(conn).location_id == "ironwind_room" and clock(conn).day == 1
    setup(conn, "ironwind_room", 12 * 60, circle="ironwind")  # day 2, 06:00
    result = master.play("t2", "I lie awake and listen to the storm, then sleep.")
    assert result.corrections == () and clock(conn).day == 2
    assert "06:00" < clock(conn).time <= "07:30"  # a nap, not a second night (decision 317)


def test_sleep_by_day_is_a_nap_and_the_story_is_told_so(conn):
    setup(conn, "wardstone_room", 20 * 60 + 60, circle="wardstone")  # day 2, 15:00
    before = clock(conn)
    transport = FakeTransport(story("You lie down on the bed and doze for a while.", [{"type": "sleep"}]),
                              story("You doze off and dream of the lake for a while.", [{"type": "sleep"}]))
    result = teller(conn, transport).play("t1", "I go to sleep.")
    task = transport.requests[0]["body"]["messages"][1]["content"]
    assert f"It is {before.time}, broad day" in task and f"wakes at {clock(conn).time}, the same day" in task
    assert result.corrections == () and clock(conn).day == before.day and clock(conn).time > before.time
    result = teller(conn, transport).play("t2", "I look out of the window.")  # the model's own sleep stays refused
    assert result.corrections == ("Did not happen: a night's sleep in the middle of the day",)
    assert "broad day" not in transport.requests[1]["body"]["messages"][1]["content"]


def test_an_idea_that_does_not_fit_costs_no_second_call(conn):
    reply = {"text": "The wind tears at the lanterns.", "changes": [], "roll": None,
             "ideas": [{"kind": "action", "text": "x" * 300}, "nonsense", {"kind": "speech", "text": "Hello."}]}
    transport = FakeTransport(chat(json.dumps(reply)))
    result = teller(conn, transport).play("t1", "I look around.")
    assert result.narration == "The wind tears at the lanterns." and [i.text for i in result.ideas] == ["Hello."]
    assert len(transport.requests) == 1
