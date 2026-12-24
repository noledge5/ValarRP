"""The story so far (decision 315): the memory keeps its size however long the game goes on."""

import json

from tests.academy.test_academy import CAMPAIGN, PLAYER, conn, story, teller  # noqa: F401 (fixture)
from tests.helpers import FakeTransport, chat
from valar import apply, days, llm


def lived(conn, first, last, words=60):
    for day in range(first, last + 1):
        conn.execute("INSERT INTO exchange (campaign_id, player_id, request_id, player_input, narration) VALUES (?, ?, ?, 'x', 'y')",
                     (CAMPAIGN, PLAYER, f"old{day}"))
        upto = conn.execute("SELECT max(exchange_id) FROM exchange").fetchone()[0]
        apply.record_day_summary(conn, campaign_id=CAMPAIGN, player_id=PLAYER, day=day, upto=upto,
                                 text=f"On day {day} " + "the character studied hard and spoke with Ida. " * (words // 8),
                                 lasting=(f"Fact of day {day} about Ida Kessler.",))


def chapter(text="The character befriended Ida and made an enemy of Casimir in the first weeks.", lasting=("Casimir is an enemy.",)):
    return chat(json.dumps({"text": text, "lasting": list(lasting)}))


def test_days_out_of_view_are_retold_and_stay_in_the_prompt(conn):
    lived(conn, 1, 20)
    before = days.recall(conn, CAMPAIGN, PLAYER)
    assert len(before.hidden) >= days.CHAPTER_DAYS and before.story == ""
    transport = FakeTransport(chapter())
    client = teller(conn, transport).client
    assert days.retell(conn, client, CAMPAIGN, PLAYER)
    asked = transport.requests[0]["body"]["messages"][1]["content"]
    assert "On day 1 " in asked and "(day 1) Fact of day 1 about Ida Kessler." in asked
    after = days.recall(conn, CAMPAIGN, PLAYER)
    assert after.story.startswith(f"Until day {before.hidden[-1]['day']}: The character befriended Ida")
    assert after.hidden == [] and after.days == before.days
    assert after.lasting[0] == "Casimir is an enemy." and not any("day 1)" in line for line in after.lasting)
    assert not days.retell(conn, client, CAMPAIGN, PLAYER)  # nothing left out of view

    transport.replies.append(story("Ida looks up from her book and waits."))
    teller(conn, transport).play("t1", "I greet Ida.")
    prompt = transport.requests[-1]["body"]["messages"][1]["content"]
    assert prompt.index("# The story so far, in short") < prompt.index("# Earlier days")


def test_the_next_chapter_builds_on_the_last(conn):
    lived(conn, 1, 20)
    transport = FakeTransport(chapter(), chapter("They fell out, and made up again after the storm had passed.", ()))
    client = teller(conn, transport).client
    days.retell(conn, client, CAMPAIGN, PLAYER)
    lived(conn, 21, 32)
    assert days.retell(conn, client, CAMPAIGN, PLAYER)
    asked = transport.requests[1]["body"]["messages"][1]["content"]
    assert "The character befriended Ida" in asked and "- Casimir is an enemy." in asked and "On day 1 " not in asked
    assert "They fell out" in days.recall(conn, CAMPAIGN, PLAYER).story


def test_a_failed_retelling_costs_nothing(conn):
    lived(conn, 1, 20)
    client = teller(conn, FakeTransport(llm.TransportError("down"), llm.TransportError("down"))).client
    try:
        days.retell(conn, client, CAMPAIGN, PLAYER)
    except llm.ModelError:
        pass
    assert days.recall(conn, CAMPAIGN, PLAYER).story == "" and len(days.recall(conn, CAMPAIGN, PLAYER).hidden) >= days.CHAPTER_DAYS


def test_the_prompt_stays_the_same_size_after_a_hundred_days(conn):
    replies = [chapter("The character lived through it. " * 20, [f"Fact {n} that still holds for Ida." for n in range(12)]) for _ in range(40)]
    client = teller(conn, FakeTransport(*replies)).client
    sizes = []
    for day in range(1, 101):
        lived(conn, day, day)
        days.retell(conn, client, CAMPAIGN, PLAYER)
        memory = days.recall(conn, CAMPAIGN, PLAYER)
        sizes.append(len(memory.story) + sum(map(len, memory.days)) + sum(map(len, memory.lasting)))
        assert len(memory.hidden) <= days.CHAPTER_DAYS
    assert max(sizes[60:]) <= max(sizes[:60]) + 50
