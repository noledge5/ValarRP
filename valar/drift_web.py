"""The engine room's page of the realms (decision 386): how they stand, and the author's sliders. The route is in valar.web."""

from __future__ import annotations

import html
import re
from collections.abc import Mapping
from urllib.parse import quote

from valar import drift
from valar.ui import u
from valar.wiki import default_wiki

e = html.escape

ABOUT = ("Once a game week every condition moves a small step. Which way is chance, weighted by season, by where it stands and by the"
         " others. What the character does moves them too, as far as the roll was hard. Something happens only when a condition has gone far enough. Nobody in play sees this page: the character hears of"
         " things from people, or feels them in prices and on the roads.")
LABELS = {"harvest": ("Harvest", "Bread is dear at {bad} and below, famine at {worse}."),
          "order": ("Order on the roads", "Robbers at {bad} and below, no mail coach at {worse}."),
          "treasury": ("Treasury", "New tolls and unpaid wages at {bad} and below."),
          "hold": ("The ruler's hold", "Unrest at {bad} and below; at {least} the ruler is driven out.")}
SHORT = {"dear": "bread is dear", "famine": "famine", "robbers": "unsafe roads", "closed": "closed roads", "empty": "empty treasury",
         "unrest": "unrest", "quarrel": "disputed rule", "war": "war", "pact": "alliance"}
MATTERS = {"harvest": "harvest", "order": "order on the roads", "treasury": "treasury", "hold": "the ruler's hold", "peace": "peace",
           "ruler": "a ruler falls"}
RANGE = re.compile(r"\d{1,3}")
LATELY = 8


def _title(realm: str) -> str:
    return default_wiki().pages[realm].title


def _slider(key: str, label: str, value: int, hint: str = "") -> str:
    return (f'<p class="regler"><label for="r-{e(key)}">{e(label)}</label><output>{value}</output>'
            f'<input type="range" id="r-{e(key)}" name="{e(key)}" min="0" max="100" value="{value}" list="schwellen">'
            f'{f"<span class=\"klein\">{e(hint)}</span>" if hint else ""}</p>')


def _realm(world: drift.World, realm: str, player_id: str, opened: bool) -> str:
    lasting = drift.lasting(world, [realm])
    state = ", ".join(dict.fromkeys(u(SHORT[happening.kind]) for happening in lasting))
    numbers = {"bad": drift.BAD, "worse": drift.WORSE, "least": drift.WORSE // 2}
    own = "".join(_slider(f"{realm}.{what}", u(label), world.values[f"{realm}.{what}"], u(hint, **numbers))
                  for what, (label, hint) in LABELS.items())
    pairs = "".join(_slider(pair, _title(next(end for end in pair.split("/") if end != realm)), world.values[pair])
                    for pair in sorted(world.pairs(realm)))
    between = (f'<h3>{u("Between them and their neighbours")}</h3><p class="klein">'
               f'{u("From war to friendship: war at {war} and below, an alliance from {pact} up.", war=drift.WAR, pact=drift.PACT)}</p>{pairs}'
               if pairs else "")
    return (f'<details class="reich" id="{e(realm)}"{" open" if opened else ""}><summary><b>{e(_title(realm))}</b>'
            f' <span class="klein">{e(world.rulers[realm].name)}</span>{f"<span class=\"reich-lage\">{e(state)}</span>" if state else ""}</summary>'
            f'<form method="post" action="/werkstatt/reiche"><input type="hidden" name="figur" value="{e(player_id)}">'
            f'<input type="hidden" name="reich" value="{e(realm)}">{own}{between}'
            f'<p class="zeile"><button name="aktion" value="setzen">{u("Save")}</button></p></form></details>')


def _deed(done: drift.Deed) -> str:
    where = " / ".join(_title(realm) for realm in (done.realm, done.other) if realm)
    by = f" {done.shift:+d}" if done.shift else ""
    unknown = f", {u('nobody knows whose doing it was')}" if not done.known else ""
    return (f'<li>{e(done.text)} <span class="klein">{e(where)}: {u(MATTERS[done.what])}{by}{unknown},'
            f' {u("day {day}", day=done.day)}</span></li>')


def page(world: drift.World, day: int, player_id: str, players: Mapping[str, str], *, opened: str = "", notice: str = "") -> str:
    pick = "".join(f'<a href="/werkstatt/reiche?figur={quote(key)}"{" aria-current=\"page\"" if key == player_id else ""}>{e(name)}</a>'
                   for key, name in players.items()) if len(players) > 1 else ""
    going = drift.lasting(world, world.rulers)
    now = "".join(f'<li>{e(drift.told(world, happening))} <span class="klein">{u("since day {day}", day=happening.day)}</span></li>' for happening in going)
    late = sorted((happening for happening in world.past if happening.kind in drift.MOMENTS), key=lambda happening: -happening.day)[:LATELY]
    lately = "".join(f'<li>{e(drift.told(world, happening))} <span class="klein">{u("day {day}", day=happening.day)}</span></li>' for happening in late)
    deeds = "".join(_deed(done) for done in reversed(world.deeds[-LATELY:]))
    standing = "".join(
        f'<li>{e(decree.text)} <span class="klein">{e(_title(decree.realm))}: '
        f'{u("helps {helps}, costs {costs}", helps=u(MATTERS[decree.helps]).lower(), costs=u(MATTERS[decree.costs]).lower())},'
        f' {u("since day {day}", day=decree.since)}</span></li>' for decree in world.decrees)
    trouble = {end for happening in going if happening.kind != "pact" for end in (happening.realm, happening.other)}
    realms = sorted(world.rulers, key=lambda realm: (realm not in trouble, _title(realm).removeprefix("The ")))
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a> › {u("Realms")}</p>
<h1>{u("How the realms stand")}</h1>
{f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else ""}
<p>{u(ABOUT)}</p>
{f'<p class="werk-sprung">{pick}</p>' if pick else ""}
<section><h2>{u("Day {day}", day=day)}</h2>
{f'<ul class="reich-liste">{now}</ul>' if now else f'<p>{u("All is quiet.")}</p>'}
{f'<h3>{u("What has happened")}</h3><ul class="reich-liste">{lately}</ul>' if lately else ""}
{f'<h3>{u("What the character changed")}</h3><ul class="reich-liste">{deeds}</ul>' if deeds else ""}
{f'<h3>{u("Decrees that stand")}</h3><ul class="reich-liste">{standing}</ul>' if standing else ""}
<form method="post" action="/werkstatt/reiche" class="zeile"><input type="hidden" name="figur" value="{e(player_id)}">
<button class="leise" name="aktion" value="woche">{u("Let a week pass for the realms")}</button></form>
<p class="klein">{u("The game's calendar stays where it is.")}</p></section>
<section><h2>{u("The realms")}</h2><p class="klein">{u("Those in trouble first. 0 is bad, 100 is good.")}</p>
<datalist id="schwellen"><option value="{drift.WORSE}"></option><option value="{drift.BAD}"></option></datalist>
{"".join(_realm(world, realm, player_id, realm == opened) for realm in realms)}</section></div>"""


def wanted(world: drift.World, realm: str, form: Mapping[str, str]) -> dict[str, int] | None:
    """The values the author set for one realm and its neighbours; None where something else was sent."""
    values = {}
    for key in (*(f"{realm}.{what}" for what in drift.CONDITIONS), *world.pairs(realm)):
        raw = form.get(key) or ""
        if not raw:
            continue
        if not RANGE.fullmatch(raw) or int(raw) > 100:
            return None
        values[key] = int(raw)
    return values
