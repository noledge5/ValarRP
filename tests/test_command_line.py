"""Step 1d: command line without a model.

Starting position: a new campaign from the test content with the fixed test character in the guild hall, day 1, 08:00
(`--testfigur`; test_character_creation.py checks creation).
"""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from valar import apply, cli, db
from valar.content import BOOMTOWN, CONTENT, GUILD_SHARD_ORDER
from valar.models import AttemptAction, Move, SubmitQuestItems, SubmitRoll

ROOT = Path(__file__).parents[1]


class Counter:
    """Predictable request_ids for tests."""

    def __init__(self, prefix: str = "t") -> None:
        self.prefix, self.n = prefix, 0

    def __call__(self) -> str:
        self.n += 1
        return f"{self.prefix}-{self.n}"


def open_session(path: Path, prefix: str = "t") -> tuple[cli.Session, io.StringIO]:
    conn = db.connect(path)
    db.init_schema(conn)
    if not conn.execute("SELECT 1 FROM campaign").fetchone():
        apply.create_campaign_from_content(conn, cli.CAMPAIGN, CONTENT)
    out = io.StringIO()
    return cli.Session(conn, out, player_id=CONTENT.start_player.player_id, new_request_id=Counter(prefix)), out


def turns(conn) -> list[tuple]:
    return [tuple(r) for r in conn.execute("SELECT request_id, status, reject_code FROM turn ORDER BY turn_id")]


@pytest.fixture
def session(db_path):
    session, _ = open_session(db_path)
    yield session
    session.conn.close()


def play(session: cli.Session, *lines: str) -> str:
    """Plays lines and returns only the new output."""
    start = len(session.out.getvalue())
    for line in lines:
        session.handle(line)
    return session.out.getvalue()[start:]


# --- 1: every command becomes the right action ---


@pytest.mark.parametrize(
    "line, action",
    [
        ("gehe Sturmhagen", Move(destination_id=BOOMTOWN)),
        ("gehe boomtown", Move(destination_id=BOOMTOWN)),
        ("geh STURMHAGEN", Move(destination_id=BOOMTOWN)),
        ("gehe Atlantis", Move(destination_id="Atlantis")),  # the core rejects it, as a turn
        ("wurf 14", SubmitRoll(value=14)),
        ("abgeben", SubmitQuestItems(quest_id=GUILD_SHARD_ORDER)),
        ("abgeben guild_shard_order", SubmitQuestItems(quest_id=GUILD_SHARD_ORDER)),
        (
            "versuche Klingenwaffen 3 stunde Er bricht die Tür auf",
            AttemptAction(skill_id="SKILL-101", difficulty="DIFF-03", duration="hour", reason="Er bricht die Tür auf"),
        ),
        (
            'versuche "Schlösser knacken" schwer augenblick Das Schloss',
            AttemptAction(skill_id="SKILL-202", difficulty="DIFF-04", duration="moment", reason="Das Schloss"),
        ),
        (
            "versuche SKILL-405 DIFF-07 halbtag Spuren lesen",
            AttemptAction(skill_id="SKILL-405", difficulty="DIFF-07", duration="half_day", reason="Spuren lesen"),
        ),
        (
            "versuche erstehilfe sehr-leicht moment Verband",
            AttemptAction(skill_id="SKILL-401", difficulty="DIFF-01", duration="moment", reason="Verband"),
        ),
    ],
)
def test_1_every_command_becomes_the_right_action(session, line, action):
    assert cli.parse(line, CONTENT, session.status()) == cli.Turn(action)


@pytest.mark.parametrize(
    "line, command",
    [
        ("schau", cli.Query("look")),
        ("status", cli.Query("status")),
        ("hilfe", cli.Help()),
        ("ende", cli.Quit()),
        ("", None),
        ("   # nur ein Kommentar", None),
    ],
)
def test_1b_queries_and_controls(session, line, command):
    assert cli.parse(line, CONTENT, session.status()) == command


def test_1c_a_command_is_played_as_a_turn(session):
    output = play(session, "gehe Sturmhagen")

    assert "Arrived: Sturmhagen" in output
    assert "Now: Day 1, 08:05" in output
    assert turns(session.conn) == [("t-1", "accepted", None)]


