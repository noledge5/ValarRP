"""Parts of the game page (decisions 186, 190, 191 and 206).

Every function builds finished HTML from the save and escapes every text. The page and the JSON way for the script
use the same functions, so everything is shown in one way only. Here is only reading: the functions run on a
connection in read mode.
"""

import html
import io
import json
import math
import re
from types import SimpleNamespace
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from valar import apply, approach, atlas, bonds, cli, continent, days, gm, graduation, hearing, journal, own_picture, pictures, queries, regard, resolve, rules, schedule, sheet, trades, travel
from valar import speech as voices
from valar.context import mentioned, span
from valar.icons import icon
from valar.models import TurnResult
from valar.setting import said_bare
from valar.turns import stored_result
from valar.ui import u
from valar.wiki import default_wiki

STORY_EXCHANGES = 20  # this many exchanges the game page shows at once
MAX_STORY_EXCHANGES = 200  # without the script: this far “Older turns” reaches
# tabs of the side bar
# the People tab groups by where someone is (decision 296); how they stand with the character is a badge beside the name (401)
PLACES_OF_PEOPLE = {1: "Here", 0: "Elsewhere", -9: "Dead or vanished"}
GONE_GROUP = -9  # decision 282
TABS = {"bogen": "Character", "status": "Day", "personen": "People", "karte": "Map",
        "tasche": "Bag", "koennen": "Skills", "notizen": "Log", "schau": "Place", "hilfe": "More"}
TOP_TABS = ("bogen", "status", "personen", "karte")  # beside "Story" on a phone; the others stand at the bottom (381)
# Hard consequences: lines of the session that begin like this get a label; the line itself stays whole.
CONSEQUENCE_LABELS = (
    ("Arrived:", "Place"),
    ("Now:", "Time"),
    ("It stops here:", "Time"),
    ("In the lessons:", "School"),
    ("Exams:", "School"),
    ("Lessons missed:", "School"),
    ("New formulas learned:", "Knowledge"),
    ("Better now at", "Skill"),
    ("Skill up:", "Skill up"),
    ("Progress:", "Progress"),
    ("Charge:", "Magic"),
    ("Money from home:", "Money"),
    ("d20 ", "Check"),
    ("Routine ", "Check"),
    ("Comes with you:", "Person"),
    ("Stays behind:", "Person"), ("No longer along:", "Person"),
    ("Correction:", "Correction"),
    ("Open check:", "Check"),
    ("Check called:", "Check"),
    ("Opposed roll:", "Check"),
    ("Reason:", "Reason"),
    ("Stake:", "Stake"),
    ("Received:", "Money"),
    ("Paid:", "Money"),
    ("Gathered:", "Pack"),
    ("Learned:", "Knowledge"),
    ("New:", "New"),
    ("Remembered by", "Person"),
    ("You and ", "Person"),
    ("Place changed:", "Place"),
    ("New campaign page:", "New"),
    ("Noted", "Note"),
    ("Marked:", "Note"),
    ("Midnight:", "Day"),
    ("Slept.", "Sleep"),
    ("Quest done:", "Quest"),
    ("Circle points:", "Circle points"),
    ("Detention:", "Appointment"), ("Hearing:", "Appointment"), ("Final examination: day", "Appointment"), ("Appointment:", "Appointment"),
    ("Handed over:", "Pack"),
    ("Level up:", "Level"),
    ("Warning:", "Budget"),
    ("Rejected:", "Rejected"),
    ("(Narration missing", "Error"),
    ("Game master unreachable", "Error"),
)
BAD_LABELS = {"Rejected", "Error", "Budget", "Correction"}
ROLL_CARD_LINES = ("Open check:", "Opposed roll:", "Reason:", "Stake:", "Roll now:")  # stand in the die field already
# input in the mode speech (decision 192); older saves hold the German form
SPEECH = re.compile(r"I say: “(.*)”|Ich sage: „(.*)“", re.S)
AUTHOR_NOTE = "Author's note: "  # decision 275: the player as author, out of character

e = html.escape


@dataclass(frozen=True)
class Reports:
    """For the report button at every turn: new request_ids and per turn the kind of the last report."""

    new_request_id: Callable[[], str]
    reported: Callable[[Iterable[str]], dict[str, str]]


# --- Kopf ---


BELL = ('<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false"><path fill="none"'
        ' stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M6 16V11a6 6 0 0 1'
        ' 12 0v5l1.5 2h-15zM10 20.5a2 2 0 0 0 4 0"/></svg>')


def bar(key: str, name: str, words: str, value: float | None = None) -> str:
    """One of the values in the head: an icon, the words and, where it can run out or fill up, a line."""
    line = "" if value is None else (
        f'<svg class="strich" viewBox="0 0 100 4" preserveAspectRatio="none" aria-hidden="true"><rect class="weg" width="100" height="4"/>'
        f'<rect class="stand" width="{max(0, min(100, round(100 * value)))}" height="4"/></svg>')
    return f'<li class="w-{name}"{key_attr(key)}><span>{icon(name)}{words}</span>{line}</li>'


SHORT_COINS = {"Gulden": "G", "Groschen": "Gr", "Pfennig": "Pf"}


def short_money(pennies: int) -> str:
    """"4 G 1 Gr" for the head, the two largest coins; to the last one in the bag and on the day's page."""
    parts = [part.split(" ", 1) for part in rules.format_money(pennies).split(", ")[:2]]
    return " ".join(f"{count} {SHORT_COINS.get(name, name)}" for count, name in parts)


def circle_of(session: cli.Session, status: queries.StatusResult) -> str:
    return next((key for key, circle in session.content.circles.items() if circle.name == status.circle), "")


def face(key: str, name: str, circle: str = "", *, large: bool = False) -> str:
    """The character's own picture where there is one, else their initials in the colour of their Circle."""
    if (painted := portrait(key)) is not None:
        src = e(picture_url(painted, f"/bild/{key}"))
        image = f'<img class="ich-bild" src="{src}" alt="">'
        return f'<a class="gross" href="{src}" target="_blank" aria-label="{e(name)}">{image}</a>' if large else image
    words = [word for word in name.split() if word[:1].isupper()] or [name]
    letters = words[0][:1] + (words[-1][:1] if len(words) > 1 else "")
    return f'<span class="ich-bild"{f' data-circle="{e(circle)}"' if circle else ""} aria-hidden="true">{e(letters)}</span>'


def render_situation(status: queries.StatusResult, url: str, bell: str = "", circle: str = "") -> str:
    """The head (decision 381): who one is, where and when, and the values that change with a turn."""
    c = status.condition
    bars, coins = [], ",".join(f"{SHORT_COINS.get(name, name)}:{value}" for name, value in rules.CURRENCY)
    if status.magic is not None:  # decision 255
        bars.append(bar("charge", "ladung", '<i class="wort">' + u("Charge") + f"</i> {status.magic.charge}/{status.magic.cap}",
                        status.magic.charge / max(1, status.magic.cap)))
    bars += [  # rested in the morning, spent after the last of the hours that count (decision 101)
        bar("erschoepfung", "ruhe", e(c.exhaustion_name), 1 - max(c.awake_hours / rules.EXHAUSTION_HOURS[-1], c.exhaustion / rules.MAX_STAGE)),
        bar("stufe", "stufe", u("Level {level}", level=status.level), status.level_ups / rules.SKILL_UPS_PER_LEVEL),
        bar("geld", "geld", e(short_money(status.money_pennies))).replace("<li", f'<li data-wert="{status.money_pennies}" data-muenzen="{coins}"', 1),
    ]
    warn = []
    if status.magic is not None and status.magic.burn:
        warn.append(("burn", u("Storm-burn −{burn}", burn=status.magic.burn)))
    if c.hunger and not rules.MEALS_PROVIDED:  # the academy feeds everyone
        warn.append(("hunger", e(c.hunger_name)))
    if c.malus:
        warn.append(("malus", u("Malus {malus}", malus=signed(c.malus))))
    if status.open_roll:
        warn.append(("probe", u("Roll pending")))
    spans = "".join(f'<span class="warn"{key_attr(k)}>{text}</span>' for k, text in warn)
    return (
        f'<a class="ich" href="{e(url)}?zeige=bogen#seite" data-reiter="bogen" aria-label="{u("Character")}">{face(status.player_id, status.name, circle)}</a>'
        f'<div class="wer-wo"><h1>{e(status.name)}</h1>'
        f'<p><b{key_attr("ort")}>{e(status.location_name)}</b>, {u("day {day}, {time}", day=status.clock.day, time=f'<span class="uhr" data-uhr>{e(status.clock.time)}</span>')}'
        f'<span class="wetter"{key_attr("wetter")}>. {e(c.weather)}</span>{spans}</p></div>'
        f'{bell}<ul class="werte">{"".join(bars)}</ul>'
    )


def render_nav(url: str, show: str, top: bool) -> str:
    """The pages of the panel as icons with a word: beside the story on a computer, above and below it on a phone."""
    keys = TOP_TABS if top else tuple(key for key in TABS if key not in TOP_TABS)
    links = [f'<a class="zur-geschichte" href="{e(url)}" data-reiter="story">{icon("story")}<span>{u("Story")}</span></a>'] if top else []
    links += [f'<a href="{e(url)}?zeige={key}#seite" data-reiter="{key}"' + (' class="aktiv" aria-current="true"' if key == show else "")
              + f'>{icon(key)}<span>{u(TABS[key])}</span></a>' for key in keys]
    return f'<nav class="{"haupt" if top else "fuss"}" aria-label="{u("Pages") if top else u("More pages")}">{"".join(links)}</nav>'


def scene_picture(content, location_id: str) -> str:
    """The address of the picture of where the character is: of the place itself, of what it lies in, or of its land."""
    current, seen = content.locations.get(location_id), set()
    land = current.land if current else ()
    while current is not None and current.location_id not in seen:
        seen.add(current.location_id)
        if (path := place_picture(current.location_id)) is not None:
            return picture_url(path, f"/bild/ort/{current.location_id}")
        current = content.locations.get(current.parent_id) if current.parent_id else None
    best = [page_id for page_id in land if page_id != "farmland"] or list(land)
    return world_picture(LAND_STANDS_IN.get(best[0], best[0])) if best else ""


def place_card(location_id: str, title: str, image: str) -> str:
    """The place as a card in the story (decision 381): its name and its picture."""
    return f'<section class="ort-karte" data-ort="{e(location_id)}"><h2 class="kapitel"><span>{e(title)}</span></h2>{image}</section>'


def first_card(session: cli.Session, location_id: str) -> str:
    place = session.content.locations.get(location_id)
    return place_card(location_id, place.name, place_image(location_id, place.name, "kapitel-bild", land=place.land)) if place else ""


# --- What one might do (decision 381) ---

# skill: icon, colour, what the button says, what it writes into the field; {who} is the one who spoke last here
WITH_PEOPLE = {
    "SKILL-301": ("rede", "blau", "Win {who} over", "I try to win {who} over."),
    "SKILL-304": ("suchen", "blau", "Find out what {who} holds back", "I try to find out what {who} is holding back."),
    "SKILL-302": ("maske", "rot", "Tell {who} a lie", "I tell {who} something that is not true: "),
    "SKILL-303": ("handlung", "rot", "Put {who} under pressure", "I put {who} under pressure."),
    "SKILL-405": ("maske", "gruen", "Take something from {who} unnoticed", "I try to take something from {who} without being noticed."),
}
ANYWHERE = {
    "SKILL-404": ("suchen", "gruen", "Take a closer look around", "I take a closer look around."),
    "SKILL-403": ("maske", "gruen", "Slip away unseen", "I try to slip away without being seen."),
    "SKILL-105": ("koennen", "violett", "Feel for magic here", "I feel for magic in this place."),
    "SKILL-203": ("handlung", "violett", "Read the sky", "I look at the sky and try to read the weather."),
    "SKILL-206": ("suchen", "gruen", "Look for tracks", "I look for the tracks of animals."),
}
MAX_IDEAS = 4


