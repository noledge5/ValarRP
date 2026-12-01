"""R2, decision 252: the one-call turn against a stand-in model, without a network.

Test data: Zunfthaus (start) leads to Sturmhagen, which points to the test village of the test wiki; the template for
new people is the charcoal burner. Hanne Ruß stands in the Zunfthaus.
"""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from tests.helpers import (
    CAMPAIGN,
    PLAYER,
    START_MONEY,
    TEST_WIKI,
    FakeTransport,
    add_campaign,
    add_player,
    chat,
    content_pointing_to,
    location,
    money,
    submit,
    write_wiki,
)
import io

from valar import cli, gm, llm, rules, turn_pipeline, wiki
from valar.content import BOOMTOWN, GUILD_HALL
from valar.models import MeetNpc

CONTENT = content_pointing_to(boomtown="testdorf", crystal_field="anderswo")
SETTINGS = llm.ModelSettings(provider=(llm.ProviderSettings(name="frei", base_url="https://frei.example/v1", model="m", key_env="FREI_KEY"),))


@pytest.fixture
def test_wiki(tmp_path: Path) -> wiki.Wiki:
    write_wiki(tmp_path / "w", TEST_WIKI)
    return wiki.load(tmp_path / "w")


@pytest.fixture
def scene(conn, test_wiki):
    add_campaign(conn, CAMPAIGN, seed=7)
    add_player(conn, PLAYER, location_id=GUILD_HALL, attributes={"STR": 14}, skills={"SKILL-101": 30})
    submit(conn, "setup", 0, action=MeetNpc(template_id="koehler", name="Hanne Ruß", description="Rußige Hände."),
           content=CONTENT, wiki=test_wiki)
    conn.execute("UPDATE npc SET money_pennies = 500, secret = 'Sie schuldet dem Zoll.'")  # no secret call (239)


def teller(conn, test_wiki, transport) -> turn_pipeline.Storyteller:
    client = llm.ModelClient(
        SETTINGS, llm.Ledger(conn), transport=transport, environ={"FREI_KEY": "k"}, now=lambda: datetime(2026, 11, 29, tzinfo=UTC)
    )
    return turn_pipeline.Storyteller(conn, client, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT, wiki=test_wiki)


def story(text="Der Rauch beißt in den Augen.", changes=(), roll=None, ideas=()):
    return chat(json.dumps({"text": text, "changes": list(changes), "roll": roll, "ideas": list(ideas)}))


def task(transport, call: int) -> str:
    return transport.requests[call]["body"]["messages"][1]["content"]


def npc(conn, column: str):
    return conn.execute(f"SELECT {column} FROM npc WHERE npc_id = 'hanne-russ'").fetchone()[0]


def exchange(conn, request_id: str):
    return conn.execute("SELECT * FROM exchange WHERE request_id = ?", (request_id,)).fetchone()


# --- one call: narration and changes ---


def test_one_call_moves_with_a_companion_by_names(conn, scene, test_wiki):
    transport = FakeTransport(story("Hanne nickt und kommt mit.", [
        {"type": "joins", "who": "hanne"},
        {"type": "move", "to": "sturmhagen"},
    ]))

    result = teller(conn, test_wiki, transport).play("r1", "Komm mit, Hanne, wir gehen nach Sturmhagen.")

    assert len(transport.requests) == 1 and result.narration == "Hanne nickt und kommt mit."
    assert location(conn) == BOOMTOWN and npc(conn, "location_id") == BOOMTOWN and npc(conn, "follows") == PLAYER
    assert [r.request_id for r in result.more] == ["r1/x1", "r1/x2"] and result.corrections == ()
    assert "Hanne Ruß" in task(transport, 0) and "Places from here: Sturmhagen" in task(transport, 0)
    assert exchange(conn, "r1")["chronicle"].endswith("go to Sturmhagen")


