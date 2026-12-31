import json
import sqlite3

from valar import apply, llm
from valar.content import CONTENT, CRYSTAL_SHARD, GUILD_HALL, GUILD_SHARD_ORDER, Content, QuestDef
from valar.models import AddItems, AttemptAction, Examine, Gather, Move, SetQuestStatus, SubmitQuestItems, SubmitRoll
from valar.turns import submit_turn

CAMPAIGN = "campaign-1"
PLAYER = "player-1"
START_MONEY = 30  # Pfennig, not 0 on purpose: the reward is added, not set
SKILL = "SKILL-101"  # Klingenwaffen, Leit-Attribute STR / GES
REASON = "Der Schürfer schlägt sich zum Ausgang durch"


def shards(conn: sqlite3.Connection, campaign_id: str = CAMPAIGN, player_id: str = PLAYER) -> int:
    row = conn.execute(
        "SELECT quantity FROM inventory WHERE campaign_id = ? AND player_id = ? AND item_id = ?",
        (campaign_id, player_id, CRYSTAL_SHARD),
    ).fetchone()
    return row["quantity"] if row else 0


def money(conn: sqlite3.Connection, campaign_id: str = CAMPAIGN, player_id: str = PLAYER) -> int:
    return conn.execute(
        "SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchone()["money_pennies"]


def quest_status(
    conn: sqlite3.Connection, campaign_id: str = CAMPAIGN, player_id: str = PLAYER
) -> str | None:
    row = conn.execute(
        "SELECT status FROM quest_state WHERE campaign_id = ? AND player_id = ? AND quest_id = ?",
        (campaign_id, player_id, GUILD_SHARD_ORDER),
    ).fetchone()
    return row["status"] if row else None


def location(conn: sqlite3.Connection, player_id: str = PLAYER) -> str:
    return conn.execute(
        "SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?", (CAMPAIGN, player_id)
    ).fetchone()["location_id"]


def set_game_minutes(conn: sqlite3.Connection, minutes: int, campaign_id: str = CAMPAIGN) -> None:
    """Sets the clock from outside (test set-up), without a turn."""
    conn.execute("UPDATE campaign SET game_minutes = ? WHERE campaign_id = ?", (minutes, campaign_id))


def campaign_row(conn: sqlite3.Connection, campaign_id: str = CAMPAIGN) -> sqlite3.Row:
    return conn.execute(
        "SELECT revision, game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)
    ).fetchone()


def turn_count(conn: sqlite3.Connection, campaign_id: str = CAMPAIGN) -> int:
    return conn.execute("SELECT count(*) FROM turn WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]


def last_turn(conn: sqlite3.Connection) -> sqlite3.Row:
    return conn.execute("SELECT * FROM turn ORDER BY turn_id DESC LIMIT 1").fetchone()


def submit(conn: sqlite3.Connection, request_id: str, expected_revision: int, **overrides):
    """Submits the default player's hand-in; `overrides` replace single arguments."""
    request = {
        "campaign_id": CAMPAIGN,
        "player_id": PLAYER,
        "request_id": request_id,
        "expected_revision": expected_revision,
        "action": SubmitQuestItems(quest_id=GUILD_SHARD_ORDER),
    } | overrides
    return submit_turn(conn, **request)


def attempt(
    conn: sqlite3.Connection,
    request_id: str,
    expected_revision: int,
    *,
    difficulty: str = "DIFF-03",
    skill_id: str = SKILL,
    duration: str = "moment",
    **overrides,
):
    action = AttemptAction(skill_id=skill_id, difficulty=difficulty, duration=duration, reason=REASON)
    return submit(conn, request_id, expected_revision, action=action, **overrides)


def move(conn: sqlite3.Connection, request_id: str, expected_revision: int, destination_id: str, **overrides):
    return submit(conn, request_id, expected_revision, action=Move(destination_id=destination_id), **overrides)


def examine(conn: sqlite3.Connection, request_id: str, expected_revision: int, page_id: str, **overrides):
    return submit(conn, request_id, expected_revision, action=Examine(page_id=page_id), **overrides)


def gather(conn: sqlite3.Connection, request_id: str, expected_revision: int, page_id: str, **overrides):
    return submit(conn, request_id, expected_revision, action=Gather(page_id=page_id), **overrides)


def roll(conn: sqlite3.Connection, request_id: str, expected_revision: int, value: int, **overrides):
    return submit(conn, request_id, expected_revision, action=SubmitRoll(value=value), **overrides)


def skill_row(
    conn: sqlite3.Connection, skill_id: str = SKILL, campaign_id: str = CAMPAIGN, player_id: str = PLAYER
) -> tuple[int, int, int] | None:
    """(value, ticks, raises) or None if there is no row (skill value 0)."""
    row = conn.execute(
        "SELECT value, ticks, ups FROM player_skill"
        " WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
        (campaign_id, player_id, skill_id),
    ).fetchone()
    return tuple(row) if row else None


def attribute_points(conn: sqlite3.Connection, player_id: str = PLAYER) -> int:
    return conn.execute(
        "SELECT attribute_points FROM player WHERE campaign_id = ? AND player_id = ?",
        (CAMPAIGN, player_id),
    ).fetchone()[0]


def total_ups(conn: sqlite3.Connection, player_id: str = PLAYER) -> int:
    return conn.execute(
        "SELECT COALESCE(SUM(ups), 0) FROM player_skill WHERE campaign_id = ? AND player_id = ?",
        (CAMPAIGN, player_id),
    ).fetchone()[0]


def open_roll_row(conn: sqlite3.Connection, campaign_id: str = CAMPAIGN) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM open_roll WHERE campaign_id = ?", (campaign_id,)).fetchone()


def add_campaign(conn: sqlite3.Connection, campaign_id: str, *, seed: int = 0) -> None:
    """A campaign with a fixed seed, so that weather and the code's rolls stay the same in tests."""
    apply.create_campaign(conn, campaign_id, seed=seed)


def add_player(
    conn: sqlite3.Connection,
    player_id: str = PLAYER,
    *,
    campaign_id: str = CAMPAIGN,
    location_id: str = GUILD_HALL,
    shards: int = 0,
    quest: str | None = None,
    money_pennies: int = START_MONEY,
    attributes: dict[str, int] | None = None,
    skills: dict[str, int] | None = None,
) -> None:
    """Creates a player; `quest` is None (never accepted), "active" or "completed"."""
    effects = []
    if shards:
        effects.append(AddItems(item_id=CRYSTAL_SHARD, quantity=shards))
    if quest:
        effects.append(SetQuestStatus(quest_id=GUILD_SHARD_ORDER, status=quest))
    conn.execute("BEGIN")
    apply.create_player(
        conn,
        campaign_id,
        player_id,
        name=player_id,
        location_id=location_id,
        money_pennies=money_pennies,
        attributes=attributes,
        skills=skills,
    )
    apply.apply_effects(conn, campaign_id, player_id, effects)
    conn.execute("COMMIT")


def custom_content(*, location=GUILD_HALL, quantity=5, reward=100, minutes=10) -> Content:
    quest = QuestDef(
        quest_id=GUILD_SHARD_ORDER,
        turn_in_location_id=location,
        item_id=CRYSTAL_SHARD,
        quantity=quantity,
        reward_pennies=reward,
    )
    # Through the constructor, so that the content is checked.
    return Content(**(dict(CONTENT) | {"quests": {GUILD_SHARD_ORDER: quest}, "action_minutes": {"submit_quest_items": minutes}}))


def assert_only_log_changed(before: dict[str, list[tuple]], after: dict[str, list[tuple]]) -> None:
    """Rejected means: state, time and revision unchanged, only one more entry in the log."""
    state_tables = set(before) - {"turn", "sqlite_sequence"}
    assert {t: after[t] for t in state_tables} == {t: before[t] for t in state_tables}
    assert len(after["turn"]) == len(before["turn"]) + 1
    assert after["turn"][:-1] == before["turn"]  # earlier entries untouched


def dump_state(conn: sqlite3.Connection) -> dict[str, list[tuple]]:
    """The whole content of all tables, to compare before and after."""
    tables = [
        row["name"]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name")
        if not row["name"].startswith("recall")  # the recall index is derived from the tables (decision 283)
    ]
    return {
        table: [tuple(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY rowid")]
        for table in tables
    }


# --- test wiki (step 1d2): test data, no world content ---


def page(type_: str, valar: str = "", *, extra: str = "", body: str = "Text.") -> str:
    """A wiki page with a type, an optional block `valar` (as YAML lines) and text."""
    block = "valar:\n" + "".join(f"  {line}\n" for line in valar.strip().splitlines()) if valar else ""
    return f"---\ntype: {type_}\n{extra}{block}---\n{body}\n"


# fixed headings for places and NPC types (decision 203)
PLACE_BODY = "Text.\n\n## Stimmung\nRuhig.\n\n## Leute\nBauern.\n\n## Konflikte\nKeine."
NPC_BODY = "Text.\n\n## Stimme\nRau.\n\n## Will\nRuhe.\n\n## Fürchtet\nFeuer."

TEST_WIKI = {
    "regionen/oberland.md": page("Region"),
    "regionen/testland.md": page("Region", "parent: oberland"),
    "landschaften/moor.md": page("Landschaft"),
    "landschaften/wald.md": page("Landschaft"),
    "orte/testdorf.md": page(
        "Ort",
        "region: testland\nlandscapes: [moor]\nwealth: 2\nruled_by: testmacht\nknowledge:\n"
        "  - {skill: SKILL-405, difficulty: DIFF-03, text: Unter der Brücke liegt ein Versteck.}",
        body=PLACE_BODY,
    ),
    "orte/anderswo.md": page("Ort", "region: oberland\nlandscapes: [wald]\nwealth: 4\nruled_by: testmacht", body=PLACE_BODY),
    "maechte/testmacht.md": page("Macht", extra="title: Testmacht\n"),
    "pflanzen/sumpfkraut.md": page(
        "Pflanze",
        "occurs:\n  - {where: testland, frequency: rare}\n  - {where: moor, frequency: common}\n"
        "item: {value_pennies: 3, gather_skill: SKILL-408}\nknowledge:\n"
        "  - {skill: SKILL-408, difficulty: DIFF-02, text: Naturkunde leicht.}\n"
        "  - {skill: SKILL-408, difficulty: DIFF-04, text: Naturkunde schwer.}\n"
        "  - {skill: SKILL-408, difficulty: DIFF-06, text: Naturkunde extrem.}\n"
        "  - {skill: SKILL-407, difficulty: DIFF-07, text: Alchemie legendär.}",
        extra="title: Sumpfkraut\n",
    ),
    "tiere/wolf.md": page("Tier", "occurs:\n  - {where: oberland, frequency: uncommon}"),
    "tiere/dorfkatze.md": page("Tier", "occurs:\n  - {where: testdorf, frequency: very_rare}\n  - {where: moor, frequency: common}"),
    "tiere/auerochse.md": page("Tier", "occurs:\n  - {where: testland, frequency: rare}", extra="status: deprecated\n"),
    "npc-typen/koehler.md": page(
        "NPC-Typ",
        "occurs:\n  - {where: wald, frequency: common}\ntemplate:\n"
        "  attributes: {STR: [9, 13], WEI: [12, 12]}\n  skills: {SKILL-402: [10, 30]}\n  money_pennies: [0, 40]",
        extra="title: Köhler\n",
        body=NPC_BODY,
    ),
    "personen/graf-test.md": page("Person", extra="title: Graf Kuno von Testhausen\n"),
}


def write_wiki(root, pages: dict[str, str]) -> None:
    for rel, text in pages.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def content_pointing_to(*, indoors: tuple[str, ...] = (), **pages: str | None) -> Content:
    """Test content whose places point to pages of the test wiki (e.g. boomtown="testdorf").
    All places lie outdoors except those named in `indoors`."""
    locations = {
        key: location.model_copy(update={"wiki": pages.get(key), "indoors": key in indoors})
        for key, location in CONTENT.locations.items()
    }
    return Content(**(dict(CONTENT) | {"locations": locations}))


# --- a fake for the model client (steps 2a and 2b), without the net ---


def chat(content: str, prompt_tokens: int | None = 100, completion_tokens: int | None = 10) -> llm.HttpResponse:
    usage = {} if prompt_tokens is None else {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
    body = {"choices": [{"message": {"role": "assistant", "content": content}}], "usage": usage}
    return llm.HttpResponse(200, json.dumps(body).encode())


OWN_STORY = {  # a character's own questline as a model writes it (decision 285); test data
    "title": "The letter that was never sent",
    "truth": "The character's mother wrote to the Rector once, years ago, asking her to take the child in if anything"
             " happened; the letter was never sent, and the Rector knows why.",
    "traces": ["A letter in a familiar hand lies pressed in a library book.", "The Rector pauses at the family name."],
    "places": ["library", "nowhere"], "people": ["raabe"], "words": ["unsent letter"],
    "stakes": "If the character steals the letter and is caught, they are sent home in disgrace."}


def fake_embedding(text: str, synonyms: dict[str, str] | None = None, dims: int = 512) -> list[float]:
    """A stand-in for an embedding model (decision 288): words, mapped to concepts by `synonyms`, hashed into buckets."""
    import re
    import zlib

    vector = [0.0] * dims
    for word in re.findall(r"\w+", text.casefold()):
        if len(word) > 2:
            vector[zlib.crc32((synonyms or {}).get(word, word).encode()) % dims] += 1.0
    return vector


class FakeTransport:
    """Plays prepared answers and remembers every request. An answer can also be a function
    that does something when called (e.g. a foreign turn) and then gives the answer."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.requests: list[dict] = []
        self.diary: list = []  # replies to day-summary calls (decision 264); a default one without
        self.diaries: list[dict] = []  # the day-summary requests, apart from `requests`
        self.own: list = []  # replies to the call that writes the character's own questline (decision 285)
        self.owns: list[dict] = []
        self.synonyms: dict[str, str] = {}  # word -> concept, for the fake embeddings (decision 288)
        self.embeddings: list[dict] = []  # the embedding requests, apart from `requests`
        self.embedding_error: int | None = None  # an HTTP status to answer embedding requests with

    def post(self, url, headers, body, timeout):
        if url.endswith("/embeddings"):  # decision 288: a bag of concepts, hashed into 512 dimensions
            request = json.loads(body)
            self.embeddings.append(request)
            if self.embedding_error:
                return llm.HttpResponse(self.embedding_error, b"{}")
            data = [{"index": n, "embedding": fake_embedding(text, self.synonyms)} for n, text in enumerate(request["input"])]
            return llm.HttpResponse(200, json.dumps({"data": data}).encode())
        self.requests.append({"url": url, "headers": dict(headers), "body": json.loads(body), "timeout": timeout})
        if "You keep the diary" in body.decode():  # day summaries have their own replies (decision 264)
            self.diaries.append(self.requests.pop())
            reply = self.diary.pop(0) if self.diary else chat(json.dumps(
                {"text": "The character went through the day at school.", "lasting": []}))
            if isinstance(reply, Exception):
                raise reply
            return reply
        if "hidden questline for a text role-playing game" in body.decode():  # decision 285
            self.owns.append(self.requests.pop())
            reply = self.own.pop(0) if self.own else chat(json.dumps(OWN_STORY))
            if isinstance(reply, Exception):
                raise reply
            return reply
        reply = self.replies.pop(0)
        if callable(reply):
            reply = reply()
        if isinstance(reply, Exception):
            raise reply
        return reply

    def get(self, url, headers, timeout):
        self.requests.append({"url": url, "headers": dict(headers), "body": None, "timeout": timeout})
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    def prompts(self) -> list[str]:
        """Everything that went to the model, one text per call."""
        return ["\n".join(m["content"] for m in r["body"]["messages"]) for r in self.requests]


# A save from before schema 49 has no ties between people (401), one from before 50 neither ideas nor sight (414, 415): tests that
# rebuild an older save take them out
AS_BEFORE = ("ALTER TABLE npc_bond DROP COLUMN tie; ALTER TABLE npc_bond DROP COLUMN tie_since;"
             "ALTER TABLE exchange DROP COLUMN ideas; ALTER TABLE exchange DROP COLUMN sight;")