def render_ideas(session: cli.Session, status: queries.StatusResult, with_master: bool) -> str:
    """Up to four things one might do now, under the last turn: made by the code from who is here, what is due and what the
    character is good at. A tap only fills the field; anything else can be written as before."""
    if not with_master or status.open_roll or status.location_id not in session.content.locations:
        return ""
    last = session.conn.execute(
        "SELECT exchange_id, narration FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 1",
        (session.campaign_id, session.player_id)).fetchone()
    if last is None or not last["narration"]:
        return ""
    turn, told = last["exchange_id"], voices.unmarked(last["narration"])
    known = {s.skill_id: s.value for s in status.skills if s.value}

    def told_at(name: str) -> int:
        return max((told.rfind(part) for part in name.split() if part not in NAME_SKIP), default=-1)

    here = sorted(session.look().npcs, key=lambda npc: -told_at(npc.name))
    spoke = [_named(name.strip(), here)[0] for name in voices.ANY_MARK.findall(last["narration"])]  # the last one to speak, if still here
    who = next((npc.name for npc in here if spoke and npc.npc_id == spoke[-1]), "")
    who = who or (here[0].name if here and (len(here) == 1 or told_at(here[0].name) >= 0) else "")
    ideas = []
    if who:
        first = next((part for part in who.split() if part not in NAME_SKIP), who)
        ideas.append(("rede", "blau", u("Talk"), u("Say something to {who}", who=who), f"{first}, ", "rede"))
    due = next((x for x in status.expected if not x.here), None)
    if due is not None:
        ideas.append(("gehen", "gelb", u("Way"), u("Go to {place}: {what}", place=due.place, what=due.what), go_prompt(due.place, True), "handlung"))
    for table in ((WITH_PEOPLE,) if who else ()) + (ANYWHERE,):
        able = [key for key in table if key in known and key in rules.SKILLS] or ["SKILL-404"] * (table is ANYWHERE and "SKILL-404" in rules.SKILLS)
        if able:
            key = able[turn % len(able)]  # another one each turn, the same one after a reload
            sign, tone, label, text = table[key]
            ideas.append((sign, tone, u(rules.SKILLS[key].name), u(label, who=who), u(text, who=who), "handlung"))
    ready = [f for f in status.magic.formulas if f.cost <= status.magic.charge] if status.magic is not None else []
    if ready:
        formula = ready[turn % len(ready)]
        ideas.append(("ladung", "violett", u("Magic"), u("Cast {formula}", formula=formula.name), u("I cast {formula}.", formula=formula.name), "handlung"))
    rows = "".join(
        f'<li><button type="button" class="idee t-{tone}" data-eingabe="{e(text)}" data-art="{kind}">{icon(sign)}<span><b>{e(skill)}</b> {e(label)}</span></button></li>'
        for sign, tone, skill, label, text, kind in ideas[:MAX_IDEAS])
    return f'<ul class="ideen nur-js" aria-label="{u("What you might do")}">{rows}</ul>' if rows else ""


# --- Verlauf ---


def render_story(
    session: cli.Session,
    url: str,
    *,
    output: str | None = None,
    current: str | None = None,
    said: str | None = None,
    before: int | None = None,
    limit: int = STORY_EXCHANGES,
    reports: Reports | None = None,
    scenes: Callable[[str, str], str] | None = None,
    undo: str = "",
) -> str:
    """The exchanges before `before` (else the newest), oldest first, with hard consequences and chapters.

    The turn `current` shows the session's output as it just came; earlier turns show their stored consequences.
    With `reports` every turn gets a report button (decision 206). `undo` stands among the last turn's tools (381)."""
    rows = session.conn.execute(
        "SELECT exchange_id, request_id, player_input, turn_request_id, narration FROM exchange"
        " WHERE campaign_id = ? AND player_id = ? AND (? IS NULL OR exchange_id < ?) ORDER BY exchange_id DESC LIMIT ?",
        (session.campaign_id, session.player_id, before, before, limit + 1),
    ).fetchall()
    more, rows = len(rows) > limit, rows[:limit]
    reported = reports.reported([row["request_id"] for row in rows]) if reports else {}
    story, shown = [], False
    people = speaking_people(session)
    apart = bool(output)  # the session's output comes as an entry of its own, below the last turn
    pictured: set[str] = set()  # decision 363
    for row in reversed(rows):
        turn = stored_result(session.conn, session.campaign_id, row["turn_request_id"]) if row["turn_request_id"] else None
        if output is not None and row["request_id"] == current:
            consequences, shown, apart = consequence_lines(output, row["narration"]), True, False
        else:
            consequences = history_lines(session, row["request_id"], turn)
        report = (
            render_report(url, row["request_id"], reported.get(row["request_id"]), reports.new_request_id())
            if reports else ""
        )
        edit = (  # decision 275
            render_edit(url, row["request_id"], row["narration"], reports.new_request_id())
            if reports and row["narration"] else ""
        )
        story.append(
            render_exchange(row["player_input"], row["narration"], consequences, newest=row["request_id"] == current,
                            report=report + (undo if row is rows[0] and not apart and before is None else ""),
                            cast=people, edit=edit, scene=named_images(session, row["narration"], pictured)
                            + (scenes(row["request_id"], row["narration"]) if scenes and row["narration"] else ""))
        )
        story.append(render_chapter(session, [step for _, step in steps_of(session, row["request_id"])]))
    if output and not shown:  # without a game master, commands, errors: the session's output as an entry of its own
        story.append(render_output(said, output))
    if undo and (apart or not rows):
        story.append(f'<div class="werkzeug">{undo}</div>')
    moved = any('class="kapitel"' in part for part in story)
    if story and rows and (not more or (not moved and before is None)):  # decision 381: a story begins with its place
        story.insert(0, first_card(session, session.content.start_location_id if moved or before else session.status().location_id))
    if more and before is None:  # decision 264: a returning player reads the last day's summary first
        diary = days.journal(session.conn, session.campaign_id, session.player_id)
        if diary:
            story.insert(0, f'<aside class="bisher"><small>{u("Previously, day {day}", day=diary[0][0])}</small>'
                            f'<p>{e(voices.unmarked(diary[0][1]))}</p></aside>')
    if more:
        oldest = rows[-1]["exchange_id"]
        story.insert(
            0,
            f'<p class="aelter"><a href="{e(url)}?verlauf={min(limit + STORY_EXCHANGES, MAX_STORY_EXCHANGES)}"'
            f' data-aelter="{oldest}">{u("Older turns")}</a></p>',
        )
    return "".join(story)


def render_exchange(
    player_input: str, narration: str | None, consequences: list[str] | None, *, newest: bool, report: str = "",
    cast: Iterable = (), edit: str = "", scene: str = "",
) -> str:
    """One exchange in the history: input, the model's narration, below it apart the hard consequences and the report button."""
    roll = rolled(player_input)
    spoken = SPEECH.fullmatch(player_input)
    words = spoken and (spoken.group(1) if spoken.group(1) is not None else spoken.group(2))
    said = roll or (f"“{words}”" if spoken else player_input)
    told = (
        '<div class="erzaehlung">' + render_narration(narration, cast) + "</div>"
        if narration else f'<p class="klein">{u("(no narration)")}</p>'
    )
    note = player_input.startswith(AUTHOR_NOTE)
    if note:
        said = player_input.removeprefix(AUTHOR_NOTE)
    you = (
        "" if player_input == gm.OPENING_INPUT
        else f'<p class="du{" rede" if spoken else ""}{" notiz" if note else ""}">'
        + (f'<small>{u("Note to the game master")}</small> ' if note else "") + f"{e(said)}</p>"
    )
    return (
        f'<article class="wechsel{" neu" if newest else ""}">{you}{told}{scene}{render_consequences(consequences or [])}'
        f'<div class="werkzeug">{edit}{report}</div></article>'
    )


def render_scene(url: str, turn: str, painted: Iterable[tuple[str, Path, str, str]], *, waiting: bool, failed: bool = False,
                 subjects: Iterable[tuple[str, str]] = (), asked: str = "", done: str = "", look: str = "", plain: str = "") -> str:
    """The pictures the author's ComfyUI painted under a turn (decision 346), and what else can be painted where a ComfyUI
    is set (387): the moment, whoever the turn names that has no picture (`subjects`), or the player's own words. `painted`:
    key, file and words of each, and the model that painted it (407). `asked`: the person or creature being painted; `done`: its picture. `look`: the prompt to
    look over before it is sent (403), in place of the choice; `plain`: why the last one was not painted by the workflow for scenes. The script
    swaps this box; without it the picture is there on the next load."""
    painted = list(painted)
    shown = "".join(
        f'<a class="gross" href="{e(src)}" target="_blank" aria-label="{e(words or u("Painted scene"))}">'
        f'<img class="kapitel-bild" src="{e(src)}" alt="{e(words or u("Painted scene"))}" loading="lazy"></a>{painter(by)}'
        for key, path, words, by in painted for src in (picture_url(path, f"/bild/szene/{key}"),)) + done
    if waiting:
        query = f"zug={quote(turn)}" + (f"&was={quote(asked)}" if asked else "")
        return (f'<div class="szene" data-szene="{e(url)}/szene?{e(query)}" data-wartet>{shown}'
                f'<p class="klein" role="status">{u("Your ComfyUI is painting …")}</p></div>')
    if plain:
        shown += (f'<p class="klein">{e(u("The workflow for scenes did not run, so the other one painted this. {reason}", reason=plain))} '
                  f'<a href="/werkstatt/text/pictures.scene_workflow">{u("What it needs")}</a></p>')
    if not pictures.COMFY_URL or len(painted) >= pictures.MAX_SCENES:
        return f'<div class="szene">{shown}</div>' if shown else ""
    if look:
        return f'<div class="szene">{shown}{look}</div>'
    problem = f'<p class="klein">{u("That did not work. Is ComfyUI running? The reason stands in the engine room under Pictures.")}</p>' if failed else ""
    form = f'<form method="post" action="{e(url)}/szene" data-szene-malen><input type="hidden" name="zug" value="{e(turn)}">'
    first = "" if painted else f'{form}<button class="leise klein">{u("Paint this scene")}</button></form>'
    again = [("", u("This scene once more"))] if painted else []
    named = "".join(f'<button class="leise klein" name="was" value="{e(key)}" formnovalidate>{e(name)}</button>' for key, name in [*again, *subjects])
    return (f'<div class="szene">{shown}{problem}<div class="werkzeug">{first}<details class="melden"><summary>{u("Paint something else")}</summary>'
            f'{form}{f"<p><span>{u('From this turn')}</span>{named}</p>" if named else ""}'
            f'<label>{u("In your own words")}<textarea name="worte" rows="2" maxlength="{MAX_PICTURE_WORDS}" required'
            f' placeholder="{u("What is to be seen? A person, a creature, a moment.")}"></textarea></label>'
            f'<button>{u("Paint")}</button></form></details></div></div>')


