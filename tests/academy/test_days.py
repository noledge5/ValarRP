"""Day summaries (decision 264)."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import days, llm


def diary(text, lasting=()):
    return chat(json.dumps({"text": text, "lasting": list(lasting)}))


def test_a_new_day_sums_up_the_last_and_the_game_master_remembers_it(conn):
    transport = FakeTransport(
        story("You promise Lene to meet her at the library tomorrow evening.", []),
        story("You go to bed in the tower.", [{"type": "sleep"}]),
        story("Morning light falls on the frost-covered window.", []),
    )
    transport.diary = [diary("The character arrived and promised Lene to meet her at the library.",
                             ["Promised Lene Achterberg to meet at the library on day 2 in the evening."])]
    master = teller(conn, transport)
    master.play("t1", "I promise Lene to meet her in the library tomorrow evening.")
    master.play("t2", "I go to bed.")
    assert len(transport.diaries) == 1
    assert "promise Lene" in transport.diaries[0]["body"]["messages"][1]["content"]
    master.play("t3", "I get up.")
    prompt = transport.prompts()[-1]
    assert "# Earlier days" in prompt and "Day 1: The character arrived" in prompt
    assert "# What stays with the character" in prompt and "Promised Lene Achterberg" in prompt
    assert days.journal(conn, CAMPAIGN, PLAYER)[0][0] == 1


def test_a_failed_summary_costs_nothing_and_the_next_covers_both(conn):
    transport = FakeTransport(story("You go to bed early.", [{"type": "sleep"}]))
    transport.diary = [llm.ModelError("no_provider", "down")]
    result = teller(conn, transport).play("t1", "I go to bed.")
    assert result.narration and days.journal(conn, CAMPAIGN, PLAYER) == []
    assert len(days.pending(conn, CAMPAIGN, PLAYER)) == 1
