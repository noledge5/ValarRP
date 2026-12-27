"""The engine room's page that draws the web of the world (decision 387). The entries come from valar.ties, the drawing from
static/netz.js; without the script the same entries stand below as lists. The routes are in valar.web."""

from __future__ import annotations

import html
import json
from collections.abc import Mapping
from urllib.parse import quote

from valar import pictures, ties, webview
from valar.ui import u

e = html.escape

ABOUT = ("Everything set down about Valar, and everything the story has added since. Tap an entry to see what it is tied to, and go"
         " on from there. What the story itself came up with has a ring.")
QUIET = ("Secret places, hidden threads and the secrets of people are left out, so nothing is given away.")
# what a tie is called from its one end and from the other
WORDS = {
    "lies in": ("Lies in", "Lies here"), "belongs to": ("Belongs to", "Belongs to it"), "ruled by": ("Ruled by", "Rules over"),
    "its land": ("Landscape", "Places of this kind"), "found in": ("Found in", "Lives and grows here"), "speaks of": ("Speaks of", "Speaks of it"),
    "part of": ("Part of", "Parts of it"), "in the realm": ("In the realm of", "Places in the realm"), "is here now": ("Is now at", "Here now"),
    "was last here": ("Last seen at", "Last seen here"), "at home in": ("At home in", "At home here"), "Circle": ("Circle", "Members"),
    "comes from": ("Comes from", "Come from here"), "happens in": ("Happens at", "Stories here"), "is about": ("Is about", "Stories about them"),
    "borders on": ("Borders on", "Borders on"),
}


PAINTED = {"person": "leute", "place": "orte", "land": "welt", "beast": "welt", "plant": "welt", "thing": "welt"}


def picture_of(key: str, entry: ties.Entry) -> tuple[str, str] | None:
    """The kind and key of the picture an entry can have (valar.pictures), or None."""
    own = entry.place if entry.kind == "place" else key.rpartition(":")[2]
    return (PAINTED[entry.kind], own) if entry.kind in PAINTED and own else None


def address(key: str, entry: ties.Entry) -> str:
    """The address of an entry's picture as it is now, "" without one."""
    aim = picture_of(key, entry)
    if aim is None:
        return ""
    kind, own = aim
    if kind == "welt":
        return webview.world_picture(own)
    path, base = (webview.portrait(own), f"/bild/{own}") if kind == "leute" else (webview.place_picture(own), f"/bild/ort/{own}")
    return webview.picture_url(path, base) if path is not None else ""


def _can_paint(key: str, entry: ties.Entry, painter: pictures.Painter) -> bool:
    """Would a painted picture be shown? A photograph that ships stays unless the author wants their own (345)."""
    aim = picture_of(key, entry)
    if aim is None or not pictures.COMFY_URL:
        return False
    return webview.OWN_FIRST or not address(key, entry) or painter.picture(*aim) is not None


def data(web: ties.Web, painter: pictures.Painter) -> str:
    """The web for the script: entries, and ties by the place of their ends in the list."""
    at = {key: number for number, key in enumerate(web.entries)}
    entries = [{"id": key, "name": one.name, "kind": one.kind, "text": one.text, "notes": one.notes, "new": one.new,
                "asleep": u("{n} more places lie asleep here. They are on the map.", n=one.asleep) if one.asleep else "", "picture": address(key, one), "paint": _can_paint(key, one, painter)}
               for key, one in web.entries.items()]
    return json.dumps({
        "kinds": {kind: {"group": group, "one": u(one), "many": u(many)} for kind, (group, one, many) in ties.KINDS.items()},
        "words": {what: [u(out), u(back)] for what, (out, back) in WORDS.items()},
        "entries": entries, "ties": [[at[a], at[b], what] for (a, b), what in web.ties.items()],
        "say": {"new": u("Came up in play"), "added": u("Added in play"), "none": u("Nothing is tied to it yet."), "nothing": u("Nothing by that name."),
                "paint": u("Paint a picture"), "again": u("Paint another picture instead"), "painting": u("Your ComfyUI is painting …")},
    }, ensure_ascii=False, separators=(",", ":"))


def page(web: ties.Web, player_id: str, players: Mapping[str, str]) -> str:
    pick = "".join(f'<a href="/werkstatt/welt?figur={quote(key)}"{" aria-current=\"page\"" if key == player_id else ""}>{e(name)}</a>'
                   for key, name in players.items()) if len(players) > 1 else ""
    by_kind: dict[str, list[tuple[str, ties.Entry]]] = {}
    for key, one in web.entries.items():
        by_kind.setdefault(one.kind, []).append((key, one))
    chips = "".join(f'<button type="button" data-art="{kind}" aria-pressed="true"><i class="netz-zeichen {group} {kind}"></i>{e(u(many))} <span>{len(by_kind[kind])}</span></button>'
                    for kind, (group, _, many) in ties.KINDS.items() if kind in by_kind)
    new = sum(one.new for one in web.entries.values())
    lists = "".join(
        f'<details><summary>{e(u(ties.KINDS[kind][2]))} <span class="klein">{len(found)}</span></summary><ul class="netz-liste">'
        + "".join(f'<li><a href="#{e(quote(key))}">{e(one.name)}</a>{f" <small>{u("Came up in play")}</small>" if one.new else ""}<p class="klein">{e(one.text)}</p></li>'
                  for key, one in sorted(found, key=lambda pair: pair[1].name.removeprefix("The ")))
        + "</ul></details>" for kind, found in sorted(by_kind.items(), key=lambda pair: list(ties.KINDS).index(pair[0])))
    return f"""<link rel="stylesheet" href="/netz.css"><div class="blatt werkstatt netz-seite">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a> › {u("The web of the world")}</p>
<h1>{u("The web of the world")}</h1>
<p>{u(ABOUT)}</p>
{f'<p class="werk-sprung">{pick}</p>' if pick else ""}
<section class="netz nur-js" data-netz="/werkstatt/welt.json?figur={e(quote(player_id))}" data-figur="{e(player_id)}" aria-label="{u("The web of the world")}">
<div class="netz-kopf"><div class="netz-suche"><input type="search" placeholder="{u("Find an entry")}" aria-label="{u("Find an entry")}" autocomplete="off"><ul hidden></ul></div>
<button type="button" class="leise" data-ganz hidden>{u("The whole web")}</button></div>
<div class="netz-arten" role="group" aria-label="{u("What is shown")}">{chips}<button type="button" data-neu aria-pressed="false"{"" if new else " disabled"}><i class="netz-zeichen neu"></i>{u("Only from play")} <span>{new}</span></button></div>
<div class="netz-raum"><canvas role="img" aria-label="{u("Drawing of all entries and their ties. The same entries stand below as lists.")}"></canvas><aside class="netz-karte" aria-live="polite" hidden></aside></div>
</section>
<section><h2>{u("All entries")}</h2><p class="klein">{u(QUIET)}</p>{lists}</section></div><script src="/netz.js" defer></script>"""