def render_prompt(url: str, turn: str, prompt: str, follow: Iterable[pictures.Reference], *, subject: str = "", words: str = "") -> str:
    """What is about to go to the author's ComfyUI (decision 403): the whole prompt to change, and the pictures the scene is
    to follow, each to leave out."""
    kept = "".join(f'<input type="hidden" name="{name}" value="{e(value)}">' for name, value in (("zug", turn), ("was", subject), ("worte", words)) if value)
    follow, takes = list(follow), pictures.slots()
    shown = "".join(
        f'<label><input type="checkbox" name="vorlage" value="{e(one.kind)}/{e(one.key)}"{" checked" if at < takes else ""}>'
        f'<img src="{e(picture_url(one.path, f"/bild/ort/{one.key}" if one.kind == "orte" else f"/bild/{one.key}"))}" alt=""><span data-bild="{u("Image")}">{e(one.name)}</span></label>'
        for at, one in enumerate(follow))
    most = " " + u("Your workflow takes {n} of them.", n=takes) if len(follow) > takes else ""
    pick = (f'<fieldset class="vorlagen"><legend>{u("Pictures it follows")}</legend>{shown}</fieldset>'
            f'<p class="klein">{u("Every name in the prompt gets the number of its picture, and a sentence for each picture says what to keep of it.")}{most}</p>') if shown else ""
    return (f'<form method="post" action="{e(url)}/szene" class="vor-dem-malen" data-szene-malen tabindex="-1">{kept}'
            f'<label>{u("The prompt for your ComfyUI")}<textarea name="text" rows="11" maxlength="{pictures.MAX_PROMPT}" required>{e(prompt)}</textarea></label>'
            f'{pick}<div class="zeile"><button>{u("Paint")}</button><button class="leise" name="lassen" value="1" formnovalidate>{u("Leave it")}</button></div></form>')


def painter(model: str) -> str:
    return f'<p class="klein gemalt-von">{e(u("Painted by {model}", model=model))}</p>' if model else ""


def painted_now(kind: str, key: str, name: str, by: str = "") -> str:
    """The small picture that tells the player that whom they asked for is painted (decision 387)."""
    path, base = (portrait(key), f"/bild/{key}") if kind == "leute" else (_painted("welt", key), f"/bild/welt/{key}")
    if path is None:
        return ""
    src = picture_url(path, base)
    return (f'<figure class="gemalt"><a class="gross" href="{e(src)}" target="_blank" aria-label="{e(name)}"><img src="{e(src)}" alt=""></a>'
            f'<figcaption>{e(name)}{painter(by)}</figcaption></figure>')


def render_edit(url: str, turn: str, narration: str, request_id: str) -> str:
    """Rewrite the narration by hand (decision 275): the model reads this version as what happened from now on."""
    return (
        f'<details class="melden aendern"><summary>{u("Edit")}</summary>'
        f'<form method="post" action="{e(url)}/erzaehlung">'
        f'<input type="hidden" name="request_id" value="{e(request_id)}"><input type="hidden" name="zug" value="{e(turn)}">'
        f'<textarea name="text" rows="8" maxlength="{apply.MAX_NARRATION}" required aria-label="{u("Story text")}">{e(narration)}</textarea>'
        f'<p class="klein">{u("Change what happened in words. For changes to time, place or things, take the input back instead.")}</p>'
        f"<button>{u('Save')}</button></form></details>"
    )


def render_report(url: str, turn: str, reported: str | None, request_id: str) -> str:
    """Report button at a turn: what it was (error, illogical, too hard, too easy, great), and a sentence.

    Without the script a form in a box that opens; the script sends it without loading the page again. It goes to the
    log, never into the save."""
    kinds = "".join(
        f'<label><input type="radio" name="was" value="{key}" required><span>{e(u(label))}</span></label>'
        for key, label in journal.REPORT_KINDS.items()
    )
    summary = (u("Reported: {kind}", kind=u(journal.REPORT_KINDS[reported])) if reported in journal.REPORT_KINDS
               else u("Report"))
    return (
        f'<details class="melden"><summary{" class=\"gemeldet\"" if reported else ""}>{e(summary)}</summary>'
        f'<form method="post" action="{e(url)}/melden" data-melden>'
        f'<input type="hidden" name="request_id" value="{e(request_id)}"><input type="hidden" name="zug" value="{e(turn)}">'
        f'<fieldset class="melde-art"><legend>{u("What was it about this turn?")}</legend>{kinds}</fieldset>'
        f'<div class="melde-satz"><input name="satz" maxlength="{journal.MAX_NOTE}" autocomplete="off"'
        f' placeholder="{u("A sentence about it (optional)")}" aria-label="{u("A sentence about it")}"><button>{u("Report")}</button></div></form></details>'
    )


def render_chapter(session: cli.Session, steps: list[TurnResult]) -> str:
    """Chapter divider after a turn that brings a new day or a new place, whichever of its steps did (408)."""
    effects = [effect for step in steps if step.status == "accepted" for effect in step.effects]
    parts = []
    days = [effect.day for effect in effects if effect.type == "day_change"]
    if days:
        parts.append(u("Day {day}", day=max(days)))
    places = [effect.location_id for effect in effects if effect.type == "enter_location"]
    shown = ""
    if places and places[-1] in session.content.locations:
        place = session.content.locations[places[-1]]
        parts.append(place.name)
        # decision 304: the place's photograph in the story itself; decision 345: a few of them move
        shown = place_image(place.location_id, place.name, "kapitel-bild", moving=True, land=place.land)
    return place_card(places[-1] if places else "", ": ".join(parts), shown) if parts else ""


def render_output(said: str | None, output: str) -> str:
    """The session's output without an exchange with the game master: commands, queries, rejection, errors."""
    lines = [line for line in output.splitlines() if not line.startswith("Roll now:")]
    text = "\n".join(lines).strip("\n")
    said_html = f'<p class="du">{e(said)}</p>' if said else ""
    return f'<article class="wechsel neu system">{said_html}<div class="ausgabe">{e(text)}</div></article>'


def consequence_lines(output: str, narration: str | None) -> list[str]:
    """The session's output without the narration: what the code decided."""
    if narration and narration in output:
        output = output.replace(narration, "", 1)
    return [line.strip() for line in output.splitlines() if line.strip() and not line.startswith(ROLL_CARD_LINES)]


def history_lines(session: cli.Session, request_id: str, turn: TurnResult | None) -> list[str]:
    """The consequences of an earlier turn from the stored turn, with the same lines as in play.

    The time afterwards is missing (it would only be today's); the roll announced stands in one line."""
    lines = []
    steps = steps_of(session, request_id)
    told = [step for kind, step in steps if kind not in SHOWN_APART]
    for step in told or ([turn] if turn is not None else []):
        if step.status == "awaiting_roll":
            roll = next((effect for effect in step.effects if effect.type == "open_roll"), None)
            if roll is not None:
                name = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
                lines.append(f"Check called: {name}. Reason: {roll.reason}")  # decision 296: no DC shown
            continue
        out, session.out = session.out, io.StringIO()
        try:
            session.show_result(step)
            text = session.out.getvalue()
        finally:
            session.out = out
        lines += [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("Now:")]
    effects = [effect for _, step in steps for effect in step.effects]
    lines += [f"New: {effect.name} ({session.title(effect.template_id)})" for effect in effects if effect.type == "create_npc"]
    lines += cli.bond_and_place_lines(session, [step for _, step in steps])
    lines += [f"Noted{' (rumor)' if effect.kind == 'rumor' else ''}: {effect.text}" for effect in effects if effect.type == "add_fact"]
    return lines


# --- Portraits beside spoken lines (decisions 271, 273) ---

PORTRAIT_DIR = Path(__file__).parent / "static" / "bilder"
PHOTO_DIR = Path(__file__).parent / "static" / "orte"  # decision 345: photographs of the written places
WORLD_DIR = Path(__file__).parent / "static" / "welt"  # decision 363: landscapes, beasts and plants, by page of the wiki
FILM_DIR = Path(__file__).parent / "static" / "filme"  # decision 345: silent loops of a few of them
PORTRAIT_TYPES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg"}
NAME_SKIP = {"Rector", "Magister", "Magistra", "Brother", "Mother", "Bruder", "Mutter", "von"}
SPEECH_OPENS = re.compile(r"(?:^|(?<=[\s(—–-]))[\"“„‘'«](?=[\w.…])")
QUOTE_CLOSES = {'"': '"', "“": "”", "„": "“", "‘": "’", "'": "'", "«": "»"}
SENTENCE_END = re.compile(r"[.!?…]+[)\]]*(?=\s|$)")
SAY = re.compile(
    r"^\W*(?:\w+\W+){0,3}?(?:says?|said|asks?|asked|whispers?|whispered|mutters?|muttered|calls?|called|replies|replied|"
    r"answers?|answered|adds?|added|snaps?|snapped|shouts?|shouted|murmurs?|murmured|hisses|hissed|cries|cried|"
    r"tells?|told|growls?|growled|sighs?|sighed|begins?|began|goes on|went on)\b"
)


MAX_PICTURE_WORDS = 400  # characters of the player's own words for a picture (387)
OWN_FIRST = False  # decision 345: ComfyUI's pictures before the ones that ship, where both are there
BIG_ROLLS = True  # decision 387: a roll that weighs something fills the page
MAX_PRESENT = 4  # faces beside such a roll
FILMS = True  # decision 345: a few places move when one arrives
OWN_PICTURES: Path | None = None  # decision 302: DATEN/bilder, painted by ComfyUI; set by the web app


def _painted(kind: str, key: str) -> Path | None:
    path = OWN_PICTURES / kind / f"{key}.webp" if OWN_PICTURES is not None else None
    return path if path is not None and path.is_file() else None


def own_face(player_id: str) -> Path | None:
    """The picture the author loaded for a character of theirs (decision 401); it comes before any other."""
    path = own_picture.path(OWN_PICTURES, player_id) if OWN_PICTURES is not None else None
    return path if path is not None and path.is_file() else None


def portrait(npc_id: str) -> Path | None:
    """The picture of a person: for the written cast the photograph that ships in static/bilder (<npc_id>.webp, .png or
    .jpg, decision 345), for everyone else the one ComfyUI made in DATEN/bilder/leute (decision 304)."""
    if (own := own_face(npc_id)) is not None or OWN_FIRST and (own := _painted("leute", npc_id)) is not None:
        return own
    for suffix in PORTRAIT_TYPES:
        path = PORTRAIT_DIR / f"{npc_id}{suffix}"
        if path.is_file():
            return path
    return _painted("leute", npc_id)


def place_picture(location_id: str) -> Path | None:
    """The picture of a place: the photograph that ships for a written place (decision 345), else ComfyUI's (302)."""
    if OWN_FIRST and (own := _painted("orte", location_id)) is not None:
        return own
    photo = PHOTO_DIR / f"{location_id}.webp"
    return photo if photo.is_file() else _painted("orte", location_id)


def place_film(location_id: str) -> Path | None:
    """The silent loop of a place, where one ships (decision 345)."""
    film = FILM_DIR / f"{location_id}.mp4"
    if not FILMS or not film.is_file() or (OWN_FIRST and _painted("orte", location_id) is not None):
        return None  # a loop belongs to the photograph it was made from
    return film


LAND_STANDS_IN = {"mountains": "high-moor", "north-forest": "old-forest", "cold-barrens": "high-moor"}  # a landscape without a photograph of its own


def world_file(page_id: str) -> Path | None:
    """The picture of a landscape, a beast, a plant or a thing: the photograph that ships (363), else ComfyUI's (387)."""
    photo, own = WORLD_DIR / f"{page_id}.webp", _painted("welt", page_id)
    return own if own is not None and (OWN_FIRST or not photo.is_file()) else photo if photo.is_file() else None


def world_picture(page_id: str) -> str:
    path = world_file(page_id)
    return picture_url(path, f"/welt/{page_id}.webp" if path.parent == WORLD_DIR else f"/bild/welt/{page_id}") if path is not None else ""


def world_image(page_id: str, name: str, css: str) -> str:
    """The photograph of a landscape, a beast or a plant that ships with the game (decision 363), where there is one."""
    src = world_picture(page_id)
    if not src:
        return ""
    return (f'<a class="gross" href="{e(src)}" target="_blank" aria-label="{e(name)}">'
            f'<img class="{css}" src="{e(src)}" alt="{e(name)}" loading="lazy"></a>')


