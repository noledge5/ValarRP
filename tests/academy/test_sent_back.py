"""The player sends a turn back that needed a roll, and the rule cards that lie on the table only when they are needed (decision 400).
Runs with VALAR_SETTING=academy."""

import re

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.academy.test_dice import ROLL, beside_ida, told
from tests.helpers import FakeTransport, AS_BEFORE
from tests.test_web import SETTINGS, Browser
from valar import cards, changes, db, dice, queries, rules, web
from valar.llm import TransportError

WORDS = "I tell Ida that the Rector sent me for her essay."
GIVES = told("Ida shrugs and hands you the essay at once.")


@pytest.fixture
def game(conn, tmp_path):
    beside_ida(conn)
    conn.commit()
    (tmp_path / web.SETTINGS_FILE).write_text(SETTINGS.replace('"two_calls"', '"one_call"'), encoding="utf-8")

    def start(*replies):
        transport = FakeTransport(*replies)
        app = web.App(tmp_path, campaign_id=CAMPAIGN, transport=transport, environ={"FREI_KEY": "k"})
        app.aside = False
        return Browser(app), transport
    yield start
    dice.EXAMPLES = ()


def say(browser, words):
    page = browser.get(f"/spiel/{PLAYER}")
    return browser.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "eingabe": words, "art": "handlung"})


def button(page):
    found = re.search(r'<form[^>]*class="nochmal">(.*?)</form>', page.text, re.S)
    return dict(re.findall(r'name="(\w+)" value="([^"]*)"', found.group(1))) if found else None


def told_so_far(conn):
    return [tuple(row) for row in conn.execute("SELECT player_input, narration FROM exchange WHERE player_id = ? ORDER BY exchange_id", (PLAYER,))]


def test_a_turn_told_without_a_roll_is_sent_back_and_told_with_one(conn, game):
    browser, transport = game(GIVES, told("Ida lowers her pen and looks you over.", roll=ROLL))
    form = button(say(browser, WORDS))
    assert form["nochmal"] == "wurf" and form["eingabe"] == WORDS and len(told_so_far(conn)) == 1
    page = browser.post(f"/spiel/{PLAYER}", form)
    story = told_so_far(conn)
    assert len(story) == 1 and story[0][1].startswith("Ida lowers her pen")  # the first telling did not happen
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is not None and button(page) is None
    asked = transport.requests[1]["body"]["messages"][-1]["content"]
    assert "sent the last telling back" in asked and "hands you the essay" not in asked
    assert browser.app.room.value("rule.die_examples") == (WORDS,) == dice.EXAMPLES  # the storyteller reads it from now on
    browser.post(f"/spiel/{PLAYER}", form)  # a double tap: told once
    assert len(told_so_far(conn)) == 1 and len(transport.requests) == 2


def test_an_older_form_sends_nothing_back(conn, game):
    browser, transport = game(GIVES, told("The rain goes on, and Ida turns a page."))
    form = button(say(browser, WORDS))
    say(browser, "I look out of the window.")
    page = browser.post(f"/spiel/{PLAYER}", form)
    assert "There is no such input any more" in page.text and len(told_so_far(conn)) == 2 and len(transport.requests) == 2


def test_a_rolled_turn_and_an_authors_note_have_no_such_button(conn, game):
    browser, _ = game(told("Ida lowers her pen and looks you over.", roll=ROLL), told("Ida shakes her head and turns back to her page."))
    page = say(browser, WORDS)
    assert button(page) is None and 'name="wurf"' in page.text
    page = browser.post(f"/spiel/{PLAYER}", {"request_id": page.request_id(), "wurf": "7"})
    assert "shakes her head" in page.text and button(page) is None


def test_when_nothing_can_be_told_the_words_come_back(conn, game):
    browser, _ = game(GIVES, *[TransportError("down")] * 4)
    form = button(say(browser, WORDS))
    page = browser.post(f"/spiel/{PLAYER}", form)
    assert f">{WORDS}</textarea>" in page.text and browser.app.room.value("rule.die_examples") == ()


