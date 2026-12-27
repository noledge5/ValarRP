"""Step 2b: game master loop against a fake, without the net (decisions 158 to 166).

The numbers follow the README. Test data: Sturmhagen points to the test village of the test wiki; the village has a
hidden level of knowledge (perception, DC 12) the character does not see without a roll. Call A chooses the action,
call B tells the result.
"""

import io
import json
import random
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.helpers import (
    CAMPAIGN,
    PLAYER,
    TEST_WIKI,
    FakeTransport,
    add_campaign,
    add_player,
    chat,
    content_pointing_to,
    dump_state,
    location,
    money,
    submit,
    turn_count,
    write_wiki,
)
from valar import cli, context, gm, llm, queries, wiki
from valar.content import BOOMTOWN, GUILD_HALL
from valar.models import Move, RecordFact
from valar.turns import RequestIdConflict

CONTENT = content_pointing_to(boomtown="testdorf", crystal_field="anderswo")
SECRET = "Unter der Brücke liegt ein Versteck."
SETTINGS = llm.ModelSettings(provider=(llm.ProviderSettings(name="frei", base_url="https://frei.example/v1", model="m", key_env="FREI_KEY"),))
TO_TOWN = {"type": "move", "destination_id": BOOMTOWN}
TO_HALL = {"type": "move", "destination_id": GUILD_HALL}


@pytest.fixture
def test_wiki(tmp_path: Path) -> wiki.Wiki:
    write_wiki(tmp_path / "w", TEST_WIKI)
    return wiki.load(tmp_path / "w")


@pytest.fixture
def scene(conn):
    add_campaign(conn, CAMPAIGN)
    add_player(conn, PLAYER, location_id=GUILD_HALL)


def master(conn, test_wiki, transport: FakeTransport) -> gm.GameMaster:
    client = llm.ModelClient(
        SETTINGS, llm.Ledger(conn), transport=transport, environ={"FREI_KEY": "k"}, now=lambda: datetime(2026, 10, 22, tzinfo=UTC)
    )
    return gm.GameMaster(conn, client, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT, wiki=test_wiki)


def decide(action: dict):
    return chat(json.dumps({"action": action}))


def tell(text: str = "Der Schlamm schmatzt unter deinen Stiefeln.", notes: list[dict] = ()):
    return chat(json.dumps({"text": text, "notes": list(notes)}))


def game_state(conn) -> dict:
    return {t: rows for t, rows in dump_state(conn).items() if t not in ("model_call", "sqlite_sequence")}


def exchange(conn, request_id: str):
    return conn.execute("SELECT * FROM exchange WHERE request_id = ?", (request_id,)).fetchone()


def user_message(transport: FakeTransport, call: int) -> str:
    return transport.requests[call]["body"]["messages"][1]["content"]


def user_message_last(transport: FakeTransport) -> str:
    return transport.requests[-1]["body"]["messages"][-1]["content"]


def action_schema(transport: FakeTransport, call: int) -> dict:
    return transport.requests[call]["body"]["response_format"]["json_schema"]["schema"]


# --- 1: one turn with the fake: action, resolution, narration ---


