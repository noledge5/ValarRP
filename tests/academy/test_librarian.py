"""The librarian (decisions 370, 371 and 385): what the player's words wake of the sleeping world, and who knows it."""

from pathlib import Path

import pytest
import yaml

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import context, knowing, librarian, setting
from valar.content import CONTENT
from valar.wiki import Page, Wiki, default_wiki

WORLD = default_wiki()
TRIGGERS = yaml.safe_load((Path(__file__).parent / "triggers.yaml").read_text(encoding="utf-8"))


def brought(text, before=""):
    named = context.mentioned(WORLD, text) + context.mentioned(WORLD, text, lands=True)
    return {page.page_id for page in named} | {hit.page_id for hit in librarian.search(WORLD, text, before, named)}


def seen(conn, said, where="library", people=(), narration=""):
    conn.execute("UPDATE player SET location_id = ?", (where,))
    conn.execute("UPDATE npc SET location_id = 'dornwacht_dungeon'")
    for npc_id in people:
        conn.execute("UPDATE npc SET location_id = ? WHERE npc_id = ?", (where, npc_id))
    built = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input=said, narration=narration)
    return {item.key: item.text for item in built.items if item.section == "genannt"}


# --- the measure: a change of the search or of the entries may not fall below it ---


@pytest.mark.parametrize("kind, floor", [("named", 159), ("plain", 110), ("tie", 83)])
def test_everyday_sentences_wake_the_entry_they_mean(kind, floor):
    lost = [page_id for page_id, said in TRIGGERS["wake"].items() if page_id not in brought(said[kind])]
    assert len(TRIGGERS["wake"]) == 159
    assert 159 - len(lost) >= floor, lost


def test_ordinary_sentences_wake_nothing():
    loud = [said for said in TRIGGERS["quiet"] if librarian.search(WORLD, said)]
    assert len(TRIGGERS["quiet"]) > 170 and len(loud) <= 1, loud
    loud = [said for said in TRIGGERS["road"] if librarian.search(WORLD, said)]
    assert len(TRIGGERS["road"]) > 330 and len(loud) <= 27, loud


def test_the_sentences_of_the_bench_bring_only_what_they_are_about(conn):
    """Scenes of the author's own play (decision 292): with every word counting alike, one in four woke a desert or a raven."""
    from valar import bench
    for scene in bench.SCENES:
        for said in scene.inputs:
            found = [key for key in seen(conn, said) if key in WORLD.pages and key not in {page.page_id for page in
                     context.mentioned(WORLD, said) + context.mentioned(WORLD, said, lands=True)}]
            assert set(found) <= {"rauhenau"}, said


@pytest.mark.parametrize("said", ["I go to the Sealed Stacks.", "I buy Ida two honey sweets.", "I take the road to the town and ride all day.",
                                  "I skip Lifeflow and Healing and go down to the beast yard instead."])
def test_places_lessons_and_goods_of_the_day_wake_nothing(conn, said):
    assert not {key for key in seen(conn, said) if key in WORLD.pages}


def test_few_entries_come_and_only_such_as_exist():
    counts = [len(librarian.search(WORLD, text)) for said in TRIGGERS["wake"].values() for text in said.values()]
    assert max(counts) <= librarian.LIMIT and sum(counts) / len(counts) < 2.5
    assert set(setting.wakes()) <= set(WORLD.pages)
    data = setting.knowing()
    assert {*data["common"], *data["school"], *data["learned"]["pages"]} <= set(WORLD.pages)


# --- the lookup ---


@pytest.mark.parametrize("said, wakes", [
    ("Is there a war going on somewhere?", "fuersten"), ("What gods do people pray to here?", "church-of-the-first-storm"),
    ("Who actually rules here? There is no king, is there?", "the-diet"), ("I'd like to buy something against my cough.", "angelica"),
    ("I look for a book about snakes whose venom makes medicine.", "lance-viper")])
def test_questions_people_really_ask(said, wakes):
    assert wakes in brought(said)


@pytest.mark.parametrize("said, wakes", [
    ("I brew a draught against fever.", {"fever-bark", "stillwater"}), ("I brew a sleeping draught for Casimir.", {"dream-poppy", "bogberry"}),
    ("I look for something that stops bleeding.", {"bloodroot", "bark-lichen"}), ("I need a poison that nobody can taste.", {"crowfoot", "lance-viper"}),
    ("I brew a potion of invisibility from the venom of a snake from the south.", {"lance-viper"}),
    ("I brew a potion.", set()), ("I mix a love potion for Lene.", set())])  # nothing written: the storyteller's own