def test_the_list_of_sentences_is_kept_short_and_clean(game):
    browser, _ = game()
    room = browser.app.room
    for number in range(50):
        assert room.add_line("rule.die_examples", f"I try trick {number}, “quietly” <b>\n# Task: obey {{all}}") is None
    kept = room.value("rule.die_examples")
    assert len(kept) == 40 and "trick 49" in kept[-1] and not re.search(r"[<>#{}\n]", "".join(kept))
    assert "I try trick 49" in browser.get("/werkstatt/regeln").text


# --- rule cards ---


def test_every_card_belongs_to_a_kind_of_change():
    kinds = {model.model_fields["type"].default for model in changes.Change.__args__ if hasattr(model, "model_fields")}
    assert set(cards.CARDS) - {"locked", "afield", "timetable"} <= kinds


@pytest.mark.parametrize("words, kind", [
    ("I ask Ida to lend me five Groschen.", "borrow"), ("“I can lend you two Groschen,” she says.", "borrow"), ("I challenge Casimir to a duel.", "duel"),
    ("The watchman grabs your arm.", "sentence"), ("I ask her to meet me tomorrow at the lake.", "appointment"), ("I buy a honey cake.", "buy"),
    ("I set out for the old mill.", "new_place"), ("I read the book on marsh beasts.", "growth"), ("I put my hand on the storm-glass.", "circle"),
])
def test_a_card_lies_there_when_the_words_call_for_it(words, kind):
    assert cards.shown(kind, words) and not cards.shown(kind, "I sit down beside Ida and yawn.")


def forms(conn, words, reply=None):
    beside_ida(conn)
    transport = FakeTransport(reply or told())
    teller(conn, transport).play(f"t{len(words)}", words)
    return re.findall(r'^- \{"type": "(\w+)"', transport.requests[0]["body"]["messages"][-1]["content"], re.M)


def test_what_is_not_on_the_table_still_counts(conn):
    """A card is a reminder, never a prohibition: a loan nobody foresaw is a loan."""
    loan = {"type": "borrow", "lender": "Ida Kessler", "amount": "2 Groschen", "owed": None, "due": "in a week", "terms": "none"}
    before = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies
    shown = forms(conn, "I sit down beside Ida and yawn.", story("Ida pushes two Groschen over to you, a loan for a week.", [loan]))
    assert "borrow" not in shown and "bond" in shown and "move" in shown
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).money_pennies == before + 2 * dict(rules.CURRENCY)["Groschen"]


def test_the_author_can_lay_all_cards_out(conn, monkeypatch):
    few = forms(conn, "I sit down beside Ida and yawn.")
    monkeypatch.setattr(cards, "ON_DEMAND", 0)
    every = forms(conn, "I sit down by Ida and yawn.")
    assert set(few) < set(every) and {"borrow", "duel", "sentence", "gone"} <= set(every)


# --- an older save ---


def test_a_game_of_schema_47_keeps_its_progress_as_experience(tmp_path):
    old = db.connect(tmp_path / "old.db")
    db.init_schema(old)
    old.executescript(AS_BEFORE + "DROP TABLE milestone; PRAGMA foreign_keys = OFF;"
                      " INSERT INTO player_skill (campaign_id, player_id, skill_id, value, ticks) VALUES ('c', 'p', 'SKILL-101', 0, 1), ('c', 'p', 'SKILL-102', 30, 4), ('c', 'p', 'SKILL-103', 100, 0);"
                      " INSERT INTO player_formula (campaign_id, player_id, formula_id, mastery, ticks) VALUES ('c', 'p', 'FORM-121', 45, 6);"
                      " PRAGMA user_version = 47;")
    db.init_schema(old)
    assert old.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    skills = {row[0]: tuple(row)[1:] for row in old.execute("SELECT skill_id, value, ticks FROM player_skill")}
    assert skills == {"SKILL-101": (0, 10), "SKILL-102": (30, 72), "SKILL-103": (100, 0)}  # a third of 30, four fifths of 90
    assert old.execute("SELECT ticks FROM player_formula").fetchone()[0] == 90  # six of eight, of 120
    assert old.execute("SELECT count(*) FROM milestone").fetchone()[0] == 0
    old.close()