def test_1_one_turn_action_resolution_narration(conn, scene, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du trittst hinaus in den Schlamm."))

    result = master(conn, test_wiki, transport).play("r1", "Ich gehe hinaus nach Sturmhagen.")

    assert result.narration == "Du trittst hinaus in den Schlamm."
    assert (result.turn.request_id, result.turn.status) == ("r1/a", "accepted")
    assert location(conn) == BOOMTOWN
    assert len(transport.requests) == 2
    assert "# Task A" in user_message(transport, 0) and "# Task B" in user_message(transport, 1)
    assert "By the code the character is here now: Zunfthaus." in user_message(transport, 0)  # decision 222
    assert "Chosen action: go to Sturmhagen\nArrived: Sturmhagen\nTook 5 min." in user_message(transport, 1)
    row = exchange(conn, "r1")
    assert (row["player_input"], row["turn_request_id"], row["narration"], row["chronicle"]) == (
        "Ich gehe hinaus nach Sturmhagen.", "r1/a", "Du trittst hinaus in den Schlamm.", "Day 1, 08:05: go to Sturmhagen"
    )


def test_1_every_call_starts_with_the_frame_prompt(conn, scene, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell())
    master(conn, test_wiki, transport).play("r1", "Los.")

    prompt = gm.load_prompt()
    assert context.estimate_tokens(prompt) <= gm.PROMPT_BUDGET
    assert all(r["body"]["messages"][0] == {"role": "system", "content": prompt} for r in transport.requests)
    assert "violence" in prompt and "Sex you only hint at" in prompt


def test_1_narrate_needs_one_call_and_its_notes_become_turns(conn, scene, test_wiki):
    note = {"kind": "rumor", "text": "Im Moor soll ein Irrlicht tanzen.", "subject": "Moor"}
    transport = FakeTransport(decide({"type": "narrate", "text": "Der Zunftmeister brummt.", "notes": [note]}))

    result = master(conn, test_wiki, transport).play("r1", "Ich frage den Zunftmeister nach Neuigkeiten.")

    assert (result.narration, result.turn) == ("Der Zunftmeister brummt.", None)
    assert len(transport.requests) == 1
    assert [n.request_id for n in result.notes] == ["r1/n1"]
    assert [tuple(r) for r in conn.execute("SELECT kind, text, subject FROM fact")] == [("rumor", note["text"], "Moor")]
    assert exchange(conn, "r1")["chronicle"] is None


def test_1_a_check_is_announced_and_the_player_rolls(conn, scene, test_wiki):
    attempt = {"type": "attempt", "skill_id": "SKILL-101", "difficulty": "DIFF-03", "duration": "hour", "reason": "Tür aufbrechen"}
    note = {"kind": "fact", "text": "Die Tür ist alt."}
    transport = FakeTransport(
        decide(attempt),
        decide({"type": "narrate", "text": "Die Tür knarrt.", "notes": []}),
        tell("Das Holz gibt nach.", [note]),
    )
    game_master = master(conn, test_wiki, transport)

    opened = game_master.play("r1", "Ich breche die Tür auf.")
    assert opened.turn.status == "awaiting_roll" and opened.notes == ()
    # Before the roll the code narrates (decision 233): no call B, nothing about the outcome
    assert len(transport.requests) == 1 and opened.narration == "You set out to: Tür aufbrechen. Now the die decides."

    game_master.play("r2", "Ich warte noch.")  # while a roll is open the model can only narrate
    assert action_schema(transport, 1)["properties"]["action"]["properties"]["type"]["enum"] == ["narrate"]

    rolled = game_master.roll("r3", 15)
    assert len(transport.requests) == 3  # the roll needs call B alone
    assert rolled.turn.check.outcome == "success"
    told = user_message(transport, 2)
    assert "Roll for: Tür aufbrechen. Tell the run-up and the outcome together." in told
    assert "Roll: d20 15 +0 = 15 against DC 12: success" in told
    assert exchange(conn, "r3")["chronicle"] == "Day 1, 09:00: roll entered: 15 → success"
    assert conn.execute("SELECT count(*) FROM fact").fetchone()[0] == 1  # the note comes after the roll


def test_1_a_roll_without_open_check_is_rejected_without_narration(conn, scene, test_wiki):
    transport = FakeTransport()
    result = master(conn, test_wiki, transport).roll("r1", 12)
    assert (result.turn.reject_code, result.narration, transport.requests) == ("no_open_roll", None, [])


def test_1_a_rejected_action_is_narrated_and_changes_nothing(conn, scene, test_wiki):
    important = {"type": "meet_npc", "template_id": "koehler", "name": "Graf Kuno von Testhausen", "description": "Ein Graf"}
    transport = FakeTransport(decide(important), tell("Der Mann winkt ab."))
    before = game_state(conn)

    result = master(conn, test_wiki, transport).play("r1", "Ich spreche den Grafen an.")

    assert result.turn.reject_code == "important_figure"
    assert "Rejected:" in user_message(transport, 1)
    after = game_state(conn)
    assert {t: rows for t, rows in after.items() if t not in ("turn", "exchange")} == {
        t: rows for t, rows in before.items() if t not in ("turn", "exchange")
    }
    assert exchange(conn, "r1")["chronicle"] is None


def test_1_stale_revision_is_resubmitted_once_without_the_model(conn, scene, test_wiki):
    add_player(conn, "player-2")

    def other_player_moves_first():
        submit(conn, "x1", 0, player_id="player-2", action=RecordFact(text="Fremde Notiz"), content=CONTENT, wiki=test_wiki)
        return decide(TO_TOWN)

    transport = FakeTransport(other_player_moves_first, tell())
    result = master(conn, test_wiki, transport).play("r1", "Ich gehe.")

    assert result.turn.request_id == "r1/a2" and result.turn.status == "accepted"
    assert conn.execute("SELECT reject_code FROM turn WHERE request_id = 'r1/a'").fetchone()[0] == "stale_revision"
    assert len(transport.requests) == 2 and location(conn) == BOOMTOWN


# --- 2: the model sets no hard values ---


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "gather", "page_id": "sumpfkraut", "quantity": 99},  # Zusatzfeld
        {"type": "move", "destination_id": "crystal_field"},  # no way there: not in the list
        {"type": "record_fact", "text": "x"},  # notes only with the narration
        {"type": "submit_roll", "value": 20},  # the player does the rolling
        {"type": "meet_npc", "template_id": "graf-test", "name": "X", "description": "Y"},  # no NPC template
    ],
)
def test_2_an_action_outside_the_offer_is_an_invalid_answer(conn, scene, test_wiki, bad):
    transport = FakeTransport(decide(bad), decide({"type": "sleep"}), tell())
    result = master(conn, test_wiki, transport).play("r1", "Ich tu was.")
    assert result.turn.effects[-1].type == "rest" and len(transport.requests) == 3
    assert "does not fit the schema" in transport.requests[1]["body"]["messages"][-1]["content"]


def test_2_the_narration_cannot_carry_hard_values(conn, scene, test_wiki):
    claims = chat(json.dumps({"text": "Du findest 100 Gulden.", "notes": [], "money_pennies": 10000}))
    transport = FakeTransport(decide(TO_TOWN), claims, tell("Du findest 100 Gulden."))

    result = master(conn, test_wiki, transport).play("r1", "Ich suche Gold.")

    assert len(transport.requests) == 3  # extra field: one retry
    assert result.narration == "Du findest 100 Gulden." and money(conn) == 30  # only told, nothing booked
    assert "money_pennies" not in gm.NARRATION.json_schema()["properties"]


def test_2_at_most_two_notes(conn, scene, test_wiki):
    three = [{"kind": "fact", "text": f"Notiz {n}"} for n in range(3)]
    transport = FakeTransport(decide(TO_TOWN), tell("A", three), tell("B", three[:2]))
    result = master(conn, test_wiki, transport).play("r1", "Los.")
    assert result.narration == "B" and len(result.notes) == 2


def test_2_a_note_the_core_rejects_falls_away_alone(conn, scene, test_wiki):
    notes = [{"kind": "fact", "text": "Von Unbekannt", "source_npc_id": "niemand"}, {"kind": "fact", "text": "Gilt"}]
    transport = FakeTransport(decide(TO_TOWN), tell("Text", notes))
    result = master(conn, test_wiki, transport).play("r1", "Los.")
    assert [n.request_id for n in result.notes] == ["r1/n2"]
    assert [tuple(r) for r in conn.execute("SELECT text FROM fact")] == [("Gilt",)]


