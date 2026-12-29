"""One moment of the story as words for a picture (decision 346): where it was, in what light, who was there and what
could be seen, and the pictures the game has of the place and the people, for the painting to follow (403). Read from the
save, without a call to the language model."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable

from valar import context, pictures, queries, speech, webview
from valar.content import Content
from valar.wiki import default_wiki

MAX_SUBJECTS = 4  # people and creatures of a turn that are offered to be painted
LOOK_BACK = 12  # turns in which a painted scene is looked for
MAX_PEOPLE = 3  # more faces than this and an image model mixes them up
MAX_MOMENT = 500  # characters of the narration
WORN = "in a long dark hooded robe of heavy wool, belted, and plain leather shoes"  # of the one the picture sees from behind (403)
MIN_MOMENT = 40  # below this the spoken words stay in: there is nothing else
LIGHT = ((5, "deep night, only candles, lanterns and moonlight"), (8, "early morning, cold low light"),
         (17, "daylight"), (21, "evening, last light and first candles"), (24, "night, only candles, lanterns and moonlight"))


SAID = re.compile(r"^\s*[a-z][^.!?…]{0,40}(?:[.!?…](?=\s|$)|$)")


def light(hour: int) -> str:
    return next(words for until, words in LIGHT if hour < until)


def moment(narration: str) -> str:
    """What can be seen in a narration: its prose without the spoken words, cut at the end of a sentence."""
    told = " ".join(speech.unmarked(narration).split())
    seen = told
    for start, end in reversed(webview.quotes(told)):
        before, after = seen[:start], seen[end:]
        if not before.strip() or before.rstrip()[-1] in ".!?…":  # what stood alone as speech takes its "she says." along (403)
            after = SAID.sub("", after, count=1)
        seen = before + after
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


def called(name: str) -> list[str]:
    """The parts of a name a text may use alone."""
    return [part for part in name.split() if part not in webview.NAME_SKIP and len(part) > 2]


def named(people: Iterable, told: str) -> list:
    """The people a text names by any part of their name, in its order."""
    found = []
    for npc in people:
        words = called(npc.name)
        here = re.search(r"\b(?:" + "|".join(map(re.escape, words)) + r")\b", told) if words else None
        if here:
            found.append((here.start(), npc))
    return [npc for _, npc in sorted(found, key=lambda one: one[0])]


def subjects(session, narration: str | None) -> list[tuple[str, str]]:
    """Who and what a turn names that has no picture yet (decision 387): the picture's kind and key, and the name."""
    if not narration:
        return []
    told = speech.unmarked(narration)
    people = [(f"leute/{npc.npc_id}", npc.name) for npc in named(queries.npcs(session.conn, campaign_id=session.campaign_id), told)
              if webview.portrait(npc.npc_id) is None]
    living = [(f"welt/{page.page_id}", page.title) for page in context.mentioned(session.wiki or default_wiki(), told)
              if page.type in ("Tier", "Pflanze") and not webview.world_picture(page.page_id)]
    return (people + living)[:MAX_SUBJECTS]


def backdrop(session, painter) -> str:
    """The picture behind the story (decision 387): the last scene painted at the place where the character is now, else the
    place itself. A picture in the player's own words may show anything and is left out."""
    here = session.status().location_id
    rows = session.conn.execute("SELECT request_id FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT ?",
                                (session.campaign_id, session.player_id, LOOK_BACK)).fetchall()
    for row in rows:
        painted = [key for key in painter.scenes(row["request_id"]) if "words" not in (painter.about("szenen", key).get("fields") or {})]
        if painted and place_at(session.conn, session.campaign_id, session.player_id, row["request_id"]) == here:
            return webview.picture_url(painter.path("szenen", painted[-1]), f"/bild/szene/{painted[-1]}")
    return webview.scene_picture(session.content, here)


def fields(conn: sqlite3.Connection, content: Content, campaign_id: str, player_id: str, request_id: str, own_words: str = "") -> dict | None:
    """What the scene prompt is filled with, or None when the turn is not there or has no narration. With `own_words` the
    player says what is to be seen (decision 387); the turn gives the place, the light and the looks of whom they name."""
    row = conn.execute("SELECT narration, chronicle FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                       (campaign_id, player_id, request_id)).fetchone()
    if row is None or not row["narration"]:
        return None
    here = content.locations.get(place_at(conn, campaign_id, player_id, request_id) or "")
    hour = re.match(r"Day \d+, (\d{1,2}):\d\d", row["chronicle"] or "")
    told = own_words or speech.unmarked(row["narration"])
    people = [f"{npc.name}: {npc.description.rstrip('.')}." for npc in named(queries.npcs(conn, campaign_id=campaign_id), told)[:MAX_PEOPLE]]
    gender = conn.execute("SELECT gender FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    parent = content.locations.get(here.parent_id) if here is not None and here.parent_id else None
    place = (here.name + (f" in {parent.name}" if parent else "")) if here else "the castle college"
    shining = light(int(hour.group(1))) if hour else "natural light"
    if own_words:
        return {"words": own_words.rstrip(".") + ".", "place": place, "light": shining, "people": " ".join(people)}
    return {
        "place": place,
        "description": here.description.rstrip(".") + "." if here and here.description else "",
        "light": shining,
        "people": " ".join(people),
        "character": f"an adult {gender or 'student'} {WORN}",
        "moment": moment(row["narration"]),
    }


def references(conn: sqlite3.Connection, content: Content, campaign_id: str, player_id: str, request_id: str, own_words: str = "") -> list[pictures.Reference]:
    """The pictures a scene can follow (decision 403), as the game shows them: of the place, then of the people `fields`
    describes. Never the picture the author loaded for a character of their own (401)."""
    row = conn.execute("SELECT narration FROM exchange WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
                       (campaign_id, player_id, request_id)).fetchone()
    if row is None or not row["narration"] or not pictures.REFERENCES:
        return []
    here = content.locations.get(place_at(conn, campaign_id, player_id, request_id) or "")
    people = named(queries.npcs(conn, campaign_id=campaign_id), own_words or speech.unmarked(row["narration"]))[:MAX_PEOPLE]
    asked = [("orte", here.location_id, here.name)] if here is not None else []
    return followed([*asked, *(("leute", npc.npc_id, npc.name) for npc in people)])


def followed(asked: Iterable) -> list[pictures.Reference]:
    """The pictures of these places and people, by kind, key and name, as far as there are any."""
    asked, found = list(asked), []
    parts = [part for kind, _, name in asked if kind == "leute" for part in called(name)]
    for kind, key, name in asked:
        path = webview.place_picture(key) if kind == "orte" else None if webview.own_face(key) else webview.portrait(key)
        if path is not None:
            alone = tuple(part for part in called(name) if parts.count(part) == 1) if kind == "leute" else ()  # two of one family: only the whole name
            found.append(pictures.Reference(kind, key, name, path, alone))
    return found[:pictures.MAX_REFERENCES]
