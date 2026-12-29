"""What people think of the character, and what two people are to each other (decision 401). Runs with VALAR_SETTING=academy."""

import io
import re

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_edges import alone_with
from tests.helpers import FakeTransport
from valar import bonds, changes, cli, context, queries, regard, rules, sheet, webview
from valar.models import RememberNpc, SetBond

NOW = {"type": "bond", "who": "Ida Kessler", "memory": "Shared her notes with the character.", "attitude": "same"}


def session(conn):
    return cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)


def feels(conn, npc_id, attitude, tie="", since=None):
    conn.execute("INSERT OR REPLACE INTO npc_bond (campaign_id, npc_id, player_id, attitude, tie, tie_since) VALUES (?, ?, ?, ?, ?, ?)",
                 (CAMPAIGN, npc_id, PLAYER, attitude, tie, since))


def bond(conn, npc_id):
    row = conn.execute("SELECT attitude, tie, tie_since FROM npc_bond WHERE npc_id = ?", (npc_id,)).fetchone()
    return tuple(row) if row else None


def page(conn):
    s = session(conn)
    return sheet.panels(s, s.status())["bogen"]


def row_of(text, npc_id):
    found = re.search(rf'<li data-k="regard-{npc_id}">.*?</li>', text, re.S)
    return found and found[0]


# --- the rules ---


@pytest.mark.parametrize("tie, attitude, begins", [
    ("friend", 1, True), ("friend", 0, False), ("lover", 1, True), ("lover", 0, False), ("ally", 0, True), ("ally", -1, False),
    ("affair", 0, True), ("affair", -1, False), ("enemy", -1, True), ("enemy", 0, False), ("rival", 1, True), ("rival", 2, False)])
def test_a_tie_needs_an_attitude_that_bears_it(tie, attitude, begins):
    assert bonds.begins(tie, attitude) is begins


def test_a_quarrel_ends_a_friendship_and_not_a_love(conn):
    for tie, left in (("friend", ""), ("ally", ""), ("lover", "lover"), ("affair", "affair"), ("rival", "rival")):
        feels(conn, "kessler", 0, tie, 5)
        alone_with(conn, "kessler")
        turn(conn, f"r-{tie}", RememberNpc(npc_id="kessler", text="Was shouted at.", step=-1))
        assert bond(conn, "kessler")[:2] == (-1, left)
        assert (bond(conn, "kessler")[2] is None) == (left == "")


@pytest.mark.parametrize("described, love", [("A tall young woman of twenty with a scar", True), ("A boy who carries water", False),
                                              ("A kitchen girl of fourteen", False), ("A baker, forty, who sells 3 kinds of bread", True),
                                              ("aged 17, thin", False), ("A small child", False)])
def test_no_love_is_written_down_with_a_child(described, love):
    assert bonds.begins("lover", 2, described) is love and bonds.begins("affair", 2, described) is love
    assert bonds.begins("friend", 2, described)


def test_nobody_of_the_written_cast_is_taken_for_a_child(conn):
    assert [name for name, described in conn.execute("SELECT name, description FROM npc") if bonds.child(described)] == []


# --- in play ---


def said(conn, **more):
    alone_with(conn, "kessler")
    return teller(conn, FakeTransport(story("Ida pushes her notes across the table.", [{**NOW, **more}]))).play("t1", "I sit down beside Ida.")


def test_the_storyteller_proposes_and_the_code_keeps_it(conn):
    feels(conn, "kessler", 0)
    said(conn, attitude="better", tie="friend")
    assert bond(conn, "kessler")[:2] == (1, "friend") and bond(conn, "kessler")[2] is not None
    seen = "\n".join(item.text for item in context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER).items)
    assert re.search(r"Attitude toward the character: \w+; they are friends \(since day \d+\)\.", seen)


def test_what_the_attitude_does_not_bear_is_left_out_and_the_memory_stays(conn):
    feels(conn, "kessler", 0)
    said(conn, tie="lover")
    assert bond(conn, "kessler")[:2] == (0, "")
    assert conn.execute("SELECT count(*) FROM npc_memory WHERE npc_id = 'kessler'").fetchone()[0] == 1


def test_a_tie_ends_when_the_story_says_so(conn):
    feels(conn, "kessler", 1, "lover", 5)
    told = said(conn, tie="none")
    assert bond(conn, "kessler") == (1, "", None)
    lines = cli.bond_and_place_lines(session(conn), told.bonds)
    assert "You and Ida Kessler: what you were to each other is over." in lines


def test_hands_laid_on_somebody_make_no_friend(conn):
    feels(conn, "kessler", 1)
    alone_with(conn, "kessler")
    teller(conn, FakeTransport(story("Ida stumbles against the shelf.", [{**NOW, "tie": "friend"}]))).play("t1", "I punch Ida in the face.")
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)
    if status.open_roll is not None:
        teller(conn, FakeTransport(story("Ida stumbles against the shelf.", [{**NOW, "tie": "friend"}]))).roll("t2", 20)
    assert bond(conn, "kessler")[1] == ""


@pytest.mark.parametrize("words, tie", [("friend", "friend"), ("Friends", "friend"), ("close friends", "friend"), ("allies", "ally"), ("enemies", "enemy"),
                                         ("over", "none"), ("none", "none"), ("not friends", None), ("acquaintance", None), (3, None), (None, None)])
def test_a_tie_in_the_models_own_words_costs_no_second_request(words, tie):
    assert changes.BondChange(who="Ida", memory="x", tie=words).tie == tie


def test_what_is_so_already_is_no_news(conn):
    feels(conn, "kessler", 1, "friend", 5)
    told = said(conn, tie="friend")
    assert bond(conn, "kessler") == (1, "friend", 5)
    assert not any(line.startswith("You and") for line in cli.bond_and_place_lines(session(conn), told.bonds))
    assert [effect.tie for result in told.bonds for effect in result.effects if isinstance(effect, SetBond)] == [None]