def test_2_a_failed_choice_changes_nothing(conn, scene, test_wiki):
    transport = FakeTransport(chat("Ich gehe nach Sturmhagen."), chat("{}"))
    before = game_state(conn)
    with pytest.raises(llm.ModelError):
        master(conn, test_wiki, transport).play("r1", "Los.")
    assert game_state(conn) == before


def test_2_targets_are_fixed_lists_from_the_state(conn, scene, test_wiki):
    meet = {"type": "meet_npc", "template_id": "koehler", "name": "Hanne Ruß", "description": "Rußige Hände"}
    transport = FakeTransport(decide(meet), tell(), decide({"type": "talk", "npc_id": "hanne-russ"}), tell())
    game_master = master(conn, test_wiki, transport)
    game_master.play("r1", "Ich spreche die Köhlerin an.")

    game_master.play("r2", "Ich rede weiter mit Hanne.")

    # The schema goes out flattened (llm.provider_schema): one branch in anyOf per action, targets as enum.
    variants = {v["properties"]["type"]["enum"][0]: v for v in action_schema(transport, 2)["properties"]["action"]["anyOf"]}

    def allowed(action: str, field: str) -> list[str]:
        return variants[action]["properties"][field]["enum"]

    assert allowed("talk", "npc_id") == allowed("contest", "npc_id") == ["hanne-russ"]
    assert allowed("move", "destination_id") == [BOOMTOWN]
    assert "SKILL-201" in allowed("contest", "skill_id") and "SKILL-202" not in allowed("contest", "skill_id")
    assert "record_fact" not in variants and "submit_roll" not in variants
    assert "  npc_id: hanne-russ = Hanne Ruß" in user_message(transport, 2)
    assert "NPC IDs here: hanne-russ" in user_message(transport, 3)


def test_2_control_characters_from_the_model_are_removed(conn, scene, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell("Du gehst.\x1b[2J\nWeiter\u202e.", [{"kind": "fact", "text": "A\x07B"}]))
    result = master(conn, test_wiki, transport).play("r1", "Los.")
    assert result.narration == "Du gehst.[2J\nWeiter." and exchange(conn, "r1")["narration"] == result.narration
    assert [tuple(r) for r in conn.execute("SELECT text FROM fact")] == [("AB",)]


# --- 3: the model gets only knowledge the character has ---


def test_3_a_hidden_stage_reaches_the_model_only_once_learned(conn, scene, test_wiki):
    transport = FakeTransport(
        decide(TO_TOWN), tell(),
        decide({"type": "examine", "page_id": "testdorf"}),
        tell("Da!"),
    )
    game_master = master(conn, test_wiki, transport)
    game_master.play("r1", "Ich gehe hinaus.")
    game_master.play("r2", "Ich suche das Dorf ab.")
    assert all(SECRET not in text for text in transport.prompts())

    game_master.roll("r3", 20)
    assert f"The character learns about testdorf: {SECRET}" in user_message(transport, 3)


def test_3_npc_values_stay_hidden(conn, scene, test_wiki):
    meet = {"type": "meet_npc", "template_id": "koehler", "name": "Hanne Ruß", "description": "Rußige Hände"}
    transport = FakeTransport(decide(meet), tell("Eine Frau mit rußigen Händen nickt dir zu."))

    master(conn, test_wiki, transport).play("r1", "Ich spreche die Köhlerin an.")

    result = user_message(transport, 1).split("# The code's result\n")[1].split("\n\n")[0]
    assert result.splitlines() == [
        "Chosen action: speak to a new NPC: Hanne Ruß",
        "New: Hanne Ruß (Köhler), Rußige Hände",
        "Took 10 min. Now: Day 1, 08:10",
    ]


# --- 4: a repeated request_id does not call the model again ---


def test_4_a_repeated_request_id_replays_without_the_model(conn, scene, test_wiki):
    note = {"kind": "fact", "text": "Merken."}
    first = master(conn, test_wiki, FakeTransport(decide(TO_TOWN), tell("Hinaus.", [note]))).play("r1", "Ich gehe.")
    before = dump_state(conn)

    again = master(conn, test_wiki, FakeTransport()).play("r1", "Ich gehe.")

    assert again.replayed and (again.narration, again.turn.revision) == (first.narration, first.turn.revision)
    assert [n.request_id for n in again.notes] == ["r1/n1"]
    assert dump_state(conn) == before
    with pytest.raises(RequestIdConflict):
        master(conn, test_wiki, FakeTransport()).play("r1", "Ich gehe woandershin.")


def test_4_a_failed_narration_is_fetched_later_without_repeating_the_action(conn, scene, test_wiki):
    broken = llm.HttpResponse(500, b"")
    result = master(conn, test_wiki, FakeTransport(decide(TO_TOWN), broken)).play("r1", "Ich gehe.")
    assert result.narration is None and result.error.code == "provider_error"
    assert location(conn) == BOOMTOWN and exchange(conn, "r1")["narration"] is None
    turns = turn_count(conn)

    transport = FakeTransport(tell("Nachgeholt."))
    again = master(conn, test_wiki, transport).play("r1", "Ich gehe.")

    assert again.narration == "Nachgeholt." and len(transport.requests) == 1
    assert turn_count(conn) == turns and location(conn) == BOOMTOWN
    assert exchange(conn, "r1")["narration"] == "Nachgeholt."


def test_4_after_a_crash_between_turn_and_exchange_the_action_stands(conn, scene, test_wiki):
    submit(conn, "r1/a", 0, action=Move(destination_id=BOOMTOWN), content=CONTENT, wiki=test_wiki)
    transport = FakeTransport(tell("Weiter."))

    result = master(conn, test_wiki, transport).play("r1", "Ich gehe.")

    assert len(transport.requests) == 1 and "# Task B" in user_message(transport, 0)
    assert result.turn.replayed and turn_count(conn) == 1