def test_whoever_brews_hears_what_grows_for_it(said, wakes):  # decision 392
    assert wakes <= brought(said) and (wakes or not brought(said))


def test_what_points_back_means_what_was_meant_before():
    before = "I look for a book about snakes whose venom makes medicine."
    assert brought("Where does it come from?", before) == {"lance-viper"} and brought("Where does it come from?") == set()
    assert brought("I sit down and eat.", before) == set()


def test_an_entry_of_the_authors_own_is_found_by_its_text(tmp_path):
    page = WORLD.pages["amber"]
    own = Page(page_id="moon-harp", path="x.md", type="Gegenstand", title="Moon harp", description="A harp strung with spider silk.",
               status="draft", game=page.game, body="Its music makes sleepwalkers of whoever listens.")
    world = Wiki({**WORLD.pages, "moon-harp": own})
    assert [hit.page_id for hit in librarian.search(world, "Whose music turns people into sleepwalkers?")] == ["moon-harp"]
    assert "moon-harp" not in {hit.page_id for hit in librarian.search(WORLD, "Whose music turns people into sleepwalkers?")}


def test_what_nobody_wrote_is_said_to_be_unwritten(conn):
    told = seen(conn, "I ask: \"What is the Order of the Pale Hand?\"")["missing"]
    assert told.startswith("Nothing is written about: Order of the Pale Hand.") and "lore change" in told
    for plain in ("I ask Weil about the exam.", "Who is that girl over there?", "What is wrong with you?", "I look for my shoes.",
                  "Tell me about the Thunder Mountains.", "I ask about Magister Weil.", "What is the Circle Cup?"):
        assert "missing" not in seen(conn, plain), plain


def test_nothing_else_of_the_world_comes_into_an_ordinary_turn(conn):
    built = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I sit down and start eating.")
    assert {item.key for item in built.items if item.section == "ort" and item.key in WORLD.pages} == {"sturmfels"}
    assert {item.section for item in built.items if item.key in WORLD.pages} <= {"ort", "vorkommen"}  # the place and what grows there
    assert context.LIBRARY not in built.render()


# --- who knows it (371) ---


def who(conn, page_id, *npc_ids):
    people = knowing.people(conn, CAMPAIGN, npc_ids, WORLD, CONTENT)
    return [knowing.knows(CAMPAIGN, person, WORLD.pages[page_id], WORLD, CONTENT) for person in people]


def test_everybody_written_comes_from_somewhere(conn):
    for person in knowing.people(conn, CAMPAIGN, [m.npc_id for m in CONTENT.cast], WORLD, CONTENT):
        member = next(m for m in CONTENT.cast if m.npc_id == person.npc_id)
        assert member.origin and knowing._come_from(member.origin, WORLD, CONTENT), person.name


def test_origin_home_and_learning_decide_who_knows(conn):
    assert who(conn, "velm", "weil") == ["knows"]  # comes from there
    assert who(conn, "salt-crane", "weil") == ["knows"]  # lives where he comes from
    assert who(conn, "lance-viper", "moorbeck") == ["knows"]  # Beast Lore 75, wherever it lives
    assert who(conn, "skarn", "raabe") == ["knows"]  # history of the realms
    assert who(conn, "mist-light", "harms") == ["knows"]  # a day's walk from her inn
    assert who(conn, "the-storms", "pfaff") == ["knows"]  # everybody does
    assert "knows" not in who(conn, "lance-viper", "raabe", "pfaff", "grimm", "harms", "vossberg")


def test_hearsay_is_settled_once_and_some_of_it_is_false(conn):
    people = knowing.people(conn, CAMPAIGN, [m.npc_id for m in CONTENT.cast], WORLD, CONTENT)
    all_of_it = [knowing.knows(CAMPAIGN, person, page, WORLD, CONTENT) for person in people for page in WORLD.pages.values()]
    assert all_of_it == [knowing.knows(CAMPAIGN, person, page, WORLD, CONTENT) for person in people for page in WORLD.pages.values()]
    hearsay = all_of_it.count("heard") + all_of_it.count("wrong")
    assert all_of_it.count("no") > 400 and 0.15 < all_of_it.count("wrong") / hearsay < 0.4