# --- 2: Falsche Eingabe ---


@pytest.mark.parametrize(
    "line",
    [
        "fliegen",
        "gehe",
        "wurf",
        "wurf 0",
        "wurf 21",
        "wurf sieben",
        "wurf 7 8",
        "versuche Klingenwaffen 3 stunde",  # Grund fehlt
        "versuche Zauberei 3 stunde Feuer",  # unbekannter Skillname
        "versuche Klingenwaffen 9 stunde x",
        "versuche Klingenwaffen 3 woche x",
        "versuche SKILL-1 3 stunde x",
        "versuche Klingenwaffen 3 stunde " + "x" * 201,
        'gehe "Sturmhagen',  # open quotation mark
    ],
)
def test_2_wrong_input_shows_help_and_is_no_turn(session, line):
    before = (session.status(), turns(session.conn))

    output = play(session, line)

    assert "Commands:" in output
    assert (session.status(), turns(session.conn)) == before


def test_2b_rejected_actions_are_turns_not_input_errors(session):
    output = play(session, "gehe Atlantis", "versuche SKILL-999 3 stunde x", "wurf 7")

    assert "Commands:" not in output
    assert [code for _, _, code in turns(session.conn)] == ["unknown_location", "unknown_skill", "no_open_roll"]


# --- 3: request_id and stale revision ---


def test_3_every_input_gets_a_new_request_id(session):
    play(session, "gehe Sturmhagen", "gehe Sturmhagen", "gehe Zunfthaus")

    assert turns(session.conn) == [("t-1", "accepted", None), ("t-2", "rejected", "already_there"), ("t-3", "accepted", None)]


def test_3b_stale_revision_reads_again_and_retries_with_a_new_request_id(db_path):
    first, _ = open_session(db_path, "a")
    second, out = open_session(db_path, "b")
    try:
        play(first, "gehe Sturmhagen")  # the second client does not know revision 1

        output = play(second, "schau", "gehe Zunfthaus")

        assert "read it again" in output
        assert turns(second.conn) == [
            ("a-1", "accepted", None),
            ("b-1", "rejected", "stale_revision"),
            ("b-2", "accepted", None),
        ]
        assert second.revision == 2
    finally:
        first.conn.close()
        second.conn.close()


# --- 4: a whole course from a script over standard input ---

SCRIPT = """\
schau
versuche Klingenwaffen 3 stunde Die Tür klemmt
gehe Sturmhagen
wurf 7
gehe Sturmhagen
status
ende
gehe Zunfthaus
"""


def run_cli(db_file: Path, script: str) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "valar.cli", "--db", str(db_file), "--testfigur"],
        input=script,
        capture_output=True,
        text=True,
        cwd=ROOT,
        timeout=60,
        check=True,
    )
    assert result.stderr == ""
    return result.stdout


def test_4_a_whole_run_from_standard_input(tmp_path):
    output = run_cli(tmp_path / "spiel.db", SCRIPT)

    assert output.startswith("New campaign with the test character created.")
    assert "[Day 1, 08:00 · Zunfthaus] > schau" in output  # inputs stand in the log
    assert "Open check: Klingenwaffen, DC 12 (average), bonus +5" in output
    assert "Rejected: A check is open. Roll first. (roll_pending)" in output
    assert "d20 7 +5 = 12 against DC 12: success" in output and "Progress: Klingenwaffen +30 XP, 30 of 90 to 31" in output
    assert "Money: 3 Groschen" in output
    assert "> gehe Zunfthaus" not in output  # after `ende` nothing more is read


def test_4b_end_of_input_ends_the_run(tmp_path):
    output = run_cli(tmp_path / "spiel.db", "gehe Sturmhagen\n")
    assert "Arrived: Sturmhagen" in output


# --- 5: quit and start again ---