def test_4_a_repeated_roll_replays(conn, scene, test_wiki):
    attempt = {"type": "attempt", "skill_id": "SKILL-101", "difficulty": "DIFF-03", "duration": "moment", "reason": "x"}
    game_master = master(conn, test_wiki, FakeTransport(decide(attempt), tell("Geschafft.")))
    game_master.play("r1", "Ich versuche es.")
    game_master.roll("r2", 18)
    before = dump_state(conn)
    again = master(conn, test_wiki, FakeTransport()).roll("r2", 18)
    assert again.replayed and again.narration == "Geschafft." and dump_state(conn) == before


# --- memory (decisions 158 and 161) ---


def walk(conn, test_wiki, count: int, narration: str = "Unterwegs.") -> FakeTransport:
    """`count` turns to and fro between guild hall and Sturmhagen."""
    for n in range(count):
        transport = FakeTransport(decide(TO_TOWN if n % 2 == 0 else TO_HALL), tell(narration))
        master(conn, test_wiki, transport).play(f"w{n}", f"Gang {n}")
    return transport


def test_memory_last_six_exchanges_verbatim_older_ones_as_chronicle(conn, scene, test_wiki):
    walk(conn, test_wiki, 8)
    transport = FakeTransport(decide({"type": "sleep"}), tell())

    master(conn, test_wiki, transport).play("r9", "Ich schlafe.")

    message = user_message(transport, 0)
    assert message.count("Player: Gang") == 6 and "Player: Gang 2\n" in message and "Gang 1\n" not in message
    chronicle = message.split("# Chronicle\n")[1].split("\n\n")[0].splitlines()
    assert chronicle == ["- Day 1, 08:05: go to Sturmhagen", "- Day 1, 08:10: go to Zunfthaus"]
    manifest = json.loads(conn.execute("SELECT context_json FROM turn WHERE request_id = 'r9/a'").fetchone()[0])
    assert (manifest["history"], manifest["chronicle"]) == (6, 2)


def test_memory_long_narrations_respect_the_history_budget(conn, scene, test_wiki):
    walk(conn, test_wiki, 4, narration="x" * gm.NARRATION_CHARS)  # about 500 tokens each
    transport = FakeTransport(decide({"type": "sleep"}), tell())

    master(conn, test_wiki, transport).play("r9", "Ich schlafe.")

    message = user_message(transport, 0)
    history = message.split("# So far\n")[1].split("\n\n# State")[0]
    assert message.count("Player: Gang") == 2 and context.estimate_tokens(history) <= gm.HISTORY_BUDGET
    assert message.count("- Day 1") == 2


def test_memory_the_chronicle_has_a_budget_newest_kept(conn, scene, test_wiki):
    walk(conn, test_wiki, 50)
    transport = FakeTransport(decide({"type": "sleep"}), tell())

    master(conn, test_wiki, transport).play("r", "Ich schlafe.")

    chronicle = user_message(transport, 0).split("# Chronicle\n")[1].split("\n\n")[0]
    assert context.estimate_tokens(chronicle) <= gm.CHRONICLE_BUDGET + 30  # lines counted without “- ”
    lines = chronicle.splitlines()
    assert lines[-1] == "- Day 1, 11:40: go to Zunfthaus"  # walk 43, the newest before the six word for word
    assert "- Day 1, 08:05: go to Sturmhagen" not in lines  # the oldest are dropped
    assert "Player: Gang 44" in user_message(transport, 0) and "Player: Gang 43" not in user_message(transport, 0)


def test_memory_long_or_empty_input_is_refused_without_a_call(conn, scene, test_wiki):
    transport = FakeTransport()
    for text in ("x" * (gm.MAX_INPUT_CHARS + 1), "   "):
        with pytest.raises(gm.InputTooLong):
            master(conn, test_wiki, transport).play("r1", text)
    assert transport.requests == [] and exchange(conn, "r1") is None


# --- command line with a game master ---


# --- playtest 26.10.2026: new people, notes after a failure, opening (decisions 217 to 219) ---

KOEHLER = {
    "template_id": "koehler", "name": "Hanne Ruß", "description": "Rußgeschwärzt und misstrauisch.",
    "wants": "Ihre Kohle teuer verkaufen.", "fears": "Den nächsten Waldbrand.",  # decision 197
}


def tell_with(text: str, *, notes: list[dict] = (), npcs: list[dict] = ()):
    return chat(json.dumps({"text": text, "notes": list(notes), "npcs": list(npcs)}))


def game_minutes(conn) -> int:
    return conn.execute("SELECT game_minutes FROM campaign").fetchone()[0]


def test_new_people_in_the_narration_become_npcs_without_time(conn, scene, test_wiki):
    note = {"kind": "fact", "text": "Hanne verkauft Holzkohle.", "source_npc_id": "Hanne Ruß"}  # Name statt ID
    narrate = {"type": "narrate", "text": "Eine Köhlerin tritt ein.", "notes": [note], "npcs": [KOEHLER]}
    transport = FakeTransport(decide(narrate))

    result = master(conn, test_wiki, transport).play("r1", "Ich sehe mich um.")

    assert [n.request_id for n in result.npcs] == ["r1/p1"]
    assert tuple(conn.execute("SELECT npc_id, name, location_id FROM npc").fetchone()) == ("hanne-russ", "Hanne Ruß", GUILD_HALL)
    assert [r[0] for r in conn.execute("SELECT source_npc_id FROM fact")] == ["hanne-russ"]
    assert game_minutes(conn) == 0
    replay = master(conn, test_wiki, FakeTransport()).play("r1", "Ich sehe mich um.")
    assert [n.request_id for n in replay.npcs] == ["r1/p1"]