def named_images(session: cli.Session, narration: str | None, shown: set[str]) -> str:
    """What the story names and a photograph shows, one picture a turn; `shown` keeps what the page has already."""
    for page in mentioned(session.wiki or default_wiki(), voices.unmarked(narration)) if narration else ():
        if page.type in ("Pflanze", "Tier") and page.page_id not in shown and (
                image := world_image(page.page_id, page.title, "kapitel-bild")):
            shown.add(page.page_id)
            return image
    return ""


def place_image(location_id: str, name: str, css: str, *, moving: bool = False, land: tuple[str, ...] = ()) -> str:
    """A place's picture as a link to it large (decision 309). `moving`: with its loop laid over it, which the script
    starts unless the reader asked for less motion. `land`: the landscapes of a place the game invented, whose
    photograph stands in until ComfyUI has painted the place itself (decision 363)."""
    path = place_picture(location_id)
    if path is None:
        best = [page_id for page_id in land if page_id != "farmland"] or land
        return world_image(LAND_STANDS_IN.get(best[0], best[0]), name, css) if best else ""
    src = picture_url(path, f"/bild/ort/{location_id}")
    film = place_film(location_id) if moving else None
    clip = f' data-film="{e(picture_url(film, f"/film/{location_id}.mp4"))}"' if film is not None else ""
    return (f'<a class="gross{" bewegt" if clip else ""}" href="{e(src)}" target="_blank" aria-label="{e(name)}"{clip}>'
            f'<img class="{css}" src="{e(src)}" alt="{e(name)}" loading="lazy"></a>')


def picture_url(path: Path, base: str) -> str:
    """The address of a picture, with its time so a picture painted again is fetched again."""
    return f"{base}?v={int(path.stat().st_mtime)}"


def quotes(text: str) -> list[tuple[int, int]]:
    """Start and end of every spoken line in a paragraph, quote marks included. An unclosed one runs to the end."""
    spans, pos = [], 0
    while (opening := SPEECH_OPENS.search(text, pos)) is not None:
        close = QUOTE_CLOSES[opening.group()]
        if close in "'’":  # the same mark is an apostrophe inside words: only one not followed by a letter closes
            found = re.compile(re.escape(close) + r"(?!\w)").search(text, opening.end())
            end = found.end() if found else len(text)
        else:
            found_at = text.find(close, opening.end())
            end = found_at + 1 if found_at >= 0 else len(text)
        spans.append((opening.start(), end))
        pos = end
    return spans


def _masked(text: str, spans: list[tuple[int, int]]) -> str:
    """The paragraph with the words inside quotes blanked: a name someone says is not the speaker."""
    chars = list(text)
    for start, end in spans:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


def _nearest(masked: str, quote_at: int, cast: Iterable, lo: int, hi: int) -> tuple[str, str] | None:
    """The person named nearest the quote between lo and hi, before it if any (after counts 1.5 times as far)."""
    best, best_distance = None, None
    for npc in cast:
        names = [n for n in npc.name.split() if n not in NAME_SKIP]
        if not names:
            continue
        for found in re.finditer(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b", masked[lo:hi]):
            start, end = found.start() + lo, found.end() + lo
            distance = quote_at - end if end <= quote_at else (start - quote_at) * 1.5
            if best_distance is None or distance < best_distance:
                best, best_distance = (npc.npc_id, npc.name), distance
    return best


MAX_TAG_WORDS = 10  # a tag this short ("Lene says, and turns.") stays in the box, quieter; longer prose leaves it


def _marks(text: str) -> tuple[str, dict[int, str]]:
    """The paragraph without marks, and who the storyteller marked as speaking at each quote's start."""
    text = voices.tidy(text)
    text = voices.ANY_MARK.sub(lambda m: m.group(0) if voices.MARK.match(text, m.start()) else m.group(1), text)
    marks, out, pos = {}, [], 0
    for found in voices.MARK.finditer(text):
        out.append(text[pos:found.start()])
        marks[sum(map(len, out))] = found.group(1).strip()
        pos = found.end()
    out.append(text[pos:])
    return "".join(out), marks


def _named(name: str, cast: list) -> tuple[str, str]:
    """The person the storyteller named: the full name first, then a single part of it nobody else shares."""
    folded = name.casefold()
    for npc in cast:
        if npc.name.casefold() == folded:
            return npc.npc_id, npc.name
    parts = {p.casefold() for p in name.split() if p not in NAME_SKIP}
    found = [npc for npc in cast if parts & {p.casefold() for p in npc.name.split() if p not in NAME_SKIP}]
    return (found[0].npc_id, found[0].name) if len(found) == 1 else ("", name)


def dialogue_parts(text: str, cast: Iterable = (), before: str = "") -> list[tuple[str, str, tuple[str, str] | None]]:
    """A paragraph cut into prose and spoken parts, in order: ("prose", text, None) or ("speech", text, (id, name)).

    A spoken part holds only the quotes, and a short tag between or after them ("Lene says."); a lead-in and longer
    prose stay outside (decision 306). Who speaks: the storyteller's mark [[Name]] before the quote (decision 306);
    without one a guess from the text, only for the picture (decision 273): a name in the quote's own sentence
    outside the quotes, else in the prose just before, else whoever spoke last in the paragraph, else the nearest
    name before it; a paragraph that opens with a quote looks at the end of the one `before`. A quote right after
    another answers it: the person who spoke before the last one. A name only after the quote does not count.
    Two parts in a row by the same person become one."""
    cast = list(cast)
    text, marks = _marks(text)
    spans = quotes(text)
    if not spans:
        return [("prose", text, None)]
    blocks: list[list] = []  # [lead start, end, first quote start, [quote spans]]
    pos = 0
    for start, end in spans:
        if blocks and blocks[-1][1] == start and start not in marks:  # the tag of the last quote ran into this one
            blocks[-1][1] = end
            blocks[-1][3].append((start, end))
        else:
            gap = text[pos:start]
            last_end = None
            for last_end in SENTENCE_END.finditer(gap):
                pass
            lead = (last_end.end() if last_end else 0) + pos
            lead += len(text[lead:start]) - len(text[lead:start].lstrip())
            blocks.append([lead, end, start, [(start, end)]])
        pos = blocks[-1][1]
        tail = text[pos:]
        stripped = tail.lstrip()
        spoken = text[start:end].rstrip("\"”“’'»").rstrip()
        if stripped and (stripped[0].islower() or stripped[0] in ",;:—–-" or spoken[-1:] == "," or SAY.match(stripped)):
            stop = SENTENCE_END.search(tail)
            next_quote = SPEECH_OPENS.search(tail)
            if next_quote and (not stop or next_quote.start() < stop.start()):
                pos += next_quote.start()
            elif stop:
                pos += stop.end()
            else:
                pos = len(text)
            blocks[-1][1] = pos
    masked = _masked(text, spans)
    parts: list[tuple[str, str, tuple[str, str] | None]] = []
    pos = 0
    speakers: list[tuple[str, str] | None] = []  # who spoke each part so far

    def add(kind: str, part: str, who: tuple[str, str] | None = None) -> None:
        part = part.strip()
        if not part:
            return
        if kind == "speech" and parts and parts[-1][0] == "speech" and parts[-1][2] == who:
            parts[-1] = ("speech", parts[-1][1] + " " + part, who)
        elif kind == "prose" and parts and parts[-1][0] == "prose":
            parts[-1] = ("prose", parts[-1][1] + " " + part, None)
        else:
            parts.append((kind, part, who))

    for start, end, quote_at, inner in blocks:
        prose_before = text[pos:start]
        who = None
        if quote_at in marks:
            who = _named(marks[quote_at], cast)
        elif cast:  # own words, then the prose just before, then whoever spoke last here, then anyone in the paragraph
            who = _nearest(masked, quote_at, cast, start, end) or _nearest(masked, quote_at, cast, pos, start)
            answering = not prose_before.strip() and text[:start].rstrip()[-1:] in "\"”“’'»"
            if who is None and speakers and answering:  # a quote right after a quote answers it: the other one
                who = next((s for s in reversed(speakers) if s != speakers[-1]), None)
            elif who is None:
                who = (speakers[-1] if speakers else None) or _nearest(masked, quote_at, cast, 0, quote_at)
                if who is None and not text[:start].strip() and before:
                    earlier = _masked(before, quotes(before))
                    who = _nearest(earlier, len(earlier), cast, 0, len(earlier))
        speakers.append(who)
        add("prose", text[pos:quote_at])  # the lead-in stays prose
        spoken, at = [], quote_at
        for q_start, q_end in inner:
            between = text[at:q_start]
            if between.strip() and len(between.split()) > MAX_TAG_WORDS:
                add("speech", " ".join(spoken), who)
                spoken = []
                add("prose", between)
            elif between.strip():
                spoken.append(between.strip())
            spoken.append(text[q_start:q_end])
            at = q_end
        tag = text[at:end]
        if tag.strip() and len(tag.split()) <= MAX_TAG_WORDS:
            spoken.append(tag.strip())
            tag = ""
        add("speech", " ".join(spoken), who)
        add("prose", tag)
        pos = end
    add("prose", text[pos:])
    return parts


def speaker(paragraph: str, cast: Iterable) -> tuple[str, str] | None:
    """Who speaks the first spoken line of a paragraph (decision 271), or None without one or without a name."""
    return next((who for kind, _, who in dialogue_parts(paragraph, cast) if kind == "speech"), None)


def render_speech(text: str, who: tuple[str, str] | None, circle: str = "", role: str = "", *, goes_on: bool = False) -> str:
    """A spoken part set apart from the prose: the portrait, the name, the words (decision 273). `goes_on`: the same person
    speaks again after a line of the story, so face and name do not come a second time (decision 408); a screen reader still hears it."""
    if goes_on and who is not None:
        picture, name, role = '<span class="bild-platz" aria-hidden="true"></span>', f'<b class="wer nur-ton">{e(who[1])}</b>', ""
    elif who is None:
        picture, name = '<span class="bild leer" aria-hidden="true"></span>', ""
    elif (painted := portrait(key := who[0] or f"amt-{trades.trade(who[1])}")) is None:  # not painted yet: an empty frame keeps the place
        picture = f'<span class="bild leer" title="{e(who[1])}" aria-hidden="true"></span>'
        name = f'<b class="wer">{e(who[1])}</b>'
    else:
        src = picture_url(painted, f"/bild/{key}")
        picture = (f'<a class="gross gesicht" href="{e(src)}" target="_blank" aria-label="{e(who[1])}">'  # decision 309
                   f'<img class="bild" src="{e(src)}" alt="{e(who[1])}" width="56" height="56"></a>')
        name = f'<b class="wer">{e(who[1])}</b>'
    if name and role:  # decision 381: who they are, beside the name
        name += f' <small class="rolle">{e(role)}</small>'
    words, pos = [], 0
    for start, end in quotes(text):  # decision 306: a short tag in the box is quieter than the words
        if text[pos:start].strip():
            words.append(f'<span class="tag">{emphasis(e(text[pos:start].strip()))}</span>')
        words.append(emphasis(e(text[start:end])))
        pos = end
    if text[pos:].strip():
        words.append(f'<span class="tag">{emphasis(e(text[pos:].strip()))}</span>')
    tint = f' data-circle="{e(circle)}"' if circle else ""  # decision 380: the name in the colour of the Circle
    return f'<div class="rede{" weiter" if goes_on and who is not None else ""}">{picture}<div class="worte"{tint}>{name}<p class="spricht">{" ".join(words)}</p></div></div>'


def only_names(text: str, who: tuple[str, str] | None) -> bool:
    """"Rosamund Eck says:" before her own words, which stand under her name anyway (decision 380)."""
    said = re.fullmatch(r"(.+?) (?:says|said|asks|asked|answers|answered|replies|replied):", text.strip())
    return bool(who and said and said[1] in (who[1], who[1].split()[0]))


def render_paragraph(text: str, cast: Iterable = (), before: str = "", spoke: list | None = None) -> str:
    """`spoke`: who spoke last in this turn; the paragraphs hand it on."""
    cast, spoke = list(cast), [None] if spoke is None else spoke
    known = {member.npc_id: (getattr(member, "circle", None) or "", getattr(member, "role", "")) for member in cast}
    parts = list(dialogue_parts(text, cast, before))
    shown = []
    for n, (kind, part, who) in enumerate(parts):
        if kind == "speech":
            shown.append(render_speech(part, who, *known.get(who[0], ("", "")) if who else ("", ""), goes_on=who is not None and who == spoke[0]))
            spoke[0] = who
        elif not (n + 1 < len(parts) and parts[n + 1][0] == "speech" and only_names(part, parts[n + 1][2])):
            shown.append(f"<p>{emphasis(e(part))}</p>")
    return "".join(shown)


def render_narration(narration: str, cast: Iterable = ()) -> str:
    """The model's narration, paragraph by paragraph, spoken parts set apart (decision 273)."""
    cast = list(cast)
    texts, spoke = paragraphs(narration), [None]
    return "".join(render_paragraph(p, cast, texts[i - 1] if i else "", spoke) for i, p in enumerate(texts))


def render_live(text: str, cast: Iterable = ()) -> str:
    """The story while the model still writes it (decision 408), set like the finished one: the bubble stands there from its
    first word, and nothing jumps when the turn is done. A mark only half there is left out, an open quotation closed."""
    text = re.sub(r"\[(?:\[[^\[\]\n]{0,80}\]{0,2})?\s*$", "", text)
    last = text.rpartition("\n")[2]
    if last.count(voices.OPENING) > last.count(voices.CLOSING):
        text = text.rstrip() + voices.CLOSING
    return render_narration(voices.tidy(text), cast)


def speaking_people(session: cli.Session) -> list:
    """Everyone who may speak: the cast and the people met in this campaign; a portrait exists only for the cast."""
    content = session.content
    rows = session.conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (session.campaign_id,)).fetchall()
    year = schedule.year_of(content, session.status().clock.day)[0] if content.cast else 1

    def role(member) -> str:  # "Emberhold, first-year": the Circle, and the first thing their title says
        title = schedule.title_in_year(member.title, year).split(",")[0] if member.title else ""
        circle = content.circles[member.circle].name if member.circle in content.circles else ""
        return ", ".join(part for part in (circle if circle not in title else "", title) if part)

    cast = [SimpleNamespace(npc_id=m.npc_id, name=m.name, circle=m.circle, role=role(m)) for m in content.cast]
    known = {member.npc_id for member in cast}
    return cast + [SimpleNamespace(npc_id=r["npc_id"], name=r["name"]) for r in rows if r["npc_id"] not in known]


