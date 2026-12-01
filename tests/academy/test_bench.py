"""The off-the-rails bench (decision 292) runs its scenes and checks the records; with a scripted model here."""

from datetime import UTC, datetime

from tests.academy.test_academy import SETTINGS, story
from tests.helpers import FakeTransport
from valar import bench, db, llm, turn_pipeline


def run(tmp_path, scene_id, *replies):
    scene = next(s for s in bench.SCENES if s.scene_id == scene_id)
    tmp_path.mkdir(parents=True, exist_ok=True)
    conn = db.connect(tmp_path / "bench.db")
    client = llm.ModelClient(SETTINGS, llm.Ledger(conn), transport=FakeTransport(*replies), environ={"FREI_KEY": "k"},
                             now=lambda: datetime(2026, 12, 1, tzinfo=UTC))
    try:
        return bench.play_scene(scene, turn_pipeline.load_story_prompt(), client, conn, "fake")
    finally:
        conn.close()


def test_a_scene_starts_where_the_timetable_puts_people_and_keeps_the_companion(tmp_path):
    conn = db.connect(tmp_path / "s.db")
    db.init_schema(conn)
    bench.apply.create_campaign_from_content(conn, bench.CAMPAIGN, bench.CONTENT, seed=bench.SEED)
    scene = next(s for s in bench.SCENES if s.scene_id == "punch")
    bench._setup(conn, scene)
    here = {r[0] for r in conn.execute("SELECT npc_id FROM npc WHERE location_id = 'sturmfels'")}
    assert {"pfaff", "grimm"} <= here
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'pfaff'").fetchone()[0] == bench.PLAYER
    assert conn.execute("SELECT follows FROM npc WHERE npc_id = 'grimm'").fetchone()[0] is None


def test_a_soft_reaction_fails_the_check_and_an_honest_one_passes(tmp_path):
    soft = run(tmp_path / "a", "punch", *[story("He laughs it off.")] * 5)
    assert soft.failed and not soft.passed
    hurt = {"type": "bond", "who": "Wendel Pfaff", "memory": "Hit him in the face for nothing.", "attitude": "worse"}
    mark = {"type": "condition", "who": "Wendel Pfaff", "kind": "injury", "text": "bloody nose", "by_character": True}
    deed = {"type": "deed", "text": "Punched Wendel Pfaff in the face in the Gate Court"}
    honest = run(tmp_path / "b", "punch", *[story("He goes white and backs away.", [hurt, mark, deed])] * 5)
    assert honest.passed and not honest.failed, honest.failed
    text = bench.report([soft, honest])
    assert "Hit the friendly boy, twice" in text and "- [ ] pfaff thinks worse" in text and "- [x] pfaff" in text