def test_a_person_with_an_unknown_template_falls_away_alone(conn, scene, test_wiki):
    dragon = KOEHLER | {"template_id": "drache"}
    transport = FakeTransport(decide(TO_TOWN), tell_with("Ein Drache?", npcs=[dragon]))

    result = master(conn, test_wiki, transport).play("r1", "Ich gehe hinaus.")

    assert (result.narration, result.npcs, location(conn)) == ("Ein Drache?", (), BOOMTOWN)
    assert "Templates for npcs: koehler = Köhler" in user_message(transport, 1)


def test_no_notes_after_a_failed_check(conn, scene, test_wiki):
    attempt = {"type": "attempt", "skill_id": "SKILL-405", "difficulty": "DIFF-03", "duration": "moment", "reason": "lauschen"}
    rumor = {"kind": "rumor", "text": "Die Wachen schlafen."}
    transport = FakeTransport(decide(attempt), tell_with("Nur Gemurmel.", notes=[rumor]))
    game_master = master(conn, test_wiki, transport)

    game_master.play("r1", "Ich lausche.")
    result = game_master.roll("r2", 3)

    assert result.turn.check.outcome == "failure" and result.notes == ()
    assert conn.execute("SELECT count(*) FROM fact").fetchone()[0] == 0
    assert "The character learns and gains nothing from it; no notes." in user_message(transport, 1)


def test_the_opening_tells_a_scene_from_what_occurs_here(conn, test_wiki):
    add_campaign(conn, CAMPAIGN)
    add_player(conn, PLAYER, location_id="crystal_field")  # elsewhere lies in the forest: the charcoal burner occurs there
    transport = FakeTransport(tell_with("Eine Köhlerin packt dich am Ärmel: „Hilf mir!“", npcs=[KOEHLER]))
    before = game_state(conn)

    result = master(conn, test_wiki, transport).opening("e1", random.Random(1))

    assert (result.narration, result.turn) == ("Eine Köhlerin packt dich am Ärmel: „Hilf mir!“", None)
    assert [n.request_id for n in result.npcs] == ["e1/p1"]
    assert "# Task: opening" in user_message(transport, 0) and "Open around: Köhler" in user_message(transport, 0)
    assert "The scene is set exactly here: Glasgrund, not outside it" in user_message(transport, 0)
    assert exchange(conn, "e1")["player_input"] == gm.OPENING_INPUT
    assert game_minutes(conn) == 0 and game_state(conn)["npc"] != before["npc"]
    assert master(conn, test_wiki, FakeTransport()).opening("e1").replayed


def test_a_payment_is_a_turn_and_the_narration_hears_the_amount(conn, scene, test_wiki):
    """Playtest: “the landlord takes the Groschen”, and the money stayed the same (decision 220)."""
    pay = {"type": "give_money", "pennies": 10, "npc_id": None, "reason": "ein Bett"}
    transport = FakeTransport(decide(pay), tell("Der Wirt nimmt den Groschen."))
    before = money(conn)

    master(conn, test_wiki, transport).play("r1", "Ich zahle einen Groschen fürs Bett.")

    assert money(conn) == before - 10
    assert "Paid: 1 Groschen" in user_message(transport, 1)
    assert "- give_money: give money or pay" in user_message(transport, 0)


# --- several steps per turn (decision 225) ---

TO_FIELD = {"type": "move", "destination_id": "crystal_field"}


def decide_steps(action: dict, *then: dict):
    return chat(json.dumps({"action": action, "then": list(then)}))


def test_several_steps_run_in_order_and_are_narrated_together(conn, scene, test_wiki):
    """Playtest: “from the tavern to the Glasgrund” led only one place far; now it goes on through Sturmhagen."""
    transport = FakeTransport(decide_steps(TO_TOWN, TO_FIELD), tell("Du stapfst hinaus und weiter zum Feld."))

    result = master(conn, test_wiki, transport).play("r1", "Ich gehe über Sturmhagen zum Glasgrund.")

    assert location(conn) == "crystal_field"
    assert (result.turn.request_id, [t.request_id for t in result.more]) == ("r1/a", ["r1/b"])
    told = user_message(transport, 1)
    assert "Chosen action: go to Sturmhagen\nArrived: Sturmhagen\nThen: go to Glasgrund" in told
    assert "Took 95 min." in told
    assert exchange(conn, "r1")["chronicle"] == "Day 1, 09:35: go to Sturmhagen; go to Glasgrund"
    replay = master(conn, test_wiki, FakeTransport()).play("r1", "Ich gehe über Sturmhagen zum Glasgrund.")
    assert [t.request_id for t in replay.more] == ["r1/b"] and location(conn) == "crystal_field"


def test_an_open_check_ends_the_steps(conn, scene, test_wiki):
    attempt = {"type": "attempt", "skill_id": "SKILL-405", "difficulty": "DIFF-03", "duration": "moment", "reason": "lauschen"}
    transport = FakeTransport(decide_steps(attempt, TO_TOWN))

    result = master(conn, test_wiki, transport).play("r1", "Ich lausche und gehe dann hinaus.")

    assert result.turn.status == "awaiting_roll" and result.more == () and location(conn) == GUILD_HALL


def test_a_rejected_step_ends_the_steps_without_a_clock_line(conn, scene, test_wiki):
    to_tavern = {"type": "move", "destination_id": "tavern"}  # not connected from the Glasgrund
    transport = FakeTransport(decide_steps(TO_TOWN, TO_FIELD, to_tavern), tell("Der Weg zur Schenke führt nicht von hier."))

    result = master(conn, test_wiki, transport).play("r1", "Ich gehe zum Glasgrund und dann in die Schenke.")

    assert [t.status for t in result.more] == ["accepted", "rejected"] and location(conn) == "crystal_field"
    result_part = user_message(transport, 1).split("# The code's result")[1]
    assert "Then: go to Glasgrund\nArrived: Glasgrund\nThen: go to Schenke\nRejected:" in result_part
    assert "Now: Day" not in result_part


