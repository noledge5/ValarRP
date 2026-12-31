"""Vectors for recall (decision 288): a ranking by meaning beside the words, optional and never in the way."""

import pytest

from tests.helpers import add_campaign, add_player, CAMPAIGN, FakeTransport, AS_BEFORE, PLAYER
from valar import llm, recall, vectors
from valar.content import CONTENT

START = CONTENT.start_minute_of_day
SYNONYMS = {"animal": "beast", "beast": "beast", "cat": "beast", "stables": "stall", "stable": "stall", "stall": "stall"}


def embedder(transport):
    return vectors.Embedder(llm.EmbeddingSettings(base_url="https://frei.example/v1", key_env="FREI_KEY"), "k", transport)


def note(conn, text):
    return conn.execute("INSERT INTO fact (campaign_id, player_id, kind, text, subject, game_minutes)"
                        " VALUES (?, ?, 'fact', ?, '', 0)", (CAMPAIGN, PLAYER, text)).lastrowid


@pytest.fixture
def world(conn):
    add_campaign(conn, CAMPAIGN)
    add_player(conn)
    note(conn, "Something with claws sleeps behind the bars of the dark stall.")
    note(conn, "Lene eats her porridge too fast.")
    return conn


def test_meaning_finds_what_the_words_miss(world):
    transport = FakeTransport()
    transport.synonyms = SYNONYMS
    found = embedder(transport)
    assert vectors.sync(world, found, CAMPAIGN) == 2
    asked = "Where was that big animal in the stables?"
    assert recall.recall(world, CAMPAIGN, PLAYER, asked, start_minute=START) == []  # no word in common
    ranked = vectors.rank(world, found, CAMPAIGN, PLAYER, asked)
    hits = recall.recall(world, CAMPAIGN, PLAYER, asked, start_minute=START, vector=ranked)
    assert [h.text for h in hits] == ["Something with claws sleeps behind the bars of the dark stall."]


def test_only_what_is_new_is_embedded_and_what_is_gone_or_changed_is_dropped(world):
    transport = FakeTransport()
    found = embedder(transport)
    vectors.sync(world, found, CAMPAIGN)
    assert vectors.sync(world, found, CAMPAIGN) == 0 and len(transport.embeddings) == 1
    gone = note(world, "The ferryman owes Bram two silver.")
    assert vectors.sync(world, found, CAMPAIGN) == 1
    world.execute("DELETE FROM fact WHERE fact_id = ?", (gone,))
    vectors.sync(world, found, CAMPAIGN)
    assert world.execute("SELECT COUNT(*) FROM recall_vec").fetchone()[0] == 2
    world.execute("UPDATE recall_vec SET crc = 0")  # as if the text had been edited since
    assert vectors.rank(world, found, CAMPAIGN, PLAYER, "porridge") == {}
    assert world.execute("SELECT COUNT(*) FROM recall_vec").fetchone()[0] < 2  # embedded again next time


def test_an_error_means_words_alone(world):
    transport = FakeTransport()
    transport.embedding_error = 500
    with pytest.raises(vectors.EmbedError):
        vectors.sync(world, embedder(transport), CAMPAIGN)
    assert recall.recall(world, CAMPAIGN, PLAYER, "porridge", start_minute=START)  # words still find it


def test_which_embedder(conn):
    settings = llm.ModelSettings(provider=(llm.ProviderSettings(name="frei", base_url="https://frei.example/v1",
                                                                model="m", key_env="FREI_KEY"),))
    client = llm.ModelClient(settings, llm.Ledger(conn), transport=FakeTransport(), environ={"FREI_KEY": "k"})
    assert vectors.embedder_for(client) is None  # no OpenRouter, no [embedding]: words alone
    routed = settings.model_copy(update={"provider": (settings.provider[0].model_copy(
        update={"base_url": "https://openrouter.ai/api/v1"}),)})
    client = llm.ModelClient(routed, llm.Ledger(conn), transport=FakeTransport(), environ={"FREI_KEY": "k"})
    assert vectors.embedder_for(client).settings.model == "openai/text-embedding-3-large"
    off = routed.model_copy(update={"embedding": llm.EmbeddingSettings(model="")})
    assert vectors.embedder_for(llm.ModelClient(off, llm.Ledger(conn), environ={"FREI_KEY": "k"})) is None


def test_vectors_of_another_model_go(world):  # decision 330
    found = embedder(FakeTransport())
    vectors.sync(world, found, CAMPAIGN)
    world.execute("INSERT INTO recall_vec SELECT record, piece, campaign_id, 'old@512', crc, vec FROM recall_vec")
    vectors.sync(world, found, CAMPAIGN)
    assert {row[0] for row in world.execute("SELECT DISTINCT model FROM recall_vec")} == {found.model}


def scene(conn, words, story):
    return conn.execute("INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration) VALUES (?, ?, ?, ?, ?)",
                        (CAMPAIGN, f"r{len(story)}", PLAYER, words, story)).lastrowid


def test_a_long_scene_is_found_and_shown_by_the_piece_that_was_meant(world):  # decision 331
    filler = "The rain runs down the high windows and nobody in the long hall says a word about it. "
    scene(world, "I sit down.", filler * 5 + "Ilse whispers that the claws of the beast behind the stall left marks on her arm. " + filler * 5)
    transport = FakeTransport()
    transport.synonyms = SYNONYMS
    found = embedder(transport)
    vectors.sync(world, found, CAMPAIGN)
    assert world.execute("SELECT MAX(piece) FROM recall_vec").fetchone()[0] >= 2
    asked = "marks animal arm Ilse"
    hits = recall.recall(world, CAMPAIGN, PLAYER, asked, start_minute=START, vector=vectors.rank(world, found, CAMPAIGN, PLAYER, asked))
    shown = next(hit.text for hit in hits if hit.source == "exchange")
    assert "Ilse whispers" in shown and shown.startswith("…") and shown.endswith("…") and len(shown) <= recall.WIDE + 2


@pytest.mark.parametrize("text", ["", "Short.", "One long sentence without an end " * 40, "A. " * 700, "Yes! " + "word " * 300 + "End."])
def test_pieces_lose_nothing(text):
    assert " ".join(" ".join(vectors.pieces(text)).split()) == " ".join(text.split())


def test_an_older_save_loses_its_vectors_and_nothing_else(world):  # decision 331
    from valar import db
    world.executescript(AS_BEFORE + "DROP TABLE recall_vec; CREATE TABLE recall_vec (record INTEGER NOT NULL, campaign_id TEXT NOT NULL,"
                        " model TEXT NOT NULL, crc INTEGER NOT NULL, vec BLOB NOT NULL, PRIMARY KEY (record, model)) STRICT;"
                        " ALTER TABLE npc DROP COLUMN origin; PRAGMA user_version = 36;")
    notes = world.execute("SELECT COUNT(*) FROM recall").fetchone()[0]
    db.init_schema(world)
    assert world.execute("SELECT COUNT(*) FROM recall").fetchone()[0] == notes
    assert vectors.sync(world, embedder(FakeTransport()), CAMPAIGN) == notes
