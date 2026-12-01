"""Invariants of a campaign (decision 263): what must hold after every turn, whatever the model wrote.

The database already refuses negative money, charge or quantities (CHECK constraints). These checks cover what spans
rows and the content: places, people, followers, the open roll, formulas, Circles, the clock. Each returns a list of
plain sentences; an empty list means the campaign is sound. Reads only.
"""

import sqlite3

from valar import queries, rules
from valar.content import CONTENT, Content
from valar.places import grown


def check(conn: sqlite3.Connection, campaign_id: str, content: Content = CONTENT) -> list[str]:
    content = grown(conn, campaign_id, content)  # decision 289
    problems: list[str] = []
    places = set(content.locations)
    campaign = conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    if campaign is None:
        return [f"campaign {campaign_id!r} is missing"]
    now = campaign["game_minutes"]
    players = conn.execute("SELECT * FROM player WHERE campaign_id = ?", (campaign_id,)).fetchall()
    for player in players:
        pid = player["player_id"]
        if player["location_id"] not in places:
            problems.append(f"{pid} stands at an unknown place {player['location_id']!r}")
        circle = player["circle"] if "circle" in player.keys() else None
        if circle is not None and content.circles and circle not in content.circles:
            problems.append(f"{pid} is in an unknown Circle {circle!r}")
        if player["arrived_at"] > now:
            problems.append(f"{pid} arrived in the future ({player['arrived_at']} > {now})")
        status = queries.status(conn, campaign_id=campaign_id, player_id=pid, content=content)
        if status.magic is not None and not 0 <= status.magic.charge <= status.magic.cap:
            problems.append(f"{pid} holds {status.magic.charge} charge of {status.magic.cap}")
        for (formula_id,) in conn.execute(
            "SELECT formula_id FROM player_formula WHERE campaign_id = ? AND player_id = ?", (campaign_id, pid)
        ):
            if formula_id not in rules.FORMULAS:
                problems.append(f"{pid} knows an unknown formula {formula_id!r}")
        rolls = conn.execute(
            "SELECT COUNT(*) FROM open_roll WHERE campaign_id = ? AND player_id = ?", (campaign_id, pid)
        ).fetchone()[0]
        if rolls > 1:
            problems.append(f"{pid} has {rolls} open rolls")
        for item_id, quantity in conn.execute(
            "SELECT item_id, quantity FROM inventory WHERE campaign_id = ? AND player_id = ? AND quantity < 0",
            (campaign_id, pid),
        ):
            problems.append(f"{pid} carries {quantity} of {item_id}")
        for npc in conn.execute(
            "SELECT name, location_id FROM npc WHERE campaign_id = ? AND follows = ?", (campaign_id, pid)
        ):
            if npc["location_id"] != player["location_id"]:
                problems.append(f"{npc['name']} follows {pid} but stands elsewhere")
    for npc in conn.execute("SELECT npc_id, name, location_id FROM npc WHERE campaign_id = ?", (campaign_id,)):
        if npc["location_id"] not in places:
            problems.append(f"{npc['name']} stands at an unknown place {npc['location_id']!r}")
    names = [row[0] for row in conn.execute("SELECT name FROM npc WHERE campaign_id = ?", (campaign_id,))]
    for member in content.cast:
        count = names.count(member.name)
        if count != 1:
            problems.append(f"{member.name} exists {count} times")
    for (location_id,) in conn.execute("SELECT location_id FROM unlocked WHERE campaign_id = ?", (campaign_id,)):
        if location_id not in places:
            problems.append(f"an unknown place {location_id!r} is unlocked")
    for (circle_id,) in conn.execute("SELECT circle_id FROM circle_points WHERE campaign_id = ?", (campaign_id,)):
        if circle_id not in content.circles:
            problems.append(f"points for an unknown Circle {circle_id!r}")
    for table in ("fact", "npc_memory", "place_memory"):
        late = conn.execute(f"SELECT COUNT(*) FROM {table} WHERE campaign_id = ? AND game_minutes > ?",
                            (campaign_id, now)).fetchone()[0]
        if late:
            problems.append(f"{late} rows in {table} lie in the future")
    return problems