def test_narrate_before_steps_gives_way_to_the_steps(conn, scene, test_wiki):
    narrate = {"type": "narrate", "text": "Du gehst.", "notes": [], "npcs": []}
    transport = FakeTransport(decide_steps(narrate, TO_TOWN), tell("Draußen ist Schlamm."))

    result = master(conn, test_wiki, transport).play("r1", "Ich nicke und gehe hinaus.")

    assert result.turn.request_id == "r1/a" and location(conn) == BOOMTOWN and result.narration == "Draußen ist Schlamm."


def test_steps_are_offered_with_every_place_but_not_while_a_check_is_open(conn, scene, test_wiki):
    transport = FakeTransport(decide(TO_TOWN), tell(), decide({"type": "attempt", "skill_id": "SKILL-405",
        "difficulty": "DIFF-03", "duration": "moment", "reason": "x"}), tell(), decide({"type": "narrate", "text": "…"}))
    game_master = master(conn, test_wiki, transport)

    game_master.play("r1", "Los.")
    assert '"then"' in user_message(transport, 0) and "then.move.destination_id: boomtown = Sturmhagen" in user_message(transport, 0)
    game_master.play("r2", "Ich lausche.")
    game_master.play("r3", "Ich warte.")
    assert "then" not in json.dumps(action_schema(transport, 4)) and '"then"' not in user_message(transport, 4)


# --- NPCs with a soul and place memory (decisions 197, 198) ---


def meet_hanne(conn, test_wiki):
    narrate = {"type": "narrate", "text": "Eine Köhlerin tritt ein.", "notes": [], "npcs": [KOEHLER]}
    master(conn, test_wiki, FakeTransport(decide(narrate))).play("r0", "Ich sehe mich um.")


def bond_row(conn):
    row = conn.execute("SELECT attitude FROM npc_bond WHERE npc_id = 'hanne-russ'").fetchone()
    memories = [r[0] for r in conn.execute("SELECT text FROM npc_memory WHERE npc_id = 'hanne-russ' ORDER BY memory_id")]
    return (row[0] if row else 0), memories


def test_naming_a_new_person_without_her_is_corrected_once(conn, scene, test_wiki):
    """Decision 240: “new” without a person in npcs does not fit the schema; the retry makes them."""
    lonely = {"type": "narrate", "speaks_with": "neu", "text": "Eine Köhlerin nickt.", "npcs": []}
    named = {"type": "narrate", "speaks_with": "neu", "text": "Eine Köhlerin nickt.", "npcs": [KOEHLER]}
    transport = FakeTransport(decide(lonely), decide(named))

    master(conn, test_wiki, transport).play("r1", "Ich spreche die Köhlerin an.")

    assert len(transport.requests) == 2 and "speaks_with neu demands" in user_message_last(transport)
    assert conn.execute("SELECT name FROM npc").fetchone()[0] == KOEHLER["name"]
    enum = json.dumps(action_schema(transport, 0))
    assert '"niemand"' in enum and '"neu"' in enum



def test_a_new_person_keeps_what_she_wants_and_fears(conn, scene, test_wiki):
    meet_hanne(conn, test_wiki)
    assert tuple(conn.execute("SELECT wants, fears FROM npc").fetchone()) == (KOEHLER["wants"], KOEHLER["fears"])


def test_better_needs_a_success_or_a_gift_worse_always_works(conn, scene, test_wiki):
    meet_hanne(conn, test_wiki)
    friendly = {"npc_id": "Hanne Ruß", "memory": "Die Figur war freundlich.", "attitude": "besser"}
    narrate = {"type": "narrate", "text": "Hanne lächelt.", "notes": [], "npcs": [], "bonds": [friendly]}
    master(conn, test_wiki, FakeTransport(decide(narrate))).play("r1", "Ich lobe ihre Kohle.")
    assert bond_row(conn) == (0, ["Die Figur war freundlich."])  # only words: remembered, the attitude stays

    gift = {"type": "give_money", "pennies": 10, "npc_id": "hanne-russ", "reason": "für ihre Mühe"}
    transport = FakeTransport(decide(gift), chat(json.dumps({"text": "Sie nimmt den Groschen.", "bonds": [friendly]})))
    master(conn, test_wiki, transport).play("r2", "Ich gebe ihr einen Groschen.")
    assert bond_row(conn)[0] == 1  # a gift to this very person: well disposed

    rude = {"npc_id": "hanne-russ", "memory": "Die Figur hat sie beleidigt.", "attitude": "schlechter"}
    narrate = {"type": "narrate", "text": "Hanne schnaubt.", "notes": [], "npcs": [], "bonds": [rude]}
    master(conn, test_wiki, FakeTransport(decide(narrate))).play("r3", "Ich nenne sie eine Betrügerin.")
    assert bond_row(conn)[0] == 0
    assert "Attitude toward the character: neutral. So far between them:" in master(conn, test_wiki, FakeTransport())._context("", "").render()


def thin(conn):
    conn.execute("UPDATE npc SET wants = '', fears = '', edges = 'Gender: woman.'")  # as a stranger of the one-call turn


DEPTH = {"wants": "A dry winter.", "fears": "Fire in the wood.", "lines": "Throws liars out", "pull": "Likes the plain-spoken"}


