"""Edges for every person and the character's gender (decision 293)."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import context
from valar.content import CONTENT, edges_text


def seen(conn):
    return context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER).render()


def alone_with(conn, *npc_ids):
    """The character in the library with only these people (a crowd gets one line each, decision 281)."""
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")
    for npc_id in npc_ids:
        conn.execute("UPDATE npc SET location_id = 'library', follows = ? WHERE npc_id = ?", (PLAYER, npc_id))


def test_every_written_person_has_edges():
    assert all(m.temperament and m.lines and m.pull for m in CONTENT.cast)
    wendel = next(m for m in CONTENT.cast if m.npc_id == "pfaff")
    assert "biscuits" not in wendel.description and "never forgets it" in wendel.temperament


def test_the_edges_of_people_here_reach_the_storyteller(conn):
    alone_with(conn, "pfaff")
    text = seen(conn)
    assert "Temperament: Friendly because he is scared" in text and "Lines: Takes one cruelty" in text


def test_a_game_begun_before_the_edges_takes_them_from_the_cast(conn):
    conn.execute("UPDATE npc SET edges = ''")
    alone_with(conn, "pfaff")
    assert "Temperament: Friendly because he is scared" in seen(conn)


def test_a_person_grown_in_play_is_born_with_edges(conn):
    person = {"type": "new_person", "template": "castle-staff", "name": "Edda Lutz", "description": "A kitchen maid.",
              "wants": "a better post", "fears": "the cook", "circle": None, "gender": "woman",
              "temperament": "Sullen and quick to take offence", "lines": "Spits in the soup of the rude",
              "pull": "Drawn to anyone who treats her as a person"}
    alone_with(conn)
    teller(conn, FakeTransport(story("A maid looks up from the hearth.", [person]))).play("t1", "I look around.")
    edges = conn.execute("SELECT edges FROM npc WHERE name = 'Edda Lutz'").fetchone()[0]
    assert edges == ("Gender: woman. Temperament: Sullen and quick to take offence. Lines: Spits in the soup of the"
                     " rude. Pull: Drawn to anyone who treats her as a person.")
    assert "Gender: woman." in seen(conn) and "Spits in the soup" not in seen(conn)  # with others here: not in sight (366)
    alone_with(conn, conn.execute("SELECT npc_id FROM npc WHERE name = 'Edda Lutz'").fetchone()[0])
    assert "Spits in the soup" in seen(conn)


def test_the_characters_gender_is_a_fact_for_the_storyteller(conn):
    conn.execute("UPDATE player SET gender = 'woman'")
    assert "The character is a woman." in seen(conn)


def test_a_new_person_with_a_field_too_many_or_too_long_still_comes_in(conn):
    alone_with(conn)
    person = {"type": "new_person", "template": "castle-staff", "name": "Ansel Kropp", "description": "A ferryman.",
              "wants": "his fare", "fears": "the lake", "gender": "man, broad and grey-bearded, sixty if a day",
              "gender_note": "an old sailor", "temperament": "Gruff. " * 60}
    teller(conn, FakeTransport(story("A ferryman spits into the water.", [person]))).play("t1", "I look around.")
    edges = conn.execute("SELECT edges FROM npc WHERE name = 'Ansel Kropp'").fetchone()[0]
    assert edges.startswith("Gender: man, broad and grey-. Temperament: Gruff.")


def test_edges_text_leaves_out_what_is_empty():
    assert edges_text("", "Calm.", "", "Likes the brave") == "Temperament: Calm. Pull: Likes the brave."
    assert edges_text() == ""
