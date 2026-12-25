"""One moment of the story as words for a picture (decision 346): where it was, in what light, who was there and what
could be seen. Read from the save, without a call to the language model."""

from __future__ import annotations

import re
import sqlite3

from valar import queries, speech, webview
from valar.content import Content

MAX_PEOPLE = 3  # more faces than this and an image model mixes them up
MAX_MOMENT = 500  # characters of the narration
MIN_MOMENT = 40  # below this the spoken words stay in: there is nothing else
LIGHT = ((5, "deep night, only candles, lanterns and moonlight"), (8, "early morning, cold low light"),
         (17, "daylight"), (21, "evening, last light and first candles"), (24, "night, only candles, lanterns and moonlight"))


def light(hour: int) -> str:
    return next(words for until, words in LIGHT if hour < until)


def moment(narration: str) -> str:
    """What can be seen in a narration: its prose without the spoken words, cut at the end of a sentence."""
    told = " ".join(speech.unmarked(narration).split())
    seen = told
    for start, end in reversed(webview.quotes(told)):
        seen = seen[:start] + seen[end:]
    seen = " ".join(seen.split())
    if len(seen) < MIN_MOMENT:
        seen = told
    if len(seen) <= MAX_MOMENT:
        return seen
    cut = seen[:MAX_MOMENT]
    ends = [found.end() for found in webview.SENTENCE_END.finditer(cut)]
    return cut[:ends[-1]] if ends else cut.rsplit(" ", 1)[0] + "…"


def place_at(conn: sqlite3.Connection, campaign_id: str, player_id: str, request_id: str) -> str | None:
    """Where the character was after a turn: the last place entered up to it, else where they are now."""
    row = conn.execute(
        "SELECT json_extract(e.value, '$.location_id') FROM turn t, json_each(t.effects_json) e"
        " WHERE t.campaign_id = ? AND t.player_id = ? AND t.status = 'accepted' AND json_extract(e.value, '$.type') = 'enter_location'"
        " AND t.turn_id <= (SELECT max(turn_id) FROM turn WHERE campaign_id = ? AND player_id = ?"
        "   AND (request_id = ? OR substr(request_id, 1, ?) = ?))"
        " ORDER BY t.turn_id DESC, e.key DESC LIMIT 1",
        (campaign_id, player_id, campaign_id, player_id, request_id, len(request_id) + 1, request_id + "/"),
    ).fetchone() or conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?",
                                 (campaign_id, player_id)).fetchone()
    return row[0] if row else None


def fields(conn: sqlite3.Connection, content: Content, campaign_id: str, player_id: str, request_id: str) -> dict | None:
    """What the scene prompt is filled with, or None when the turn is not there or has no narration."""
    row = conn.execute("SELECT narration, chronicle FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                       (campaign_id, player_id, request_id)).fetchone()
    if row is None or not row["narration"]:
        return None
    here = content.locations.get(place_at(conn, campaign_id, player_id, request_id) or "")
    hour = re.match(r"Day \d+, (\d{1,2}):\d\d", row["chronicle"] or "")
    told = speech.unmarked(row["narration"])
    named = []
    for npc in queries.npcs(conn, campaign_id=campaign_id):
        words = [name for name in npc.name.split() if name not in webview.NAME_SKIP and len(name) > 2]
        found = re.search(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", told) if words else None
        if found:
            named.append((found.start(), npc))
    people = [f"{npc.name}: {npc.description.rstrip('.')}." for _, npc in sorted(named, key=lambda one: one[0])[:MAX_PEOPLE]]
    gender = conn.execute("SELECT gender FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    parent = content.locations.get(here.parent_id) if here is not None and here.parent_id else None
    return {
        "place": (here.name + (f" in {parent.name}" if parent else "")) if here else "the academy",
        "description": here.description.rstrip(".") + "." if here and here.description else "",
        "light": light(int(hour.group(1))) if hour else "natural light",
        "people": " ".join(people),
        "character": f"an adult {gender or 'student'}",
        "moment": moment(row["narration"]),
    }