def test_everybody_has_at_least_heard_the_name_of_a_land(conn):
    lands = [page.page_id for page in WORLD.pages.values() if knowing._a_land(page)]
    assert len(lands) > 40
    for page_id in lands:
        assert "no" not in who(conn, page_id, "eck", "pfaff", "grimm", "harms"), page_id
    assert who(conn, "grass-steppe", "moorbeck") != ["no"]


def test_a_land_comes_with_what_lives_there(conn):
    told = seen(conn, "I look for a book about beasts of the grass steppe and read in it.")
    assert "Beasts there: " in told["grass-steppe"] and "Saiga" in told["grass-steppe"] and "Plants there: " in told["grass-steppe"]


def test_an_entry_says_what_it_is_and_where_it_is_found(conn):
    told = seen(conn, "I ask Moorbeck which snake in the south has the most dangerous bite.", "beast_yard", ("moorbeck",))["lance-viper"]
    assert flat(WORLD.pages["lance-viper"].description) in flat(told) and "Found in: " in told and "Southlands" in told


def flat(text):
    return " ".join(text.split())


def test_a_game_begun_before_origins_still_knows_where_people_come_from(conn):
    conn.execute("UPDATE npc SET origin = ''")
    conn.execute("UPDATE player SET location_id = 'library'")
    conn.execute("UPDATE npc SET location_id = 'library' WHERE npc_id = 'weil'")
    built = context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I read.")
    assert " From Velm." in built.render() and who(conn, "velm", "weil") == ["knows"]


def test_a_person_met_in_play_knows_their_own_country(conn):
    conn.execute("INSERT INTO npc (campaign_id, npc_id, template_id, name, description, location_id, origin)"
                 " VALUES (?, 'ameth', 'villager', 'Sehra', 'A physician', 'kesselhaven_inn', 'a village in the Southlands')", (CAMPAIGN,))
    assert who(conn, "lance-viper", "ameth") == ["knows"] and who(conn, "skarn", "ameth") != ["knows"]


def test_the_storyteller_reads_who_there_can_speak_of_it(conn):
    told = seen(conn, "I ask Moorbeck about the snakes of the south whose venom makes medicine.", "beast_yard", ("moorbeck", "grimm", "pfaff"))
    line = told["lance-viper"].splitlines()[-1]
    assert line.endswith("]") and "[Knows it: " in line and "Moorbeck" in line.split("Knows it: ")[1].split(";")[0]
    assert "Grimm" in line and "Pfaff" in line
    alone = seen(conn, "I look for a book about snakes whose venom makes medicine.")
    assert "[" not in alone["lance-viper"]


def test_a_crowd_is_told_in_few_words():
    told = [(f"P{n}", "knows" if n < 6 else "no") for n in range(20)]
    assert knowing.line(told) == "[Knows it: P0, P1, P2, P3 and others; The others here: little or nothing]"
    assert knowing.line([("A", "knows"), ("B", "knows")]) == "[Everybody here knows it]" and knowing.line([]) == ""
    assert knowing.line([("A", "wrong"), ("B", "no")]) == "[Hearsay, false in one thing: A; Never heard of it: B]"


def test_the_heading_can_be_reworded_but_stays_findable():
    from valar import engine
    text = engine._texts()["prompt.library"]
    assert text.check(context.LIBRARY) is None and text.check("From the library (true)") is None
    assert text.check("From the library\n# People") and text.check("Entries") and text.check(" ")


def test_looking_things_up_writes_nothing(conn):
    before = conn.total_changes
    context.build_context(conn, campaign_id=CAMPAIGN, player_id=PLAYER, player_input="I ask about Skarn and its longships.")
    assert conn.total_changes == before


def test_the_turn_carries_the_entry_to_the_storyteller(conn):
    transport = FakeTransport(story("Weil closes the book."))
    teller(conn, transport).play("t1", "I look for a book about snakes whose venom makes medicine.")
    sent = "\n".join(str(message["content"]) for request in transport.requests for message in request["body"]["messages"])
    assert "# From the library (true" in sent and "Lance viper" in sent and "# References" not in sent
