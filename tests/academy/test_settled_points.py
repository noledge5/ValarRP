"""Circle points for a deed are settled: the game master knows, and the page says what for (decision 409)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_won_duel import after, in_the_hall, points, status
from tests.helpers import FakeTransport
from valar import webview

BOOTS = {"type": "points", "by": "Magister Kaltenbach", "amount": -5, "reason": "boots on the desk"}


def told(transport, number):
    return "\n".join(m["content"] for m in transport.requests[number]["body"]["messages"])


def in_class(conn):  # noqa: F811
    in_the_hall(conn, "kaltenbach", "kessler")
    conn.execute("UPDATE player SET circle = 'wardstone'")
    conn.commit()


def test_the_game_master_hears_what_was_taken_already(conn):  # noqa: F811
    in_class(conn)
    transport = FakeTransport(story("“Off the wood, and at once!”", [BOOTS]), story("He turns back to his slate."))
    master = teller(conn, transport)
    master.play("t1", "I put my feet up on the desk.")
    assert "settled: " not in told(transport, 0)
    master.play("t2", "I take them down again and listen.")
    assert "Circle points of the last turns, settled: -5, boots on the desk (Magister Ruprecht Kaltenbach)." in told(transport, 1)


def test_an_old_deed_drops_out_of_the_state(conn):  # noqa: F811
    in_class(conn)
    transport = FakeTransport(story("“Off the wood, and at once!”", [BOOTS]), *[story(f"The lesson goes on, part {n}.") for n in range(5)])
    master = teller(conn, transport)
    for number, words in enumerate(["I put my feet up on the desk."] + ["I listen to him."] * 5):
        master.play(f"t{number}", words)
    assert "settled: -5" in told(transport, 4) and "settled: " not in told(transport, 5)
    assert status(conn).points_lately == []


def test_a_new_deed_costs_again(conn):  # noqa: F811
    in_class(conn)
    before = points(conn)
    paper = {**BOOTS, "reason": "a ball of paper at Linus"}
    master = teller(conn, FakeTransport(story("“Off the wood, and at once!”", [BOOTS]), story("“And who threw that, I wonder?”", [paper])))
    master.play("t1", "I put my feet up on the desk.")
    master.play("t2", "I throw a ball of paper at Linus.")
    assert points(conn) - before == 10
    assert [line.split(" (")[0] for line in status(conn).points_lately] == ["-5, boots on the desk", "-5, a ball of paper at Linus"]


def test_more_right_after_is_taken_only_aloud(conn):  # noqa: F811
    in_class(conn)
    before = points(conn)
    more = {**BOOTS, "reason": "insolence"}
    transport = FakeTransport(story("“Off the wood, and at once!”", [BOOTS]), story("“See that they stay there, student.”", [more]),
                              story("“Off the wood, I said!”", [BOOTS]), story("“Still smiling? Five more from Wardstone.”", [more]))
    master = teller(conn, transport)
    master.play("t1", "I put my feet up on the desk.")
    master.play("t2", "I take them down again and listen.")
    assert points(conn) - before == 5  # measured: five more, and not a word of it in the story
    master.play("t3", "I put them up again.")
    assert points(conn) - before == 10
    master.play("t4", "I grin at him.")
    assert points(conn) - before == 15  # he says so: it counts


def test_points_of_a_run_up_count_as_the_turn_before(conn):  # noqa: F811
    in_class(conn)
    before = points(conn)
    noise = {**BOOTS, "reason": "blatant disrespect and disturbance"}
    laugh = {"skill": "Persuasion", "difficulty": "average", "against": "Magister Kaltenbach", "reason": "Laughing it off", "duration": "moment",
             "win": "nothing", "item": None, "source": None, "loss": False, "formula": None}
    master = teller(conn, FakeTransport(story("Your laughter rings out over the benches.", [noise], roll=laugh), after("He points at the door without a word."),
                                        story("He does not look up from his notes again.", [{**noise, "amount": -20}])))
    master.play("t1", "I laugh out loud.")
    master.roll("r1", 5)
    assert points(conn) - before == 5
    master.play("t2", "I fall silent and wait.")
    assert points(conn) - before == 5  # measured: twenty more for falling silent


def test_somebody_else_may_take_points_too(conn):  # noqa: F811
    in_class(conn)
    before = points(conn)
    master = teller(conn, FakeTransport(story("“Off the wood, and at once!”", [BOOTS]),
                                        story("She writes something down.", [{**BOOTS, "by": "Henrike Vossberg", "reason": "a rude answer"}])))
    master.play("t1", "I put my feet up on the desk.")
    conn.execute("UPDATE npc SET location_id = 'practice_hall' WHERE npc_id = 'vossberg'")  # she comes in
    conn.commit()
    master.play("t2", "“Yes, yes,” I say.")
    assert points(conn) - before == 10


def test_the_page_says_what_the_points_were_for():
    line = "Circle points: −5 for Wardstone, boots on the desk (Magister Ruprecht Kaltenbach)"
    kept = "Remembered by Magister Ruprecht Kaltenbach: Took 5 points from the character's Circle: boots on the desk"
    shown = webview.render_consequences([line, kept])
    assert "<b>Circle points</b> −5 for Wardstone, boots on the desk" in shown and "b-pokal" in shown
    assert "Remembered by" not in shown and "Remembered by" in webview.render_consequences([kept])  # said once


def test_every_label_has_its_sign():
    without = {label for _, label in webview.CONSEQUENCE_LABELS} - set(webview.SIGNS) - webview.BAD_LABELS
    assert without == set()
    called = webview.render_consequences(["Check called: Persuasion. Reason: to talk Ida round"])
    assert "b-wuerfel" in called and "<b>Check</b> Persuasion. Reason: to talk Ida round" in called
