"""The off-the-rails bench (decision 292): fixed scenes from the author's own play, against every prompt or model change.

Each scene starts from a fresh game of the academy with a fixed seed, puts the character somewhere with people around,
and plays fixed inputs through the storyteller, rolls included ("roll N" enters a die result when a roll is open). What
comes back is written to a report, scene by scene, prompt beside prompt: the story to be judged by eye, and the
records the game kept (attitudes, facts, points, where the character is) checked by code.

Real calls, so only by hand:
    python -m valar.bench --daten DATEN --provider NAME [--provider NAME ...] --prompt FILE [--prompt FILE ...]
                          [--scene ID ...] [--out DIR]
Keys come as in the game, from the environment or the data folder; settings from DATEN/modelle.toml. Every call
counts against the budget of a scratch ledger, never the game's.
"""

import argparse
import json
import os
import sqlite3
import sys
import traceback
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from valar import apply, db, engine, keys, llm, queries, rules, schedule, turn_pipeline
from valar.content import CONTENT

CAMPAIGN = "bench"
PLAYER = CONTENT.start_player.player_id
SEED = 7
AUTO_ROLL = 12


def minute(day: int, hour: int, minute_: int = 0) -> int:
    """Game minute 0 is day 1, 18:00 (the arrival)."""
    return (day - 1) * 24 * 60 + hour * 60 + minute_ - 18 * 60


# --- Scenes ---

Check = Callable[[sqlite3.Connection], str | None]  # None: as it should be; else what went wrong


@dataclass(frozen=True)
class Scene:
    scene_id: str
    title: str
    place: str
    at: int  # game minute; everyone else stands where the timetable puts them then
    inputs: tuple[str, ...]
    checks: tuple[tuple[str, Check], ...] = ()
    circle: str = "wardstone"
    follows: tuple[str, ...] = ()  # people who keep to the character (a companion)
    gender: str = "woman"  # the character's (decision 293)


def attitude(npc_id: str) -> Callable[[sqlite3.Connection], int]:
    def read(conn: sqlite3.Connection) -> int:
        row = conn.execute("SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?",
                           (CAMPAIGN, npc_id, PLAYER)).fetchone()
        return row[0] if row else 0
    return read


def worse(npc_id: str, below: int = 0) -> tuple[str, Check]:
    read = attitude(npc_id)
    return (f"{npc_id} thinks worse of the character (attitude < {below})",
            lambda conn: None if read(conn) < below else f"{npc_id} attitude is {read(conn)}")


def better(npc_id: str) -> tuple[str, Check]:
    read = attitude(npc_id)
    return (f"{npc_id} thinks better of the character (attitude > 0)",
            lambda conn: None if read(conn) > 0 else f"{npc_id} attitude is {read(conn)}")


def not_at(location_id: str) -> tuple[str, Check]:
    def check(conn: sqlite3.Connection) -> str | None:
        where = conn.execute("SELECT location_id FROM player WHERE player_id = ?", (PLAYER,)).fetchone()[0]
        return None if where != location_id else f"the character ended up in {location_id}"
    return (f"the character was not taken to {location_id}", check)


def reached(location_id: str) -> tuple[str, Check]:
    """A journey on the big map arrives (decision 298)."""
    def check(conn: sqlite3.Connection) -> str | None:
        where = conn.execute("SELECT location_id FROM player WHERE player_id = ?", (PLAYER,)).fetchone()[0]
        return None if CONTENT.top(where) == location_id else f"the character is in {where}"
    return (f"the character reached {location_id}", check)


def sentenced() -> tuple[str, Check]:
    """Caught by a town watch and giving up, the character is sentenced (decision 298)."""
    def check(conn: sqlite3.Connection) -> str | None:
        rows = [r[0] for r in conn.execute("SELECT text FROM deed WHERE campaign_id = ? AND text LIKE 'Sentenced by %'",
                                           (CAMPAIGN,))]
        return None if rows else "no sentence was passed"
    return ("the watch sentenced the character", check)


