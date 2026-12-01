"""Where a student comes from, the People tab by standing, and leads in the notes (decision 280).

Runs with VALAR_SETTING=academy."""

import io
import random

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from valar import apply, character, cli, context, queries, webview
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
    assert "<h3>Family</h3><p>Old house</p>" in webview.render_status(session(conn, player_id), status)


def test_an_unknown_family_is_refused_and_none_is_fine(conn):
    with pytest.raises(CharacterError) as error:
        new_student(conn, "royal")
    assert error.value.code == "unknown_family"
    player_id = new_student(conn, None)
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=player_id).family == ""


def test_people_are_grouped_by_where_they_are_and_attitudes_stay_hidden(conn):
    """Decision 296 (replaces 280's grouping): the player reads people from the story, not from a label."""
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'pfaff', ?, 2)", (CAMPAIGN, PLAYER))
    conn.execute("INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, 'brandt', ?, -1)", (CAMPAIGN, PLAYER))
    here = conn.execute("SELECT location_id FROM player").fetchone()[0]
    conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = 'pfaff'", (here,))
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'brandt'")
    s = session(conn)
    page = webview.render_people(s, queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER))
    assert page.index("Here") < page.index("Wendel Pfaff") < page.index("Elsewhere") < page.index("Matthis Brandt")
    assert not any(word in page for word in ("Close to you", "Wary of you", "friendly", "hostile"))


def test_notes_on_a_thread_gather_as_a_lead_without_its_title(conn):
    conn.execute(
        "INSERT INTO fact (campaign_id, player_id, kind, text, subject, game_minutes) VALUES (?, ?, 'fact', ?, 'stall', 0)",
        (CAMPAIGN, PLAYER, "Scorch marks and rime on the bars."),
    )
    page = webview.render_notes(session(conn))
    assert "<h3>Leads</h3>" in page and "Beast Yard · Jost Moorbeck" in page
    assert "What breathes in the dark stall" not in page
