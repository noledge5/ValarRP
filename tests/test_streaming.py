"""Streaming the story while the model writes (decision 270)."""

import json

from tests.helpers import FakeTransport
from tests.test_web import (  # noqa: F401 (fixtures)
    PLAYER, TO_TOWN, Browser, data_dir, decide, game_db, make_app, tell, test_wiki,
)
from valar import llm


class StreamingTransport(FakeTransport):
    """Plays the scripted replies as an event stream, seven characters at a time."""

    def post_stream(self, url, headers, body, timeout, first_byte=None):
        self.first_bytes = [*getattr(self, "first_bytes", []), first_byte]
        response = self.post(url, headers, body, timeout)
        if response.status != 200:
            return response.status, iter([response.body])
        content = json.loads(response.body)["choices"][0]["message"]["content"]
        pieces = [content[i:i + 7] for i in range(0, len(content), 7)]
        lines = [b": OPENROUTER PROCESSING\n"]
        lines += [("data: " + json.dumps({"choices": [{"delta": {"content": p}}]}) + "\n\n").encode() for p in pieces]
        lines += [b'data: {"choices": [], "usage": {"prompt_tokens": 50, "completion_tokens": 9}}\n\n', b"data: [DONE]\n"]
        return 200, iter(lines)


def events(text):
    out = []
    for block in text.split("\n\n"):
        if block.strip():
            kind = block.split("\n")[0].removeprefix("event: ")
            data = "\n".join(line[6:] for line in block.split("\n") if line.startswith("data: "))
            out.append((kind, data))
    return out


def test_the_story_field_is_read_while_it_is_written():
    assert llm.story_text('{"changes": []') is None
    assert llm.story_text('{"text": "One') == "One"
    assert llm.story_text('{"text": "a \\n b') == "a \n b"
    assert llm.story_text('{"text": "say \\"hi\\"", "x"') == 'say "hi"'
    assert llm.story_text('{"text": "\\u00e4') == "\u00e4"
    assert llm.story_text('{"text": "cut \\u00') == "cut "


def test_the_turn_streams_its_story_then_sends_the_parts(game_db, data_dir, test_wiki):
    transport = StreamingTransport(decide(TO_TOWN), tell("Du gehst den Hang hinunter in die Stadt."))
    browser = Browser(make_app(data_dir, test_wiki, transport))
    page = browser.get(f"/spiel/{PLAYER}")
    result = browser.call("POST", f"/spiel/{PLAYER}/zug", {"request_id": page.request_id(), "eingabe": "Ich gehe."},
                          headers={"HTTP_ACCEPT": "text/event-stream"})
    assert result.headers["Content-Type"].startswith("text/event-stream")
    seen = events(result.text)
    texts = [json.loads(data)["text"] for kind, data in seen if kind == "text"]
    assert len(texts) > 2 and texts[-1] == "Du gehst den Hang hinunter in die Stadt."
    kind, data = seen[-1]
    assert kind == "done" and "Du gehst den Hang hinunter" in json.loads(data)["teile"]["verlauf"]
    assert transport.requests[-1]["body"].get("stream") is True
    assert transport.first_bytes[-1] == 20  # decision 274: a silent provider hands over after 20 s


def test_without_a_stream_the_turn_answers_as_before(game_db, data_dir, test_wiki):
    browser = Browser(make_app(data_dir, test_wiki, FakeTransport(decide(TO_TOWN), tell("Du gehst."))))
    page = browser.get(f"/spiel/{PLAYER}")
    result = browser.call("POST", f"/spiel/{PLAYER}/zug", {"request_id": page.request_id(), "eingabe": "Ich gehe."},
                          headers={"HTTP_ACCEPT": "text/event-stream"})
    assert events(result.text)[-1][0] == "done"


def test_what_the_player_need_not_wait_for_runs_after_the_reply_and_before_the_next_turn(game_db, data_dir, test_wiki,
                                                                                        monkeypatch):  # decision 311
    import threading
    from valar import gm
    go, done = threading.Event(), []

    def slow(self, day):
        assert go.wait(5)
        done.append(day)

    monkeypatch.setattr(gm.GameMaster, "_end_of_day", slow)
    app = make_app(data_dir, test_wiki, FakeTransport(decide(TO_TOWN), tell("Du gehst.")))
    app.aside = True
    browser = Browser(app)
    page = browser.get(f"/spiel/{PLAYER}")
    result = browser.call("POST", f"/spiel/{PLAYER}/zug", {"request_id": page.request_id(), "eingabe": "Ich gehe."})
    assert "Du gehst." in result.text and done == [] and app.lock.locked()  # answered; the next turn has to wait
    go.set()
    assert app.lock.acquire(timeout=5) and done == [1]
    app.lock.release()


def test_a_turn_that_breaks_leaves_the_lock_free(game_db, data_dir, test_wiki, monkeypatch):  # decision 329
    app = make_app(data_dir, test_wiki, FakeTransport(decide(TO_TOWN), tell("Du gehst.")))
    app.aside = True
    browser = Browser(app)
    page = browser.get(f"/spiel/{PLAYER}")

    def broken(*args, **kwargs):
        raise RuntimeError("no page")

    monkeypatch.setattr(app, "play_response", broken)
    try:
        browser.call("POST", f"/spiel/{PLAYER}/zug", {"request_id": page.request_id(), "eingabe": "Ich gehe."})
    except RuntimeError:
        pass
    assert app.lock.acquire(timeout=5)
    app.lock.release()