def test_5_state_and_open_roll_survive_a_restart(tmp_path):
    db_file = tmp_path / "spiel.db"
    run_cli(db_file, "gehe Sturmhagen\nversuche Klingenwaffen 3 halbtag Ein Gerangel\nende\n")

    output = run_cli(db_file, "status\nwurf 7\n")

    assert "New campaign" not in output  # no second campaign
    assert "[Day 1, 08:05 · Sturmhagen · check open] > status" in output
    assert "Open check: Klingenwaffen" in output
    assert "d20 7 +5 = 12 against DC 12: success" in output
    assert "Now: Day 1, 14:05" in output  # halber Tag gutgeschrieben


# --- Anzeige ---


def test_status_shows_money_clock_figure_and_open_roll(session):
    output = play(session, "versuche Klingenwaffen 3 moment Kleinigkeit", "status")

    assert "Testfigur · Level 1 · Zunfthaus" in output
    assert "Day 1, 08:00 · Revision 1" in output
    assert "Money: 3 Groschen" in output
    assert "Klingenwaffen 30 (0 of 90 XP to 31)" in output
    assert "Open check: Klingenwaffen, DC 12" in output
    assert "Roll now" in output


def test_routine_succeeds_without_a_roll(session):
    """Decision 252: if a 5 or less would do, there is no roll."""
    output = play(session, "versuche Klingenwaffen 1 moment Kleinigkeit", "status")

    assert "Routine (bonus +5 against DC 8): succeeds without a roll" in output
    assert "Roll now" not in output and "Day 1, 08:05 · Revision 1" in output


def test_a_second_success_in_the_scene_teaches_half(session):
    output = play(session, "versuche Klingenwaffen 3 moment a", "wurf 7", "versuche Klingenwaffen 3 moment b", "wurf 8")
    assert "Progress: Klingenwaffen +15 XP, 45 of 90 to 31" in output


def test_look_shows_exits_with_direction_distance_and_time(session):
    output = play(session, "gehe Sturmhagen", "schau")
    assert "Sturmhagen · Day 1, 08:05" in output
    assert "  Glasgrund (NE, 7.5 km, 90 min)" in output
    assert "  Zunfthaus (S, 400 m, 5 min)" in output


def test_quest_turn_in_shows_the_reward(session):
    output = play(session, "abgeben")
    assert "Received: 1 Gulden" in output
    assert "Quest done: guild_shard_order" in output


def test_queries_change_nothing(session):
    before = json.dumps(session.status().model_dump())
    play(session, "schau", "status", "hilfe")
    assert json.dumps(session.status().model_dump()) == before
    assert turns(session.conn) == []


# --- Schritt 1e: Betrachten, Untersuchen, Sammeln ---


@pytest.fixture
def wiki_session(db_path, tmp_path):
    from tests.helpers import TEST_WIKI, content_pointing_to, write_wiki
    from valar import wiki

    write_wiki(tmp_path / "w", TEST_WIKI)
    conn = db.connect(db_path)
    db.init_schema(conn)
    content = content_pointing_to(boomtown="testdorf")
    apply.create_campaign_from_content(conn, cli.CAMPAIGN, content)
    session = cli.Session(
        conn,
        io.StringIO(),
        player_id=content.start_player.player_id,
        content=content,
        wiki=wiki.load(tmp_path / "w"),
        new_request_id=Counter("w"),
    )
    yield session
    conn.close()


def test_1e_look_lists_what_occurs_here(wiki_session):
    out = play(wiki_session, "schau")
    assert "Region: testland · Landscape: moor" in out
    assert "  Sumpfkraut (plant, common, gatherable)" in out
    assert "  wolf (animal, uncommon)" in out


def test_1e_examine_and_gather_by_name(wiki_session):
    out = play(wiki_session, "betrachte Sumpfkraut")
    assert "Sumpfkraut (plant)" in out and "You know: Naturkunde leicht." in out
    assert turns(wiki_session.conn) == []  # examining is no turn

    out = play(wiki_session, "untersuche sumpfkraut", "wurf 20")
    assert "Reason: examine Sumpfkraut" in out
    assert "Learned: Naturkunde extrem." in out

    out = play(wiki_session, "sammle Sumpfkraut", "wurf 15")
    assert "Reason: gather Sumpfkraut" in out and "Gathered: " in out
    assert "Sumpfkraut" in play(wiki_session, "status").split("Pack: ")[1]


