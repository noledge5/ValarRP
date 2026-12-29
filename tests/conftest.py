import os
import sqlite3
from pathlib import Path

# The suite tests the engine with the old setting valar1; tests/academy tests the academy and runs in its own process
# with VALAR_SETTING=academy (test_academy_suite.py). The setting is read once, at import, so this comes first.
if os.environ.get("VALAR_SETTING") != "academy":
    os.environ["VALAR_SETTING"] = "valar1"
    collect_ignore = ["academy"]
else:
    collect_ignore_glob = ["test_*.py", "unit/*"]

import pytest  # noqa: E402

from tests.helpers import CAMPAIGN, PLAYER, SKILL, add_campaign, add_player  # noqa: E402
from valar import db, llm  # noqa: E402
from valar.content import GUILD_HALL  # noqa: E402


@pytest.fixture
def binds(monkeypatch):
    """The college insists on its timetable: the switch of decision 404 on, as it always was before."""
    from valar import schedule
    monkeypatch.setattr(schedule, "BINDS", True)


@pytest.fixture(autouse=True)
def no_resting_providers():
    """Resting providers count in the whole process (decision 223); every test begins without any."""
    llm.RESTING.clear()
    llm.SCHEMA_FORM.clear()
    yield
    llm.RESTING.clear()
    llm.SCHEMA_FORM.clear()


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    return tmp_path / "valar.db"


@pytest.fixture
def conn(db_path: Path):
    connection = db.connect(db_path)
    db.init_schema(connection)
    yield connection
    connection.close()


@pytest.fixture
def make_scenario(conn: sqlite3.Connection):
    """Creates a digger with an active quest of the guild. Deviations through arguments."""

    def make(*, shards: int = 5, location_id: str = GUILD_HALL) -> None:
        add_campaign(conn, CAMPAIGN)
        add_player(conn, PLAYER, location_id=location_id, shards=shards, quest="active")

    return make


@pytest.fixture
def scenario(make_scenario) -> None:
    """The digger in the guild hall with 5 crystal shards and an active quest of the guild."""
    make_scenario()


@pytest.fixture
def make_roll_scenario(conn: sqlite3.Connection):
    """A player character for rolls. Default: STR 14 (+2), DEX 8 and bladed weapons 30 (+3), bonus +5.

    Against DC 12 (DIFF-03) a 7 is enough then.
    """

    def make(*, skills: dict[str, int] | None = None, attributes: dict[str, int] | None = None) -> None:
        add_campaign(conn, CAMPAIGN)
        add_player(
            conn,
            PLAYER,
            attributes={"STR": 14, "GES": 8} if attributes is None else attributes,
            skills={SKILL: 30} if skills is None else skills,
        )

    return make


@pytest.fixture
def roll_scenario(make_roll_scenario) -> None:
    make_roll_scenario()
