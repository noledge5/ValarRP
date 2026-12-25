"""German words for places, the morning after the curfew, and the memory in German (decisions 314 and 316)."""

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
    ("Bibliothek", "library"), ("die Bibliothek", "library"), ("zum Seetor", "ferry_landing"), ("Alten Flügel", "old_wing"),
    ("Library", "library"), ("Shingle Shore", "lake_shore"), ("im Versiegelten Archiv", "sealed_stacks"),
    ("Dornwacht Dungeon", "dornwacht_dungeon"), ("Kerker von Dornwacht", "dornwacht_dungeon"), ("Kerker", None), ("Torturm", None),
    ("Krankenflügel", "infirmary"), ("ans Seeufer", "lake_shore"), ("Mondpalast", None),
])
def test_a_place_goes_by_its_german_name(conn, said, place):
    put(conn, "storm_hall")
    assert teller(conn, FakeTransport())._place_named(said) == place


def test_the_hall_of_a_far_town_is_not_the_storm_hall(conn):
    put(conn, "hohenbrueck")
    game = teller(conn, FakeTransport())
    assert game._place_named("die Halle") is None and game._place_named("Storm Hall") == "storm_hall"


def test_a_new_place_elsewhere_stays_a_new_place(conn):
    put(conn, "storm_hall")
    game = teller(conn, FakeTransport())
    assert game._place_named("Stall", near="Kesselhaven") is None and game._place_named("Stall", near="Beast Yard") == "beast_yard"


def test_a_move_to_the_german_name_goes_there_and_grows_no_twin(conn):
    put(conn, "sturmfels")
    transport = FakeTransport(story("Du gehst hinunter ans Wasser, der Nebel liegt still.", [{
        "type": "move", "to": "Seetor", "new_place": "Ein altes Tor über dem Wasser.", "near": None}]))
    teller(conn, transport).play("t1", "Ich gehe hinunter.")
    assert status(conn).location_id == "ferry_landing"


def test_nobody_wakes_into_the_curfew(conn):
    conn.execute("UPDATE campaign SET game_minutes = game_minutes + 240 WHERE campaign_id = ?", (CAMPAIGN,))
    done = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=models.Sleep(), content=CONTENT)
    minutes = next(e.minutes for e in done.effects if isinstance(e, models.AdvanceTime))
    start = conn.execute("SELECT game_minutes FROM campaign").fetchone()[0] + CONTENT.start_minute_of_day
    assert not schedule.curfew(CONTENT, (start + minutes) % 1440)


def test_the_codes_own_rolls_speak_german(conn):
    put(conn, "storm_hall")
    done = resolve.resolve(conn, campaign_id=CAMPAIGN, player_id=PLAYER, action=models.Move(destination_id="old_wing"), content=CONTENT)
    assert "überwinden" in done.effects[0].reason and "Get past" not in done.effects[0].reason


def test_words_are_found_in_another_form():
    assert recall.terms("Was war noch mal mit den verschwundenen Kristallen?") == ["verschwunden", "kristall"]
    assert recall.terms("Weißt du noch, was Ida gesagt hat?") == ["ida"]


def test_a_compound_is_found_by_its_first_word(conn):
    conn.execute("INSERT INTO recall (text, campaign_id, player_id, source, minutes, day) VALUES (?, ?, ?, 'note', 0, 1)",
                 ("Die Kristallkammer war offen, das Schloss zerkratzt.", CAMPAIGN, PLAYER))
    found = recall.recall(conn, CAMPAIGN, PLAYER, "Was war mit den Kristallen?", start_minute=0)
    assert [r.text for r in found] == ["Die Kristallkammer war offen, das Schloss zerkratzt."]


# --- the places' own names are German (decision 339) ---

ENGLISH = [english for english, german in setting.PLACE_NAMES.values() if english != german]


def test_the_storyteller_reads_no_english_place_name(conn):
    put(conn, "storm_hall")
    conn.execute("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, 'Storm Hall', 'Ein Tisch der Storm Hall wackelt.', 5)",
                 (CAMPAIGN,))  # from a save begun before
    transport = FakeTransport(story("Du setzt dich an den Tisch, und über dem Glasdach jagen die Wolken vorbei."))
    teller(conn, transport).play("t1", "Ich setze mich und denke an den Old Wing und die Crystal Vault.")
    read = "\n".join(message["content"] for message in transport.requests[0]["body"]["messages"])
    assert "Ein Tisch der Sturmhalle wackelt." in read and "denke an den Alter Flügel" in read
    assert [name for name in (*ENGLISH, "Hundred Steps", "Drowned Bell") if name in read and name != "The Tower"] == []


def test_older_moments_with_the_english_name_are_found(conn):
    conn.execute("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, 'Shingle Shore', 'Hier sank ein Boot.', 5)",
                 (CAMPAIGN,))
    assert places.lore_about(conn, CAMPAIGN, ["Kiesufer"]) == ["Shingle Shore: Hier sank ein Boot."]
    found = recall.recall(conn, CAMPAIGN, PLAYER, "Was war am Kiesufer?", start_minute=CONTENT.start_minute_of_day)
    assert any("Boot" in hit.text for hit in found)