def emphasis(escaped: str) -> str:
    """*italic* or **bold** from the narration as italics; the text is escaped already."""
    return re.sub(r"\*{1,2}([^*\n]+?)\*{1,2}", r"<em>\1</em>", escaped)


# what a turn keeps without a line of its own, or with one below (408): the same as while playing, where only the steps of the act speak
SHOWN_APART = {"remember_npc", "introduce_npc", "record_fact", "note_place", "open_place", "wake_places", "keep_story", "note_condition",
               "note_state", "note_deed", "keep_lore", "deepen_npc", "keep_secret"}


def steps_of(session: cli.Session, request_id: str) -> list[tuple[str, TurnResult]]:
    """Everything a turn did, as stored, in its order, with the kind of each step: the roll, what the story brought, what was
    learned, who remembers it (decisions 225, 388, 400). Before 408 only the steps known by letter were read, and an earlier
    turn lost its money and its arrival as soon as the page was loaded again."""
    rows = session.conn.execute(
        "SELECT request_id, json_extract(action_json, '$.type') FROM turn WHERE campaign_id = ? AND request_id > ? AND request_id < ?"
        " AND status IN ('accepted', 'awaiting_roll') ORDER BY turn_id", (session.campaign_id, f"{request_id}/", f"{request_id}0")).fetchall()  # "0" follows "/"
    return [(kind, stored_result(session.conn, session.campaign_id, step)) for step, kind in rows]


HIDDEN_NUMBERS = (  # decisions 296 and 400: a check shows its numbers now; what others think in numbers stays hidden
    (re.compile(r"^Opposed roll: (.+?) rolls \d+.*$"), r"Opposed roll: \1 rolls against you."),
    (re.compile(r" \(attitude: [^)]*\)$"), ""),
)


def hide_numbers(line: str) -> str:
    for pattern, replacement in HIDDEN_NUMBERS:
        line = pattern.sub(replacement, line)
    return line


# decision 408: a small sign before each line, in the colour its thing has everywhere on the page
SIGNS = {"Place": ("schau", "blau"), "Time": ("status", ""), "Day": ("status", ""), "Sleep": ("ruhe", "gruen"), "School": ("notizen", ""),
         "Knowledge": ("koennen", "violett"), "Skill": ("koennen", "violett"), "Skill up": ("stufe", "gruen"), "Level": ("stufe", "gruen"),
         "Progress": ("stufe", "violett"), "Magic": ("ladung", "blau"), "Money": ("geld", "gelb"), "Person": ("personen", ""), "Pack": ("tasche", ""),
         "Note": ("notizen", ""), "New": ("notizen", "blau"), "Quest": ("notizen", "gruen"), "Check": ("wuerfel", "blau"),
         "Reason": ("wuerfel", ""), "Stake": ("wuerfel", ""), "Circle points": ("pokal", ""), "Appointment": ("status", "blau")}
DIE_LINE = re.compile(r"^(d20 (\d+) .+? = -?\d+ against DC -?\d+): ([^,(]+)(.*)$")
DIE = ('<svg class="w20" viewBox="0 0 40 44" aria-hidden="true" focusable="false"><path d="M20 2 37.500 12v20L20 42 2.500 32V12z"/>'
       '<path class="kanten" d="M20 11.500 31 30H9zM20 2v9.500M37.500 12 20 11.500 2.500 12M37.500 12 31 30l6.500 2M2.500 12 9 30l-6.500 2M31 30 20 42 9 30"/>'
       '<text x="20" y="27.500">{number}</text></svg>')


def render_die_line(line: str) -> str:
    """A roll among the consequences (decision 408): the die with its number, how it came out, and the sum below."""
    found = DIE_LINE.match(line)
    if found is None:
        return ""
    how, more = found[3].strip(), found[4].strip()
    good = how.endswith("success") or how.endswith("Erfolg")
    summed = re.sub(r" ([+-])(\d+) = ", lambda m: f" {'+' if m[1] == '+' else '−'} {m[2]} = ", found[1])
    return (f'<li class="wurf-folge {"gut" if good else "schlecht-gewuerfelt"}{" besonders" if found[2] in ("1", "20") else ""}">{DIE.format(number=e(found[2]))}'
            f'<span><b>{e(how[:1].upper() + how[1:])}</b>{e(f" {more}" if more.startswith("(") else more)} <small>{e(summed)}</small></span></li>')


def render_consequences(lines: list[str]) -> str:
    if not lines:
        return ""
    items = []
    lines = [line for number, line in enumerate(lines) if not line.startswith("Now:") or not any(later.startswith("Now:") for later in lines[number + 1:])]
    if any(line.startswith("Circle points:") for line in lines):  # who took them and what for stands there already (409)
        lines = [line for line in lines if not (line.startswith("Remembered by") and " points from the character's Circle: " in line)]
    for line in map(hide_numbers, lines):  # the time once, at the end: what was learned is a step of its own (400)
        if rolled_line := render_die_line(line):
            items.append(rolled_line)
            continue
        label = next((label for prefix, label in CONSEQUENCE_LABELS if line.startswith(prefix)), None)
        bad = ' class="schlecht"' if label in BAD_LABELS else ' class="gewachsen"' if line.startswith(("Skill up:", "Level up:")) else ""
        if label and line.startswith((f"{label}:", f"{label} called:")):  # the words name themselves
            line = line.partition(":")[2].strip()
        sign, tone = SIGNS.get(label, ("", ""))
        mark = f'<span class="zeichen{f" t-{tone}" if tone else ""}">{icon(sign)}</span>' if sign else '<span class="zeichen"></span>'
        items.append(f"<li{bad}>{mark}<span>" + (f"<b>{u(label)}</b> " if label else "") + f"{e(line)}</span></li>")
    return f'<ul class="folgen" aria-label="{u("Consequences")}">{"".join(items)}</ul>'


# --- Eingabe ---


def render_backdrop(src: str, sky_now: str = "") -> str:
    """The picture behind the story (decision 387); a veil of paper over it keeps every line readable. `sky_now`: weather,
    light and roof of the place (408), which the script draws over its pictures."""
    return (f'<img src="{e(src)}" alt="">' if src else "") + (f"<i{sky_now}></i>" if sky_now else "")


def _present(session: cli.Session, roll: queries.OpenRollView) -> str:
    """Who is there when it counts: whoever rolls against the character first, then who looks on, with small faces."""
    here = sorted(session.look().npcs, key=lambda npc: not (roll.npc_roll and npc.npc_id == roll.npc_roll.npc_id))[:MAX_PRESENT]
    rows = []
    for npc in here:
        face = portrait(npc.npc_id)
        against = roll.npc_roll is not None and npc.npc_id == roll.npc_roll.npc_id
        rows.append(f'<li{" class=gegner" if against else ""}>'
                    + (f'<img src="{e(picture_url(face, f"/bild/{npc.npc_id}"))}" alt="">' if face is not None else "")
                    + f"<span>{u('{name} rolls against you.', name=e(npc.name)) if against else e(npc.name)}</span></li>")
    return f'<ul class="wurf-leute" aria-label="{u("Who is there")}">{"".join(rows)}</ul>' if rows else ""


def rolled(player_input: str) -> str:
    """A roll in the history: its number, and how the character went about it (decision 389). Empty for anything else."""
    roll = approach.read(player_input)
    if roll is None:
        return ""
    return u("Rolled: {number}", number=roll.value) + {"careful": u(", carefully"), "all_in": u(", all in")}.get(roll.way, "") \
        + (u(", +{count} charge", count=roll.charge) if roll.charge else "")


def _choice(name: str, options: list[tuple[str, str]], chosen: str) -> str:
    """Radio buttons that look like one switch; the inputs stand before the words on them, so that the page needs no script."""
    return "".join(f'<input type="radio" name="{name}" value="{value}" id="{name}-{value}"{" checked" if value == chosen else ""}>'
                   f'<label for="{name}-{value}">{e(text)}</label>' for value, text in options)


def _from(number: int) -> str:
    return u("a 20") if number >= 20 else u("{number} or more", number=number)


def render_number(roll: queries.OpenRollView) -> str:
    """What the die has to show and why (decision 400), and what is learned from it."""
    why = ", ".join([u("target {dc}", dc=roll.dc), *(f"{u(name)} {signed(value)}" for name, value in roll.parts)])
    xp = (u("{won} XP if it works, {lost} if not", won=roll.ticks_on_success, lost=rules.xp_for(roll.ticks_on_success, "failure"))
          if roll.ticks_on_success else "")
    return (f'<p class="zielzahl">{u("You need {number}.", number=f"<b>{_from(roll.needed)}</b>")}</p>'
            f'<p class="klein">{e(why)}{f". {e(xp)}" if xp else ""}</p>')