def test_1e_unknown_things(wiki_session):
    assert play(wiki_session, "betrachte Bär") == "That is not here.\n"
    assert "(unknown_page)" in play(wiki_session, "sammle Bär")
    assert "(not_gatherable)" in play(wiki_session, "sammle wolf")
    assert "What?" in play(wiki_session, "untersuche")


# --- Schritt 1f: NPCs, Notizen, Kampagnen-Seiten ---


def test_1f_meet_talk_note_and_page(wiki_session):
    out = play(wiki_session, 'triff köhler "Hanne Ruß" Rußige Hände')
    assert "New: Hanne Ruß (Köhler), ID hanne-russ" in out
    assert "People: Hanne Ruß (Köhler): Rußige Hände" in play(wiki_session, "schau")
    assert "You speak with Hanne Ruß (Köhler)." in play(wiki_session, "rede Hanne")

    assert "Noted (rumor)." in play(wiki_session, "notiere gerücht Im Moor spukt es")
    assert "Rumor: Im Moor spukt es" in play(wiki_session, "notizen")

    out = play(wiki_session, 'seite heilkraut "Graue Minze" Wächst im Schlamm')
    assert "New campaign page: Graue Minze (Pflanze), ID graue-minze" in out
    assert "Graue Minze (plant, uncommon, gatherable)" in play(wiki_session, "schau")


def test_1f_wrong_input(wiki_session):
    assert "(unknown_template)" in play(wiki_session, 'triff drache "Bob" groß')
    assert "meet needs" in play(wiki_session, "triff köhler")
    assert "(important_figure)" in play(wiki_session, 'triff köhler "Graf Kuno von Testhausen" Ein Graf')
    assert "(unknown_npc)" in play(wiki_session, "rede niemand")
    assert "Nothing noted yet." in play(wiki_session, "notizen")


# --- Schritt 1g: Vergleichsprobe ---


def test_1g_contest_shows_the_npc_roll_before_the_players_roll(wiki_session):
    play(wiki_session, 'triff köhler "Hanne Ruß" Rußige Hände')
    out = play(wiki_session, "vergleiche Täuschen Hanne augenblick Sie soll mir glauben")
    assert "Opposed roll: Hanne Ruß rolls" in out and "(Menschenkenntnis). That is the DC" in out
    assert "Open check: Täuschen, DC" in out
    assert "d20 20" in play(wiki_session, "wurf 20")
    assert "(no_counter_skill)" in play(wiki_session, "vergleiche Naturkunde Hanne augenblick x")
    assert "contest needs" in play(wiki_session, "vergleiche Täuschen Hanne")


# --- Schritt 1h: Schlafen, Zustand, Knappheit ---


def test_1h_sleep_status_and_scarcity(wiki_session):
    out = play(wiki_session, "status")
    assert "Hunger: Satt · Exhaustion: Ausgeruht (0 h awake) · Weather: Kühler Altweibersommer" in out
    assert "3 ration" in out  # in the test wiki without a page of its own: the ID

    out = play(wiki_session, "schlafe")
    assert "Slept. Rested." in out and "Now: Day 1, 20:00" in out  # 8 o'clock: 12 hours at most
    out = play(wiki_session, "schlafe")
    assert "Midnight: Day 2, weather: " in out and "Ate a ration." in out

    out = play(wiki_session, "knapp Sumpfkraut weg woche Abgegrast")
    assert "Marked: Sumpfkraut is gone here." in out
    assert "(scarce)" in play(wiki_session, "sammle Sumpfkraut")
    assert "LEVEL: scarce or gone" in play(wiki_session, "knapp Sumpfkraut viel tag x")


# --- step 1j: looking things up and context ---


def test_1j_lookup_and_context_are_queries(wiki_session):
    out = play(wiki_session, "suche Sumpfkraut")
    assert out.startswith("1. Sumpfkraut")
    assert "Nothing found." in play(wiki_session, "suche xyzzy")
    out = play(wiki_session, "kontext Ich pflücke Sumpfkraut")
    assert out.startswith("# State") and "# From the library" in out and "tokens of world knowledge" in out
    assert turns(wiki_session.conn) == []