def test_what_the_code_refuses_becomes_a_correction_and_reaches_the_next_turn(conn, scene, test_wiki):
    transport = FakeTransport(
        story("Du zahlst dem Wirt zwei Gulden.", [
            {"type": "pay", "amount": 200, "to": "Hanne Ruß", "reason": "Bier"},
            {"type": "joins", "who": "Graf Unbekannt"},
        ]),
        story("Hanne zuckt die Schultern."),
    )
    master = teller(conn, test_wiki, transport)

    result = master.play("r1", "Ich zahle.")

    assert money(conn) == START_MONEY
    # paying more than one has is corrected; a stranger "joining" is only narration (measured, decision 253)
    assert len(result.corrections) == 1 and result.corrections[0].startswith("Nicht geschehen: ")
    assert exchange(conn, "r1")["corrections"].splitlines() == list(result.corrections)

    master.play("r2", "Und jetzt?")
    assert "Corrections (did not happen): Nicht geschehen: " in task(transport, 1)


def test_a_gift_is_trimmed_and_says_so(conn, scene, test_wiki):
    transport = FakeTransport(story("Hanne drückt dir einen Beutel in die Hand.", [
        {"type": "receive", "giver": "Hanne", "what": "money", "item": None, "amount": 400, "reason": "Dank"},
    ]))

    result = teller(conn, test_wiki, transport).play("r1", "Ich danke Hanne.")

    assert money(conn) == START_MONEY + rules.GIFT_CAP
    assert result.corrections == (f"Gekürzt: Hanne Ruß gibt nur {rules.format_money(rules.GIFT_CAP)} statt"
                                  f" {rules.format_money(400)}",)


def test_a_new_person_can_be_named_by_later_changes_of_the_same_reply(conn, scene, test_wiki):
    transport = FakeTransport(story("Ein Junge zupft an deinem Ärmel.", [
        {"type": "new_person", "template": "koehler", "name": "Jost Weber", "description": "Ein dürrer Junge.",
         "wants": "Brot.", "fears": "Hunde."},
        {"type": "bond", "who": "Jost", "memory": "Hat ihm zugehört.", "attitude": "better"},
        {"type": "note", "kind": "rumor", "text": "Im Moor tanzt ein Irrlicht.", "subject": "Moor", "source": "Jost Weber"},
    ]))

    result = teller(conn, test_wiki, transport).play("r1", "Ich höre dem Jungen zu.")

    assert [r.request_id for r in result.npcs] == ["r1/p1"]
    assert conn.execute("SELECT attitude FROM npc_bond WHERE npc_id = 'jost-weber'").fetchone()[0] == 1
    assert conn.execute("SELECT source_npc_id FROM fact").fetchone()[0] == "jost-weber"


def test_talk_alone_lifts_attitude_only_up_to_friendly(conn, scene, test_wiki):
    better = {"type": "bond", "who": "Hanne Ruß", "memory": "Nett geplaudert.", "attitude": "better"}
    transport = FakeTransport(story(changes=[better]), story(changes=[better]))
    master = teller(conn, test_wiki, transport)

    master.play("r1", "Ich plaudere mit Hanne.")
    master.play("r2", "Ich plaudere weiter.")

    assert conn.execute("SELECT attitude FROM npc_bond").fetchone()[0] == 1


def test_talk_leaves_a_line_in_the_chronicle(conn, scene, test_wiki):
    teller(conn, test_wiki, FakeTransport(story())).play("r1", "Ich frage Hanne nach dem Weg.")
    assert exchange(conn, "r1")["chronicle"].endswith(": „Ich frage Hanne nach dem Weg.“")


# --- rolls ---

ATTEMPT = {"skill": "Klingenwaffen", "difficulty": "hard", "against": None, "reason": "Tür aufbrechen",
           "duration": "moment", "win": "nothing", "item": None, "source": None, "loss": False}


def test_a_roll_stops_at_the_run_up_and_the_outcome_comes_after_the_d20(conn, scene, test_wiki):
    transport = FakeTransport(
        story("Du stemmst die Schulter gegen die Tür.", roll=ATTEMPT),
        story("Das Holz splittert unter dir.", changes=[{"type": "note", "kind": "fact", "text": "Die Tür ist alt.", "subject": None,
                                                 "source": None}]),
    )
    master = teller(conn, test_wiki, transport)

    opened = master.play("r1", "Ich breche die Tür auf.")

    assert opened.turn.status == "awaiting_roll" and len(transport.requests) == 1
    assert opened.narration == "Du stemmst die Schulter gegen die Tür.\n\nDu setzt an: Tür aufbrechen. Jetzt entscheidet der Wurf."

    rolled = master.roll("r2", 15)

    assert rolled.turn.check.outcome == "success" and rolled.narration == "Das Holz splittert unter dir."
    assert "Roll: d20 15 +5 = 20 against DC 14" in task(transport, 1) and '"roll": null' in task(transport, 1)
    assert [n.request_id for n in rolled.notes] == ["r2/bn1"]


