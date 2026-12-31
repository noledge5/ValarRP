"""The end of school (decision 392): whoever feels ready asks for the final examination, and the powers write to whom they want."""

import io

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_hearing import bring, charged, expel
from tests.academy.test_night import night_reply
from tests.academy.test_places_said import status
from tests.academy.test_story_and_state import asked
from tests.academy.test_ways import NIGHT, at
from tests.helpers import FakeTransport, AS_BEFORE
from valar import apply, cli, db, graduation, hearing, schedule, sheet, webview
from valar.content import CONTENT
from valar.models import AnswerOffer, AskFinal, DeedNow, SitFinal, WorldDrift

DAY9 = 1440 * 8 - 8 * 60  # day 9, 10:00 (the game begins on day 1 at 18:00)
EXAM = 1440 * 14 + (16 - 18) * 60 + 10  # day 15, 16:10


def exams(conn):
    return [(row["day"], row["start"], row["status"]) for row in conn.execute(
        "SELECT day, start, status FROM appointment WHERE kind = 'final' ORDER BY appointment_id")]


def results(conn):
    return [tuple(row) for row in conn.execute("SELECT day, result, again_day FROM final_exam ORDER BY day")]


def offers(conn):
    return {row["power"]: row for row in conn.execute("SELECT * FROM offer ORDER BY day")}


def marks(conn, score, count=8, subject="Wardcraft", kind="class"):
    conn.executemany("INSERT INTO mark (campaign_id, player_id, subject, day, kind, score) VALUES (?, ?, ?, ?, ?, ?)",
                     [(CAMPAIGN, PLAYER, subject, day + 1, kind, score) for day in range(count)])


def summoned(conn, state="kept", day=15):
    conn.execute("INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind, status)"
                 " SELECT campaign_id, player_id, 'raabe', 'storm_hall', ?, 960, 'Final examination', 'final', ? FROM player", (day, state))


def examined(conn, state="kept"):
    """The character stands before the examiners."""
    at(conn, "storm_hall", EXAM)
    bring(conn, "storm_hall", "raabe", "hartig")
    summoned(conn, state)


def passes(conn, result="passed", day=1, bed=15):
    conn.execute("INSERT INTO final_exam (campaign_id, player_id, day, result) VALUES (?, ?, ?, ?)", (CAMPAIGN, PLAYER, day, result))
    conn.execute("INSERT INTO standing (campaign_id, player_id, standing, since_day, until_day) VALUES (?, ?, 'graduate', ?, ?)",
                 (CAMPAIGN, PLAYER, day, bed))


def letters(conn, fine=False, day=1):
    found = graduation.letters(conn, CAMPAIGN, PLAYER, CONTENT, day, fine)
    return {offer.power: offer for offer in found[0].offers} if found else {}


def write(conn, power="league", name="the League", claim=0, state="open", day=1, until=60):
    conn.execute("INSERT INTO offer (campaign_id, player_id, power, name, place, post, asks, why, claim, day, until_day, status)"
                 " VALUES (?, ?, ?, ?, 'Meerwacht', 'a place in the counting house', 'loyalty', 'good marks', ?, ?, ?, ?)",
                 (CAMPAIGN, PLAYER, power, name, claim, day, until, state))
    return conn.execute("SELECT MAX(offer_id) FROM offer").fetchone()[0]


# --- asking ---


@pytest.mark.parametrize("words, asks", [
    ("I ask the Rector to let me sit the final examination.", True),
    ("I go to Raabe and say: “I want to take the final exam.”", True),
    ("I ask the Rector if I may sit the final examination.", True),
    ("I ask the Rector for the final examination.", True),
    ("I tell her I am ready to graduate.", True),
    ("I ask Lene about the final examination.", False),
    ("I ask when I can sit the final examination.", True),
    ("How does one sit the final examination?", False),
    ("I tell Ida that I will take the final exam next year.", False),
    ("I do not want to sit the final examination.", False),
    ("I study for the exam in Crystal Lore.", False),
    ("After breakfast I ask the Rector to let me sit the final examination.", True),
    ("When the lesson is over, I go to Raabe and ask for my final exam.", True),
    ("Mara asks the Rector if she may take the final examination.", True),
    ("I ask Lene whether she wants to take the final exam.", False),
    ("I ask Ida: “Will you take the final exam this year?”", False),
    ("Casimir Dornhagen wants to take the final exam.", False),
    ("I don't dare to ask for the final examination.", False),
])
def test_it_is_asked_for_and_not_only_spoken_of(conn, words, asks):
    assert teller(conn, FakeTransport())._asks_final(words) is asks