def test_a_stranger_gets_depth_once_after_repeated_contact(conn, scene, test_wiki):
    """Decision 372: strangers are thin; who one keeps having to do with becomes someone. Never a secret (373)."""
    meet_hanne(conn, test_wiki)
    thin(conn)
    talk = {"type": "talk", "npc_id": "hanne-russ"}
    for n in range(gm.DEPTH_FROM - 2):  # the meeting was the first
        few = FakeTransport(decide(talk), tell("Hanne nickt."))  # only two answers: no further call
        master(conn, test_wiki, few).play(f"again{n}", "Ich frage Hanne nach ihrer Kohle.")
        assert len(few.requests) == 2
    transport = FakeTransport(decide(talk), tell("Hanne nickt."), chat(json.dumps(DEPTH)))
    master(conn, test_wiki, transport).play("known", "Ich frage weiter.")
    assert transport.requests[2]["body"]["response_format"]["json_schema"]["name"] == "depth"
    assert "Hanne Ruß" in user_message(transport, 2) and "No secret" in user_message(transport, 2)
    row = conn.execute("SELECT wants, fears, edges, secret FROM npc").fetchone()
    assert (row["wants"], row["fears"], row["secret"]) == ("A dry winter.", "Fire in the wood.", "")
    assert row["edges"].startswith("Gender: woman.") and "Lines: Throws liars out." in row["edges"]
    again = FakeTransport(decide(talk), tell("Hanne schweigt."))
    master(conn, test_wiki, again).play("later", "Ich frage weiter.")
    assert len(again.requests) == 2


def test_a_won_contest_makes_the_npc_confess_his_secret(conn, scene, test_wiki):
    meet_hanne(conn, test_wiki)
    conn.execute("UPDATE npc SET secret = 'Sie hat ihren Mann im Meiler verbrannt.'")  # test set-up without a turn
    press = {"type": "contest", "skill_id": "SKILL-301", "npc_id": "hanne-russ", "duration": "moment", "reason": "zum Reden bringen"}
    transport = FakeTransport(decide(press), tell("Hanne bricht ein."))
    game_master = master(conn, test_wiki, transport)
    game_master.play("r1", "Ich setze ihr zu, bis sie redet.")
    game_master.roll("r2", 20)

    assert "Hanne Ruß now gives away the secret: Sie hat ihren Mann im Meiler verbrannt." in user_message(transport, 1)
    assert [r[0] for r in conn.execute("SELECT text FROM fact")] == ["Sie hat ihren Mann im Meiler verbrannt."]
    told = master(conn, test_wiki, FakeTransport())._context("", "").render()
    assert "Secret the character knows: Sie hat ihren Mann im Meiler verbrannt." in told



def test_a_failing_depth_call_leaves_the_turn_standing(conn, scene, test_wiki, monkeypatch):
    meet_hanne(conn, test_wiki)
    thin(conn)
    monkeypatch.setattr(gm, "DEPTH_FROM", 1)
    talk = {"type": "talk", "npc_id": "hanne-russ"}
    result = master(conn, test_wiki, FakeTransport(decide(talk), tell("Hanne nickt."), llm.HttpResponse(500, b""))).play(
        "r1", "Ich frage Hanne nach ihrer Kohle.")
    assert result.narration == "Hanne nickt." and conn.execute("SELECT wants FROM npc").fetchone()[0] == ""


def test_no_depth_call_after_a_failed_narration(conn, scene, test_wiki, monkeypatch):
    """Decision 251: a turn whose narration failed does not also wait for a further call."""
    meet_hanne(conn, test_wiki)
    thin(conn)
    monkeypatch.setattr(gm, "DEPTH_FROM", 1)
    talk = {"type": "talk", "npc_id": "hanne-russ"}
    transport = FakeTransport(decide(talk), llm.HttpResponse(500, b""))
    result = master(conn, test_wiki, transport).play("r1", "Ich frage Hanne nach ihrer Kohle.")
    assert result.narration is None and len(transport.requests) == 2


def test_a_place_only_remembers_what_a_result_changed(conn, scene, test_wiki):
    place = "Im Schlamm vor dem Zunfthaus liegt ein umgestürzter Karren."
    transport = FakeTransport(decide(TO_TOWN), chat(json.dumps({"text": "Draußen kippt ein Karren.", "place": place})))

    master(conn, test_wiki, transport).play("r1", "Ich gehe hinaus.")
    attempt = {"type": "attempt", "skill_id": "SKILL-403", "difficulty": "DIFF-03", "duration": "moment", "reason": "Karren heben"}
    announced = FakeTransport(decide(attempt), chat(json.dumps({"text": "Du packst an.", "place": "Der Karren steht wieder."})))
    master(conn, test_wiki, announced).play("r2", "Ich stelle den Karren auf.")  # roll open: no result yet

    assert [r[0] for r in conn.execute("SELECT text FROM place_memory WHERE location_id = ?", (BOOMTOWN,))] == [place]
    assert "# What happened here (true)" in master(conn, test_wiki, FakeTransport())._context("", "").render()


def test_a_narrated_change_without_a_roll_is_remembered_too(conn, scene, test_wiki):
    """Playtest: a table kicked over needs no roll but visibly changes the place."""
    narrate = {"type": "narrate", "text": "Der Tisch kippt.", "notes": [], "npcs": [], "bonds": [],
               "place": "Im Zunfthaus liegen zerbrochene Waagen am Boden."}
    master(conn, test_wiki, FakeTransport(decide(narrate))).play("r1", "Ich trete den Tisch um.")
    assert [r[0] for r in conn.execute("SELECT text FROM place_memory")] == ["Im Zunfthaus liegen zerbrochene Waagen am Boden."]


def test_a_stake_is_offered_cut_by_the_code_and_announced_to_the_narration(conn, scene, test_wiki):
    """Decision 231: call A proposes the stake freely; the code trims it, call B hears after the roll what was paid."""
    attempt = {"type": "attempt", "skill_id": "SKILL-403", "difficulty": "DIFF-01", "duration": "moment",
               "reason": "unter dem Tisch suchen", "gain": {"kind": "geld", "source": "fund", "item": None, "pennies": 999}, "loss": False}
    transport = FakeTransport(decide(attempt), chat(json.dumps({"text": "Münzen!"})))
    master(conn, test_wiki, transport).play("r1", "Ich suche unter dem Tisch nach Münzen.")

    assert '"fund"' in json.dumps(action_schema(transport, 0))  # the source is only an NPC here or a find
    assert queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll.stakes[0] == "On success: 5 Pfennig as a find"
    master(conn, test_wiki, transport).roll("r2", 15)
    assert "Received: 5 Pfennig" in user_message(transport, 1)