def test_after_a_failed_roll_nothing_is_learned_or_given(conn, scene, test_wiki):
    gift = {"type": "receive", "giver": "Hanne", "what": "money", "item": None, "amount": 10, "reason": "Mitleid"}
    note = {"type": "note", "kind": "fact", "text": "Geheim.", "subject": None, "source": None}
    transport = FakeTransport(story("Du nimmst Anlauf zur Tür.", roll=ATTEMPT), story("Die Tür hält stand, du nicht.", changes=[gift, note]))
    master = teller(conn, test_wiki, transport)
    master.play("r1", "Ich breche die Tür auf.")

    rolled = master.roll("r2", 2)

    assert rolled.turn.check.outcome in ("failure", "fumble") and rolled.notes == () and money(conn) == START_MONEY
    assert rolled.corrections == ("Nicht geschehen: Hanne gibt nichts, der Versuch ist gescheitert",)


def test_routine_is_not_rolled_and_its_outcome_is_told_at_once(conn, scene, test_wiki):
    easy = ATTEMPT | {"difficulty": "very_easy", "reason": "Kiste anheben"}
    transport = FakeTransport(story("Du packst die Kiste an.", roll=easy), story("Sie wiegt fast nichts."))

    result = teller(conn, test_wiki, transport).play("r1", "Ich hebe die Kiste.")

    assert result.turn.status == "accepted" and result.turn.check.die is None and len(transport.requests) == 2
    assert result.narration == "Du packst die Kiste an.\n\nSie wiegt fast nichts."
    assert "Already told (the run-up, do not repeat it): Du packst die Kiste an." in task(transport, 1)


def test_a_contest_against_a_named_person(conn, scene, test_wiki):
    contest = ATTEMPT | {"skill": "Überzeugen", "against": "Hanne", "reason": "Hanne überzeugen"}
    transport = FakeTransport(story("Du lehnst dich zu Hanne vor.", roll=contest))

    result = teller(conn, test_wiki, transport).play("r1", "Ich überrede Hanne.")

    roll = next(e for e in result.turn.effects if e.type == "open_roll")
    assert roll.npc_roll is not None and roll.npc_roll.npc_id == "hanne-russ"


# --- repeat, failure, opening ---


def test_the_same_request_replays_without_a_model(conn, scene, test_wiki):
    transport = FakeTransport(story("Hanne nickt dir knapp zu.", [{"type": "joins", "who": "Hanne"}, {"type": "pay", "amount": 999,
                                                                                         "to": None, "reason": "x"}]))
    master = teller(conn, test_wiki, transport)
    first = master.play("r1", "Komm mit.")

    again = master.play("r1", "Komm mit.")

    assert again.replayed and len(transport.requests) == 1
    assert (again.narration, again.corrections) == (first.narration, first.corrections)
    assert [r.request_id for r in again.more] == ["r1/x1", "r1/x2"]


def test_a_failed_outcome_call_is_fetched_by_the_same_request(conn, scene, test_wiki):
    transport = FakeTransport(story("Du nimmst Anlauf zur Tür.", roll=ATTEMPT), llm.HttpResponse(500, b""),
                              story("Es klappt beim ersten Stoß."))
    master = teller(conn, test_wiki, transport)
    master.play("r1", "Ich breche die Tür auf.")

    failed = master.roll("r2", 15)
    fetched = master.roll("r2", 15)

    assert failed.narration is None and failed.error is not None
    assert fetched.narration == "Es klappt beim ersten Stoß." and fetched.turn.check.outcome == "success"