def test_the_rector_sets_a_day_a_week_ahead(conn):
    at(conn, "storm_hall", DAY9)
    transport = FakeTransport(story("The Rector looks up. [[Rector Mechthild Raabe]]“Day sixteen, then.”"))
    result = teller(conn, transport).play("t1", "I ask the Rector to let me sit the final examination.")
    assert exams(conn) == [(16, 960, "open")] and "day 16 at 16:00" in asked(transport)
    assert any(step.effects and step.effects[0].type == "add_appointment" for step in result.more)


@pytest.mark.parametrize("prepare, code", [
    (lambda conn: charged(conn), "no_final"), (lambda conn: expel(conn), "not_a_student"), (lambda conn: passes(conn), "not_a_student"),
    (lambda conn: summoned(conn, "open"), "final_set"),
    (lambda conn: conn.execute("INSERT INTO final_exam (campaign_id, player_id, day, result, again_day) VALUES (?, ?, 3, 'failed', 31)",
                               (CAMPAIGN, PLAYER)), "too_soon")])
def test_when_it_is_not_granted(conn, prepare, code):
    at(conn, "storm_hall", DAY9)
    prepare(conn)
    assert turn(conn, "a", AskFinal()).reject_code == code


def test_nobody_examines_in_the_holidays(conn):
    at(conn, "storm_hall", 1440 * 81)  # day 82; the term ends on day 84
    day = next(e.day for e in turn(conn, "a", AskFinal()).effects if e.type == "add_appointment")
    assert day == 99 and schedule.term_of(CONTENT, day) is not None


# --- how hard it is ---


def test_a_newcomer_may_try_and_hardly_has_a_chance(conn):
    at(conn, "storm_hall", DAY9)
    assert graduation.level(conn, CAMPAIGN, PLAYER, CONTENT) == graduation.HARDEST
    assert graduation.outlook(conn, CAMPAIGN, PLAYER, CONTENT) in ("far too early", "a long shot")


@pytest.mark.parametrize("score, year, level", [(3, 1, 5), (4, 1, 4), (2, 1, 6), (4, 2, 3), (4, 9, graduation.EASIEST)])
def test_marks_and_years_make_it_easier(conn, score, year, level):
    at(conn, "storm_hall", DAY9 + (year - 1) * 336 * 1440)
    marks(conn, score)
    assert graduation.level(conn, CAMPAIGN, PLAYER, CONTENT) == level


def test_a_few_marks_say_nothing_and_absences_weigh(conn):
    at(conn, "storm_hall", DAY9)
    marks(conn, 4, count=3)
    assert graduation.level(conn, CAMPAIGN, PLAYER, CONTENT) == graduation.HARDEST
    marks(conn, 0, count=8, subject="Brewing", kind="absent")
    assert graduation.level(conn, CAMPAIGN, PLAYER, CONTENT) == graduation.HARDEST


# --- the examination ---


def test_the_examiners_ask_first_and_the_words_decide_what_is_shown(conn):
    examined(conn)
    transport = FakeTransport(story("Your name is called. [[Rector Mechthild Raabe]]“What will you show us?”"),
                              story("You set the cauldron down before them.", [{"type": "move", "to": "Kesselhaven"}]))
    game = teller(conn, transport)
    game.play("t1", "I bow to the high table.")
    assert "The final examination is on" in asked(transport) and status(conn).open_roll is None
    result = game.play("t2", "I brew a draught against the river fever, from memory.")
    said = transport.requests[-1]["body"]["messages"][-1]["content"]
    assert "shows at the final examination" in said and "on Brewing" in said
    assert "Show the examiners" in result.narration and status(conn).location_id == "storm_hall"
    roll = status(conn).open_roll
    assert roll.skill_id == "SKILL-204" and roll.ways == ("plain", "all_in")


