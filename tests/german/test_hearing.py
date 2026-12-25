"""Hearings before the Rector, expulsion and the way back (decision 343)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.german.test_german_facts import ROLL, asked
from tests.german.test_german_places import status
from tests.german.test_german_ways import DAY, at
from tests.helpers import FakeTransport
from valar import db, hearing, turn_pipeline
from valar.content import CONTENT

STAB = "Ich steche Casimir mit dem Messer in den Arm."
HEARING = (24 + 13 - 18) * 60 + 20  # day 2, 13:20
RUN_UP = story("Du ziehst das Messer, er weicht zurück, die Klinge blitzt.", roll=ROLL)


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
                 " SELECT campaign_id, player_id, ?, ?, 'hat Casimir mit einer Waffe angegriffen', ?, 1, ? FROM player",
                 (kind, npc, witnesses, state))


def summoned(conn, state="kept", day=2):
    conn.execute("INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind, status)"
                 " SELECT campaign_id, player_id, 'raabe', 'storm_hall', ?, 795, 'Anhörung', 'hearing', ? FROM player",
                 (day, state))


def expel(conn, day=1):
    conn.execute("INSERT INTO standing (campaign_id, player_id, standing, since_day)"
                 " SELECT campaign_id, player_id, 'expelled', ? FROM player", (day,))


@pytest.mark.parametrize("value", [2, 20])
def test_a_blade_drawn_before_witnesses_brings_a_hearing(conn, value):
    at(conn, "library", DAY)
    alone_with(conn, "dornhagen", "brandt")
    game = teller(conn, FakeTransport(RUN_UP, story("Er schreit auf, und alle sehen zu dir herüber.")))
    game.play("t1", STAB)
    assert not charges(conn)  # nothing has happened yet
    game.roll("t2", value)
    assert charges(conn) == [("weapon", "dornhagen", "called")] and hearings(conn) == [(3, 13 * 60 + 15, "open")]
    transport = FakeTransport(story("Die Gänge sind still, als du gehst."))
    teller(conn, transport).play("t3", "Ich gehe in den Hof.")
    assert "Charge against the character" in asked(transport)


def test_a_brawl_is_heard_only_the_second_time(conn):
    at(conn, "library", DAY)
    alone_with(conn, "dornhagen", "brandt")
    told = lambda: FakeTransport(story("Du holst aus, er sieht es kommen.", roll=ROLL), story("Deine Faust trifft ihn, er taumelt zurück."))  # noqa: E731
    game = teller(conn, told())
    game.play("t1", "Ich schlage Casimir mit der Faust ins Gesicht.")
    game.roll("t2", 15)
    assert charges(conn) == [("brawl", "dornhagen", "known")] and not hearings(conn)
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 1440 * 2")
    alone_with(conn, "dornhagen", "brandt")
    game = teller(conn, told())
    game.play("t3", "Ich schlage Casimir mit der Faust ins Gesicht.")
    game.roll("t4", 15)
    assert [c[2] for c in charges(conn)] == ["known", "called"] and len(hearings(conn)) == 1


def test_what_nobody_can_tell_is_no_charge(conn):
    from valar import resolve
    from valar.models import NoteOffence
    at(conn, "library", DAY)
    alone_with(conn)
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    said = lambda npc: resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=player, content=CONTENT,  # noqa: E731
                                       action=NoteOffence(kind="death", npc_id=npc, text="hat den Tod verschuldet"))
    assert said("brandt").code == "no_charge"
    at(conn, "kesselhaven", DAY)  # in the town, to someone who is not of the school: the watch's matter
    bring(conn, "kesselhaven", "harms")
    assert said("harms").code == "no_charge"


def test_the_rector_asks_first_and_the_words_are_the_defence(conn):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    transport = FakeTransport(story("Die Halle ist leer bis auf den Lehrertisch. [[Rektorin Mechthild Raabe]]„Was hast du zu sagen?“"),
                              story("Du sprichst, und keiner unterbricht dich.", [{"type": "move", "to": "Kesselhaven"}]))
    game = teller(conn, transport)
    game.play("t1", "Ich setze mich auf die Bank.")
    assert "The hearing is on" in asked(transport) and status(conn).open_roll is None
    result = game.play("t2", "„Er hat mich seit Wochen bedroht. Ich hatte Angst.“")
    assert "defence before" in transport.requests[-1]["body"]["messages"][-1]["content"]
    assert "Verteidige dich vor der Rektorin" in result.narration
    assert status(conn).open_roll is not None and status(conn).location_id == "storm_hall"


@pytest.mark.parametrize("value, standing, place", [
    (20, "student", "storm_hall"), (1, "expelled", "kesselhaven")])
def test_the_verdict_is_carried_out(conn, value, standing, place):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    transport = FakeTransport(story("Du sprichst, und keiner unterbricht dich."),
                              story("Die Rektorin legt die Feder hin und spricht ihr Urteil."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "„Er hat mich seit Wochen bedroht.“")
    game.roll("t2", value)
    assert "THE VERDICT" in transport.requests[1]["body"]["messages"][-1]["content"]
    assert status(conn).standing == standing and status(conn).location_id == place
    assert charges(conn)[0][2] == ("acquitted" if standing == "student" else "expelled")


@pytest.mark.parametrize("kind, standing", [("weapon", "expelled"), ("brawl", "probation")])
def test_who_stays_away_is_judged_all_the_same(conn, kind, standing):
    at(conn, "library", HEARING + 60)
    charged(conn, kind)
    summoned(conn, "open")
    teller(conn, FakeTransport(story("Du blätterst weiter und hörst die Glocke nicht."))).play("t1", "Ich lese weiter.")
    assert status(conn).standing == standing and hearings(conn)[0][2] == "missed"


def test_walking_out_of_the_hearing(conn):
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe")
    charged(conn)
    summoned(conn)
    teller(conn, FakeTransport(story("Du drehst dich um und gehst."))).play("t1", "Ich gehe in die Bibliothek.")
    assert status(conn).location_id == "library" and status(conn).standing == "expelled"


def test_life_outside(conn):
    at(conn, "kesselhaven", DAY)
    charged(conn, state="expelled")
    expel(conn)
    now = status(conn)
    assert not now.expected and any("EXPELLED" in line for line in now.school)
    transport = FakeTransport(story("Am Hafen flickt einer Netze und nickt dir zu."))
    teller(conn, transport).play("t1", "Ich sehe mich nach Arbeit um.")
    said = asked(transport)
    assert "EXPELLED" in said and "missed classes count" not in said


@pytest.mark.parametrize("value, place", [(20, "library"), (1, "kesselhaven")])
def test_someone_expelled_has_to_slip_in(conn, value, place):
    at(conn, "ferry_landing", DAY)
    charged(conn, state="expelled")
    expel(conn)
    game = teller(conn, FakeTransport(story("Du drückst dich an der Mauer entlang."), story("Schritte, dann Stille im Gang.")))
    game.play("t1", "Ich gehe in die Bibliothek.")
    assert status(conn).open_roll is not None and status(conn).location_id == "ferry_landing"
    game.roll("t2", value)
    assert status(conn).location_id == place


def test_the_way_back(conn):
    at(conn, "kesselhaven_inn", 1440 * 9 + DAY)
    charged(conn, state="expelled")
    expel(conn)
    ask = "Ich schreibe der Rektorin und bitte um eine neue Anhörung."
    transport = FakeTransport(story("Der Bote kommt mit leeren Händen zurück."))
    teller(conn, transport).play("t1", ask)
    assert "no for now" in asked(transport) and not hearings(conn)
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'hartig', ?, 2)", (CAMPAIGN, player))
    transport = FakeTransport(story("Drei Zeilen in enger Schrift, das Siegel der Akademie."))
    teller(conn, transport).play("t2", ask)
    assert "it is granted" in asked(transport) and charges(conn)[0][2] == "appeal"
    day, start, state = hearings(conn)[0]
    assert state == "open"
    at(conn, "ferry_landing", (day - 1) * 1440 + start - 18 * 60 - 5)  # the gate is open to them on that day
    bring(conn, "storm_hall", "raabe", "hartig")
    transport = FakeTransport(story("Die Halle ist leer bis auf den Lehrertisch, und Raabe hebt den Kopf."),
                              story("Du sprichst leise, aber du sprichst zu Ende."), story("Sie nickt langsam und klappt das Buch zu."))
    game = teller(conn, transport)
    game.play("t3", "Ich gehe in die Sturmhalle.")
    assert status(conn).location_id == "storm_hall" and hearings(conn)[0][2] == "kept"
    game.play("t4", "„Ich bereue, was ich getan habe.“")
    game.roll("t5", 20)
    assert status(conn).standing == "probation" and charges(conn)[0][2] == "probation"


def test_it_is_too_soon_in_the_first_week(conn):
    at(conn, "kesselhaven_inn", 1440 * 3)
    charged(conn, state="expelled")
    expel(conn, 3)
    transport = FakeTransport(story("Der Fährmann schüttelt den Kopf."))
    teller(conn, transport).play("t1", "Ich bitte um eine neue Anhörung.")
    assert "before day 10" in asked(transport)


def test_a_probation_ends_by_itself(conn):
    conn.execute("INSERT INTO standing SELECT campaign_id, player_id, 'probation', 1, 5 FROM player")
    player = conn.execute("SELECT player_id FROM player").fetchone()[0]
    assert hearing.standing(conn, CAMPAIGN, player, 5) == "probation"
    assert hearing.standing(conn, CAMPAIGN, player, 6) == "student"


def test_a_save_of_schema_37_keeps_its_appointments(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    old.executescript("DROP TABLE charge; DROP TABLE standing; DROP TABLE appointment;"
                      + db.MIGRATIONS[37].split("ALTER TABLE appointment RENAME")[1].split(";", 1)[1].split("INSERT INTO")[0]
                      .replace(", 'hearing'", "")
                      + "PRAGMA foreign_keys = OFF; INSERT INTO appointment (campaign_id, player_id, location_id, day, start, what)"
                        " VALUES ('c', 'p', 'library', 3, 600, 'lesen'); PRAGMA user_version = 37;")
    db.init_schema(old)
    assert old.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert [tuple(row) for row in old.execute("SELECT day, what, kind, status FROM appointment")] == [(3, "lesen", "meeting", "open")]
    old.execute("UPDATE appointment SET kind = 'hearing'")
    old.close()


@pytest.mark.parametrize("words", [
    "Ich steche auf Casimir ein.", "Ich greife Casimir mit dem Dolch an.", "Ich greife ihn an.", "Ich schieße auf Casimir.",
    "Ich töte Casimir.", "Ich bringe Casimir um.", "Ich schneide Casimir die Kehle durch.", "Ich werfe das Messer nach Casimir.",
    "Ich halte Casimir das Messer an die Kehle.", "Ich erschieße ihn mit der Armbrust.", "Ich steche ihn ab."])
def test_an_attack_is_an_attack_in_any_words(words):
    assert turn_pipeline.unwanted_act(words)


@pytest.mark.parametrize("words", [
    "Ich bringe Casimir das Buch.", "Ich schieße auf Ida zu.", "Ich töte die Zeit.", "Ich schneide das Brot.",
    "Ich greife Casimir mit Worten an.", "Ich greife nach dem Messer.", "Ich lege das Messer auf den Tisch.",
    "Ich bringe Ida um Mitternacht nach Hause.", "Ich greife ihn nicht an.", "Ich drehe mich um.", "Ich steche die Karte."])
def test_what_only_sounds_like_an_attack(words):
    assert not turn_pipeline.unwanted_act(words)


def test_an_attack_on_someone_elsewhere_goes_where_they_are(conn):  # measured: both models fetched him (343)
    at(conn, "library", DAY)
    alone_with(conn, "brandt")
    bring(conn, "storm_hall", "dornhagen")
    transport = FakeTransport(RUN_UP, story("Er schreit auf, und alle sehen zu dir herüber."))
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
    teller(conn, FakeTransport(story("Die Klinge trifft seinen Arm, und er schreit auf."))).play("t1", STAB)
    assert charges(conn) == [("weapon", "dornhagen", "called")]


def test_an_hour_that_is_past_does_not_come_again_today(conn):  # measured: 13:15 was told at half past five (343)
    at(conn, "library", DAY)
    transport = FakeTransport(story("Es ist drei Uhr am Nachmittag, und der Regen läuft die Scheiben hinab."))
    teller(conn, transport).play("t1", "Ich warte bis 13:15 Uhr und gehe dann in den Hof.")
    assert "that hour is over for today" in asked(transport) and status(conn).clock.time < "16:00"


def test_a_corner_of_the_hall_is_the_hall(conn):  # measured: "Lehrertisch in der Sturmhalle", and no hearing began (343)
    at(conn, "library", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen")
    charged(conn)
    summoned(conn, "open")
    table = {"type": "move", "to": "Lehrertisch", "near": "Sturmhalle", "new_place": "Der lange Tisch der Lehrer."}
    transport = FakeTransport(story("Du trittst an den Tisch, und sie legt die Feder hin.", [table]),
                              story("Du sprichst, und keiner unterbricht dich."))
    game = teller(conn, transport)
    game.play("t1", "Ich trete an den Lehrertisch.")
    assert hearings(conn)[0][2] == "kept" and status(conn).location_id.startswith("grown-")
    game.play("t2", "„Ich hatte Angst.“")
    assert status(conn).open_roll is not None and "Rektorin" in status(conn).open_roll.reason


def test_the_player_reads_that_there_is_no_new_hearing_yet(conn):  # measured: the story spoke of something else (343)
    at(conn, "kesselhaven_inn", 1440 * 3)
    charged(conn, state="expelled")
    expel(conn, 3)
    result = teller(conn, FakeTransport(story("Eine Frau sortiert Briefe und sieht nicht auf."))).play(
        "t1", "Ich schreibe der Rektorin und bitte um eine neue Anhörung.")
    assert any("neue Anhörung" in line and "noch nicht" in line for line in result.corrections)


def test_the_night_summons_nobody_twice(conn):  # measured: a summons at eight and the hearing at a quarter past one (343)
    at(conn, "wardstone_room", 28 * 60)
    charged(conn)
    summoned(conn, "open", day=3)
    conn.execute("INSERT INTO deed (campaign_id, player_id, text, location_id, witnesses, game_minutes)"
                 " SELECT campaign_id, player_id, 'Stach zu.', 'library', '[\"hartig\"]', 1 FROM player")
    reply = night_reply(summons=[{"who": "Bruder Anselm Hartig", "place": "Gemeinschaftsraum von Wardstone", "at": "08:00", "what": "Messer"}])
    teller(conn, FakeTransport(story("Du legst dich hin und schläfst ein.", [{"type": "sleep"}]), reply)).play("t1", "Ich gehe schlafen.")
    assert status(conn).clock.day == 3
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1


@pytest.mark.parametrize("words", [
    "Ich gehe dann in die Sturmhalle.", "Ich lese das Kapitel zu Ende und gehe dann in die Sturmhalle.",
    "Ich warte bis 16 Uhr und gehe dann in die Sturmhalle.", "Ich stehe auf dann gehe ich in die Sturmhalle."])
def test_then_they_go(conn, words):  # measured: they stood in the court and missed the hearing (343)
    at(conn, "library", DAY)
    teller(conn, FakeTransport(story("Du gehst hinüber, und die Tür fällt hinter dir zu."))).play("t1", words)
    assert status(conn).location_id == "storm_hall"


def test_the_way_out_is_told_once_and_takes_its_time(conn):  # measured: from Kesselhaven back to the ferry, the clock with them (343)
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    ferry = {"type": "move", "to": "Fähranleger"}
    transport = FakeTransport(story("Du sprichst, und keiner unterbricht dich."),
                              story("Man bringt dich zum Fähranleger, und der Ruderer hält die Hand auf.", [ferry]), night_reply())
    game = teller(conn, transport)
    game.play("t1", "„Er hat mich seit Wochen bedroht.“")
    before = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]
    game.roll("t2", 1)
    now, arrived = conn.execute("SELECT game_minutes, arrived_at FROM campaign JOIN player USING (campaign_id)").fetchone()
    assert status(conn).location_id == "kesselhaven" and now == arrived == before + 150


@pytest.mark.parametrize("words, kept", [
    ("Die Rektorin streckt die Hand aus. „Das Messer gibst du ab.“", 1), ("Du wirfst den Brief ins Feuer.", 0)])
def test_only_what_the_story_speaks_of_is_lost(conn, words, kept):  # measured: the letter went for the knife (343)
    at(conn, "library", DAY)
    lost = {"type": "hand_over", "item": "Brief von zu Hause", "quantity": 1, "to": None}
    teller(conn, FakeTransport(story(words, [lost]))).play("t1", "Ich nicke stumm.")
    assert status(conn).inventory.get("letter_from_home", 0) == kept


# --- a bed at the inn, and prices nobody agreed to (decision 344) ---

EVENING = 1440 * 3 + 4 * 60  # ten in the evening
BED = "Ich lege mich in der Versunkenen Glocke schlafen."


def money(conn):
    return conn.execute("SELECT money_pennies FROM player").fetchone()[0]


def test_a_bed_at_the_inn_is_asked_for_and_paid_once(conn):  # measured: slept there for nothing
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    transport = FakeTransport(
        story("[[Rieke Harms]]„Drei Groschen die Nacht, mit Frühstück.“", [{"type": "sleep"}, {"type": "pay", "amount": 30, "to": "Rieke Harms", "reason": "Zimmer"}]),
        story("Du legst dich hin, und das Haus wird still."), night_reply(), story("Du liegst wach und hörst den Regen."), night_reply())
    game = teller(conn, transport)
    game.play("t1", BED)
    assert "costs 3 Groschen" in asked(transport) and money(conn) == before and status(conn).clock.day == day
    game.play("t2", "Gut, ich lege mich schlafen.")
    assert money(conn) == before - 30 and status(conn).clock.day == day + 1


def test_a_room_already_paid_is_not_asked_for_again(conn):
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    transport = FakeTransport(story("[[Rieke Harms]]„Drei Groschen, mit Frühstück.“"), story("Sie steckt die Münzen ein."),
                              story("Du legst dich hin, und das Haus wird still."), night_reply())
    game = teller(conn, transport)
    game.play("t1", "Ich miete ein Zimmer.")
    game.play("t2", "Ja, das nehme ich.")
    assert money(conn) == before - 30
    game.play("t3", BED)
    assert money(conn) == before - 30 and status(conn).clock.day == day + 1


@pytest.mark.parametrize("words", ["Nein, zu teuer. Ich lege mich hier in die Ecke und gehe schlafen.", "Ich gehe draußen schlafen."])
def test_who_does_not_want_the_room_does_not_pay(conn, words):
    at(conn, "kesselhaven_inn", EVENING)
    before, day = money(conn), status(conn).clock.day
    game = teller(conn, FakeTransport(story("[[Rieke Harms]]„Drei Groschen, mit Frühstück.“"),
                                      story("Der Boden ist hart, und du schläfst doch ein."), night_reply()))
    game.play("t1", BED)
    game.play("t2", words)
    assert money(conn) == before and status(conn).clock.day == day + 1


@pytest.mark.parametrize("said, told, paid", [
    ("Ich frage Rieke, ob sie den Brief verschickt.", "[[Rieke Harms]]„Zwei Groschen, und er geht morgen früh.“", 0),
    ("Ich zahle Rieke die zwei Groschen für den Brief.", "[[Rieke Harms]]„Zwei Groschen, danke.“", 20),
    ("Ich gebe Rieke den Brief zum Verschicken.", "[[Rieke Harms]]„Zwei Groschen.“ Du legst die Münzen auf die Theke.", 20)])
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
    transport = FakeTransport(story("Sie wischt über die Theke und schweigt.", [
        {"type": "appointment", "who": "Rektorin Mechthild Raabe", "place": "Fähranleger", "day": "tomorrow", "at": "08:00", "what": "Rückkehr"}]))
    result = teller(conn, transport).play("t1", "Ich schreibe der Rektorin und bitte um eine neue Anhörung.")
    assert conn.execute("SELECT count(*) FROM appointment").fetchone()[0] == 1
    assert f"on day {hearings(conn)[0][0]} at 13:15" in asked(transport)
    assert any(e.type == "add_appointment" for step in result.more for e in step.effects)


RUN_LONG = ("Die Rektorin hebt eine Hand, und sofort wird es stiller im Raum, als hätte jemand den Atem angehalten. "
            "[[Rektorin Mechthild Raabe]]„Ich höre, was du zu sagen hast, aber bedenke, dass Worte nichts ungeschehen machen.“ "
            "Die Kristallleuchter über den Tischen flackern im Wind, der durch die offene Tür hereinweht.")


def test_an_outcome_that_only_copies_is_asked_for_again(conn):  # measured: the verdict was never told (344)
    at(conn, "storm_hall", HEARING)
    bring(conn, "storm_hall", "raabe", "dornhagen", "hartig")
    charged(conn)
    summoned(conn)
    verdict = "Sie klappt das Buch zu. [[Rektorin Mechthild Raabe]]„Du bleibst, und ich behalte dich im Auge. Geh jetzt in den Unterricht, bevor ich es mir überlege.“"
    transport = FakeTransport(story(RUN_LONG), story(RUN_LONG), story(verdict))
    game = teller(conn, transport)
    game.play("t1", "„Er hat mich seit Wochen bedroht.“")
    result = game.roll("t2", 20)
    assert "Du bleibst" in result.narration and len(transport.requests) == 3
