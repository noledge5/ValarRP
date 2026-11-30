"""The character's own questline (decision 285): written once from family, background and keepsake, then kept like
the school's secrets. Runs with VALAR_SETTING=academy."""

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller, turn  # noqa: F401 (fixture)
from tests.academy.test_threads import at, quiet_minute, seen, setup
from tests.helpers import FakeTransport, chat
from valar import own_story
from valar.resolve import own_key

OWN = own_key(PLAYER)
from valar.content import CONTENT
from valar.models import RecordFact


def test_it_is_written_once_and_kept_to_the_world(conn):
    setup(conn, "library", at(3, 10))
    family = next(iter(CONTENT.families))
    conn.execute("UPDATE player SET keepsake = 'A cracked brass compass', background = 'Raised by an aunt.',"
                 " family = ?", (family,))
    transport = FakeTransport(story("You turn a page while the rain ticks at the window."), story("You turn another page and the candle gutters."))
    master = teller(conn, transport)
    master.play("r1", "I read.")
    master.play("r2", "I read on.")
    assert len(transport.owns) == 1  # once
    kept = own_story.load(conn, CAMPAIGN, PLAYER)
    assert kept.places == ("library",) and kept.people == ("raabe",)  # "nowhere" dropped
    asked = transport.owns[0]["body"]["messages"][1]["content"]
    assert "Keepsake: A cracked brass compass" in asked and "Background: Raised by an aunt." in asked
    assert f"Family: {CONTENT.families[family].name}" in asked and "- library: Library" in asked
    assert CONTENT.threads["stall"].truth not in asked  # the school's secrets: titles only


def test_it_comes_into_the_scene_like_a_school_secret(conn):
    setup(conn, "library", at(3, 0) + quiet_minute(3, OWN))
    teller(conn, FakeTransport(story("You turn a page while the rain ticks at the window."))).play("r1", "I read.")
    text = seen(conn)
    assert "The letter that was never sent" in text and f'note subject "{OWN}"' in text
    assert "asking her to take the child in" not in text  # the truth waits
    turn(conn, "n1", RecordFact(text="A letter in my mother's hand lies in a book.", subject=OWN))
    turn(conn, "n2", RecordFact(text="The Rector paused at my name.", subject=OWN))
    assert "asking her to take the child in" in seen(conn)
    setup(conn, "beast_yard", at(3, 0) + quiet_minute(3, OWN))
    assert "The letter that was never sent" not in seen(conn)


def test_if_the_model_fails_play_goes_on_and_it_stops_trying(conn):
    setup(conn, "library", at(3, 10))
    transport = FakeTransport(*[story("You turn a page while the rain ticks at the window.") for _ in range(5)])
    transport.own = [chat("no json") for _ in range(20)]
    master = teller(conn, transport)
    for n in range(own_story.ATTEMPTS + 1):
        assert master.play(f"r{n}", "I read.").narration
    calls = len(transport.owns)
    master.play("r9", "I read.")
    assert len(transport.owns) == calls and own_story.load(conn, CAMPAIGN, PLAYER) is None
    assert conn.execute("SELECT attempts FROM own_thread").fetchone()[0] == own_story.ATTEMPTS


def test_a_missing_title_is_named_by_the_code():  # measured with Grok (decision 285)
    written = own_story.OwnThread(truth="x" * 30, traces=("a", "b"), places=("library",), words=("tin whistle",),
                                  stakes="It costs something.")
    assert own_story.check(written, CONTENT).title == "The character's own past: tin whistle"


def test_a_questline_tied_to_nothing_of_this_world_is_not_kept():
    written = own_story.OwnThread(title="Nowhere", truth="x" * 30, traces=("a", "b"), places=("atlantis",),
                                  people=("nobody",), stakes="It costs something.")
    assert own_story.check(written, CONTENT) is None


def test_in_a_shared_game_each_own_story_is_apart(conn):  # decision 287
    from tests.helpers import OWN_STORY
    from valar import apply, queries, resolve

    other = "zweite"
    conn.execute("INSERT INTO player (campaign_id, player_id, name, location_id) SELECT campaign_id, ?, 'Zweite',"
                 " location_id FROM player WHERE player_id = ?", (other, PLAYER))
    for player in (PLAYER, other):
        thread = own_story.check(own_story.OwnThread(**OWN_STORY), CONTENT)
        apply.keep_own_thread(conn, CAMPAIGN, player, thread.model_dump_json())
    mine = resolve.threads_of(conn, CAMPAIGN, PLAYER, CONTENT)
    theirs = resolve.threads_of(conn, CAMPAIGN, other, CONTENT)
    assert own_key(PLAYER) in mine and own_key(PLAYER) not in theirs and own_key(other) in theirs
    conn.execute("INSERT INTO thread_outcome (campaign_id, thread, day, text) VALUES (?, ?, 3, 'Told the Rector.')",
                 (CAMPAIGN, own_key(PLAYER)))
    changed = queries.thread_changes(conn, CAMPAIGN)
    assert own_key(PLAYER) in changed and own_key(other) not in changed