def render_ways(roll: queries.OpenRollView) -> str:
    """How the character goes about a weighty roll (decision 389): what it buys and what it costs, in words."""
    if not roll.ways:
        return ""
    def number(way: str) -> str:
        return u("You need {number}.", number=_from(rules.needed(roll.dc, roll.bonus + approach.bonus(way, 0)))) + " "

    known = [("careful", u("Carefully"), number("careful") + u("Slower and harder, but a near miss costs nothing.")),
            ("plain", u("As said"), number("plain") + u("Just the way you put it.")),
            ("all_in", u("All in"), number("all_in") + u("Better odds. It tires you, and a miss is at its worst."))]
    ways = [entry for entry in known if entry[0] in roll.ways]
    out = (f'<fieldset class="wege"><legend>{u("How do you go about it?")}</legend>'
           + _choice("weg", [(key, name) for key, name, _ in ways], "plain")
           + "".join(f'<p class="heisst-{key}">{e(what)}</p>' for key, _, what in ways) + "</fieldset>")
    if roll.cost:
        drawn = [(str(n), str(roll.cost + n)) for n in range(approach.CHARGE_MOST + 1)]
        out += (f'<fieldset class="wege"><legend>{u("How much charge do you draw?")}</legend>' + _choice("ladung", drawn, "0")
                + f'<p>{u("You hold {held}. Each one more takes {bonus} off the number; past {held} you risk storm-burn.", held=roll.held, bonus=approach.CHARGE_BONUS)}</p></fieldset>')
    return out


def render_roll(session: cli.Session, roll: queries.OpenRollView, url: str, new_id: str, src: str = "") -> str:
    """The open check as a dialog (decision 296): what is tried, why and what is at stake; the player rolls their own
    d20 and types the number. The number it takes stands there with its reasons (decision 400). A roll that
    weighs something fills the page (decision 387): `src` is the picture of the scene, and who is there stands with it."""
    large = roll.weighty and BIG_ROLLS
    name = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
    against = ""
    there = _present(session, roll) if large else ""
    if roll.npc_roll and "class=gegner" not in there:
        who = {n.npc_id: n.name for n in queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki)}
        against = f'<p class="klein">{u("{name} rolls against you.", name=e(who.get(roll.npc_roll.npc_id, roll.npc_roll.npc_id)))}</p>'
    stakes = "".join(f'<p class="einsatz">{e(line)}</p>' for line in roll.stakes)  # decision 231
    # decision 299: twenty numbers to tap, no keyboard and no native modal (measured on an iPhone: the number pad has
    # no return key, and the centred dialog sat behind it)
    dice = "".join(f'<button name="wurf" value="{n}">{n}</button>' for n in range(1, 21))
    return (
        f'<section class="wurf-dialog{" gross" if large else ""}" data-wurf aria-labelledby="wurf-titel">'
        + (f'<img class="wurf-bild" src="{e(src)}" alt="">' if large and src else "")
        + f'<form method="post" action="{e(url)}" data-zug class="wurf"><div>'
        f'<p class="probe-titel" id="wurf-titel">{u("Roll:")} <strong>{e(name)}</strong></p>'
        f'<p class="grund">{e(roll.reason)}</p>{render_number(roll)}{stakes}{against}{there}</div>'
        f'<input type="hidden" name="request_id" value="{new_id}">'
        f"{render_ways(roll)}"
        f'<p class="wurf-feld" id="wurf-frage">{u("Roll your d20, then tap the number.")}</p>'
        f'<div class="wuerfel" role="group" aria-labelledby="wurf-frage">{dice}</div>'
        f'<button type="button" class="wurf-spaeter nur-js" data-wurf-spaeter>{u("Read the story first")}</button>'
        f'<button type="button" class="wurf-jetzt nur-js" data-wurf-jetzt>{u("Roll now")}</button>'  # on a phone: back to the numbers
        "</form></section>"
    )


def render_expected(status: queries.StatusResult, url: str, new_id: str, with_master: bool) -> str:
    """What is expected now or soon (decision 296) as a bell in the head with a count (decision 300: on the phone the
    cards above the input filled the screen); a tap opens the list, with a way to go there at once. Ignoring it is a
    choice the world answers; the story never urges."""
    if not status.expected:
        return ""
    rows = []
    for n, x in enumerate(status.expected):
        go = "" if x.here else (
            f'<form method="post" action="{e(url)}" data-zug class="geh-jetzt">'
            f'<input type="hidden" name="request_id" value="{new_id}">'
            f'<input type="hidden" name="eingabe" value="{e(go_prompt(x.place, with_master))}">'
            f"<button>{u('Go now')}</button></form>")
        where = u("you are there") if x.here else x.place
        rows.append(f'<li{key_attr(f"erwartet-{n}")} class="{"jetzt" if x.now else "bald"}">'
                    f"<span><b>{e(x.when)}</b> {e(x.what)} <small>({e(where)})</small></span>{go}</li>")
    now = any(x.now and not x.here for x in status.expected)
    count = len(status.expected)
    label = u("Coming up: {count}", count=count) + (u(", one now") if now else "")
    return (f'<details class="glocke{" jetzt" if now else ""}" data-glocke>'
            f'<summary aria-label="{e(label)}" title="{e(label)}">{BELL}<b class="zahl">{count}</b></summary>'
            f'<div class="erwartet"><p class="klein">{u("Coming up")}</p><ul>{"".join(rows)}</ul></div></details>')


# --- Seitenleiste ---


def render_status(session: cli.Session, status: queries.StatusResult) -> str:
    c = status.condition
    fields = [("geld", u("Money"), rules.format_money(status.money_pennies))]
    if status.circle:  # the academy (decision 254)
        fields.append(("circle", u("Circle"), status.circle))
    if status.magic is not None:  # decision 255
        m = status.magic
        fields.append(("charge", u("Charge"), u("{charge} of {cap} (one back every {minutes} min)", charge=m.charge, cap=m.cap,
                                                minutes=m.regen_minutes)))
        if m.burn:
            fields.append(("burn", u("Storm-burn"), u("−{burn} on all checks until you sleep", burn=m.burn)))
        if m.marks:
            fields.append(("marks", u("Frost-marks"), str(m.marks)))
    if not rules.MEALS_PROVIDED:  # the academy feeds everyone: no hunger to show
        fields.append(("hunger", u("Hunger"), c.hunger_name))
    fields += [
        ("erschoepfung", u("Exhaustion"), u("{state} ({hours} h awake)", state=c.exhaustion_name, hours=c.awake_hours)),
        ("wetter", u("Weather"), c.weather),
    ]
    if c.malus:
        fields.append(("malus", u("Malus on checks"), signed(c.malus)))
    if status.attribute_points:
        fields.append(("punkte", u("Attribute points in the pool"), str(status.attribute_points)))
    if status.duel:  # decision 268
        fields.append(("duel", u("Duel"), status.duel))
    for n, debt in enumerate(status.debts):  # decision 297
        late = (u(", {days} day overdue" if debt.overdue == 1 else ", {days} days overdue", days=debt.overdue)
                if debt.overdue else "")
        fields.append((f"debt-{n}", u("Debt"), u("{money} to {name}, due day {day}", money=rules.format_money(debt.owed),
                                                  name=debt.name, day=debt.due_day) + late))
    if status.standing != "student":  # decision 343
        fields.append(("standing", u("Academy"), {"probation": u("on probation"), "expelled": u("expelled"),
                                                  "graduate": u("finished with school")}[status.standing]))
    if status.demerits and session.content.detention is not None:  # decision 265
        fields.append(("demerits", u("Demerits"), u("{count} of {limit} (then detention)", count=status.demerits,
                                                    limit=session.content.detention.demerits)))
    agenda = render_day(session, status)
    day = (u("{weekday}, day {day}", weekday=schedule.weekday_name(session.content, status.clock.day), day=status.clock.day)
           if session.content.timetable else u("Day {day}", day=status.clock.day))
    cup = "".join(f"<li{key_attr('cup-' + str(n))}><span>{e(name)}</span><span>{points}</span></li>"
                  for n, (name, points) in enumerate(status.cup))
    grades = "".join(  # decision 266
        f"<li{key_attr('grade-' + str(n))}><span>{e(g.subject)}"
        + (f" <small>{u('exam {grade}', grade=e(g.exam))}</small>" if g.exam else "")
        + (f" <small>{u('absent {count}', count=g.absent)}</small>" if g.absent else "")
        + f"</span><span>{e(g.grade)}</span></li>"
        for n, g in enumerate(status.grades))
    quests = "".join(
        f"<li{key_attr('quest-' + quest)}><span>{e(session.title(quest))}</span><span>{u('active') if state == 'active' else u('done')}</span></li>"
        for quest, state in status.quests.items()
    )
    return (
        f"<h2>{e(day)}</h2>" + agenda
        + f'<h3>{u("How things stand")}</h3><dl class="felder">{"".join(f"<dt>{e(label)}:</dt><dd{key_attr(k)}>{e(v)}</dd>" for k, label, v in fields)}</dl>'
        + (f'<h3>{u("Grades")}</h3><ul class="liste">{grades}</ul>' if grades else "")
        + render_final(session, status)
        + (f'<h3>{u("Circle Cup")}</h3><ul class="liste">{cup}</ul>' if cup else "")
        + (f'<h3>{u("Quests")}</h3><ul class="liste">{quests}</ul>' if quests else "")
    )


def render_final(session: cli.Session, status: queries.StatusResult) -> str:
    """How the final examination would go today, in words, and the words to ask for it (decision 392)."""
    if session.content.final is None or status.standing in hearing.OUT:
        return ""
    line = u("If you sat it today: {outlook}.", outlook=u(graduation.outlook(session.conn, session.campaign_id, session.player_id, session.content)))
    if status.schooling.again_day:
        line = u("You may try again from day {day}.", day=status.schooling.again_day)
    elif any(a.kind == "final" for a in status.appointments):
        line += " " + u("The day is set.")
    ask = "" if status.schooling.again_day or any(a.kind == "final" for a in status.appointments) else (
        f'<button type="button" class="leise klein nur-js" data-eingabe="{e(u("I ask the Rector to let me sit the final examination."))}">{u("Ask for it")}</button>')
    return (f'<h3>{u("Final examination")}</h3><p class="klein"{key_attr("final")}>{e(line)}</p>'
            f'<p class="klein">{u("Whoever feels ready asks the Rector. Good marks and years at the college make it easier.")} {ask}</p>')


def render_day(session: cli.Session, status: queries.StatusResult) -> str:
    """The whole day's timetable (decision 261): what is over is pale, what is on now is marked; after the day's last
    entry comes what is next and the curfew. Without a timetable the agenda lines as before."""
    content = session.content
    if not content.timetable:
        lines = "".join(f"<li{key_attr(f'agenda-{n}')}>{e(line)}</li>" for n, line in enumerate(status.agenda))
        return f'<ul class="punkte agenda">{lines}</ul>' if lines else ""
    minute = schedule.minute_of(status.clock.time)
    names = {member.npc_id: member.name for member in content.cast}
    rows, now_line = [], f'<li class="nun" aria-label="{u("Now")}"><b class="zeit">{e(status.clock.time)}</b></li>'  # decision 408: where the day stands
    for n, entry in enumerate(schedule.on_day(content, status.clock.day)):
        start, end = schedule.minute_of(entry.start), schedule.minute_of(entry.end)
        state = ' class="vorbei"' if end <= minute else (' class="jetzt"' if start <= minute else "")
        if start > minute and now_line not in rows:
            rows.append(now_line)
        hours, _, what = schedule.describe(entry, content, names).partition(" ")
        what, _, where = what.rpartition(" (")
        rows.append(f"<li{key_attr(f'plan-{n}')}{state}><b class=\"zeit\">{e(hours)}</b> <span>{e(what)} <small>({e(where)}</small></span></li>")
    if now_line not in rows:
        rows.append(now_line)
    for n, a in enumerate(status.appointments):  # decision 265
        when = u("now") if a.now else (a.time if a.day == status.clock.day else u("day {day}, {time}", day=a.day, time=a.time))
        who = u(" with {who}", who=a.who) if a.who else ""
        rows.append(f"<li{key_attr(f'termin-{n}')} class=\"termin{' jetzt' if a.now else ''}\">"
                    f"{e(when)}: {e(a.what)}{e(who)} ({e(a.place)})</li>")
    later = [line for line in status.agenda if line.startswith("Curfew") or (
        line.startswith("Next:") and all(' class="vorbei"' in row or row == now_line for row in rows))]
    rows += [f"<li{key_attr(f'agenda-{n}')}>{e(line)}</li>" for n, line in enumerate(later)]
    term = "".join(f'<p class="klein">{e(line)}</p>' for line in status.calendar[1:])  # decision 266
    return f'{term}<ul class="punkte agenda tag" aria-label="{u("Timetable")}">{"".join(rows)}</ul>'


