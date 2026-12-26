"""Everyday words for places, the morning after the curfew, and the names an older German save has (decisions 316, 339, 359)."""

from contextlib import closing

import pytest

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import changes, db, models, places, queries, recall, resolve, schedule, setting, vault, web, webview
from valar.content import CONTENT
from valar.setting import SETTING


def status(conn):
    return queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER)


def put(conn, place):
    conn.execute("UPDATE player SET location_id = ? WHERE campaign_id = ? AND player_id = ?", (place, CAMPAIGN, PLAYER))


@pytest.mark.parametrize("said, place", [
    ("Library", "library"), ("the library", "library"), ("to the Lake Gate", "ferry_landing"), ("Old Wing", "old_wing"),
    ("the reading room", "library"), ("Shingle Shore", "lake_shore"), ("in the Sealed Stacks", "sealed_stacks"),
    ("Dornwacht Dungeon", "dornwacht_dungeon"), ("Kerker von Dornwacht", "dornwacht_dungeon"), ("Bibliothek", "library"), ("dungeon", None), ("gate tower", None),
    ("hospital wing", "infirmary"), ("to the lakeshore", "lake_shore"), ("moon palace", None),
])
def test_a_place_goes_by_its_everyday_name(conn, said, place):
    put(conn, "storm_hall")
    assert teller(conn, FakeTransport())._place_named(said) == place


def test_the_hall_of_a_far_town_is_not_the_storm_hall(conn):
    put(conn, "hohenbrueck")
    game = teller(conn, FakeTransport())
    assert game._place_named("the hall") is None and game._place_named("Storm Hall") == "storm_hall"


def test_a_new_place_elsewhere_stays_a_new_place(conn):
    put(conn, "storm_hall")
    game = teller(conn, FakeTransport())
    assert game._place_named("stable", near="Kesselhaven") is None and game._place_named("stable", near="Beast Yard") == "beast_yard"


def test_a_move_to_the_everyday_name_goes_there_and_grows_no_twin(conn):
    put(conn, "sturmfels")
    transport = FakeTransport(story("You walk down to the water; the mist lies still.", [{
        "type": "move", "to": "the jetty", "new_place": "An old gate above the water.", "near": None}]))
    teller(conn, transport).play("t1", "I walk down.")
    assert status(conn).location_id == "ferry_landing"


def test_nobody_wakes_into_the_curfew(conn):
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 240 WHERE campaign_id = ?", (CAMPAIGN,))
    done = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=models.Sleep(), content=CONTENT)
    minutes = next(e.minutes for e in done.effects if isinstance(e, models.AdvanceTime))
    start = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] + CONTENT.start_minute_of_day
    assert not schedule.curfew(CONTENT, (start + minutes) % 1440)


# --- a save from the German game has German names (decision 339, the other way round since 359) ---

GERMAN = [german for english, german in setting.OLDER_NAMES.values() if german not in english]


def test_the_storyteller_reads_no_german_place_name(conn):
    put(conn, "storm_hall")
    conn.execute("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, 'Sturmhalle', 'Ein Tisch der Sturmhalle wackelt.', 5)",
                 (CAMPAIGN,))  # from a save begun before
    transport = FakeTransport(story("You sit down at the table, and above the glass roof the clouds race past."))
    teller(conn, transport).play("t1", "I sit down and think of the Old Wing and the Crystal Vault.")
    read = "\n".join(message["content"] for message in transport.requests[0]["body"]["messages"])
    assert "Ein Tisch der Storm Hall wackelt." in read and "think of the Old Wing" in read
    assert [name for name in (*GERMAN, "Hundert Stufen", "Sturmhalle") if name in read] == []


def test_older_moments_with_the_german_name_are_found(conn):
    conn.execute("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, 'Kiesufer', 'Hier sank ein Boot.', 5)",
                 (CAMPAIGN,))
    assert places.lore_about(conn, CAMPAIGN, ["Shingle Shore"]) == ["Kiesufer: Hier sank ein Boot."]
    found = recall.recall(conn, CAMPAIGN, PLAYER, "What was it at the Shingle Shore?", start_minute=CONTENT.start_minute_of_day)
    assert any("Boot" in hit.text for hit in found)


