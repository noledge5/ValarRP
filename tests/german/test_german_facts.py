"""What the story tells and what the game keeps stay the same thing (decision 341)."""

import pytest

from tests.academy.test_academy import CAMPAIGN, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_night import night_reply
from tests.german.test_german_places import status
from tests.german.test_german_ways import DAY, at
from tests.helpers import FakeTransport
from valar import speech


def purse(conn):
    return conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()[0]


def asked(transport):
    return transport.requests[0]["body"]["messages"][-1]["content"]


ROLL = {"skill": "Athletik", "difficulty": "average", "against": "Casimir von Dornhagen", "duration": "moment",
        "reason": "Mit dem Messer auf Casimir einstechen", "win": "nothing", "item": None, "source": None, "worth": 0, "loss": True}


@pytest.mark.parametrize("words, reason, costs", [
    ("Ich ziehe mein Messer und steche auf Casimir ein.", "Mit dem Messer auf Casimir einstechen", False),
    ("Ich überhole Casimir auf der Treppe.", "schneller sein als er", False),
    ("Ich wette mit Casimir um drei Groschen, dass ich schneller bin.", "die Wette gewinnen", True)])
def test_a_failure_costs_coins_only_where_coins_are_in_play(conn, words, reason, costs):
    at(conn, "library", DAY)
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'dornhagen'")
    game = teller(conn, FakeTransport(story("Du setzt an, er sieht dich.", roll=ROLL | {"reason": reason}), story("Es misslingt dir, und er lacht leise.")))
    before = purse(conn)
    game.play("t1", words)
    game.roll("t2", 2)
    assert (purse(conn) < before) is costs


@pytest.mark.parametrize("words", ["Ich fahre mit der Fähre nach Kesselhaven.", "Ich reise nach Sturmhagen."])
def test_without_the_fare_the_story_knows_it(conn, words):
    at(conn, "library", DAY)
    conn.execute("UPDATE player SET money_pennies = 0 WHERE campaign_id = ?", (CAMPAIGN,))
    transport = FakeTransport(story("Der Fährmann hält die Hand auf, und du hast nichts."))
    result = teller(conn, transport).play("t1", words)
    assert "do not arrive" in asked(transport) and "set out for" not in asked(transport)
    assert not result.corrections and status(conn).location_id == "library"


def test_with_the_fare_nothing_changes(conn):
    at(conn, "library", DAY)
    transport = FakeTransport(story("Die Fähre legt an, und du steigst aus."))
    teller(conn, transport).play("t1", "Ich fahre mit der Fähre nach Kesselhaven.")
    assert "do not arrive" not in asked(transport) and status(conn).location_id == "kesselhaven"


@pytest.mark.parametrize("moves", [[], [{"type": "move", "to": "Wachhaus von Kesselhaven", "new_place": "ein Bett", "near": "Wachhaus"}]])
def test_away_from_the_college_they_sleep_where_they_are(conn, moves):
    at(conn, "kesselhaven", 28 * 60)
    before = purse(conn)
    transport = FakeTransport(story("Du legst dich hin und schläfst ein.", [*moves, {"type": "sleep"}]), night_reply())
    teller(conn, transport).play("t1", "Ich gehe schlafen.")
    assert status(conn).location_id.startswith("kesselhaven") and purse(conn) == before and status(conn).clock.day == 3
    assert "away from the college" in asked(transport)


def test_waiting_until_midnight(conn):
    at(conn, "library", 21 * 60)
    teller(conn, FakeTransport(story("Die Stunden vergehen."))).play("t1", "Ich warte bis Mitternacht.")
    assert status(conn).clock.time in ("23:59", "00:04")  # the turn itself takes minutes


def test_waiting_until_midnight_somewhere_else_goes_there_first(conn):
    at(conn, "blackpine_wood", 21 * 60)
    result = teller(conn, FakeTransport(story("Du wartest auf den Steinen am Wasser.", [
        {"type": "move", "to": "Kiesufer"}, {"type": "time", "passes": "until", "at": "00:00"}]))).play(
        "t1", "Ich warte bis Mitternacht am Kiesufer.")
    assert status(conn).location_id == "lake_shore" and status(conn).clock.time == "23:59" and not result.corrections