def render_look(session: cli.Session, with_master: bool) -> str:
    seen = session.look()
    parent = session.content.locations.get(seen.parent_id) if seen.parent_id else None
    parts = [f'<h2{key_attr("ort")}>{e(seen.name)}</h2>']
    place = session.content.locations.get(seen.location_id)  # None: the world lost the place (decision 365)
    parts.append(place_image(seen.location_id, seen.name, "ort-bild", land=place.land if place else ()))  # decision 302
    if parent:
        parts.append(f'<p class="klein">{u("in {place}", place=e(parent.name))}</p>')
    parts.append(f"<p>{e(seen.description)}</p>")
    if seen.others_here:
        parts.append(f'<p><b class="etikett">{u("Here:")}</b> {e(", ".join(seen.others_here))}</p>')
    if seen.npcs:
        people = "".join(f"<li>{small_face(n.npc_id)}<div><b>{e(n.name)}</b><small>{e(n.template_title)}</small><p>{e(n.description)}</p></div></li>" for n in seen.npcs)
        parts.append(f'<h3>{u("People")}</h3><ul class="personen">{people}</ul>')
    parts.append(f'<h3>{u("Ways")}</h3>{render_exits(seen, with_master)}')
    if seen.regions:
        landscapes = [u("Landscape: {names}", names=", ".join(seen.landscapes))] if seen.landscapes else []
        parts.append(f'<p class="klein">{e(". ".join([u("Region: {name}", name=seen.regions[0]), *landscapes, *seen.standing]))}.</p>')
    for text in seen.known_here:
        parts.append(f'<p><b class="etikett">{u("You know:")}</b> {e(text)}</p>')
    listed = [t for t in seen.things if t.frequency in cli.SEEN_AT_ONCE or not session.content.grounds]
    if listed:
        things = "".join(
            f"<li><span>{e(t.title)} <small>({e(u(cli.TYPE_NAMES.get(t.type, t.type)))}, {cli.FREQUENCY_NAMES[t.frequency]}{u(', gatherable') if t.gatherable else ''})</small></span></li>"
            for t in listed
        )
        parts.append(f'<h3>{u("Found here")}</h3><ul class="liste">{things}</ul>')
    return "".join(parts)


def render_exits(seen: queries.LookResult, with_master: bool) -> str:
    exits = []
    for exit_ in seen.exits:
        direction = f"{exit_.direction}, " if exit_.direction else ""
        prompt = go_prompt(exit_.name, with_master, exit_.location_id)
        exits.append(
            f"<li><span>{e(exit_.name)} <small>({e(direction)}{e(cli.format_distance(exit_.distance_m))},"
            f" {span(exit_.minutes)})</small></span>"
            f'<button type="button" class="leise klein nur-js" data-eingabe="{e(prompt)}">{u("Go")}</button></li>'
        )
    return f'<ul class="liste">{"".join(exits) or "<li>" + u("none") + "</li>"}</ul>'


def map_labels(spots: dict[str, tuple[float, float]], labels: dict[str, str], unit: float, width: float, height: float
               ) -> dict[str, tuple[float, float]]:
    """Middle and baseline of every place's name on the map: above, below or beside the place, where it covers no other
    name or place and stays on the page (decision 339: the German names are longer)."""
    size = unit * 4.2
    taken = [(x - unit * 1.8, y - unit * 1.8, x + unit * 1.8, y + unit * 1.8) for x, y in spots.values()]
    out = {}
    for key, (x, y) in spots.items():
        half = len(labels[key]) * size * 0.24
        inside = min(max(x, half + unit), max(width - half - unit, half + unit))
        best = None
        for tx, ty in ((x, y - unit * 3.4), (x, y + unit * 6.2), (x + half + unit * 3, y + size * 0.3), (x - half - unit * 3, y + size * 0.3),
                       (inside, y - unit * 3.4), (inside, y + unit * 6.2), (inside, y - unit * 7.8), (inside, y + unit * 10.6)):
            box = (tx - half, ty - size * 0.8, tx + half, ty + size * 0.25)
            over = sum(max(0, min(box[2], b[2]) - max(box[0], b[0])) * max(0, min(box[3], b[3]) - max(box[1], b[1])) for b in taken)
            off = max(0, -box[0]) + max(0, box[2] - width) + max(0, -box[1]) + max(0, box[3] - height)
            cost = over + off * size
            if best is None or cost < best[0] - 1e-6:
                best = (cost, tx, ty, box)
        out[key] = best[1:3]
        taken.append(best[3])
    return out


def places_seen(session: cli.Session) -> set[str]:
    """Every place the character was at, and every place a way leads to from there: what they know the way to."""
    been = queries.places_been(session.conn, session.campaign_id, session.player_id)
    been |= {p for p in (session.content.start_location_id, session.look().location_id) if p}
    return been | {end for route in session.content.routes if route.a in been or route.b in been for end in (route.a, route.b)}


def map_stand(session: cli.Session) -> dict:
    """What this game puts on the map (decision 384): where the character is, the places the story knows, the ways."""
    here = session.look().location_id
    been = queries.places_been(session.conn, session.campaign_id, session.player_id)
    been |= {p for p in (session.content.start_location_id, here) if p}
    been |= {parent for place in list(been) if place in session.content.locations and (parent := session.content.locations[place].parent_id)}
    return atlas.stand(session.content, here, places_seen(session), been)


def map_point(session: cli.Session, x: int, y: int, place: str | None, storey: int | None, with_master: bool) -> dict | None:
    """The card for a point or a place of the map, with the sentence its button puts in the input field."""
    here = session.look().location_id
    answer = atlas.about(session.content, here, x, y, place, storey, frozenset(places_seen(session)), session.wiki or default_wiki())
    if answer is not None and answer["id"] and not answer["here"] and answer.get("ways"):
        answer["go"] = go_prompt(answer["title"], with_master, answer["id"])
    if answer is not None and not with_master:
        answer.pop("words", None)  # the commands know places, not points
    return answer


def render_map(session: cli.Session, with_master: bool, url: str = "") -> str:
    """The one map (decisions 375 and 384): the script draws it into the frame, from the continent to the rooms of the
    college. Without the script, and in a setting without a continent, the region as a plain drawing (191).

    A tap only asks what lies there; its button only fills the input field."""
    seen = session.look()
    svg, roads = drawn_map(session, seen, with_master) if seen.location_id in session.content.locations else ("", "")  # 365
    ways = f'<p class="etikett">{u("Ways from {place}:", place=e(seen.name))}</p>{render_exits(seen, with_master)}'
    found = atlas.sheet(session.content)
    if found is not None and url:
        def data(value: object) -> str:
            return e(json.dumps(value, ensure_ascii=False, separators=(",", ":")))

        return (
            f'<h2>{u("Map")}</h2><div class="atlas nur-js" data-atlas data-welt="/karte/welt.json?v={found[1]}" data-punkt="{e(url)}/punkt" data-ort="{e(url)}/ort"'
            f' data-stand="{data(map_stand(session))}" data-arten="{data({key: u(name) for key, name in atlas.KINDS.items()})}"></div>'
            f'<noscript>{svg}{roads}</noscript>'
            f'<p class="klein nur-js">{u("Tap a point to see what lies there and how far it is. Two fingers or the wheel zoom.")}</p>{ways}'
        )
    return (
        f'<h2>{u("Map")}</h2>{svg}<p class="klein">{u("North is up. Red: you; ringed: reachable from here.")}'
        f'{u(" Tap a place to fill the input field.") if " data-eingabe=" in svg else ""}</p>{roads}{ways}'
    )


AROUND_KM, AROUND_SHOWN = 90, 12  # the sleeping towns on the map of a far place (decision 382)


def round_about(content, here: str) -> tuple[list, list[tuple[str, list]]]:
    """What sleeps round about a far place, and the roads between: (places, [(kind, line)]). None near the college: there
    the written map stands."""
    earth = continent.of(content)
    if earth is None or travel.near_home(content, here):
        return [], []
    x, y = content.locations[here].point
    reach = [site.site_id for _, site in earth.near(x, y, 99, AROUND_KM)]
    towns = [key for key in reach if earth.sites[key].kind != "inn"][:AROUND_SHOWN]
    return [earth.place(key) for key in earth.asleep(towns, content)], earth.tracks({here, *towns, *earth.between([here, *towns], reach)})


def drawn_map(session: cli.Session, seen: queries.LookResult, with_master: bool) -> tuple[str, str]:
    """The region the character is in, drawn from the points of its places, and the roads that lead out of it."""
    content = session.content
    here = seen.location_id
    while content.locations[here].parent_id:
        here = content.locations[here].parent_id
    reachable = {}
    for exit_ in seen.exits:
        target = exit_.location_id
        if content.locations[target].parent_id is None:
            reachable[target] = go_prompt(exit_.name, with_master, exit_.location_id)
    places = [loc for loc in content.locations.values() if loc.parent_id is None]
    # decision 298: the map shows the region the character is in; the roads out of it are named below it
    book = session.wiki or default_wiki()

    def region(location_id: str) -> str | None:
        place = content.locations[location_id]
        if place.region is not None:  # decision 382
            return place.region
        if place.founded and place.like in content.locations:  # decision 364: it lies in the region of the place it came up from
            place = content.locations[place.like]
        page = book.pages.get(place.wiki or "")
        return page.game.region if page is not None else None

    mine = region(here)
    inside = {loc.location_id for loc in places if mine is None or region(loc.location_id) == mine}
    places = [loc for loc in places if loc.location_id in inside]
    shown = [route for route in content.routes if route.a in inside and route.b in inside]
    asleep, tracks = round_about(content, here)
    reachable |= {loc.location_id: go_prompt(loc.name, with_master, loc.location_id) for loc in asleep}
    places += asleep
    out = [(route.a, route.b) if route.a in inside else (route.b, route.a) for route in content.routes
           if (route.a in inside) != (route.b in inside) and not content.locations[route.a].parent_id
           and not content.locations[route.b].parent_id]
    points = [(loc.x, loc.y) for loc in places] + [p for route in shown for p in content.route_points(route)] + [p for _, line in tracks for p in line]
    min_x, max_x = min(x for x, _ in points), max(x for x, _ in points)
    min_y, max_y = min(y for _, y in points), max(y for _, y in points)
    extent = max(max_x - min_x, max_y - min_y, 1000)
    pad_x, pad_y = extent // 5, extent // 8  # room for names at the edge
    width, height = max_x - min_x + 2 * pad_x, max_y - min_y + 2 * pad_y
    unit = max(width, height) / 100  # 1 unit = 1 % of the longer side

    def at(x: int, y: int) -> str:
        return f"{x - min_x + pad_x},{max_y - y + pad_y}"  # Norden oben

    lines = [f'<polyline class="weg weg-{e(kind)}" points="{" ".join(at(x, y) for x, y in line)}"/>' for kind, line in tracks]
    for route in shown:
        a, b = content.locations[route.a], content.locations[route.b]
        if a.parent_id or b.parent_id:
            continue
        coords = " ".join(at(x, y) for x, y in content.route_points(route))
        lines.append(f'<polyline class="weg weg-{e(route.kind)}" points="{coords}"/>')
    marks = []
    spots = {loc.location_id: tuple(float(n) for n in at(loc.x, loc.y).split(",")) for loc in places}
    labels = {loc.location_id: loc.name + (f" ({seen.name})" if loc.location_id == here != seen.location_id else "") for loc in places}
    first = sorted(spots, key=lambda key: (key != here, key not in reachable))  # these get the best place for their name
    label_at = map_labels({key: spots[key] for key in first}, labels, unit, width, height)
    for loc in places:
        cx, cy = at(loc.x, loc.y).split(",")
        kind = "hier" if loc.location_id == here else ("ziel" if loc.location_id in reachable else "ort")
        fill = f' data-eingabe="{e(reachable[loc.location_id])}" role="button" tabindex="0"' if kind == "ziel" else ""
        tx, ty = label_at[loc.location_id]
        marks.append(
            f'<g class="karte-{kind}"{fill}><circle cx="{cx}" cy="{cy}" r="{unit * (2.2 if kind == "hier" else 1.6):.0f}"/>'
            f'<text x="{tx:.0f}" y="{ty:.0f}" font-size="{unit * 4.2:.0f}">{e(labels[loc.location_id])}</text></g>'
        )
    svg = (
        f'<svg class="karte" viewBox="0 0 {width} {height}" role="img" aria-label="{u("Map: you are at {place}", place=e(seen.name))}">'
        f'<g stroke-width="{unit * 0.7:.0f}">{"".join(lines)}</g>{"".join(marks)}</svg>'
    )
    return svg, (
        (f'<p class="klein">{u("Roads out:")} ' + ", ".join(
            u("from {start} to {end}", start=e(content.locations[a].name), end=e(content.locations[b].name))
            + (f" ({e(book.pages[region(b)].title)})" if region(b) in book.pages else "") for a, b in dict.fromkeys(out)) + "</p>"
           if out else "")
    )