def test_the_opening_is_one_call_with_people_and_without_a_roll(conn, scene, test_wiki):
    person = {"type": "new_person", "template": "koehler", "name": "Mara Stein", "description": "Eine Botin.",
              "wants": "Eile.", "fears": "Zoll."}
    transport = FakeTransport(story("Eine Botin stolpert herein.", [person]))

    result = teller(conn, test_wiki, transport).opening("o1")

    assert result.narration == "Eine Botin stolpert herein." and [r.request_id for r in result.npcs] == ["o1/p1"]
    schema = json.dumps(transport.requests[0]["body"]["response_format"])
    assert '"move"' not in schema and "Klingenwaffen" not in schema


def test_the_prompt_names_the_language_and_the_world(conn, scene, test_wiki):
    transport = FakeTransport(story())
    teller(conn, test_wiki, transport).play("r1", "Ich warte.")
    system = transport.requests[0]["body"]["messages"][0]["content"]
    assert "in German" in system and "crystal rush" in system
    assert "sexual" not in system  # decision 290: no content rules in the engine


# --- switch and display ---


def test_the_settings_choose_the_game_master(conn, scene, test_wiki):
    assert llm.ModelSettings(provider=SETTINGS.provider).pipeline == "one_call"  # decision 253
    client = teller(conn, test_wiki, FakeTransport()).client
    kwargs = {"campaign_id": CAMPAIGN, "player_id": PLAYER, "content": CONTENT, "wiki": test_wiki}
    assert type(turn_pipeline.make_game_master("one_call", conn, client, **kwargs)) is turn_pipeline.Storyteller
    assert type(turn_pipeline.make_game_master("two_calls", conn, client, **kwargs)) is gm.GameMaster


def test_the_command_line_shows_corrections_and_companions(conn, scene, test_wiki):
    transport = FakeTransport(story("Hanne kommt mit; du zahlst ein Vermögen.", [
        {"type": "joins", "who": "Hanne"}, {"type": "pay", "amount": 99999, "to": None, "reason": "Wucher"},
    ]))
    out = io.StringIO()
    session = cli.Session(conn, out, player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT, wiki=test_wiki,
                          game_master=teller(conn, test_wiki, transport))

    session.handle("Hanne, komm mit. Ich zahle alles.")

    text = out.getvalue()
    assert "Comes with you: Hanne Ruß" in text and "Correction: Nicht geschehen: " in text


def test_measured_slips_are_absorbed(conn, scene, test_wiki):
    """Measured in the stress test (decision 252): "x" as narration, "niemand" as a name, "leaves" for someone who just
    walks off, and the model writing the code's announcement itself."""
    nobody = [{"type": "joins", "who": "niemand"}, {"type": "leaves", "who": "Hanne"},
              {"type": "receive", "giver": "niemand", "what": "money", "item": None, "amount": 5, "reason": "x"}]
    run_up = "Du stemmst dich gegen die Tür.\n\nDu setzt an: Tür aufbrechen. Jetzt entscheidet der Wurf."
    transport = FakeTransport(story("x"), story("Hanne dreht sich weg und geht.", nobody), story(run_up, roll=ATTEMPT))
    master = teller(conn, test_wiki, transport)

    first = master.play("r1", "Ich warte.")
    assert first.corrections == () and len(transport.requests) == 2  # "x" was invalid, the retry counted
    assert first.narration == "Hanne dreht sich weg und geht." and npc(conn, "follows") is None

    opened = master.play("r2", "Ich breche die Tür auf.")
    assert opened.narration.count("Du setzt an:") == 1


def test_bystanders_and_repeats_do_not_flood_the_corrections(conn, scene, test_wiki):
    """Measured (decision 253): a model listed eight bystanders as leaving and joined the same person twice."""
    crowd = [{"type": "leaves", "who": who} for who in ("Wache", "Priester", "Bauer", "Söldner", "Händler")]
    pay = [{"type": "pay", "amount": 9999 + n, "to": None, "reason": "x"} for n in range(5)]
    transport = FakeTransport(story("Die Schenke leert sich langsam.", crowd + [{"type": "joins", "who": "Hanne"}] * 2 + pay[:1]),
                              story("Du zahlst und zahlst und zahlst.", pay))
    master = teller(conn, test_wiki, transport)

    first = master.play("r1", "Ich schaue zu.")
    second = master.play("r2", "Ich zahle alles.")

    assert npc(conn, "follows") == PLAYER and len(first.corrections) == 1
    assert len(second.corrections) == 4 and second.corrections[-1] == "… und 2 weitere"