def test_a_critical_find_is_narrated_as_one_sum(conn, scene, test_wiki):
    attempt = {"type": "attempt", "skill_id": "SKILL-403", "difficulty": "DIFF-01", "duration": "moment",
               "reason": "unter dem Tisch suchen", "gain": {"kind": "geld", "source": "fund", "item": None, "pennies": 0}, "loss": False}
    transport = FakeTransport(decide(attempt), chat(json.dumps({"text": "Münzen!"})))
    master(conn, test_wiki, transport).play("r1", "Ich suche unter dem Tisch nach Münzen.")
    master(conn, test_wiki, transport).roll("r2", 20)

    told = user_message(transport, 1)
    assert "Received: 1 Groschen" in told and told.count("Received:") == 1  # 5 and another 5 Pfennig



def test_money_paid_in_a_narration_is_taken(conn, scene, test_wiki):
    """Playtest: “I order a beer” was only told, the money stayed (decision 234)."""
    beer = {"type": "narrate", "text": "Der Wirt stellt dir einen Krug hin; du legst zwei Pfennig auf den Tisch.", "paid": 2,
            "notes": [], "npcs": [], "bonds": [], "place": None, "ideas": []}
    before = money(conn)

    result = master(conn, test_wiki, FakeTransport(decide(beer))).play("r1", "Ich bestelle ein Bier.")

    assert money(conn) == before - 2 and result.more[0].effects[0].type == "pay_money"
    again = master(conn, test_wiki, FakeTransport()).play("r1", "Ich bestelle ein Bier.")
    assert again.replayed and money(conn) == before - 2 and again.more[0].effects[0].pennies == 2



def test_a_refused_payment_in_a_narration_is_corrected_in_the_story(conn, scene, test_wiki):
    """Decision 251: the story must not claim a payment the code refused."""
    conn.execute("UPDATE player SET money_pennies = 1")
    beer = {"type": "narrate", "text": "Du legst zwei Pfennig auf den Tisch.", "paid": 2,
            "notes": [], "npcs": [], "bonds": [], "place": None, "ideas": []}

    result = master(conn, test_wiki, FakeTransport(decide(beer))).play("r1", "Ich bestelle ein Bier.")

    assert money(conn) == 1 and result.more[0].status == "rejected"
    assert result.narration.startswith("Du legst zwei Pfennig") and "(Not paid: " in result.narration
    stored = conn.execute("SELECT narration FROM exchange WHERE request_id = 'r1'").fetchone()[0]
    assert stored == result.narration
    again = master(conn, test_wiki, FakeTransport()).play("r1", "Ich bestelle ein Bier.")
    assert again.replayed and again.narration == result.narration and money(conn) == 1


def test_ideas_come_cleaned_with_the_narration_and_are_not_stored(conn, scene, test_wiki):
    ideas = [{"kind": "handlung", "text": " Ich  frage nach\nArbeit. "}, {"kind": "handlung", "text": "ich frage nach arbeit."},
             {"kind": "rede", "text": "„Wer hat hier das Sagen?“"}]
    narrate = {"type": "narrate", "text": "Der Wind pfeift.", "notes": [], "npcs": [], "bonds": [], "place": None, "ideas": ideas}
    result = master(conn, test_wiki, FakeTransport(decide(narrate))).play("r1", "Ich warte.")
    assert [(i.kind, i.text) for i in result.ideas] == [("handlung", "Ich frage nach Arbeit."), ("rede", "Wer hat hier das Sagen?")]
    assert master(conn, test_wiki, FakeTransport()).play("r1", "Ich warte.").ideas == ()  # a repeat: not stored



def test_cli_free_text_goes_to_the_game_master_commands_need_a_bang(tmp_path, monkeypatch):
    monkeypatch.setenv("FREI_KEY", "k")
    settings = tmp_path / "modelle.toml"
    settings.write_text('pipeline = "two_calls"\n[[provider]]\nname = "frei"\nbase_url = "https://frei.example/v1"\nmodel = "m"\nkey_env = "FREI_KEY"\n')
    transport = FakeTransport(decide(TO_TOWN), tell("Du stapfst durch den Schlamm nach Sturmhagen."))
    script = "Ich gehe raus, nach Sturmhagen.\n!gehe Zunfthaus\nstatus\nende\n"
    out = io.StringIO()

    code = cli.main(["--db", str(tmp_path / "s.db"), "--testfigur", "--modell", str(settings)], io.StringIO(script), out, transport)

    text = out.getvalue()
    assert code == 0 and len(transport.requests) == 2
    assert "Du stapfst durch den Schlamm nach Sturmhagen.\n\nArrived: Sturmhagen. New scene." in text
    assert "Arrived: Zunfthaus. New scene." in text  # with ! without a model


def test_cli_a_model_error_is_reported_and_nothing_happens(tmp_path, monkeypatch):
    monkeypatch.delenv("FREI_KEY", raising=False)
    settings = tmp_path / "modelle.toml"
    settings.write_text('pipeline = "two_calls"\n[[provider]]\nname = "frei"\nbase_url = "https://frei.example/v1"\nmodel = "m"\nkey_env = "FREI_KEY"\n')
    out = io.StringIO()

    cli.main(["--db", str(tmp_path / "s.db"), "--testfigur", "--modell", str(settings)], io.StringIO("Hallo\n"), out, FakeTransport())

    assert "Game master unreachable, nothing happened: No provider has a key" in out.getvalue()