@pytest.mark.parametrize("words", ["“Good morning, Rector.”", "I sit down and wait.", "“I am nervous,” I say.", "I look at Brother Hartig."])
def test_nothing_is_rolled_before_something_is_shown(conn, words):
    examined(conn)
    assert teller(conn, FakeTransport())._session("t1", words).kind == "opens"


@pytest.mark.parametrize("words, skill", [
    ("I raise a shield over the whole table.", "SKILL-103"), ("I light every candle in the hall with one flame.", "SKILL-102"),
    ("“Let me speak of the treaties after the last High Prince.”", "SKILL-207"), ("I begin.", None)])
def test_what_the_words_mean(conn, words, skill):
    examined(conn)
    session = teller(conn, FakeTransport())._session("t1", words)
    assert session.kind == "rolls" and session.action.skill_id == (skill or graduation.best(conn, CAMPAIGN, PLAYER, CONTENT)[0])


def test_magic_shown_there_draws_charge_like_anywhere(conn):
    examined(conn)
    conn.execute("INSERT OR REPLACE INTO player_formula (campaign_id, player_id, formula_id, mastery) VALUES (?, ?, 'FORM-131', 40)", (CAMPAIGN, PLAYER))
    turn(conn, "a", SitFinal(skill_id="SKILL-103", formula_id="FORM-131"))
    assert status(conn).open_roll.cost


