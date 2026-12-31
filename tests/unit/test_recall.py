"""Recall of older moments (decision 283): the index follows its tables, the search keeps to what is not in view."""

from tests.helpers import add_campaign, add_player, CAMPAIGN, AS_BEFORE, PLAYER
from valar import db, recall
from valar.content import CONTENT

START = CONTENT.start_minute_of_day


def setup(conn):
    add_campaign(conn, CAMPAIGN)
    add_player(conn)


def exchange(conn, request_id, said, narration, player=PLAYER):
    return conn.execute(
        "INSERT INTO exchange (campaign_id, request_id, player_id, player_input, narration) VALUES (?, ?, ?, ?, ?)",
        (CAMPAIGN, request_id, player, said, narration)).lastrowid


def note(conn, text, player=PLAYER):
    return conn.execute("INSERT INTO fact (campaign_id, player_id, kind, text, subject, game_minutes)"
                        " VALUES (?, ?, 'fact', ?, '', 0)", (CAMPAIGN, player, text)).lastrowid


def find(conn, query, **kw):
    return recall.recall(conn, CAMPAIGN, PLAYER, query, start_minute=START, **kw)


def indexed(conn, source):
    return conn.execute("SELECT COUNT(*) FROM recall WHERE source = ?", (source,)).fetchone()[0]


def test_the_index_follows_its_tables(conn):
    setup(conn)
    ex = exchange(conn, "r1", "I climb the tower.", None)
    assert indexed(conn, "exchange") == 0  # no story yet
    conn.execute("UPDATE exchange SET narration = 'From the lighthouse you see the fleet.' WHERE exchange_id = ?", (ex,))
    assert [hit.ref for hit in find(conn, "lighthouse")] == [ex]
    conn.execute("UPDATE exchange SET narration = 'From the belfry you see the fleet.' WHERE exchange_id = ?", (ex,))
    assert find(conn, "lighthouse") == [] and find(conn, "belfry")  # an edited story is found as edited
    conn.execute("DELETE FROM exchange WHERE exchange_id = ?", (ex,))
    assert find(conn, "belfry") == [] and indexed(conn, "exchange") == 0  # taken back, forgotten
    fact = note(conn, "The ferryman owes Bram two silver.")
    assert find(conn, "ferryman")[0].source == "note"
    conn.execute("DELETE FROM fact WHERE fact_id = ?", (fact,))
    assert find(conn, "ferryman") == []


def test_a_day_summed_up_again_is_indexed_once(conn):
    setup(conn)
    for text in ("The character met the smith.", "The character met the smith and the miller."):
        conn.execute("INSERT OR REPLACE INTO day_summary (campaign_id, player_id, day, upto, text) VALUES (?, ?, 2, 9, ?)",
                     (CAMPAIGN, PLAYER, text))
    assert indexed(conn, "day") == 1
    assert "miller" in find(conn, "smith")[0].text


def test_words_are_found_by_their_stem_and_what_is_in_view_is_not_repeated(conn):
    setup(conn)
    old = exchange(conn, "r1", "I look at the beasts.", "Behind the stalls something breathes in the dark.")
    later = exchange(conn, "r2", "I go on.", "The yard is quiet.")
    note(conn, "Moorbeck buys too much meat for one stall.")
    hits = find(conn, "What is in the stall?")
    assert {h.source for h in hits} == {"exchange", "note"}
    assert all(h.source != "exchange" for h in find(conn, "stall", before_exchange=old))  # word for word in view
    assert [h.source for h in find(conn, "stall", seen="Fact: Moorbeck buys too much meat for one stall.")] == ["exchange"]
    assert all(h.source != "exchange" for h in find(conn, "stall", seen="Chronicle: Behind the stalls something breathes in the dark."))
    assert later  # not about the stall, never found
    assert all(h.ref != later for h in find(conn, "stall"))


def test_what_is_private_stays_with_its_character_and_talk_is_for_all(conn):
    setup(conn)
    add_player(conn, "other")
    note(conn, "The key to the cellar hangs behind the clock.", player="other")
    conn.execute("INSERT INTO talk (campaign_id, day, text) VALUES (?, 3, 'They say the cellar floods at night.')",
                 (CAMPAIGN,))
    hits = find(conn, "cellar")
    assert [h.source for h in hits] == ["talk"] and hits[0].day == 3


def test_filler_finds_nothing_and_query_syntax_is_harmless(conn):
    setup(conn)
    note(conn, "Near the well stands a crooked tree.")
    assert recall.terms("I go and look at it, yes?") == []
    assert find(conn, "I go and look at it.") == []
    assert find(conn, 'NEAR(" OR * well:tree "') and find(conn, "AND OR NOT") == []


def test_limit_and_budget(conn):
    setup(conn)
    for n in range(10):
        note(conn, f"Lantern number {n} was lit by a different hand than the others, careful and slow.")
    assert len(find(conn, "lantern")) == recall.RECALL_MAX
    assert len(find(conn, "lantern", budget=30)) == 1


def test_the_check_counts_a_scene_found_by_a_question(conn):
    import json

    from tests.helpers import FakeTransport, chat
    from valar import llm, recall_check
    from valar.gm import HISTORY_EXCHANGES

    setup(conn)
    exchange(conn, "r0", "I follow the smoke.", "Behind the bakehouse Wendel sleeps on the warm flour sacks.")
    for n in range(1, HISTORY_EXCHANGES + 1):
        exchange(conn, f"r{n}", "I wait.", "Rain.")
    transport = FakeTransport(chat(json.dumps({"plain": "Where did Wendel sleep?", "other": "Where does he rest at night?"})))
    settings = llm.ModelSettings(provider=(llm.ProviderSettings(name="frei", base_url="https://frei.example/v1",
                                                                model="m", key_env="FREI_KEY"),))
    client = llm.ModelClient(settings, llm.Ledger(conn), transport=transport, environ={"FREI_KEY": "k"})
    found = recall_check.measure(conn, client, CAMPAIGN, PLAYER, n=5)
    assert found["scenes"] == 1 and found["words:plain"] == 1 and found["words:other"] == 0  # words miss a paraphrase


def test_an_older_save_gets_its_index(db_path):
    conn = db.connect(db_path)
    db.init_schema(conn)
    setup(conn)
    for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'recall_%'").fetchall():
        conn.execute(f"DROP TRIGGER {name}")
    conn.execute("DROP TABLE recall")
    for column in ("role", "home", "circle", "edges", "state", "state_at"):  # schema 26 comes after (284), 31 (293), 32 (294)
        conn.execute(f"ALTER TABLE npc DROP COLUMN {column}")
    conn.execute("ALTER TABLE player DROP COLUMN gender")
    conn.execute("ALTER TABLE player DROP COLUMN away_pressed")
    conn.executescript(AS_BEFORE + "DROP TABLE body_condition; DROP TABLE deed;")
    note(conn, "The lantern of the north gate is cracked.")
    exchange(conn, "r1", "I ask about the gate.", "The north gate stays shut after dark.")
    conn.execute("ALTER TABLE npc DROP COLUMN origin")
    conn.execute("PRAGMA user_version = 24")
    conn.commit()
    db.init_schema(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert {h.source for h in find(conn, "north gate")} == {"note", "exchange"}
    conn.close()
