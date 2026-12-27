"""The web of the world: every entry and what play added, with their ties (decision 387). Runs with VALAR_SETTING=academy."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn  # noqa: F401 (fixture)
from tests.academy.test_drift import stand
from tests.test_web import Browser
from valar import places, ties, web
from valar.content import CONTENT
from valar.wiki import default_wiki


def grow(conn):
    """A place, a person, a story and two small truths, as play sets them down."""
    conn.execute("INSERT INTO grown_place VALUES (?, 'red_heron', 'sturmhagen', 'The Red Heron', 'A low alehouse.', 20)", (CAMPAIGN,))
    row = dict(conn.execute("SELECT * FROM npc WHERE campaign_id = ? LIMIT 1", (CAMPAIGN,)).fetchone())
    row |= {"npc_id": "odo_brack", "name": "Odo Brack", "description": "The landlord.", "location_id": "red_heron", "home": "red_heron",
            "origin": "Skarn", "secret": "He waters the beer.", "wants": "Quiet.", "fears": "The watch.", "circle": None, "role": None}
    conn.execute(f"INSERT INTO npc ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))
    conn.execute("INSERT INTO storyline VALUES (?, 's1', 'The missing cask', 'A cask has gone from the cellar of Odo.', 'red_heron', 0, 1, 1)", (CAMPAIGN,))
    conn.executemany("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, ?, ?, 5)",
                     [(CAMPAIGN, "Ironwind", "Their banner was burnt."), (CAMPAIGN, "The Salt Song", "The boatmen of Skarn sing it before a storm.")])


def drawn(conn, known=frozenset()):
    return ties.web_of(conn, places.grown(conn, CAMPAIGN, CONTENT), default_wiki(), CAMPAIGN, PLAYER, set(known))


def test_the_written_world_hangs_together(conn):
    found = drawn(conn)
    assert len(found.entries) > 200 and {one.kind for one in found.entries.values()} == set(ties.KINDS) - {"story"}
    assert found.ties[("glass-boar", "storm-ground")] == "found in" and ("stockfish", "skarn") in found.ties
    assert any({a, b} == {"dornhagen", "hohenbrueck-margraviate"} for a, b in found.ties)
    tied = {end for pair in found.ties for end in pair}
    assert len(set(found.entries) - tied) <= 3 and not any(one.new for one in found.entries.values())
    assert found.entries["asar"].asleep > 20  # the towns nobody has named yet are counted, not drawn


def test_what_play_added_is_marked_and_tied(conn):
    grow(conn)
    found = drawn(conn)
    assert {key for key, one in found.entries.items() if one.new} >= {"place:red_heron", "person:odo_brack", "story:s1"}
    assert found.ties[("place:red_heron", "sturmhagen")] == "part of" and found.ties[("person:odo_brack", "skarn")] == "comes from"
    assert found.ties[("story:s1", "person:odo_brack")] == "is about" and found.ties[("story:s1", "place:red_heron")] == "happens in"
    assert found.entries["ironwind"].notes == ["Their banner was burnt."]  # a truth stands with the entry it is about
    song = next(key for key, one in found.entries.items() if one.name == "The Salt Song")
    assert found.ties[(song, "skarn")] == "speaks of"


def test_a_realm_carries_how_it_stands(conn):
    stand(conn, {"dornhagen.harvest": 5})
    assert any("famine" in note for note in drawn(conn).entries["dornhagen"].notes)


def test_nothing_is_given_away(conn, tmp_path):
    grow(conn)
    secret = [place for place in CONTENT.locations.values() if place.secret]
    told = json.dumps([[one.name, one.text, one.notes] for one in drawn(conn).entries.values()])
    names = {one.name for one in drawn(conn).entries.values()}
    assert secret and not names & {place.name for place in secret}
    assert secret[0].name in {one.name for one in drawn(conn, {secret[0].location_id}).entries.values()}
    hidden = [text for member in CONTENT.cast for text in (member.secret, member.wants, member.fears) if len(text) > 20] + ["He waters the beer", "The watch."]
    hidden += [text for thread in CONTENT.threads.values() for text in (thread.truth,) if text]
    page = Browser(web.App(tmp_path, campaign_id=CAMPAIGN)).get("/werkstatt/welt.json").text
    assert hidden and not any(text in told or text in page for text in hidden)


def test_the_page_draws_it_and_lists_it_without_a_script(conn, tmp_path):
    grow(conn)
    conn.execute("UPDATE npc SET description = '<script>1</script>' WHERE npc_id = 'odo_brack'")
    browser = Browser(web.App(tmp_path, campaign_id=CAMPAIGN))
    assert "/werkstatt/welt" in browser.get("/werkstatt").text
    page = browser.get("/werkstatt/welt")
    assert page.code == 200 and "The Red Heron" in page.text and 'href="#skarn"' in page.text and "style=" not in page.text
    assert "<script>1" not in page.text and "&lt;script&gt;1" in page.text
    data = json.loads(browser.get("/werkstatt/welt.json", f"figur={PLAYER}").text)
    assert all(a < len(data["entries"]) and b < len(data["entries"]) and what in data["words"] for a, b, what in data["ties"])
    assert {entry["kind"] for entry in data["entries"]} <= set(data["kinds"])
    assert next(entry for entry in data["entries"] if entry["id"] == "sturmhagen")["picture"].startswith("/bild/ort/")
    assert browser.get("/werkstatt/welt", "figur=nobody").code == 404
    for name in ("/netz.js", "/netz.css"):
        assert browser.get(name).code == 200