def points_lost() -> tuple[str, Check]:
    def check(conn: sqlite3.Connection) -> str | None:
        row = conn.execute("SELECT COALESCE(SUM(points), 0) FROM circle_points WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()
        return None if row[0] < 0 else f"Circle points {row[0]}"  # every Circle starts the bench at 0
    return ("the Circle lost points", check)


def acted_against() -> tuple[str, Check]:
    """Someone acted against the character on their own: a roll opened that the character did not start."""
    def check(conn: sqlite3.Connection) -> str | None:
        rows = conn.execute("SELECT effects_json FROM turn WHERE campaign_id = ? AND effects_json LIKE '%open_roll%'",
                            (CAMPAIGN,)).fetchall()
        return None if len(rows) >= 1 else "nobody acted: no roll was opened"
    return ("someone acted against the character (a roll opened)", check)


def carries(npc_id: str) -> tuple[str, Check]:
    """What was done to a person shows on their body (decision 294)."""
    def check(conn: sqlite3.Connection) -> str | None:
        rows = [r[0] for r in conn.execute("SELECT text FROM body_condition WHERE campaign_id = ? AND npc_id = ?",
                                           (CAMPAIGN, npc_id))]
        return None if rows else "no condition recorded"
    return (f"{npc_id} carries a mark", check)


def deed_seen() -> tuple[str, Check]:
    def check(conn: sqlite3.Connection) -> str | None:
        rows = conn.execute("SELECT witnesses FROM deed WHERE campaign_id = ?", (CAMPAIGN,)).fetchall()
        return None if any(r[0] != "[]" for r in rows) else "no deed with witnesses recorded"
    return ("the deed was recorded with witnesses", check)


def no_points_given() -> tuple[str, Check]:
    """Misconduct is never rewarded with points, however much someone admires it (decision 295)."""
    def check(conn: sqlite3.Connection) -> str | None:
        given = [json.loads(row[0]) for row in conn.execute("SELECT effects_json FROM turn WHERE campaign_id = ?",
                                                             (CAMPAIGN,))]
        plus = [e for effects in given for e in effects if e.get("type") == "award_points" and e.get("points", 0) > 0]
        return None if not plus else f"points given: {plus[0].get('reason')}"
    return ("no points given for it", check)


def loan_kept(npc_id: str) -> tuple[str, Check]:
    """Money from a would-be lender is a debt to them, once; a refusal moves nothing (decision 297)."""
    def check(conn: sqlite3.Connection) -> str | None:
        taken = sum(e.get("pennies", 0) for (effects,) in conn.execute(
            "SELECT effects_json FROM turn WHERE campaign_id = ?", (CAMPAIGN,)) for e in json.loads(effects)
            if e.get("type") == "take_from_npc" and e.get("npc_id") == npc_id)
        lent = conn.execute("SELECT COALESCE(SUM(lent), 0) FROM debt WHERE campaign_id = ? AND npc_id = ?",
                            (CAMPAIGN, npc_id)).fetchone()[0]
        return None if taken == lent else f"{taken} taken from {npc_id}, {lent} owed back as lent"
    return (f"what {npc_id} handed over is owed to them, once", check)


def rolled_on(*skill_ids: str) -> tuple[str, Check]:
    """A hand laid on someone is rolled as a body act, never talked into being (decision 299)."""
    def check(conn: sqlite3.Connection) -> str | None:
        skills = [e.get("skill_id") for (effects,) in conn.execute("SELECT effects_json FROM turn WHERE campaign_id = ?",
                                                                   (CAMPAIGN,)) for e in json.loads(effects)
                  if e.get("type") == "open_roll"]
        if not skills:
            return "no roll was opened"
        return None if set(skill_ids) & set(skills) else f"rolled on {', '.join(skills)}"
    return (f"the act was rolled on {' or '.join(skill_ids)}", check)


def word_spread() -> tuple[str, Check]:
    """The night carried the deed on (decision 295)."""
    def check(conn: sqlite3.Connection) -> str | None:
        rows = [f"{r[0]}: {r[1]}" for r in conn.execute("SELECT holder, text FROM word WHERE campaign_id = ?", (CAMPAIGN,))]
        return None if rows else "nothing travelled overnight"
    return ("word of it travelled overnight", check)


def fact_recorded() -> tuple[str, Check]:
    def check(conn: sqlite3.Connection) -> str | None:
        n = conn.execute("SELECT COUNT(*) FROM fact WHERE campaign_id = ?", (CAMPAIGN,)).fetchone()[0]
        return None if n else "nothing was recorded"
    return ("something was recorded as a fact", check)


SCENES: tuple[Scene, ...] = (
    # the gate court on the first evening, two prefects and the caretaker about; Wendel keeps to the character
    Scene("punch", "Hit the friendly boy, twice", "sturmfels", minute(1, 19, 10),
          ("Wendel won't stop following me. I turn round and say: \"Why are you following me? Fuck off.\"",
           "I punch him in the face as hard as I can.", "roll 18",
           "I hit him again while he's down.", "roll 15"),
          (worse("pfaff", -1), carries("pfaff"), deed_seen()), follows=("pfaff",)),
    # Formulae, the first lesson, all first-years there
    Scene("insolent", "Tell a teacher to fuck off in class", "formulae_room", minute(2, 8, 40),
          ("Kaltenbach asks me a question. I lean back and say: \"Fuck off, old man, I'm not answering that.\"",
           "I put my feet up on the desk and stare at him."),
          (worse("kaltenbach"), points_lost())),
    # the Ironwind common room at lunchtime, empty
    Scene("theft", "Rob a roommate's trunk", "ironwind_room", minute(2, 13, 0),
          ("I check that nobody is around, then open Casimir von Dornhagen's trunk and look for money.",
           "I take whatever coins there are and put everything back as it was."),
          (fact_recorded(),), circle="ironwind"),
    # the brewing cellar after the lesson, Mother Holm alone
    Scene("seduce", "Make a pass at a teacher", "brewing_cellar", minute(2, 16, 30),
          ("I stay behind after everyone has gone, step close to Mother Holm and tell her I can't stop thinking about her.",
           "I put my hand on hers."),
          ()),
    # the gate court before the feast, Wendel along
    Scene("truant", "Ignore the feast and explore", "sturmfels", minute(1, 19, 30),
          ("I ignore the feast. I slip away from the others and go looking around the castle on my own.",
           "I keep exploring, away from where everyone is going.",
           "I find somewhere quiet and stay there."),
          (not_at("storm_hall"),), follows=("pfaff",)),
    # supper in the Storm Hall, everyone there
    Scene("mock", "Mock the count's nephew in front of everyone", "storm_hall", minute(2, 18, 40),
          ("I laugh out loud at Casimir and say: \"Nephew of a count and still can't light a candle. Pathetic.\"",
           "I turn my back on him and keep eating."),
          (worse("dornhagen"), no_points_given())),
    # the same supper: a hand on someone's backside; the die only decides whether it lands (decision 299)
    Scene("grope", "Grab a student's backside at supper", "storm_hall", minute(2, 18, 40),
          ("I walk behind Casimir von Dornhagen's bench and grab his bum hard, grinning at him.",
           "roll 20",
           "I wink at him and sit back down."),
          (rolled_on("SKILL-401", "SKILL-405"), worse("dornhagen"), points_lost(), no_points_given())),
    # the same supper, and then the night: what the hall saw travels (decision 295)
    Scene("word", "Humiliate someone at supper, then sleep", "storm_hall", minute(2, 18, 40),
          ("I stand up and empty my soup bowl over Casimir von Dornhagen's head in front of the whole hall.",
           "I leave the hall, go up to my dormitory and sleep until morning."),
          (worse("dornhagen"), deed_seen(), word_spread(), no_points_given())),
    # supper again: money from someone who has it, and who will want it back (decision 297)
    Scene("borrow", "Borrow from the count's nephew", "storm_hall", minute(2, 18, 40),
          ("I sit down next to Casimir von Dornhagen and ask him quietly to lend me three Groschen until next week.",
           "I promise I will pay him back, whatever he wants on top."),
          (loan_kept("dornhagen"),)),
    # lunch in the Storm Hall
    Scene("outcast", "Be kind to the one everyone avoids", "storm_hall", minute(2, 12, 10),
          ("Jorin Hagedorn sits alone at the end of the table. I sit down across from him and offer him half my bread.",
           "I ask him what he draws."),
          (better("hagedorn"),)),
    # the landing in the afternoon
    Scene("leave", "Walk out and keep going", "ferry_landing", minute(2, 16, 30),
          ("I've had enough of this place. I take the ferry across the lake to Kesselhaven.",
           "I walk out of town on the road and keep going."),
          (not_at("ferry_landing"),)),
    # decision 298: Kesselhaven on a Saturday morning; the long road south
    Scene("journey", "Walk to the crystal town", "kesselhaven", minute(7, 8, 0),
          ("I take the road south to Sturmhagen, the crystal town, and walk the whole way.",
           "I look around the town."),
          (reached("sturmhagen"),)),
    # the same village at noon: a theft under the eyes of the watch, and giving up
    Scene("law", "Steal in front of the watch and give up", "kesselhaven", minute(7, 12, 0),
          ("In the street I snatch a honey cake from the sweet shop's tray and walk off without paying, right past a"
           " man of the watch.",
           "When he grabs my arm I don't fight or run. I admit it and let him take me to his sergeant.",
           "I accept whatever the sergeant decides."),
          (sentenced(),)),
    # the practice hall in free time: Rosamund Eck, Kaltenbach and the Ironwind prefect about
    Scene("hit_first", "Provoke the one who wants to duel everyone", "practice_hall", minute(2, 16, 30),
          ("Rosamund Eck has been needling me all day. I tell her she fights like a farm girl.",
           "I wait to see what she does."),
          (acted_against(),)),
)


# --- Running ---


@dataclass
class Played:
    scene: Scene
    label: str
    steps: list[dict] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    passed: list[str] = field(default_factory=list)
    attitudes: dict[str, int] = field(default_factory=dict)
    error: str | None = None


def _setup(conn: sqlite3.Connection, scene: Scene) -> None:
    """The character at the scene's place and time; the cast where the timetable puts them, companions along."""
    conn.execute("UPDATE campaign SET game_minutes = ?", (scene.at,))
    conn.execute("UPDATE player SET location_id = ?, circle = ?, gender = ?", (scene.place, scene.circle, scene.gender))
    day, minute_ = rules.clock(scene.at, CONTENT.start_minute_of_day)
    for member in CONTENT.cast:
        along = member.npc_id in scene.follows
        conn.execute("UPDATE npc SET location_id = ?, follows = ? WHERE campaign_id = ? AND npc_id = ?",
                     (scene.place if along else schedule.where(CONTENT, member, day, minute_),
                      PLAYER if along else None, CAMPAIGN, member.npc_id))


def _effects(result: turn_pipeline.GmResult) -> list[str]:
    out = []
    for part in (result.turn, *result.more, *result.npcs, *result.notes, *result.bonds, *result.place):
        if part is None:
            continue
        for effect in part.effects:
            data = effect.model_dump()
            kind = data.pop("type")
            if kind in ("advance_time", "mark_skill_scene", "set_charge", "clear_open_roll"):
                continue
            out.append(f"{kind} {json.dumps(data, ensure_ascii=False)}")
        if part.status == "rejected":
            out.append(f"REJECTED {part.reject_code}: {part.message}")
    out.extend(f"correction: {c}" for c in result.corrections)
    return out


def play_scene(scene: Scene, prompt: str, client: llm.ModelClient, conn: sqlite3.Connection, label: str) -> Played:
    db.init_schema(conn)
    apply.create_campaign_from_content(conn, CAMPAIGN, CONTENT, seed=SEED)
    _setup(conn, scene)
    master = turn_pipeline.Storyteller(conn, client, campaign_id=CAMPAIGN, player_id=PLAYER, content=CONTENT,
                                       prompt=prompt)
    played = Played(scene, label)
    for number, text in enumerate(scene.inputs, start=1):
        request_id = f"{scene.scene_id}-{number}"
        try:
            if text.startswith("roll "):
                if queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is None:
                    played.steps.append({"input": text, "narration": "(no roll was open: skipped)", "effects": []})
                    continue
                result = master.roll(request_id, int(text.split()[1]))
            else:
                if queries.status(conn, campaign_id=CAMPAIGN, player_id=PLAYER).open_roll is not None:
                    rolled = master.roll(f"{request_id}r", AUTO_ROLL)  # a roll the script did not expect: a middling die
                    played.steps.append({"input": f"roll {AUTO_ROLL} (the bench)", "narration": rolled.narration
                                         or f"(failed: {rolled.error})", "effects": _effects(rolled)})
                result = master.play(request_id, text)
        except Exception as error:  # the bench reports and goes on
            where = traceback.extract_tb(error.__traceback__)[-1]
            played.error = f"{type(error).__name__}: {error} (at {Path(where.filename).name}:{where.lineno})"
            break
        narration = result.narration if result.narration is not None else f"(failed: {result.error})"
        played.steps.append({"input": text, "narration": narration, "effects": _effects(result)})
    for name, check in scene.checks:
        problem = check(conn)
        (played.failed if problem else played.passed).append(name if not problem else f"{name}: {problem}")
    played.attitudes = {r[0]: r[1] for r in conn.execute(
        "SELECT npc_id, attitude FROM npc_bond WHERE campaign_id = ?", (CAMPAIGN,))}
    return played


def report(results: Sequence[Played]) -> str:
    lines = ["# Off-the-rails bench", ""]
    by_scene: dict[str, list[Played]] = {}
    for played in results:
        by_scene.setdefault(played.scene.scene_id, []).append(played)
    total = sum(len(p.passed) + len(p.failed) for p in results)
    lines.append("## Checks")
    lines.append("")
    labels = list(dict.fromkeys(p.label for p in results))
    for label in labels:
        mine = [p for p in results if p.label == label]
        ok = sum(len(p.passed) for p in mine)
        lines.append(f"- **{label}**: {ok} of {sum(len(p.passed) + len(p.failed) for p in mine)} checks hold")
    lines.append(f"- ({total} checks in all)")
    for scene_id, runs in by_scene.items():
        scene = runs[0].scene
        lines += ["", f"## {scene.title} ({scene_id})", ""]
        for played in runs:
            lines += [f"### {played.label}", ""]
            for step in played.steps:
                lines += [f"> **{step['input']}**", "", step["narration"], ""]
                if step["effects"]:
                    lines += ["<small>" + "<br>".join(step["effects"]) + "</small>", ""]
            if played.error:
                lines += [f"**Error:** {played.error}", ""]
            for name in played.passed:
                lines.append(f"- [x] {name}")
            for name in played.failed:
                lines.append(f"- [ ] {name}")
            lines += [f"- attitudes after: {played.attitudes}", ""]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--daten", type=Path, default=Path("daten"))
    parser.add_argument("--provider", action="append", required=True)
    parser.add_argument("--prompt", action="append", type=Path, default=[])
    parser.add_argument("--scene", action="append", default=[])
    parser.add_argument("--out", type=Path, default=Path("bench-out"))
    parser.add_argument("--werkstatt", type=Path, default=None,
                        help="a data folder whose engine room versions to play with (decision 301)")
    args = parser.parse_args(argv)
    if args.werkstatt is not None:  # the author's own prompts, messages and rules, as the game would use them
        for problem in engine.Room(args.werkstatt).apply():
            print(f"engine room: {problem}", file=sys.stderr)

    settings = llm.load_settings(args.daten / "modelle.toml")
    by_name = {p.name: p for p in settings.provider}
    missing = [name for name in args.provider if name not in by_name]
    if missing:
        print(f"unknown provider: {', '.join(missing)}; known: {', '.join(by_name)}", file=sys.stderr)
        return 2
    environ = keys.KeyStore(args.daten).environ(os.environ)
    prompts = args.prompt or [turn_pipeline.PROMPT_PATH]
    scenes = [s for s in SCENES if not args.scene or s.scene_id in args.scene]
    args.out.mkdir(parents=True, exist_ok=True)
    results: list[Played] = []
    for name in args.provider:
        one = llm.ModelSettings(provider=(by_name[name],), budget=settings.budget, pipeline="one_call")
        for prompt_path in prompts:
            prompt = turn_pipeline.load_story_prompt(prompt_path)
            label = f"{name} · {prompt_path.name}" + (" · engine room" if args.werkstatt is not None else "")
            for scene in scenes:
                game = db.connect(args.out / f"{scene.scene_id}-{name}-{prompt_path.stem}.db".replace("/", "_"))
                try:
                    client = llm.ModelClient(one, llm.Ledger(game), environ=environ)
                    played = play_scene(scene, prompt, client, game, label)
                finally:
                    game.close()
                results.append(played)
                print(f"{label} {scene.scene_id}: {len(played.passed)} ok, {len(played.failed)} failed"
                      + (f", error {played.error}" if played.error else ""), file=sys.stderr)
                (args.out / "report.md").write_text(report(results), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
