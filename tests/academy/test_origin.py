"""Where a student comes from, the People tab by standing, and leads in the notes (decision 280).

Runs with VALAR_SETTING=academy."""

import io
import random

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from valar import apply, character, cli, context, queries, sheet, webview
from valar.character import CharacterError
from valar.content import CONTENT


def new_student(conn, family_id):
    sheet = character.random_sheet(CONTENT, random.Random(3)).model_copy(update={"name": "Ada Fenn", "family_id": family_id})
    return apply.create_character(conn, CAMPAIGN, sheet, CONTENT)


def session(conn, player_id=PLAYER):
    return cli.Session(conn, io.StringIO(), player_id=player_id, campaign_id=CAMPAIGN, content=CONTENT)


def test_a_student_comes_from_a_family_the_storyteller_knows(conn):
    player_id = new_student(conn, "old_house")
    status = queries.status(conn, campaign_id=CAMPAIGN, player_id=player_id)
    assert status.family == "old_house"
    text = context.build_context(conn, campaign_id=CAMPAIGN, player_id=player_id).render()
    assert "Family: Old house. An old dynasty of drawers." in text
    assert "<p>Old house</p>" in sheet.panels(session(conn, player_id), status)["bogen"]


def test_an_unknown_family_is_refused_and_none_is_fine(conn):
    with pytest.raises(CharacterError) as error:
        new_student(conn, "royal")
    assert error.value.code == "unknown_family"
    player_id = new_student(conn, None)
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=player_id).family == ""


def test_people_are_grouped_by_where_they_are_with_a_word_for_how_they_stand(conn):
    """Decision 296 for the groups; the word beside the name is decision 401, the number behind it stays hidden."""
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'pfaff', ?, 2)", (CAMPAIGN, PLAYER))
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'brandt', ?, -1)", (CAMPAIGN, PLAYER))
    here = conn.execute("SELECT location_id FROM player").fetchone()[0]
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (here,))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'brandt'")
    s = session(conn)
    page = webview.render_people(s, queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER))
    assert page.index("Here") < page.index("Wendel Pfaff") < page.index("Elsewhere") < page.index("Matthis Brandt")
    assert page.index("Wendel Pfaff") < page.index(">Friend<") < page.index("Matthis Brandt") < page.index(">Wary of you<")
    assert "attitude" not in page and ">Stranger<" in page


def test_notes_on_a_thread_gather_as_a_lead_without_its_title(conn):
    conn.execute(
        "INSERT INTO fact (campaign_id, player_id, kind, text, subject, game_minutes) VALUES (?, ?, 'fact', ?, 'stall', 0)",
        (CAMPAIGN, PLAYER, "Scorch marks and rime on the bars."),
    )
    page = webview.render_notes(session(conn))
    assert "<h3>Leads</h3>" in page and "Beast Yard · Jost Moorbeck" in page
    assert "What breathes in the dark stall" not in page