# --- for the player ---


def test_the_page_says_who_is_what_to_the_character(conn):
    conn.execute("DELETE FROM npc_bond")
    assert "Nobody has made up their mind about you yet" in page(conn)
    for row in (("kessler", 2, "lover", 0), ("pfaff", 1, "ally", 0), ("holm", 2), ("asmus", -1), ("dornhagen", -2, "enemy", 0)):
        feels(conn, *row)
    shown = page(conn)
    assert "1 lover, 1 friend, 1 ally, 1 wary of you, 1 enemy." in shown
    order = [row_of(shown, npc) for npc in ("kessler", "holm", "pfaff", "asmus", "dornhagen")]
    assert [re.search(r"data-band=\"\w+\">([^<]+)<", row)[1] for row in order] == ["Lover", "Friend", "Ally", "Wary of you", "Enemy"]
    assert [shown.index(row) for row in order] == sorted(shown.index(row) for row in order)
    assert "Strangers:" in shown and "style=" not in shown


def test_who_has_spoken_with_the_character_is_no_stranger(conn):
    conn.execute("DELETE FROM npc_bond")
    s = session(conn)
    weil = next(npc for npc in queries.npcs(conn, campaign_id=CAMPAIGN, player_id=PLAYER) if npc.name.endswith("Weil"))
    assert regard.word(weil, set()) == "Stranger" and regard.word(weil, {"weil"}) == "Neutral" and regard.word(weil, {"ida kessler"}) == "Stranger"
    conn.execute("INSERT INTO exchange (campaign_id, player_id, request_id, player_input, narration, chronicle) VALUES (?, ?, 'x1', 'Hello', ?, '')",
                 (CAMPAIGN, PLAYER, "He looks up. [[Magister Konstantin Weil]]“Sit down.”"))
    assert "Neutral: Magister Konstantin Weil." in regard.overview(s, s.status(), lambda npc_id: "")
    assert ">Neutral<" in webview.render_people(s, s.status())


@pytest.mark.parametrize("written, read", [
    ("The character asked her about rosemary.", "You asked her about rosemary."), ("Took 10 points from the character's Circle.", "Took 10 points from your Circle."),
    ("The character was late and the character tells lies.", "You were late and you tell lies."), ("Gave the character lessons in the snow.", "Gave you lessons in the snow."),
    ("Liked that the character stood up for himself.", "Liked that the character stood up for himself."), ("Shared bread.", "Shared bread.")])
def test_a_memory_reads_as_said_to_the_player(written, read):
    assert bonds.to_you(written) == read


def test_names_and_memories_are_escaped(conn):
    feels(conn, "kessler", 1)
    conn.execute("UPDATE npc SET name = 'Ida <b>K</b>' WHERE npc_id = 'kessler'")
    conn.execute("INSERT INTO npc_memory (campaign_id, npc_id, player_id, text, game_minutes) VALUES (?, 'kessler', ?, '<script>x</script>', 0)", (CAMPAIGN, PLAYER))
    row = row_of(page(conn), "kessler")
    assert "<script>" not in row and "<b>K</b>" not in row and "&lt;script&gt;" in row


# --- skills and magic on the same page ---


def test_the_character_page_has_every_skill_and_every_spell(conn):
    conn.execute("DELETE FROM player_formula")
    shown = page(conn)
    assert all(f'data-k="sheet-line-{key}"' in shown for key in rules.SKILLS)
    assert "None yet." in shown and all(f'data-k="sheet-unknown-{key}"' in shown for key in rules.FORMULAS)
    conn.execute("INSERT INTO player_formula (campaign_id, player_id, formula_id, mastery) VALUES (?, ?, 'FORM-111', 34)", (CAMPAIGN, PLAYER))
    shown = page(conn)
    s = session(conn).status()
    bonus = rules.check_bonus("SKILL-101", next((x.value for x in s.skills if x.skill_id == "SKILL-101"), 0), s.attributes) + 3
    spell = re.search(r'<li data-k="sheet-spell-FORM-111">.*?</li>', shown, re.S)[0]
    assert 'data-eingabe="I cast Push."' in spell and f"Force, +{bonus} on the d20, mastery 34 of 100" in spell
    assert 'sheet-unknown-FORM-111"' not in shown and f"Spells still to learn ({len(rules.FORMULAS) - 1})" in shown
    assert all(f'data-k="sheet-raw-{key}"' in shown for key in rules.MAGIC.effect_skills)


def test_no_two_lines_of_the_sheet_share_a_key(conn):
    s = session(conn)
    keys = re.findall(r'data-k="([^"]+)"', "".join(sheet.panels(s, s.status()).values()))
    assert len(keys) == len(set(keys))


def test_the_page_gives_no_hidden_room_away(conn):
    hidden = [place.name for place in cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN).content.locations.values() if place.secret]
    assert hidden and not any(name in page(conn) for name in hidden)
    assert "No lesson teaches it, and no book you know of." in page(conn)
    conn.execute("UPDATE player SET location_id = 'sealed_stacks'")
    assert "A book in the" in page(conn)


def test_little_charge_is_said_before_the_spell(conn):
    conn.execute("INSERT OR REPLACE INTO player_formula (campaign_id, player_id, formula_id, mastery) VALUES (?, ?, 'FORM-111', 34)", (CAMPAIGN, PLAYER))
    assert "you would overdraw" not in page(conn)
    conn.execute("UPDATE player SET charge = 0, charge_at = (SELECT game_minutes FROM campaign)")
    assert "you would overdraw" in page(conn)
