"""The character sheet (decisions 379 and 381). Runs with VALAR_SETTING=academy."""

import io
import re

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from valar import cli, rules, sheet


def shown(conn):
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN)
    return "".join(sheet.panels(session, session.status()).values())


def item_of(page, key):
    return re.search(rf'<li data-k="sheet-{re.escape(key)}".*?</li>', page, re.S)[0]


def test_every_skill_stands_there_with_what_it_adds_to_the_die(conn):
    conn.execute("INSERT OR REPLACE INTO player_skill (campaign_id, player_id, skill_id, value, ticks) VALUES (?, ?, 'SKILL-201', 41, 3)",
                 (CAMPAIGN, PLAYER))
    page = shown(conn)
    assert all(f'data-k="sheet-skill-{key}"' in page for key in rules.SKILLS)
    row = item_of(page, "skill-SKILL-201")
    assert "41 of 100, 3 of 8 steps to 42" in row and "<b>+5</b>" in row and "fremd" not in row
    assert "never learned" in item_of(page, "skill-SKILL-407")


def test_a_formula_goes_into_the_players_words(conn):
    conn.execute("DELETE FROM player_formula")
    assert "You know no formula yet" in shown(conn)
    conn.execute("INSERT INTO player_formula (campaign_id, player_id, formula_id, mastery) VALUES (?, ?, 'FORM-111', 34)", (CAMPAIGN, PLAYER))
    row = item_of(shown(conn), "formula-FORM-111")
    assert 'data-eingabe="I cast Push."' in row and "mastery 34 of 100" in row


def test_belongings_say_what_they_are(conn):
    conn.execute("DELETE FROM inventory")
    assert "Your pack is empty." in shown(conn)
    for item, count in (("bogberry", 4), ("a brass <compass>", 1)):
        conn.execute("INSERT INTO inventory VALUES (?, ?, ?, ?)", (CAMPAIGN, PLAYER, item, count))
    page = shown(conn)
    berry = item_of(page, "item-bogberry")
    assert "<b>4</b>" in berry and "numbs when eaten raw" in berry and "I take out the bogberry." in berry
    assert "A brass &lt;compass&gt;" in page and "<compass>" not in page and "I take out a brass &lt;compass&gt;." in page


def test_the_store_of_charge_is_shown_in_crystals(conn):
    page = shown(conn)
    store = page.split('class="kristalle"')[1].split("</span>")[0]
    told = re.search(r"(\d+) of (\d+) charge", page)
    assert store.count("<svg") == int(told[2]) and store.count("kristall voll") == int(told[1])
    assert "style=" not in page  # the page's rules forbid inline styles
