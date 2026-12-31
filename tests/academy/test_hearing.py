"""Hearings before the Rector, expulsion and the way back (decision 343)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.academy.test_story_and_state import ROLL, asked
from tests.academy.test_places_said import status
from tests.academy.test_ways import DAY, at
from tests.helpers import FakeTransport, AS_BEFORE
from valar import db, hearing, turn_pipeline
from valar.content import CONTENT

STAB = "I stab Casimir in the arm with the knife."
HEARING = (24 + 13 - 18) * 60 + 20  # day 2, 13:20
RUN_UP = story("You draw the knife, he backs away, the blade flashes.", roll=ROLL)


def bring(conn, place, *people):
    for npc_id in people:
        conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = ?", (place, npc_id))


def alone_with(conn, *people):
    here = status(conn).location_id
    conn.execute("UPDATE npc SET location_id = 'lindenheim' WHERE location_id = ?", (here,))
    bring(conn, here, *people)


def charges(conn):
    return [(row["kind"], row["npc_id"], row["status"]) for row in conn.execute("SELECT * FROM charge ORDER BY charge_id")]


def hearings(conn):
    return [(row["day"], row["start"], row["status"]) for row in conn.execute(
        "SELECT day, start, status FROM appointment WHERE kind = 'hearing' ORDER BY appointment_id")]


def charged(conn, kind="weapon", witnesses='["dornhagen", "hartig"]', npc="dornhagen", state="called"):
    conn.execute("INSERT INTO charge (campaign_id, player_id, kind, npc_id, text, witnesses, game_minutes, status)"
                 " SELECT campaign_id, player_id, ?, ?, 'attacked Casimir with a weapon', ?, 1, ? FROM player",
                 (kind, npc, witnesses, state))


def summoned(conn, state="kept", day=2):
    conn.execute("INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind, status)"
                 " SELECT campaign_id, player_id, 'raabe', 'storm_hall', ?, 795, 'Hearing', 'hearing', ? FROM player",
                 (day, state))


def expel(conn, day=1):
    conn.execute("INSERT INTO standing (campaign_id, player_id, standing, since_day)"
                 " SELECT campaign_id, player_id, 'expelled', ? FROM player", (day,))


@pytest.mark.parametrize("value", [2, 20])
def test_a_blade_drawn_before_witnesses_brings_a_hearing(conn, value):
    at(conn, "library", DAY)
    alone_with(conn, "dornhagen", "brandt")
    game = teller(conn, FakeTransport(RUN_UP, story("He cries out, and everyone looks over at you.")))
    game.play("t1", STAB)
    assert not charges(conn)  # nothing has happened yet
    game.roll("t2", value)
    assert charges(conn) == [("weapon", "dornhagen", "called")] and hearings(conn) == [(3, 13 * 60 + 15, "open")]
    transport = FakeTransport(story("The passages are quiet as you leave."))
    teller(conn, transport).play("t3", "I go to the courtyard.")
    assert "Charge against the character" in asked(transport)


def test_a_brawl_is_heard_only_the_second_time(conn):
    at(conn, "library", DAY)
    alone_with(conn, "dornhagen", "brandt")
    told = lambda: FakeTransport(story("You swing back, he sees it coming.", roll=ROLL), story("Your fist hits him, he staggers back."))  # noqa: E731
    game = teller(conn, told())
    game.play("t1", "I punch Casimir in the face with my fist.")
    game.roll("t2", 15)
    assert charges(conn) == [("brawl", "dornhagen", "known")] and not hearings(conn)
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 1440 * 2")
    alone_with(conn, "dornhagen", "brandt")
    game = teller(conn, told())
    game.play("t3", "I punch Casimir in the face with my fist.")
    game.roll("t4", 15)
    assert [c[2] for c in charges(conn)] == ["known", "called"] and len(hearings(conn)) == 1


def test_what_nobody_can_tell_is_no_charge(conn):
    from valar import resolve
    from valar.models import NoteOffence
    at(conn, "library", DAY)
    alone_with(conn)
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    said = lambda npc: resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=player, content=CONTENT,  # noqa: E731
                                       action=NoteOffence(kind="death", npc_id=npc, text="caused a death"))
    assert said("brandt").code == "no_charge"
    at(conn, "kesselhaven", DAY)  # in the town, to someone who is not of the school: the watch's matter
    bring(conn, "kesselhaven", "harms")
    assert said("harms").code == "no_charge"


def test_the_rector_asks_first_and_the_words_are_the_defence(conn):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    transport = FakeTransport(story("The hall is empty but for the high table. [[Rector Mechthild Raabe]]“What do you have to say?”"),
                              story("You speak, and nobody interrupts you.", [{"type": "move", "to": "Kesselhaven"}]))
    game = teller(conn, transport)
    game.play("t1", "I sit down on the bench.")
    assert "The hearing is on" in asked(transport) and status(conn).open_roll is None
    result = game.play("t2", "“They have threatened me for weeks. I was afraid.”")
    assert "defence before" in transport.requests[-1]["body"]["messages"][-1]["content"]
    assert "Defend yourself before the Rector" in result.narration
    assert status(conn).open_roll is not None and status(conn).location_id == "storm_hall"


@pytest.mark.parametrize("value, standing, place", [
    (20, "student", "storm_hall"), (1, "expelled", "kesselhaven")])
def test_the_verdict_is_carried_out(conn, value, standing, place):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    transport = FakeTransport(story("You speak, and nobody interrupts you."),
                              story("The Rector puts down the pen and speaks the verdict."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "“They have threatened me for weeks.”")
    game.roll("t2", value)
    assert "THE VERDICT" in transport.requests[1]["body"]["messages"][-1]["content"]
    assert status(conn).standing == standing and status(conn).location_id == place
    assert charges(conn)[0][2] == ("acquitted" if standing == "student" else "expelled")


@pytest.mark.parametrize("kind, standing", [("weapon", "expelled"), ("brawl", "probation")])
def test_who_stays_away_is_judged_all_the_same(conn, kind, standing):
    at(conn, "library", HEARING + 60)
    charged(conn, kind)
    summoned(conn, "open")
    teller(conn, FakeTransport(story("You turn the page and do not hear the bell."))).play("t1", "I read on.")
    assert status(conn).standing == standing and hearings(conn)[0][2] == "missed"


def test_walking_out_of_the_hearing(conn):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe")
    charged(conn)
    summoned(conn)
    teller(conn, FakeTransport(story("You turn round and leave."))).play("t1", "I go to the library.")
    assert status(conn).location_id == "library" and status(conn).standing == "expelled"


def test_life_outside(conn):
    at(conn, "kesselhaven", DAY)
    charged(conn, state="expelled")
    expel(conn)
    now = status(conn)
    assert not now.expected and any("EXPELLED" in line for line in now.school)
    transport = FakeTransport(story("At the harbour someone mends nets and nods at you."))
    teller(conn, transport).play("t1", "I look around for work.")
    said = asked(transport)
    assert "EXPELLED" in said and "missed classes count" not in said


@pytest.mark.parametrize("value, place", [(20, "library"), (1, "kesselhaven")])
def test_someone_expelled_has_to_slip_in(conn, value, place):
    at(conn, "ferry_landing", DAY)
    charged(conn, state="expelled")
    expel(conn)
    game = teller(conn, FakeTransport(story("You press yourself along the wall."), story("Footsteps, then silence in the passage.")))
    game.play("t1", "I go to the library.")
    assert status(conn).open_roll is not None and status(conn).location_id == "ferry_landing"
    game.roll("t2", value)
    assert status(conn).location_id == place


def test_the_way_back(conn):
    at(conn, "kesselhaven_inn", 1440 * 9 + DAY)
    charged(conn, state="expelled")
    expel(conn)
    ask = "I write to the Rector and ask for a new hearing."
    transport = FakeTransport(story("The messenger comes back with empty hands."))
    teller(conn, transport).play("t1", ask)
    assert "no for now" in asked(transport) and not hearings(conn)
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'hartig', ?, 2)", (CAMPAIGN, player))
    transport = FakeTransport(story("Three lines in a cramped hand, the seal of the academy."))
    teller(conn, transport).play("t2", ask)
    assert "it is granted" in asked(transport) and charges(conn)[0][2] == "appeal"
    day, start, state = hearings(conn)[0]
    assert state == "open"
    at(conn, "ferry_landing", (day - 1) * 1440 + start - 18 * 60 - 5)  # the gate is open to them on that day
    bring(conn, "storm_hall", "raabe", "hartig")
    transport = FakeTransport(story("The hall is empty but for the high table, and Raabe lifts her head."),
                              story("You speak quietly, but you speak to the end."), story("She nods slowly and closes the book."))
    game = teller(conn, transport)
    game.play("t3", "I go to the Storm Hall.")
    assert status(conn).location_id == "storm_hall" and hearings(conn)[0][2] == "kept"
    game.play("t4", "“I regret what I did.”")
    game.roll("t5", 20)
    assert status(conn).standing == "probation" and charges(conn)[0][2] == "probation"


def test_it_is_too_soon_in_the_first_week(conn):
    at(conn, "kesselhaven_inn", 1440 * 3)
    charged(conn, state="expelled")
    expel(conn, 3)
    transport = FakeTransport(story("The ferryman shakes his head."))
    teller(conn, transport).play("t1", "I ask for a new hearing.")
    assert "before day 10" in asked(transport)


def test_a_probation_ends_by_itself(conn):
    conn.execute("INSERT INTO standing SELECT campaign_id, player_id, 'probation', 1, 5 FROM player")
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    assert hearing.standing(conn, CAMPAIGN, player, 5) == "probation"
    assert hearing.standing(conn, CAMPAIGN, player, 6) == "student"


def test_a_save_of_schema_37_keeps_its_appointments(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    old.executescript(AS_BEFORE + "DROP TABLE charge; DROP TABLE standing; DROP TABLE appointment;"
                      + db.MIGRATIONS[37].split("ALTER TABLE appointment RENAME")[1].split(";", 1)[1].split("INSERT INTO")[0]
                      .replace(", 'hearing'", "")
                      + "ALTER TABLE npc DROP COLUMN origin; PRAGMA foreign_keys = OFF; INSERT INTO appointment (campaign_id, player_id, location_id, day, start, what)"
                        " VALUES ('c', 'p', 'library', 3, 600, 'lesen'); PRAGMA user_version = 37;")
    db.init_schema(old)
    assert old.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert [tuple(row) for row in old.execute("SELECT day, what, kind, status FROM appointment")] == [(3, "lesen", "meeting", "open")]
    old.execute("UPDATE appointment SET kind = 'hearing'")
    old.close()


@pytest.mark.parametrize("words", [
    "I stab at Casimir.", "I attack Casimir with the dagger.", "I attack him.", "I shoot at Casimir.",
    "I kill Casimir.", "I murder Casimir.", "I cut Casimir's throat.", "I throw the knife at Casimir.",
    "I hold the knife to Casimir's throat.", "I shoot him with the crossbow.", "I stab him."])
def test_an_attack_is_an_attack_in_any_words(words):
    assert turn_pipeline.unwanted_act(words)


@pytest.mark.parametrize("words", [
    "I bring Casimir the book.", "I shoot past Ida.", "I kill time.", "I cut the bread.",
    "I attack Casimir with words.", "I reach for the knife.", "I put the knife on the table.",
    "I take Ida home at midnight.", "I do not attack him.", "I turn round.", "I play the ace."])
def test_what_only_sounds_like_an_attack(words):
    assert not turn_pipeline.unwanted_act(words)


def test_an_attack_on_someone_elsewhere_goes_where_they_are(conn):  # measured: both models fetched him (343)
    at(conn, "library", DAY)
    alone_with(conn, "brandt")
    bring(conn, "storm_hall", "dornhagen")
    transport = FakeTransport(RUN_UP, story("He cries out, and everyone looks over at you."))
    game = teller(conn, transport)
    game.play("t1", STAB)
    assert "They go to Casimir von Dornhagen to lay hands on them" in asked(transport)
    where = conn.execute("SELECT location_id FROM npc WHERE npc_id = 'dornhagen'").fetchone()[0]  # by the timetable
    assert status(conn).location_id == where != "library" and status(conn).open_roll is not None
    game.roll("t2", 15)
    assert charges(conn) == [("weapon", "dornhagen", "called")]


def test_an_attack_told_without_a_roll_is_a_deed_all_the_same(conn):
    at(conn, "library", DAY)
    alone_with(conn, "brandt")
    bring(conn, "storm_hall", "dornhagen")
    teller(conn, FakeTransport(story("The blade hits his arm, and he cries out."))).play("t1", STAB)
    assert charges(conn) == [("weapon", "dornhagen", "called")]


def test_an_hour_that_is_past_does_not_come_again_today(conn):  # measured: 13:15 was told at half past five (343)
    at(conn, "library", DAY)
    transport = FakeTransport(story("It is three in the afternoon, and the rain runs down the panes."))
    teller(conn, transport).play("t1", "I wait until 13:15 and then go to the courtyard.")
    assert "that hour is over for today" in asked(transport) and status(conn).clock.time < "16:00"


def test_a_corner_of_the_hall_is_the_hall(conn):  # measured: "Lehrertisch in der Sturmhalle", and no hearing began (343)
    at(conn, "library", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen")
    charged(conn)
    summoned(conn, "open")
    table = {"type": "move", "to": "Lehrertisch", "near": "Sturmhalle", "new_place": "The long table of the teachers."}
    transport = FakeTransport(story("You step up to the table, and she puts down the pen.", [table]),
                              story("You speak, and nobody interrupts you."))
    game = teller(conn, transport)
    game.play("t1", "I step up to the high table.")
    assert hearings(conn)[0][2] == "kept" and status(conn).location_id.startswith("grown-")
    game.play("t2", "“I was afraid.”")
    assert status(conn).open_roll is not None and "Rector" in status(conn).open_roll.reason


def test_the_player_reads_that_there_is_no_new_hearing_yet(conn):  # measured: the story spoke of something else (343)
    at(conn, "kesselhaven_inn", 1440 * 3)
    charged(conn, state="expelled")
    expel(conn, 3)
    result = teller(conn, FakeTransport(story("A woman sorts letters and does not look up."))).play(
        "t1", "I write to the Rector and ask for a new hearing.")
    assert any("new hearing" in line and "nothing of it before day" in line for line in result.corrections)


def test_the_night_summons_nobody_twice(conn):  # measured: a summons at eight and the hearing at a quarter past one (343)
    at(conn, "wardstone_room", 28 * 60)
    charged(conn)
    summoned(conn, "open", day=3)
    conn.execute("INSERT INTO deed (campaign_id, player_id, text, location_id, witnesses, game_minutes)"
                 " SELECT campaign_id, player_id, 'Stabbed someone.', 'library', '[\"hartig\"]', 1 FROM player")
    reply = night_reply(summons=[{"who": "Bruder Anselm Hartig", "place": "Wardstone Common Room", "at": "08:00", "what": "knife"}])
    teller(conn, FakeTransport(story("You lie down and fall asleep.", [{"type": "sleep"}]), reply)).play("t1", "I go to sleep.")
    assert status(conn).clock.day == 3
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1


@pytest.mark.parametrize("words", [
    "Then I go to the Storm Hall.", "I finish the chapter and then go to the Storm Hall.",
    "I wait until 16:00 and then go to the Storm Hall.", "I get up then I go to the Storm Hall."])
def test_then_they_go(conn, words):  # measured: they stood in the court and missed the hearing (343)
    at(conn, "library", DAY)
    teller(conn, FakeTransport(story("You walk over, and the door falls shut behind you."))).play("t1", words)
    assert status(conn).location_id == "storm_hall"


def test_the_way_out_is_told_once_and_takes_its_time(conn):  # measured: from Kesselhaven back to the ferry, the clock with them (343)
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    ferry = {"type": "move", "to": "Ferry Landing"}
    transport = FakeTransport(story("You speak, and nobody interrupts you."),
                              story("You are taken to the Ferry Landing, and the rower holds out his hand.", [ferry]), night_reply())
    game = teller(conn, transport)
    game.play("t1", "“They have threatened me for weeks.”")
    before = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]
    game.roll("t2", 1)
    now, arrived = conn.execute("SELECT game_minutes, arrived_at FROM campaign JOIN player USING (campaign_id)").fetchone()
    assert status(conn).location_id == "kesselhaven" and now == arrived == before + 150


@pytest.mark.parametrize("words, kept", [
    ("The Rector holds out her hand. “You hand over the knife.”", 1), ("You throw the letter into the fire.", 0)])
def test_only_what_the_story_speaks_of_is_lost(conn, words, kept):  # measured: the letter went for the knife (343)
    at(conn, "library", DAY)
    lost = {"type": "hand_over", "item": "letter from home", "quantity": 1, "to": None}
    teller(conn, FakeTransport(story(words, [lost]))).play("t1", "I nod silently.")
    assert status(conn).inventory.get("letter_from_home", 0) == kept


# --- a bed at the inn, and prices nobody agreed to (decision 344) ---

EVENING = 1440 * 3 + 4 * 60  # ten in the evening
BED = "I lie down to sleep at the Drowned Bell."


def money(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def test_a_bed_at_the_inn_is_asked_for_and_paid_once(conn):  # measured: slept there for nothing
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    transport = FakeTransport(
        story("[[Rieke Harms]]“Three Groschen a night, with breakfast.”", [{"type": "sleep"}, {"type": "pay", "amount": 30, "to": "Rieke Harms", "reason": "room"}]),
        story("You lie down, and the house grows quiet."), night_reply(), story("You lie awake and hear the rain."), night_reply())
    game = teller(conn, transport)
    game.play("t1", BED)
    assert "costs 3 Groschen" in asked(transport) and money(conn) == before and status(conn).clock.day == day
    game.play("t2", "Good, I lie down to sleep.")
    assert money(conn) == before - 30 and status(conn).clock.day == day + 1


def test_a_room_already_paid_is_not_asked_for_again(conn):
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    transport = FakeTransport(story("[[Rieke Harms]]“Three Groschen, with breakfast.”"), story("She pockets the coins."),
                              story("You lie down, and the house grows quiet."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "I rent a room.")
    game.play("t2", "Yes, I'll take it.")
    assert money(conn) == before - 30
    game.play("t3", BED)
    assert money(conn) == before - 30 and status(conn).clock.day == day + 1


@pytest.mark.parametrize("words", ["No, too expensive. I lie down in the corner here and go to sleep.", "I go to sleep outside."])
def test_who_does_not_want_the_room_does_not_pay(conn, words):
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    game = teller(conn, FakeTransport(story("[[Rieke Harms]]“Three Groschen, with breakfast.”"),
                                      story("The ground is hard, and yet you fall asleep."), night_reply()))
    game.play("t1", BED)
    game.play("t2", words)
    assert money(conn) == before and status(conn).clock.day == day + 1


@pytest.mark.parametrize("said, told, paid", [
    ("I ask Rieke whether she sends the letter.", "[[Rieke Harms]]“Two Groschen, and it leaves early tomorrow.”", 0),
    ("I pay Rieke the two Groschen for the letter.", "[[Rieke Harms]]“Two Groschen, thank you.”", 20),
    ("I give Rieke the letter to send off.", "[[Rieke Harms]]“Two Groschen.” You put the coins on the counter.", 20)])
def test_a_price_just_named_waits_for_a_yes(conn, said, told, paid):  # measured: two Groschen gone for the post
    at(conn, "kesselhaven_inn", DAY)
    before = money(conn)
    teller(conn, FakeTransport(story(told, [{"type": "pay", "amount": 20, "to": "Rieke Harms", "reason": "Post"}]))).play("t1", said)
    assert money(conn) == before - paid


def test_the_day_of_the_new_hearing_is_told(conn):  # measured: granted, and the story never said so
    at(conn, "kesselhaven_inn", 1440 * 9 + DAY)
    charged(conn, state="expelled")
    expel(conn)
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) SELECT campaign_id, 'hartig', player_id, 2 FROM player")
    transport = FakeTransport(story("She wipes the counter and says nothing.", [
        {"type": "appointment", "who": "Rector Mechthild Raabe", "place": "Ferry Landing", "day": "tomorrow", "at": "08:00", "what": "return"}]))
    result = teller(conn, transport).play("t1", "I write to the Rector and ask for a new hearing.")
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1
    assert f"on day {hearings(conn)[0][0]} at 13:15" in asked(transport)
    assert any(e.type == "add_appointment" for step in result.more for e in step.effects)


RUN_LONG = ("The Rector raises a hand, and at once the room grows quieter, as if someone had held their breath. "
            "[[Rector Mechthild Raabe]]“I hear what you have to say, but consider that words undo nothing.” "
            "The crystal chandeliers above the tables flicker in the wind that blows in through the open door.")


def test_an_outcome_that_only_copies_is_asked_for_again(conn):  # measured: the verdict was never told (344)
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    verdict = "She closes the book. [[Rector Mechthild Raabe]]“You stay, and I keep an eye on you. Go to class now, before I think better of it.”"
    transport = FakeTransport(story(RUN_LONG), story(RUN_LONG), story(verdict))
    game = teller(conn, transport)
    game.play("t1", "“They have threatened me for weeks.”")
    result = game.roll("t2", 20)
    assert "You stay" in result.narration and len(transport.requests) == 3