def test_the_vault_takes_the_english_names_and_keeps_what_the_author_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "LOOK_EVERY", 0)
    before = {key: place.model_copy(update={"name": setting.OLDER_NAMES[key][1]}) if key in setting.OLDER_NAMES else place
              for key, place in CONTENT.locations.items()}
    old = vault.Vault(tmp_path, CONTENT.model_copy(update={"locations": before}), SETTING.wiki_dir, SETTING.world)
    folder = old.root / "World" / "Places"
    hall, court = folder / "Sturmhalle.md", folder / "Torhof.md"
    hall.write_text(hall.read_text(encoding="utf-8") + "\nEin Tisch wackelt.\n", encoding="utf-8")
    court.rename(folder / "Court of Ravens.md")  # the author's own name
    person = old.root / "World" / "People" / "Konrad Asmus.md"  # edited, with a link to the old name
    person.write_text(person.read_text(encoding="utf-8") + "\nEr hinkt.\n", encoding="utf-8")
    assert "[[" in person.read_text(encoding="utf-8")
    box = vault.Vault(tmp_path, CONTENT, SETTING.wiki_dir, SETTING.world)
    content = box.world()[0]
    assert not hall.exists() and (folder / "Storm Hall.md").exists() and not (folder / "Bibliothek.md").exists()
    assert content.locations["storm_hall"].name == "Storm Hall" and "wackelt" in content.locations["storm_hall"].description
    assert content.locations["sturmfels"].name == "Court of Ravens" and content.locations["library"].name == "Library"
    homes = {member.npc_id: member.home for member in content.cast}
    assert homes == {member.npc_id: member.home for member in CONTENT.cast} and not box.world_problems.lines


# --- people's titles (decision 340) ---

@pytest.mark.parametrize("said, who", [
    ("Rector", "raabe"), ("Rektorin Raabe", "raabe"), ("Rektorin Mechthild Raabe", "raabe"), ("Bruder Hartig", "hartig"),
    ("Brother Hartig", "hartig"), ("Mother Holm", "holm"), ("Mutter Wiebke", "holm"), ("Mutter", None), ("Bruder", None),
])
def test_a_teacher_goes_by_the_title_and_the_older_one(said, who):
    assert changes.match(said, {member.npc_id: member.name for member in CONTENT.cast}) == who


@pytest.mark.parametrize("words, who", [
    ("I ask the Rector about the crystal.", "Rector Mechthild Raabe"), ("I talk to my mother in a dream.", None),
    ("I ask myself what my brother is doing.", None),
])
def test_the_rector_is_addressed_by_her_title_and_the_own_mother_is_nobody_here(conn, words, who):
    put(conn, "library")
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")
    found = teller(conn, FakeTransport())._addressed(words)
    assert (found and found[0]) == who


def test_an_older_save_and_its_vault_take_the_english_titles(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "LOOK_EVERY", 0)
    german = tuple(m.model_copy(update={"name": setting.OLDER_NAMES.get(m.npc_id, (m.name,) * 2)[1]}) for m in CONTENT.cast)
    old = vault.Vault(tmp_path, CONTENT.model_copy(update={"cast": german}), SETTING.wiki_dir, SETTING.world)
    note = old.root / "World" / "People" / "Mutter Wiebke Holm.md"
    note.write_text(note.read_text(encoding="utf-8") + "\nSie hinkt.\n", encoding="utf-8")
    old.sync(conn, CAMPAIGN, old.world()[0])
    name = "SELECT name FROM npc WHERE campaign_id = ? AND npc_id = 'holm'"
    assert conn.execute(name, (CAMPAIGN,)).fetchone()[0] == "Mutter Wiebke Holm"
    box = vault.Vault(tmp_path, CONTENT, SETTING.wiki_dir, SETTING.world)
    content = box.world()[0]
    box.sync(conn, CAMPAIGN, content)
    assert conn.execute(name, (CAMPAIGN,)).fetchone()[0] == "Mother Wiebke Holm"
    assert not note.exists() and "hinkt" in {m.npc_id: m for m in content.cast}["holm"].description
    assert not box.world_problems.lines
    assert content.threads.keys() == CONTENT.threads.keys()
    cast = [m for m in content.cast]
    assert webview.dialogue_parts("[[Mutter Wiebke Holm]]“Sit down.”", cast) == [
        ("speech", "“Sit down.”", ("holm", "Mother Wiebke Holm"))]


def test_the_storyteller_reads_no_german_title():
    text = setting.current_names("Mutter Holm lies to the Rektorin; Graf Albrecht von Dornhagen pays; a mother and a brother wait.")
    assert text == "Mother Holm lies to the Rector; Count Albrecht von Dornhagen pays; a mother and a brother wait."


@pytest.mark.parametrize("with_vault", [True, False])
def test_the_start_gives_an_older_save_the_english_titles(tmp_path, with_vault):
    web.App(tmp_path, campaign_id=CAMPAIGN)
    with closing(db.connect(tmp_path / "spiel.db")) as save:
        save.execute("UPDATE npc SET name = 'Rektorin Mechthild Raabe' WHERE npc_id = 'raabe'")
        save.execute("UPDATE npc SET name = 'Anselm the Grey' WHERE npc_id = 'hartig'")
    web.App(tmp_path, campaign_id=CAMPAIGN, with_vault=with_vault)
    with closing(db.connect(tmp_path / "spiel.db")) as save:
        names = dict(save.execute("SELECT npc_id, name FROM npc").fetchall())
    assert names["raabe"] == "Rector Mechthild Raabe" and names["hartig"] == "Anselm the Grey"  # no written name: left alone
