"""How a turn went between storyteller and engine, as the engine room shows it (decision 347)."""

import io
import json
import typing

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport
from valar import changes, cli, insight, insight_web, models
from valar.content import CONTENT
from valar.journal import Journal


def played(conn, tmp_path, said, *replies):
    """A turn with the log of its calls, as the web app keeps it; the insight of it, and the page."""
    journal = Journal(tmp_path / "log.db")
    master = teller(conn, FakeTransport(*replies))
    master.client.call_log = journal.calls(player_id=PLAYER, request_id="t1")
    master.play("t1", said)
    with journal.reading() as log:
        turns, more = insight.turns(conn, log, CAMPAIGN, PLAYER)
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    return turns[0], insight_web.page(session, turns, more, players={PLAYER: "x"}, cost=lambda *_: 1200)


def test_each_proposal_shows_what_the_engine_made_of_it(conn, tmp_path):
    conn.execute("UPDATE player SET location_id = 'storm_hall', money_pennies = 5")
    turn, page = played(conn, tmp_path, "I walk to the library and look for a <b>book</b>.", story("You walk through the court to the library.", [
        {"type": "move", "to": "Library"},
        {"type": "pay", "amount": "3 Groschen", "to": "found", "reason": "a book"},
        {"type": "place", "text": "A window stands open <script>alert(1)</script>"}]))
    fates = {p.kind: p.fate for call in turn.calls for p in call.proposals}
    assert fates["move"] == "taken" and fates["pay"] in ("refused", "nothing") and fates["place"] == "taken"
    assert turn.corrections  # the money that was not there: told to the storyteller
    assert "<script>" not in page and "&lt;script&gt;" in page and "<b>book" not in page
    assert "Library" in page and "Its craft and the world" in page and "0.12" in page


def test_the_engines_own_steps_stand_apart_and_a_turn_without_a_log_says_so(conn, tmp_path):
    turn, _ = played(conn, tmp_path, "I look around.", story())
    assert [step.kind for step in turn.own] == ["pass_time"] and turn.calls[0].proposals == []
    turns, _ = insight.turns(conn, None, CAMPAIGN, PLAYER)
    assert turns[0].calls == [] and turns[0].own
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    assert "older than the log keeps" in insight_web.page(session, turns, None, players={}, cost=lambda *_: None)


def test_an_unreadable_reply_is_shown_as_one(conn, tmp_path):
    turn, page = played(conn, tmp_path, "I look around.", story())
    call = turn.calls[0]
    call.outcome, call.error, call.proposals = "invalid", "no JSON", []
    session = cli.Session(conn, io.StringIO(), player_id=PLAYER, campaign_id=CAMPAIGN, content=CONTENT)
    assert "could not be read" in insight_web.page(session, [turn], None, players={}, cost=lambda *_: None)
    assert insight._read_reply("[1]") == insight._read_reply(None) == insight._read_reply("{") == []
    assert insight.sections([{"role": "user", "content": "# Task: opening\nx\n# People here (now)\ny"}]) == [("Task", 18), ("People here", 21)]


def test_the_page_shows_what_the_librarian_brought_and_why(conn, tmp_path):
    conn.execute("UPDATE player SET location_id = 'library'")
    turn, page = played(conn, tmp_path, "I read about snakes whose venom makes medicine.", story("You read in it for a while."))
    entries, memories = insight.library(turn.calls[0].messages, {"Lance viper", "Horned viper"})
    assert [title for title, _ in entries][:1] == ["Lance viper"] and memories == []
    assert "What the librarian brought" in page and "by the words: " in page and "venom" in page
    assert insight.library([{"role": "user", "content": "# Remembered (x)\n- Day 1: a <i>raven</i>\n\n# Place\n- no"}], set()) == ([], ["Day 1: a <i>raven</i>"])
    assert insight.library([{"role": "user", "content": "# From the library (x)\nWolf: Grey.\nIt howls. [Knows it: A]\n- Raven: Black. [Nobody here has heard of it]"}],
                           {"Wolf", "Raven"})[0] == [("Wolf", "Knows it: A"), ("Raven", "Nobody here has heard of it")]


def test_every_change_and_action_has_its_words():
    kinds = {typing.get_args(model.model_fields["type"].annotation)[0] for model in vars(changes).values()
             if isinstance(model, type) and "type" in getattr(model, "model_fields", {})}
    assert kinds - {"NewPerson"} <= set(insight.ACTIONS) and kinds <= set(insight_web.KINDS)
    actions = {typing.get_args(model.model_fields["type"].annotation)[0] for model in vars(models).values()
               if isinstance(model, type) and "type" in getattr(model, "model_fields", {})}
    assert {kind for some in insight.ACTIONS.values() for kind in some} <= actions
    assert json.dumps(sorted(set(insight_web.STEPS) - actions)) == "[]"