@pytest.mark.parametrize("value, result, standing", [(20, "distinction", "graduate"), (1, "failed", "student")])
def test_what_the_examiners_say_is_carried_out(conn, value, result, standing):
    examined(conn)
    marks(conn, 3)
    transport = FakeTransport(story("You raise the shield."), story("The Rector puts down her pen."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "I raise a shield over the whole table.")
    game.roll("t2", value)
    assert "THE EXAMINERS" in transport.requests[1]["body"]["messages"][-1]["content"]
    assert status(conn).standing == standing and [row[1] for row in results(conn)] == [result]
    assert bool(offers(conn)) is (standing == "graduate")
    talk = conn.execute("SELECT text FROM talk").fetchall()
    assert any("final examination" in row[0] for row in talk)


def test_excellent_marks_make_a_pass_a_distinction(conn):
    examined(conn)
    marks(conn, 4)
    turn(conn, "a", SitFinal(skill_id="SKILL-103"))
    assert any("you pass with distinction" in line for line in status(conn).open_roll.stakes)


def test_nearly_passed_is_sooner_again_than_failed(conn):
    examined(conn)
    turn(conn, "a", SitFinal(skill_id="SKILL-103"))
    lines = status(conn).open_roll.stakes
    assert "On a near miss: not yet; you may come again from day 29" in lines and "On failure: you fail and may come again from day 43" in lines


def test_who_does_not_come_has_failed(conn):
    at(conn, "library", EXAM + 60)
    summoned(conn, "open")
    teller(conn, FakeTransport(story("You turn the page and do not hear the bell."))).play("t1", "I read on.")
    assert results(conn) == [(15, "failed", 43)] and exams(conn)[0][2] == "missed" and status(conn).standing == "student"


def test_who_walks_out_has_failed(conn):
    examined(conn)
    teller(conn, FakeTransport(story("You turn round and leave."))).play("t1", "I go to the library.")
    assert status(conn).location_id == "library" and [row[1] for row in results(conn)] == ["failed"]


def test_all_teachers_come_to_it(conn):
    at(conn, "library", 1440 * 14 + (15 - 18) * 60 + 30)
    summoned(conn, "open")
    teller(conn, FakeTransport(story("You go over your notes once more."))).play("t1", "I wait until 15:45.")
    here = {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE location_id = 'storm_hall'")}
    assert {m.npc_id for m in CONTENT.cast if m.role == "teacher"} <= here


# --- cheating ---


@pytest.mark.parametrize("value, standing, again", [(20, "graduate", None), (1, "probation", 71)])
def test_a_trick_is_as_hard_for_everybody_and_costs_more(conn, value, standing, again):
    examined(conn)
    transport = FakeTransport(story("You slide the paper out of your sleeve."), story("The hall is silent."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "I cheat: I read the answer off the notes in my sleeve.")
    assert "with a trick" in transport.requests[0]["body"]["messages"][-1]["content"]
    assert status(conn).open_roll.skill_id in CONTENT.final.cheats
    game.roll("t2", value)
    assert status(conn).standing == standing and results(conn)[-1][2] == again
    if standing == "graduate":
        assert results(conn)[-1][1] == "passed"  # no distinction for a trick


# --- who writes ---


def test_a_circle_is_looked_at_by_its_power(conn):
    at(conn, "storm_hall", DAY9, circle="wellspring")
    assert "open-hand" in letters(conn) and letters(conn)["open-hand"].why.startswith("the Wellspring Circle")


def test_marks_and_a_good_word_open_other_doors(conn):
    at(conn, "storm_hall", DAY9, circle="wellspring")
    assert "league" not in letters(conn)
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'funck', ?, 2)", (CAMPAIGN, PLAYER))
    assert "a word from Magistra Leonore Funck" in letters(conn)["league"].why
    marks(conn, 4, subject="Wardcraft")
    assert "the marks in Wardcraft" in letters(conn)["church-of-the-first-storm"].why


def test_a_bad_name_closes_doors(conn):
    at(conn, "storm_hall", DAY9, circle="wardstone")
    assert "church-of-the-first-storm" in letters(conn)
    charged(conn, state="probation")
    assert "church-of-the-first-storm" not in letters(conn)


@pytest.mark.parametrize("shift, writes", [(8, True), (-8, False)])
def test_deeds_in_a_realm_are_remembered_there(conn, shift, writes):
    at(conn, "storm_hall", DAY9)
    apply.set_world(conn, CAMPAIGN, WorldDrift(values={"dornhagen.harvest": 60}, deeds=[DeedNow(day=3, realm="dornhagen", what="harvest", shift=shift, reach="realm", text="The granaries")]))
    conn.execute("UPDATE player SET circle = ?", ("wellspring" if writes else "ironwind",))
    assert ("dornhagen" in letters(conn)) is writes
    assert not writes or "what was done for" in letters(conn)["dornhagen"].why


def test_who_was_paid_for_is_claimed(conn):
    at(conn, "storm_hall", DAY9, circle="wellspring")
    conn.execute("UPDATE player SET family = 'guild'")
    letter = letters(conn)["crystal-guild"]
    assert letter.claim == 6000 and letter.until_day is None and "the money it paid" in letter.why


def test_a_distinction_brings_more_and_better_letters(conn):
    at(conn, "storm_hall", DAY9)
    plain, fine = letters(conn), letters(conn, fine=True)
    assert len(fine) == graduation.MOST > len(plain)
    assert all(offer.post == CONTENT.offers[power].fine for power, offer in fine.items())
    assert sorted(offer.day for offer in fine.values()) == [2, 4, 6, 8]  # one after the other


def test_nobody_writes_to_themselves(conn):
    from tests.academy.test_rule import crowned
    crowned(conn)
    conn.execute("UPDATE player SET circle = 'ironwind'")
    assert "dornhagen" not in letters(conn, fine=True) and "hohenbrueck-margraviate" in letters(conn, fine=True)


def test_a_letter_is_announced_when_it_comes(conn):
    passes(conn)
    write(conn, day=3)
    at(conn, "wardstone_room", NIGHT)  # day 2
    assert not status(conn).schooling.offers
    transport = FakeTransport(story("You go to bed in the tower.", [{"type": "sleep"}]), night_reply())
    result = teller(conn, transport).play("t1", "I go to bed.")
    assert status(conn).clock.day == 3 and [o.name for o in status(conn).schooling.offers] == ["the League"]
    out = io.StringIO()
    session = cli.Session(conn, out, player_id=PLAYER, campaign_id=CAMPAIGN)
    for step in result.more:
        session.show_result(step)
    assert "A letter from the League has come for you." in out.getvalue()


# --- afterwards ---


def test_whoever_is_done_with_school_is_no_student(conn):
    passes(conn, "distinction")
    at(conn, "library", NIGHT)
    now = status(conn)
    assert not any(line.startswith("Curfew") for line in now.agenda) and not now.grades
    assert not any("first-year" in line for line in now.calendar) and any("with distinction on day 1" in line for line in now.school)
    assert hearing.enrolled(conn, CAMPAIGN, PLAYER) is False
    transport = FakeTransport(story("You walk down the dark stairs."))
    teller(conn, transport).play("t1", "I go to the storm hall.")
    assert status(conn).location_id == "storm_hall" and status(conn).open_roll is None  # no patrol


def test_bed_and_board_last_two_weeks(conn):
    passes(conn, bed=15)
    at(conn, "library", NIGHT)
    assert status(conn).schooling.bed_until == 15 and any("Breakfast" in line for line in status(conn).agenda)
    at(conn, "library", NIGHT + 1440 * 14)
    assert status(conn).schooling.bed_until is None and not any("Breakfast" in line for line in status(conn).agenda)
    assert any("no bed and no place at table" in line for line in status(conn).school)


def test_classes_bring_no_marks_any_more(conn):
    passes(conn)
    at(conn, "practice_hall", 1440 * 7 + (9 - 18) * 60)  # a Tuesday, Wardcraft
    teller(conn, FakeTransport(story("You watch from the door."))).play("t1", "I watch the lesson.")
    assert not conn.execute("SELECT 1 FROM mark").fetchall()


def test_an_offer_is_taken_in_the_players_own_words(conn):
    passes(conn)
    at(conn, "library", DAY9)
    write(conn), write(conn, "open-hand", "the Healers of the Open Hand")
    transport = FakeTransport(story("You write your yes on the back of the letter.", [{"type": "offer", "of": "the League", "answer": "take"}]))
    result = teller(conn, transport).play("t1", "I accept the League's offer.")
    said = asked(transport)
    assert "Letter from the League (Meerwacht)" in said and '"type": "offer"' in said
    now = status(conn).schooling
    assert now.service.name == "the League" and [o.name for o in now.offers] == ["the Healers of the Open Hand"]
    assert any(e.type == "set_offer" for step in result.more for e in step.effects)
    assert any("In the service of the League" in line for line in status(conn).school)


def test_whoever_has_no_letter_reads_nothing_of_it(conn):
    transport = FakeTransport(story("The wind tears at the lanterns, and nobody is about."))
    teller(conn, transport).play("t1", "I look around.")
    assert '"type": "offer"' not in asked(transport)
    assert not status(conn).schooling.result and not status(conn).school


def test_nobody_serves_two_masters(conn):
    passes(conn)
    at(conn, "library", DAY9)
    write(conn, state="taken")
    other = write(conn, "open-hand", "the Healers of the Open Hand")
    turn(conn, "a", AnswerOffer(offer_id=other, answer="take"))
    assert {power: row["status"] for power, row in offers(conn).items()} == {"league": "left", "open-hand": "taken"}
    turn(conn, "b", AnswerOffer(offer_id=other, answer="leave"))
    assert status(conn).schooling.service is None


def test_what_a_power_paid_for_it_wants_back(conn):
    passes(conn)
    at(conn, "library", DAY9)
    guild = write(conn, "crystal-guild", "the crystal guild", claim=6000, until=None)
    turn(conn, "a", AnswerOffer(offer_id=guild, answer="decline"))
    assert any("sends people for it" in line for line in status(conn).school)
    conn.execute("UPDATE player SET money_pennies = 100")
    assert turn(conn, "b", AnswerOffer(offer_id=guild, answer="pay")).reject_code == "not_enough_money"
    conn.execute("UPDATE player SET money_pennies = 6100")
    assert turn(conn, "c", AnswerOffer(offer_id=guild, answer="pay")).status == "accepted"
    assert status(conn).money_pennies == 100 and not status(conn).schooling.owed


PAID = {"type": "pay", "amount": "60 Gulden", "to": "the crystal guild", "reason": "settling the debt"}


@pytest.mark.parametrize("changes", [
    [PAID, {"type": "offer", "of": "assessor's clerk", "answer": "pay"}],  # as a model wrote it: paid, and the claim stood on
    [{"type": "offer", "of": "assessor's clerk", "answer": "pay"}, PAID], [PAID], [PAID | {"to": None, "reason": "what the crystal guild paid for the place"}],
    [{"type": "offer", "of": None, "answer": "pay"}]])
def test_money_sent_back_settles_the_claim_once(conn, changes):
    passes(conn)
    at(conn, "library", DAY9)
    write(conn), write(conn, "crystal-guild", "the crystal guild", claim=6000, until=None)
    conn.execute("UPDATE offer SET post = ? WHERE power = 'crystal-guild'", (CONTENT.offers["crystal-guild"].post,))
    conn.execute("UPDATE player SET money_pennies = 13000 WHERE campaign_id = ?", (CAMPAIGN,))
    result = teller(conn, FakeTransport(story("You count out the coins and send them.", changes))).play("t1", "I send sixty Gulden to the crystal guild. Now we are even.")
    assert offers(conn)["crystal-guild"]["status"] == "settled" and status(conn).money_pennies == 7000 and result.corrections == ()


def test_a_part_of_it_settles_nothing_and_a_purchase_is_a_purchase(conn):
    passes(conn)
    at(conn, "library", DAY9)
    write(conn, "crystal-guild", "the crystal guild", claim=6000, until=None)
    conn.execute("UPDATE player SET money_pennies = 13000 WHERE campaign_id = ?", (CAMPAIGN,))
    result = teller(conn, FakeTransport(story("You count out the coins and send them.", [PAID | {"amount": "20 Gulden"}, {"type": "offer", "of": "the crystal guild", "answer": "pay"}]))).play(
        "t1", "I pay the crystal guild twenty Gulden back.")
    assert any("wants all of it at once, 60 Gulden" in line for line in result.corrections) and status(conn).money_pennies == 13000
    teller(conn, FakeTransport(story("The clerk wraps up the shard for you.", [PAID | {"amount": "2 Groschen", "reason": "a shard"}]))).play(
        "t2", "I buy a shard from the crystal guild and pay two Groschen.")
    assert status(conn).money_pennies < 13000 and offers(conn)["crystal-guild"]["status"] == "open"


@pytest.mark.parametrize("answer, state, day", [("leave", "open", 1), ("decline", "taken", 1), ("pay", "open", 1), ("take", "declined", 1), ("take", "open", 30)])
def test_what_cannot_be_answered(conn, answer, state, day):
    passes(conn)
    at(conn, "library", DAY9)
    assert turn(conn, "a", AnswerOffer(offer_id=write(conn, state=state, day=day), answer=answer)).reject_code == "no_such_offer"


# --- the page and the store ---


def test_the_page_shows_the_outlook_without_a_number(conn):
    at(conn, "library", DAY9)
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    page = webview.render_final(session, status(conn))
    assert "Final examination" in page and "Ask for it" in page and "%" not in page
    passes(conn)
    assert webview.render_final(session, status(conn)) == ""


def test_the_sheet_shows_letters_and_service(conn):
    passes(conn)
    at(conn, "library", DAY9)
    write(conn), write(conn, "open-hand", "the Healers of the Open Hand", state="taken")
    page = sheet._after_school(status(conn))
    assert "After school" in page and 'data-eingabe="I accept the offer of the League."' in page
    assert "Your service" in page and "I leave the service of the Healers of the Open Hand." in page


def test_a_game_of_schema_45_goes_on(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    for table in ("standing", "appointment"):
        made = old.execute("SELECT sql FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
        old.executescript(f"DROP TABLE {table}; " + made.replace(", 'graduate'", "").replace(", 'final'", ""))
    old.executescript(AS_BEFORE + "DROP TABLE final_exam; DROP TABLE offer; PRAGMA foreign_keys = OFF;"
                      " INSERT INTO appointment (campaign_id, player_id, location_id, day, start, what, kind) VALUES ('c', 'p', 'library', 3, 600, 'read', 'hearing');"
                      " INSERT INTO standing (campaign_id, player_id, standing, since_day, until_day) VALUES ('c', 'p', 'probation', 4, 60); PRAGMA user_version = 45;")
    db.init_schema(old)
    assert old.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert [tuple(row) for row in old.execute("SELECT day, what, kind, status FROM appointment")] == [(3, "read", "hearing", "open")]
    assert [tuple(row) for row in old.execute("SELECT standing, since_day, until_day FROM standing")] == [("probation", 4, 60)]
    old.execute("UPDATE appointment SET kind = 'final'")
    old.execute("UPDATE standing SET standing = 'graduate'")
    old.close()