def test_the_place_under_near_is_the_new_one(conn):
    at(conn, "kesselhaven", DAY)
    teller(conn, FakeTransport(story("Durch die Tür der Glocke dringt Gelächter, und du trittst ein.", [
        {"type": "move", "to": "Wachhaus von Kesselhaven", "near": "Gasthaus Zur Glocke", "new_place": "Ein langer Tresen."}]))).play(
        "t1", "Ich bestelle ein Bier.")
    place = conn.execute("SELECT name, parent_id FROM grown_place WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()
    assert place["name"] == "Gasthaus Zur Glocke" and status(conn).location_id not in ("kesselhaven", "kesselhaven_watch")


def test_a_move_nobody_tells_of_does_not_happen(conn):
    at(conn, "storm_hall", DAY)
    move = {"type": "move", "to": "Torhof", "near": "Sturmhalle", "new_place": "ein Fleck auf dem Steinboden"}
    teller(conn, FakeTransport(story("Alle Gespräche verstummen.", [move]))).play("t1", "Ich schlage auf den Tisch.")
    assert status(conn).location_id == "storm_hall"
    teller(conn, FakeTransport(story("Du trittst hinaus in den Torhof.", [move]))).play("t2", "Ich habe genug davon.")
    assert status(conn).location_id == "sturmfels"


@pytest.mark.parametrize("told, shown", [
    ("Er starrt auf die Hand des Charakters.", "Er starrt auf deine Hand."),
    ("Die Hand des Charakters zittert.", "Deine Hand zittert."),
    ("Sie sieht den Charakter an und gibt dem Charakter den Brief.", "Sie sieht dich an und gibt dir den Brief."),
    ("Das prägt den Charakter der Gegend.", "Das prägt den Charakter der Gegend."),
    ("Sie sagt: „Das zeigt den Charakter.“ Er nickt.", "Sie sagt: „Das zeigt den Charakter.“ Er nickt."),
])
def test_the_player_is_you(told, shown):
    assert speech.as_you(told) == shown


def test_waiting_elsewhere_when_the_reply_forgets_it(conn):
    at(conn, "blackpine_wood", 21 * 60)
    teller(conn, FakeTransport(story("Du wartest auf den Steinen am Wasser."))).play("t1", "Ich warte bis Mitternacht am Kiesufer.")
    assert status(conn).location_id == "lake_shore" and status(conn).clock.time == "23:59"


def test_what_the_player_pays_is_paid_once(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    transport = FakeTransport(
        story("Der Wirt wischt sich die Hände ab. [[der Wirt]]„Ein Zimmer kostet zwei Groschen. Vorher.“"),
        story("Er steckt die Münzen ein und reicht dir den Schlüssel."),
        story("Er schüttelt den Kopf, das ist längst erledigt."))
    game = teller(conn, transport)
    game.play("t1", "Ich miete mir ein Zimmer für die Nacht.")
    assert purse(conn) == before and "Money: the character has" in asked(transport)
    game.play("t2", "Ich bezahle das Zimmer.")
    assert purse(conn) == before - 20
    game.play("t3", "Ich bezahle das Zimmer.")
    assert purse(conn) == before - 20


def test_what_is_too_dear_is_not_paid(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    result = teller(conn, FakeTransport(story("[[der Wirt]]„Das macht drei Gulden, mein Freund.“ Er wartet."))).play(
        "t1", "Ich bezahle die Zeche.")
    assert purse(conn) == before and not result.corrections


def test_a_room_at_the_inn_is_at_the_inn(conn):
    at(conn, "kesselhaven", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story("Die Treppe knarrt, oben ist die Kammer mit einem schmalen Bett.", [
        {"type": "move", "to": "Schlafkammer in der Glocke", "near": "Glocke", "new_place": "Ein Bett und ein Fenster zum Hafen."},
        {"type": "pay", "amount": "2 Groschen", "to": "die Wirtin", "reason": "für eine Nacht"}]))).play("t1", "Ich miete mir ein Zimmer.")
    assert status(conn).location_id.startswith("grown-") and purse(conn) == before - 20


def test_the_fare_is_paid_once_whatever_the_story_names(conn):
    at(conn, "library", DAY)
    before = purse(conn)
    teller(conn, FakeTransport(story("Der Fährmann nimmt die Münzen und stößt ab.", [
        {"type": "move", "to": "Kesselhaven"},
        {"type": "pay", "amount": "2 Groschen", "to": "der Fährmann", "reason": "Überfahrt nach Kesselhaven"}]))).play(
        "t1", "Ich fahre mit der Fähre nach Kesselhaven.")
    assert status(conn).location_id == "kesselhaven" and purse(conn) == before - 2


def test_the_seller_asks_back_and_a_no_buys_nothing(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    transport = FakeTransport(story("Sie greift nach einem Krug. [[Rieke Harms]]„Drei Pfennig. Hell oder dunkel?“"),
                              story("Sie zuckt mit den Schultern und stellt den Krug weg."),
                              story("Sie greift wieder zum Krug. [[Rieke Harms]]„Drei Pfennig, wie eben.“"),
                              story("Der Krug steht vor dir, Schaum läuft über den Rand."))
    game = teller(conn, transport)
    game.play("t1", "Ich bestelle ein Bier.")
    said = asked(transport)
    assert "names the price or asks back" in said and "ein Krug Bier 3 Pfennig" in said and purse(conn) == before
    game.play("t2", "„Nein, das ist mir zu teuer.“")
    assert purse(conn) == before
    game.play("t3", "Ich bestelle doch ein Bier.")
    game.play("t4", "„Dunkel. Ja, her damit.“")
    assert "agree to the price" in transport.requests[-1]["body"]["messages"][-1]["content"] and purse(conn) == before - 3


def test_a_price_named_the_turn_before_keeps_its_coin(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("Sie mustert dich. [[Rieke Harms]]„Drei Groschen die Nacht.“"),
        story("Sie steckt die Münzen ein und nickt zur Treppe.", [{"type": "pay", "amount": 3, "to": "Rieke Harms", "reason": "Zimmer"}])))
    game.play("t1", "Ich miete ein Zimmer.")
    game.play("t2", "Ich bezahle das Zimmer.")
    assert purse(conn) == before - 30


def test_the_inn_and_its_keeper(conn):  # decision 342
    at(conn, "library", DAY)
    transport = FakeTransport(story("Drinnen riecht es nach Rauch und nassen Netzen."))
    teller(conn, transport).play("t1", "Ich fahre mit der Fähre nach Kesselhaven und gehe in die Versunkene Glocke.")
    assert status(conn).location_id == "kesselhaven_inn" and "Rieke Harms" in asked(transport)


def test_who_was_written_later_joins_an_older_save(conn):  # decision 342
    from valar import apply
    from valar.content import CONTENT
    conn.execute("PRAGMA foreign_keys = OFF")
    for table in [row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")]:
        if any(column[1] == "npc_id" for column in conn.execute(f"PRAGMA table_info({table})")):
            conn.execute(f"DELETE FROM {table} WHERE npc_id = 'harms'")
    conn.commit()
    apply.add_cast(conn, CONTENT)
    apply.add_cast(conn, CONTENT)
    assert conn.execute("SELECT location_id FROM npc WHERE npc_id = 'harms'").fetchall()[0][0] == "kesselhaven_inn"


def test_a_drink_costs_what_was_said_the_turn_before(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("Sie wischt über das Holz. [[Rieke Harms]]„Drei Pfennig.“"),
        story("Sie schiebt dir den Becher hin.", [{"type": "buy", "item": "Bier", "quantity": 1, "amount": 3, "seller": "Rieke Harms"}])))
    game.play("t1", "Ich bestelle ein Bier.")
    game.play("t2", "„Ja, das nehme ich.“")
    assert purse(conn) == before - 3


def test_the_innkeeper_is_paid_from_the_room_upstairs(conn):  # decision 342
    at(conn, "kesselhaven_inn", DAY)
    before = purse(conn)
    game = teller(conn, FakeTransport(
        story("[[Rieke Harms]]„Drei Groschen, mit Frühstück.“ Oben steht ein schmales Bett.", [
            {"type": "move", "to": "Zimmer im Gasthaus", "near": "Versunkene Glocke", "new_place": "Ein schmales Bett."}]),
        story("Sie steckt die Münzen ein und geht.", [{"type": "pay", "amount": "3 Groschen", "to": "Rieke Harms", "reason": "Zimmer"}])))
    game.play("t1", "Ich miete ein Zimmer.")
    assert status(conn).location_id.startswith("grown-")
    assert not game.play("t2", "Ich bezahle das Zimmer.").corrections and purse(conn) == before - 30


def test_the_price_is_known_when_a_seller_forgot_to_name_it(conn):  # measured: four Pfennig for a beer (342)
    at(conn, "kesselhaven_inn", DAY)
    transport = FakeTransport(story("[[Rieke Harms]]„Setz dich. Eins kommt.“"), story("Sie stellt den Krug hin."))
    game = teller(conn, transport)
    game.play("t1", "Ich bestelle ein Bier.")
    game.play("t2", "„Dunkel, bitte. Ja, das nehme ich.“")
    assert "ein Krug Bier 3 Pfennig" in transport.requests[-1]["body"]["messages"][-1]["content"]


def test_a_condition_copied_from_the_state_is_kept_once(conn):  # measured: one broken leg was kept twice (343)
    at(conn, "library", DAY)
    hurt = {"type": "condition", "who": "the character", "kind": "injury", "text": "Bein gebrochen", "serious": True,
            "hours": 48, "by_character": True}
    game = teller(conn, FakeTransport(story("Du schlägst auf dem Boden auf.", [hurt]),
                                      story("Du kommst kaum hoch.", [hurt | {"text": "Bein gebrochen (serious)"}])))
    game.play("t1", "Ich springe vom Regal.")
    game.play("t2", "Ich stehe auf.")
    assert conn.execute("SELECT count(*) FROM body_condition").fetchone()[0] == 1
