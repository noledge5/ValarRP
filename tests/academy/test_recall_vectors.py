"""The game master recalls by meaning when vectors are there (decision 288). Runs with VALAR_SETTING=academy."""

from datetime import UTC, datetime

from tests.academy.test_academy import CAMPAIGN, PLAYER, SETTINGS, conn, story  # noqa: F401 (fixture)
from tests.academy.test_recall_scene import lived
from tests.academy.test_threads import at, setup
from tests.helpers import FakeTransport
from valar import llm, turn_pipeline
from valar.content import CONTENT


def teller(conn, transport):
    settings = SETTINGS.model_copy(update={"embedding": llm.EmbeddingSettings(base_url="https://frei.example/v1",
                                                                              key_env="FREI_KEY")})
    client = llm.ModelClient(settings, llm.Ledger(conn), transport=transport, environ={"FREI_KEY": "k"},
                             now=lambda: datetime(2026, 11, 29, tzinfo=UTC))
    return turn_pipeline.Storyteller(conn, client, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT)


def test_an_old_moment_comes_back_by_its_meaning(conn):
    setup(conn, "library", at(3, 10))
    lived(conn, 0, "Ida, where do you keep your letters?",
          "Ida glances round, then shows you the loose stone behind the Farsight hearth.", "Talked with Ida.")
    for n in range(1, 9):
        lived(conn, n, "I eat.", "You eat your porridge while the rain beats on the glass.", "Ate.")
    transport = FakeTransport(story("You think of the hearth and the stone."), story("You read on by the window."))
    transport.synonyms = {"post": "letter", "letters": "letter", "mail": "letter", "hidden": "hide", "hides": "hide",
                          "stashed": "hide", "keep": "hide", "stone": "hide"}
    master = teller(conn, transport)
    master.play("r1", "Where has my friend stashed her mail?")  # no word of the old scene but its meaning
    prompt = transport.requests[0]["body"]["messages"][1]["content"]
    assert "# Remembered" in prompt and "loose stone behind the Farsight hearth" in prompt
    assert len(transport.embeddings) == 2  # the records once, then the input

    transport.embedding_error = 503  # vectors fail: the turn goes on, with words alone
    master.play("r2", "I read about the storms.")
    assert len(transport.requests) == 2