def small_face(npc_id: str) -> str:
    painted = portrait(npc_id)
    return ('<span class="bild" aria-hidden="true"></span>' if painted is None
            else f'<img class="bild" src="{e(picture_url(painted, f"/bild/{npc_id}"))}" alt="" loading="lazy">')


def render_people(session: cli.Session, status: queries.StatusResult) -> str:
    """All known NPCs: who, where, how described and what is noted about them."""
    people = queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki, player_id=session.player_id)
    notes = queries.facts(session.conn, campaign_id=session.campaign_id, player_id=session.player_id)
    cast = {member.npc_id: member for member in session.content.cast}
    circles = session.content.circles
    spoken = queries.spoken_with(session.conn, session.campaign_id, session.player_id)
    groups: dict[int, list[str]] = {}
    for npc in sorted(people, key=lambda n: (n.location_id != status.location_id, n.name)):
        place = session.content.locations.get(npc.location_id)
        where = place.name if place else npc.location_id
        about = [
            n.text for n in notes
            if n.source_npc_id == npc.npc_id or (n.subject and n.subject.casefold() in npc.name.casefold())
        ]
        known = "".join(f"<li>{e(text)}</li>" for text in [*map(bonds.to_you, npc.memories), *about])
        member = cast.get(npc.npc_id)  # decision 261: who they are at school, and their Circle
        role = (schedule.title_in_year(member.title, schedule.year_of(session.content, status.clock.day)[0])
                if member and member.title else npc.template_title)
        circle = circles[member.circle].name if member and member.circle in circles else ""
        tags = ", ".join(part for part in (role, circle, "" if npc.location_id == status.location_id else where) if part)  # "Here" stands above them
        tags = (u("with you") + ", " if npc.follows else "") + tags
        if npc.gone:  # decision 282
            tags = f"{u('dead') if npc.gone == 'dead' else u('vanished')}, " + ", ".join(p for p in (role, circle) if p)
        group = GONE_GROUP if npc.gone else (1 if npc.location_id == status.location_id else 0)
        groups.setdefault(group, []).append(
            f'<li{key_attr("npc-" + npc.npc_id)}>{small_face(npc.npc_id)}<div><b>{e(npc.name)}</b> {regard.badge(regard.word(npc, spoken))}<small>{e(tags)}</small><p>{e(npc.description)}</p>'
            + (f'<ul class="punkte">{known}</ul>' if known else "") + "</div></li>"
        )
    if not groups:
        return f"<h2>{u('People')}</h2><p>{u('You have not met anyone yet.')}</p>"
    return f"<h2>{u('People')}</h2>" + "".join(
        f'<h3 class="haltung">{e(u(PLACES_OF_PEOPLE.get(group, "")))}</h3>'
        f'<ul class="personen">{"".join(groups[group])}</ul>'
        for group in sorted(groups, reverse=True)  # here, elsewhere, the gone last (GONE_GROUP is lowest)
    )


def lead_name(content, key: str, threads: dict | None = None) -> str:
    """A thread's notes under its places and people, never its title (decision 280: nothing gives a thread away)."""
    thread = (content.threads if threads is None else threads)[key]
    names = {member.npc_id: member.name for member in content.cast}
    parts = [content.locations[p].name for p in thread.places if p in content.locations]
    parts += [names[p] for p in thread.people if p in names]
    return ", ".join(parts) or key


NOTHING_NOTED = ("Nothing noted yet. What you find out or hear from people is written down here by itself, and every night"
                 " adds a page to your diary.")


def render_notes(session: cli.Session) -> str:
    notes = queries.facts(session.conn, campaign_id=session.campaign_id, player_id=session.player_id)
    threads = resolve.threads_of(session.conn, session.campaign_id, session.player_id, session.content)  # 285
    leads: dict[str, list[str]] = {}
    items = []
    for number, note in enumerate(notes):
        day, minute = rules.clock(note.game_minutes, session.content.start_minute_of_day)
        kind = u("rumor") if note.kind == "rumor" else u("fact")
        line = (
            f'<li{key_attr(f"note-{number}")}><small>{u("Day {day}", day=day)}, {minute // 60:02d}:{minute % 60:02d}, {kind}</small>'
            f"<br>{e(note.text)}</li>"
        )
        if note.subject in threads:  # decision 280: what the character found on one matter, together
            leads.setdefault(note.subject, []).append(line)
        else:
            items.append(line)
    leads_html = "".join(
        f'<details class="spur" open><summary>{e(lead_name(session.content, key, threads))} <small>({len(lines)})</small></summary>'
        f'<ul class="notizen">{"".join(lines)}</ul></details>'
        for key, lines in leads.items()
    )
    notes_html = (f"<h3>{u('Leads')}</h3>{leads_html}" if leads_html else "") + (
        f'<ul class="notizen">{"".join(items)}</ul>' if items else ("" if leads_html else f"<p>{u(NOTHING_NOTED)}</p>"))
    diary = days.journal(session.conn, session.campaign_id, session.player_id)  # decision 264
    diary_html = f"<h3>{u('Diary')}</h3>" + "".join(
        f'<p class="tagebuch"><small>{u("Day {day}", day=day)}</small><br>{e(text)}</p>' for day, text in diary) if diary else ""
    return f"<h2>{u('Log')}</h2>" + notes_html + diary_html


def render_help(with_master: bool) -> str:
    intro = f"<p>{e(u(cli.MODEL_HELP))}</p>" if with_master else f"<p>{u('Without a game master these commands apply directly.')}</p>"
    rows = []  # a command, and what it does beside it or on the lines below
    for line in u(cli.HELP).splitlines()[1:]:
        command, _, text = line.strip().partition("  ")
        if line.startswith("  ") and line[2:3].strip():
            rows.append([command, text.strip()])
        elif rows:
            rows[-1][1] = f"{rows[-1][1]} {line.strip()}".strip()
    listed = "".join(f"<dt>{e(command)}</dt><dd>{e(text)}</dd>" for command, text in rows)
    return f'<h2>{u("Help")}</h2>{intro}<h3>{u("Commands")}</h3><dl class="hilfe">{listed}</dl>'


def render_side(session: cli.Session, status: queries.StatusResult, url: str, show: str, with_master: bool, newer: int = 0) -> str:
    """The panel beside the story, one page at a time; the links to them stand in the two navs (decision 381). The
    script marks pages with news."""
    panels = {
        **sheet.panels(session, status, face=face(status.player_id, status.name, circle_of(session, status), large=True),
                       own_picture=own_face(status.player_id) is not None, small_face=small_face),
        "status": render_status(session, status),
        "schau": render_look(session, with_master),
        "karte": render_map(session, with_master, url),
        "personen": render_people(session, status),
        "notizen": render_notes(session),
        "hilfe": render_more(session, with_master, newer),
    }
    body = "".join(
        f'<section class="tafel" data-tafel="{key}"{"" if key == show else " hidden"}>{panel}</section>'
        for key, panel in panels.items()
    )
    return body


def render_more(session: cli.Session, with_master: bool, newer: int = 0) -> str:
    """Everything that is not the game itself: the reader's text size and light, the other pages, the commands. `newer`: under how many of
    the author's versions the built-in one has changed (decision 410)."""
    waiting = f' <span class="werk-zahl">{u("{n} newer versions" if newer != 1 else "{n} newer version", n=newer)}</span>' if newer else ""
    return (
        f'<h2>{u("More")}</h2><p class="mehr-wege"><a href="/">{u("Characters")}</a><a href="/werkstatt/welt?figur={e(session.player_id)}">{u("The web of the world")}</a>'
        f'<a href="/werkstatt{"#newer" if newer else ""}">{u("Engine room")}{waiting}</a>'
        f'<a href="/einstellungen">{u("Settings")}</a></p>'
        f'<div class="lesen nur-js"><h3>{u("How it looks here")}</h3><div class="stellen"><span>{u("Text size")}</span>'
        f'<span class="grad"><button type="button" class="leise" data-schriftgrad="-1" aria-label="{u("Smaller text")}">A−</button>'
        f'<button type="button" class="leise" data-schriftgrad="1" aria-label="{u("Larger text")}">A+</button></span></div>'
        + "".join(f'<button type="button" class="schalter" role="switch" aria-checked="false" data-{key}><span>{u(name)}</span><i aria-hidden="true"></i></button>'
                  for key, name in (("licht", "Dark"), ("kulisse", "Picture behind the story"), ("bewegung", "Movement and weather")))
        + "</div>"
        f"{render_help(with_master)}"
    )


# --- Hilfen ---


def speech(text: str) -> str:
    """Speech instead of action: so the input stands clearly as direct speech for the model."""
    return f"I say: “{text}”"


def author_note(text: str) -> str:
    """A note from the player as author (decision 275): the prompt says the model follows it out of character."""
    return f"{AUTHOR_NOTE}{text}"


def go_prompt(place: str, with_master: bool, location_id: str | None = None) -> str:
    """What a way button puts in the input field: a sentence for the game master, else the command."""
    if not with_master:
        return f"go {place}"
    town = (location_id or "").startswith(continent.PREFIX) and not place.startswith("The ")  # decision 382: "to Velm"
    if (bare := said_bare()) and location_id not in bare and not town:  # decision 359: "to the Library", but "to Kesselhaven"
        place = "the " + re.sub(r"^the\s+", "", place, flags=re.IGNORECASE)
    return u("I go to {place}.", place=place)


def key_attr(key: str | None) -> str:
    """A key by which the script sees after a turn what has changed."""
    return f' data-k="{e(key)}"' if key else ""


def signed(number: int) -> str:
    """Sign with a real minus, as the script shows it."""
    return f"+{number}" if number >= 0 else f"−{-number}"


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