def test_the_vault_takes_the_german_names_and_keeps_what_the_author_wrote(tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "LOOK_EVERY", 0)
    before = {key: place.model_copy(update={"name": setting.PLACE_NAMES[key][0]}) if key in setting.PLACE_NAMES else place
              for key, place in CONTENT.locations.items()}
    old = vault.Vault(tmp_path, CONTENT.model_copy(update={"locations": before}), SETTING.wiki_dir, SETTING.world)
    folder = old.root / "World" / "Places"
    hall, court = folder / "Storm Hall.md", folder / "Gate Court.md"
    hall.write_text(hall.read_text(encoding="utf-8") + "\nEin Tisch wackelt.\n", encoding="utf-8")
    court.rename(folder / "Innenhof der Raben.md")  # the author's own name
    person = old.root / "World" / "People" / "Konrad Asmus.md"  # edited, with a link to the old name
    person.write_text(person.read_text(encoding="utf-8") + "\nEr hinkt.\n", encoding="utf-8")
    assert "[[" in person.read_text(encoding="utf-8")
    box = vault.Vault(tmp_path, CONTENT, SETTING.wiki_dir, SETTING.world)
    content = box.world()[0]
    assert not hall.exists() and (folder / "Sturmhalle.md").exists() and not (folder / "Library.md").exists()
    assert content.locations["storm_hall"].name == "Sturmhalle" and "wackelt" in content.locations["storm_hall"].description
    assert content.locations["sturmfels"].name == "Innenhof der Raben" and content.locations["library"].name == "Bibliothek"
    homes = {member.npc_id: member.home for member in content.cast}
    assert homes == {member.npc_id: member.home for member in CONTENT.cast} and not box.world_problems.lines


# --- people's titles are German (decision 340) ---

@pytest.mark.parametrize("said, who", [
    ("Rektorin", "raabe"), ("Rector Raabe", "raabe"), ("Rector Mechthild Raabe", "raabe"), ("Bruder Hartig", "hartig"),
    ("Brother Hartig", "hartig"), ("Mother Holm", "holm"), ("Mutter Wiebke", "holm"), ("Mutter", None), ("Bruder", None),
])
def test_a_teacher_goes_by_the_german_title_and_the_older_one(said, who):
    assert changes.match(said, {member.npc_id: member.name for member in CONTENT.cast}) == who


@pytest.mark.parametrize("words, who", [
    ("Ich frage die Rektorin nach dem Kristall.", "Rektorin Mechthild Raabe"), ("Ich spreche mit meiner Mutter im Traum.", None),
    ("Ich frage mich, was mein Bruder macht.", None),
])
def test_the_rector_is_addressed_by_her_title_and_the_own_mother_is_nobody_here(conn, words, who):
    put(conn, "library")
    conn.execute("UPDATE npc SET location_id = 'storm_hall'")
    found = teller(conn, FakeTransport())._addressed(words)
    assert (found and found[0]) == who


def test_an_older_save_and_its_vault_take_the_german_titles(conn, tmp_path, monkeypatch):
    monkeypatch.setattr(vault, "LOOK_EVERY", 0)
    english = tuple(m.model_copy(update={"name": setting.CAST_NAMES[m.npc_id][0]}) for m in CONTENT.cast)
    old = vault.Vault(tmp_path, CONTENT.model_copy(update={"cast": english}), SETTING.wiki_dir, SETTING.world)
    note = old.root / "World" / "People" / "Mother Wiebke Holm.md"
    note.write_text(note.read_text(encoding="utf-8") + "\nSie hinkt.\n", encoding="utf-8")
    old.sync(conn, CAMPAIGN, old.world()[0])
    name = "SELECT name FROM npc WHERE campaign_id = ? AND npc_id = 'holm'"
    assert conn.execute(name, (CAMPAIGN,)).fetchone()[0] == "Mother Wiebke Holm"
    box = vault.Vault(tmp_path, CONTENT, SETTING.wiki_dir, SETTING.world)
    content = box.world()[0]
    box.sync(conn, CAMPAIGN, content)
    assert conn.execute(name, (CAMPAIGN,)).fetchone()[0] == "Mutter Wiebke Holm"
    assert not note.exists() and "hinkt" in {m.npc_id: m for m in content.cast}["holm"].description
    assert not box.world_problems.lines
    assert content.threads.keys() == CONTENT.threads.keys()
    cast = [m for m in content.cast]
    assert webview.dialogue_parts("[[Mother Wiebke Holm]]„Setz dich.“", cast) == [
        ("speech", "„Setz dich.“", ("holm", "Mutter Wiebke Holm"))]


def test_the_storyteller_reads_no_english_title():
    text = setting.german_names("Mother Holm lies to the Rector; Count Albrecht von Dornhagen pays; a mother and a brother wait.")
    assert text == "Mutter Holm lies to the Rektorin; Graf Albrecht von Dornhagen pays; a mother and a brother wait."


@pytest.mark.parametrize("with_vault", [True, False])
def test_the_start_gives_an_older_save_the_german_titles(tmp_path, with_vault):
    web.App(tmp_path, campaign_id=CAMPAIGN)
    with closing(db.connect(tmp_path / "spiel.db")) as save:
        save.execute("UPDATE npc SET name = 'Rector Mechthild Raabe' WHERE npc_id = 'raabe'")
        save.execute("UPDATE npc SET name = 'Anselm the Grey' WHERE npc_id = 'hartig'")
    web.App(tmp_path, campaign_id=CAMPAIGN, with_vault=with_vault)
    with closing(db.connect(tmp_path / "spiel.db")) as save:
        names = dict(save.execute("SELECT npc_id, name FROM npc").fetchall())
    assert names["raabe"] == "Rektorin Mechthild Raabe" and names["hartig"] == "Anselm the Grey"  # no written name: left alone
