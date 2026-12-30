"""The engine room's pages (decision 301): built from the room, every text escaped. The routes are in valar.web."""

from __future__ import annotations

import html
from urllib.parse import quote

from valar import engine, pictures, setting, webview
from valar.ui import u

e = html.escape

NOTICES = {
    "gespeichert": "Saved. It applies from the next turn.",
    "gespeichert-neustart": "Saved. It applies after a restart.",
    "zurueck": "Back to the built-in version.",
    "notiz": "Note kept for Claude.",
    "notiz-erledigt": "Note marked done.",
    "notiz-offen": "Note open again.",
    "notiz-geloescht": "Note deleted.",
    "bild-nochmal": "Asked ComfyUI to paint it again; reload in half a minute.",
    "bild-nicht": "Not asked: no address set, it is already waiting, or the prompt it came from is unknown.",
    "bild-weg": "Picture deleted. It is painted anew the next time the character meets them or is there.",
}
DATA_STATES = {
    "builtin": "Built-in.",
    "own": "Your version, in use since the start.",
    "saved": "Your version is saved; it applies after a restart.",
    "reset": "Back to built-in after a restart; your earlier version is still in use until then.",
    "problem": "Your version could not be used at this start, so the built-in one runs. Why:",
}
# the longer paragraphs
INTRO = ("Everything the code tells the model, everything it says in its own words, and the numbers and switches it decides"
         " by.\nChange any of it here: your version is kept in the data folder, stays through updates, and <i>Back to"
         " built-in</i> undoes\nit. Or leave a note for Claude on any of it: open notes are what Claude reads and works on"
         " next time.")
INTRO_SMALL = ("Prompts, messages and rules apply from the next turn. The data files apply after a restart. Ask Claude\nto"
               " run the bench after a prompt change: it plays fixed scenes against the model and checks what the world did.")
PICTURES_ABOUT = ('Portraits, places and scenes painted by your ComfyUI while you\nplay (<a href="/werkstatt/regeln#rule.comfy_url">its'
                  ' address</a>: {address}).\n<a href="/werkstatt/bilder">The pictures painted so far</a>.')
RULES_COUNT = ('<a href="/werkstatt/regeln">Numbers, switches and word lists</a>\n({count}, {own} yours{notes}): what counts'
               ' as an assault,\nhow many points, fines, what the night passes on, what the storyteller sees.')
NOTES_ABOUT = ('Claude reads them from <a href="/werkstatt/notizen.md">notizen.md</a> (also in the data folder,'
               ' werkstatt/notes.json).\nMark a note done once it is dealt with.')
NO_DATA_DIR = ("This server was started without VALAR_DATEN, so it reads no data files of its own; the server in Docker"
               " does.")
RULES_ABOUT = ("The numbers, switches and word lists the code decides by. A change applies from the next turn. Logic itself"
               " (when a\nrule fires, what it does) is code: leave a note for Claude at the end.")
PICTURES_PAGE_ABOUT = ("After every turn the game asks your ComfyUI for whoever is there and the place, if they have no"
                       " picture yet. It never\nwaits for it: a picture shows from the turn after it is done. The"
                       " prompt under each is what Paint again would send now, and yours to change. The"
                       " written people and places\ncome with fixed pictures; <a href=\"/werkstatt/regeln#rule.own_pictures_first\">a"
                       " switch</a> lets your ComfyUI paint them too.")


def _banner(notice: str | None, error: str | None) -> str:
    return (f'<p class="hinweis" role="status">{e(u(notice))}</p>' if notice else "") + (
        f'<p class="fehler" role="alert">{e(u(error))}</p>' if error else "")


def _mine(yes: bool) -> str:
    return f' <span class="werk-eigen">{u("yours")}</span>' if yes else ""


def _shown(key: str, value: str) -> str:
    """A rule's value as shown: only a switch (on, off) goes through `u`, never a word list or a number."""
    knob = engine.KNOBS.get(key)
    return u(value) if knob is not None and knob.kind == "bool" else value


def _count(notes: list[dict], key: str) -> str:
    n = sum(1 for note in notes if note["key"] == key and not note.get("done"))
    words = u("{n} notes" if n != 1 else "{n} note", n=n)
    return f' <span class="werk-zahl" title="{u("open notes for Claude")}">{words}</span>' if n else ""


def _note_list(notes: list[dict], back: str, with_aspect: bool = False) -> str:
    rows = []
    for note in notes:
        aspect = f'<b>{e(u(engine.label(note["key"])))}</b> ' if with_aspect else ""
        state = "done" if note.get("done") else "open"
        toggle = "offen" if note.get("done") else "erledigt"
        rows.append(
            f'<li class="werk-notiz {state}">{aspect}<span class="klein">#{note["id"]}, {e(str(note.get("at", ""))[:10])}</span>'
            f'<p>{e(note["text"])}</p>'
            f'<form method="post" action="/werkstatt/notiz/{note["id"]}" class="zeile">'
            f'<input type="hidden" name="zurueck" value="{e(back)}">'
            f'<button class="leise klein" name="aktion" value="{toggle}">{u("Open again") if note.get("done") else u("Done")}</button>'
            f'<button class="leise klein" name="aktion" value="loeschen">{u("Delete")}</button></form></li>')
    return f'<ul class="werk-notizen">{"".join(rows)}</ul>' if rows else ""


def _note_form(key: str | None, back: str, choices: list[tuple[str, str]] = ()) -> str:
    pick = ""
    if key is None:
        options = "".join(f'<option value="{e(k)}">{e(title)}</option>' for k, title in choices)
        pick = (f'<label>{u("About")} <select name="key"><option value="{engine.GENERAL}">{u("General")}</option>{options}'
                '</select></label>')
    else:
        pick = f'<input type="hidden" name="key" value="{e(key)}">'
    return (f'<form method="post" action="/werkstatt/notiz" class="werk-notiz-neu">'
            f'<input type="hidden" name="zurueck" value="{e(back)}">{pick}'
            f'<label>{u("Note for Claude")}<textarea name="text" rows="3" maxlength="4000" placeholder="'
            f'{u("What should change, and why: what happened in play, what you want instead.")}"></textarea></label>'
            f'<p class="zeile"><button>{u("Keep the note")}</button></p></form>')


def overview(room: engine.Room, *, notice: str | None = None, error: str | None = None, problems: list[str] = (),
             can_restart: bool = False) -> str:
    notes = room.notes()
    own_texts = {key for key in engine.TEXTS if room.own_text(key) is not None}
    own_values = room.own_values()

    def items(group: str) -> str:
        rows = []
        for key, item in engine.TEXTS.items():
            if item.group != group:
                continue
            state = ""
            if item.restart:
                state = f'<span class="klein"> · {e(u(DATA_STATES[room.data_state(key)]).split(";")[0].rstrip(":."))}</span>'
            rows.append(f'<li><a href="/werkstatt/text/{quote(key)}">{e(u(item.title))}</a>{_mine(key in own_texts)}'
                        f'{_count(notes, key)}{state}<p class="klein">{e(u(item.about))}</p></li>')
        return f'<ul class="werk-liste">{"".join(rows)}</ul>'

    messages_changed = sum(1 for k in own_texts if engine.TEXTS[k].group == "Messages")
    rule_notes = sum(1 for n in notes if n["key"] in engine.KNOBS and not n.get("done"))
    restart = (
        f'<form method="post" action="/werkstatt/neustart" class="zeile"><button class="leise">{u("Restart the game server")}'
        f'</button></form><p class="klein">{u("Takes a few seconds; the page answers again after it.")}</p>'
        if can_restart else f'<p class="klein">{u("Restart the game server to apply a saved data file.")}</p>')
    if setting.own_data_dir() is None:
        restart += f'<p class="klein">{u(NO_DATA_DIR)}</p>'
    open_notes = [n for n in notes if not n.get("done")]
    done = [n for n in notes if n.get("done")]
    choices = [(k, f"{u(i.group)}: {u(i.title)}") for k, i in engine.TEXTS.items()] + \
              [(k, f"{u('Rules')}: {u(i.title)}") for k, i in engine.KNOBS.items()]
    trouble = "".join(f"<li>{e(p)}</li>" for p in problems)
    address = e(pictures.COMFY_URL or u("not set, so no pictures"))
    rules_count = u(RULES_COUNT, count=len(engine.KNOBS), own=len(own_values),
                    notes=(u(", 1 notes") if rule_notes == 1 else u(", {n} notes", n=rule_notes)) if rule_notes else "")
    message_count = u("All {count}\nsentences the code writes itself ({own} yours)",
                      count=sum(1 for i in engine.TEXTS.values() if i.group == "Messages"), own=messages_changed)
    return f"""<div class="blatt werkstatt">
<h1>{u("Engine room")}</h1>
{_banner(notice, error)}
<p>{u(INTRO)}</p>
<p class="klein">{u(INTRO_SMALL)}</p>
{f'<div class="fehler" role="alert"><p>{u("Not used at this start:")}</p><ul>{trouble}</ul></div>' if trouble else ""}
<p class="werk-zuege"><a href="/werkstatt/zuege">{u("How the turns went")}</a><br><span class="klein">{u("What the storyteller proposed in each turn, and what the engine made of it.")}</span></p>
<p class="werk-zuege"><a href="/werkstatt/welt">{u("The web of the world")}</a><br><span class="klein">{u("Every entry of Valar and everything the story added, with their ties.")}</span></p>
<p class="werk-zuege"><a href="/werkstatt/reiche">{u("How the realms stand")}</a><br><span class="klein">{u("Harvests, roads, treasuries, rulers and wars, each with a slider.")}</span></p>
<p class="werk-sprung"><a href="#prompts">{u("Prompts")}</a><a href="#pictures">{u("Pictures")}</a><a href="/werkstatt/regeln">{u("Rules")}</a><a href="#messages">{u("Messages")}</a><a
href="#data">{u("Data")}</a><a href="#notes">{u("Notes for Claude ({n})", n=len(open_notes))}</a></p>
<section id="prompts"><h2>{u("Prompts")}</h2><p class="klein">{u("What the model is told.")}</p>{items("Prompts")}</section>
<section id="pictures"><h2>{u("Pictures")}</h2><p class="klein">{u(PICTURES_ABOUT, address=address)}</p>{items("Pictures")}</section>
<section id="rules"><h2>{u("Rules")}</h2><p>{rules_count}</p></section>
<section id="messages"><h2>{u("Messages")}</h2><details><summary>{message_count}</summary>{items("Messages")}</details></section>
<section id="data"><h2>{u("Data (after a restart)")}</h2>{items("Data (after a restart)")}{restart}</section>
<section id="notes"><h2>{u("Notes for Claude")}</h2>
<p class="klein">{u(NOTES_ABOUT)}</p>
{_note_form(None, "/werkstatt#notes", choices)}
{_note_list(open_notes, "/werkstatt#notes", with_aspect=True)}
{f'<details><summary>{u("Done ({n})", n=len(done))}</summary>{_note_list(done, "/werkstatt#notes", with_aspect=True)}</details>' if done else ""}
</section></div>"""


def text_page(room: engine.Room, key: str, *, notice: str | None = None, error: str | None = None,
              draft: str | None = None, version: str | None = None) -> str:
    item = engine.TEXTS[key]
    own = room.own_text(key)
    back = f"/werkstatt/text/{quote(key)}"
    loaded = room.version(key, version) if version else None
    if loaded is not None and draft is None:
        draft = loaded
        notice = notice or u("The version of {when} is in the editor. Save to use it again.", when=engine.when(version))
    current = draft if draft is not None else room.text(key)
    if item.restart:
        state = room.data_state(key)
        status = u(DATA_STATES[state])
        if state == "problem":
            status += " " + setting.OWN_PROBLEMS.get(item.file, "")
    else:
        status = u("Your version, since {since}.", since=room.since(key)) if own is not None else u("Built-in.")
    rows = min(40, max(4, current.count("\n") + 3)) if len(current) < 4000 else 30
    versions = room.versions(key)
    history = "".join(f'<li>{e(engine.when(s))} <a href="{back}?version={s}">{u("Load into the editor")}</a></li>'
                      for s in versions)
    notes = [n for n in room.notes() if n["key"] == key]
    reset = (f'<form method="post" action="{back}" class="zeile"><input type="hidden" name="aktion" value="zuruecksetzen">'
             f'<button class="leise">{u("Back to built-in")}</button></form>' if own is not None else "")
    group = "messages" if item.group == "Messages" else ("data" if item.restart else "prompts")
    facts = u("Decisions: {decisions}. Key: {key}.", decisions=e(u(item.decisions or "-")), key=f"<code>{e(key)}</code>")
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a> › <a href="/werkstatt#{group}">{e(u(item.group))}</a></p>
<h1>{e(u(item.title))}{_mine(own is not None)}</h1>
{_banner(notice, error)}
<p>{e(u(item.about))}</p>
<p class="klein">{e(status)} {facts}</p>
<form method="post" action="{back}"><input type="hidden" name="aktion" value="speichern">
<textarea name="text" class="werk-text" rows="{rows}" spellcheck="false" autocapitalize="off" autocomplete="off"
aria-label="{e(u(item.title))}">{e(current)}</textarea>
<p class="zeile"><button>{u("Save")}</button></p></form>
{reset}
<details><summary>{u("The built-in version")}</summary><pre class="werk-pre">{e(item.builtin())}</pre></details>
{f'<details><summary>{u("Earlier versions ({n})", n=len(versions))}</summary><ul class="werk-liste">{history}</ul></details>' if versions else ""}
<section><h2>{u("Notes for Claude")}</h2>
<p class="klein">{u("For what you cannot or do not want to change yourself: Claude reads it next time and works on it.")}</p>
{_note_form(key, back)}{_note_list(notes, back)}</section></div>"""


def rules_page(room: engine.Room, *, notice: str | None = None, error: str | None = None,
               failed: tuple[str, str] | None = None) -> str:
    own = room.own_values()
    notes = room.notes()
    groups: dict[str, list[str]] = {}
    for key, knob in engine.KNOBS.items():
        value = room.value(key)
        raw = failed[1] if failed and failed[0] == key else engine.shown(knob, value)
        field_id = "w-" + key.replace(".", "-")
        if knob.kind == "bool":
            field = (f'<select name="wert" id="{field_id}"><option value="an"{" selected" if value else ""}>{u("on")}</option>'
                     f'<option value="aus"{"" if value else " selected"}>{u("off")}</option></select>')
        elif knob.kind in ("words", "lines"):
            field = f'<textarea name="wert" id="{field_id}" rows="3" spellcheck="false">{e(raw)}</textarea>'
        else:
            mode = ' inputmode="numeric"' if knob.kind == "int" else ""
            field = f'<input name="wert" id="{field_id}" value="{e(raw)}"{mode} autocomplete="off">'
        builtin = _shown(key, engine.shown(knob, knob.default))
        if len(builtin) > 120:
            builtin = builtin[:117] + "…"
        reset = (f'<button class="leise" name="aktion" value="zuruecksetzen">{u("Back to built-in")}</button>'
                 if key in own else "")
        wrong = f'<p class="fehler" role="alert">{e(u(error))}</p>' if failed and failed[0] == key and error else ""
        decision = u(" Decision {decisions}.", decisions=e(knob.decisions)) if knob.decisions else ""
        groups.setdefault(knob.group, []).append(
            f'<form method="post" action="/werkstatt/regel/{quote(key)}" class="werk-regel" id="{e(key)}">'
            f'<label for="{field_id}"><b>{e(u(knob.title))}</b>{_mine(key in own)}{_count(notes, key)}</label>'
            f'<p class="klein">{e(u(knob.about))} {u("Built-in: {value}.", value=e(builtin))}{decision}</p>{wrong}'
            f'<div class="zeile">{field}<button name="aktion" value="speichern">{u("Save")}</button>{reset}</div></form>')
    sections = "".join(f"<section><h2>{e(u(name))}</h2>{''.join(rows)}</section>" for name, rows in groups.items())
    changes = "".join(f'<li>{e(engine.when(c.get("at", "")))}: {e(u(engine.label(c.get("key", ""))))}: '
                      f'{e(_shown(c.get("key", ""), str(c.get("before", ""))))[:80]} → '
                      f'{e(_shown(c.get("key", ""), str(c.get("after", ""))))[:80]}</li>'
                      for c in room.rule_history())
    open_notes = [n for n in notes if n["key"] in engine.KNOBS and not n.get("done")]
    choices = [(k, u(i.title)) for k, i in engine.KNOBS.items()]
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a></p>
<h1>{u("Rules")}</h1>
{_banner(notice, None if failed else error)}
<p>{u(RULES_ABOUT)}</p>
{sections}
{f'<section><h2>{u("Recent changes")}</h2><ul class="werk-liste">{changes}</ul></section>' if changes else ""}
<section id="notes"><h2>{u("Notes for Claude")}</h2>{_note_form(None, "/werkstatt/regeln#notes", choices)}
{_note_list(open_notes, "/werkstatt/regeln#notes", with_aspect=True)}</section></div>"""


def pictures_page(painter: pictures.Painter, *, notice: str | None = None, reach: str | None = None) -> str:
    """What ComfyUI painted (decision 302), each with its prompt, to paint again or delete."""
    state = u("ComfyUI answers.") if reach is None else u(reach)
    waiting = painter.busy()
    cards = []
    for kind, key, about in painter.all():
        path = painter.path(kind, key)
        src = f"/werkstatt/bild/{kind}/{key}"
        shown = {"orte": webview.place_picture, "leute": webview.portrait, "welt": webview.world_file}.get(kind, lambda _: path)(key)
        hidden = "" if shown == path else f'<span class="klein">{u("In play the fixed picture is shown.")}</span>'
        names = ", ".join(str(one[2]) for one in about.get("follows") or ())
        follows = (f'<p class="klein">{e(u("The workflow for scenes did not run, so the other one painted this. {reason}", reason=about["plain_because"]))}</p>' if about.get("plain_because")
                   else f'<p class="klein">{e(u("Follows the pictures of: {names}", names=names))}</p>' if names else "")
        cards.append(
            f'<li class="werk-bild {kind}"><img src="{e(src)}?v={int(path.stat().st_mtime)}" alt="" loading="lazy">'
            f'<div><b>{e(key)}</b> <span class="klein">{e(about.get("at", ""))}</span>{webview.painter(pictures.painted_by(about))}{hidden}'
            f'{follows}<form method="post" action="/werkstatt/bild/{kind}/{e(key)}">'
            f'<details><summary class="klein">{u("Prompt")}</summary><textarea name="text" rows="8" maxlength="{pictures.MAX_PROMPT}"'
            f' aria-label="{u("Prompt")}">{e(painter.next_prompt(kind, key))}</textarea></details>'
            f'<div class="zeile"><button class="leise klein" name="aktion" value="nochmal">{u("Paint again")}</button>'
            f'<button class="leise klein" name="aktion" value="loeschen">{u("Delete")}</button></div></form></div></li>')
    people = [c for c in cards if ' leute"' in c]
    places = [c for c in cards if ' orte"' in c]
    scenes = [c for c in cards if ' szenen"' in c]
    world = [c for c in cards if ' welt"' in c]
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a> › <a href="/werkstatt#pictures">{u("Pictures")}</a></p>
<h1>{u("Pictures")}</h1>
{_banner(notice, None)}
<p>{u(PICTURES_PAGE_ABOUT)}</p>
<p class="klein">{e(state)} {u("Waiting: {waiting}. Painted since the start: {painted}.", waiting=len(waiting), painted=painter.painted)}
{e(u("Last problem: {problem}", problem=painter.last_problem)) if painter.last_problem else ""}</p>
<section><h2>{u("People ({n})", n=len(people))}</h2><ul class="werk-bilder">{"".join(people)}</ul></section>
<section><h2>{u("Places ({n})", n=len(places))}</h2><ul class="werk-bilder">{"".join(places)}</ul></section>
<section><h2>{u("Creatures, plants, things and landscapes ({n})", n=len(world))}</h2><ul class="werk-bilder">{"".join(world)}</ul></section>
<section><h2>{u("Scenes ({n})", n=len(scenes))}</h2><ul class="werk-bilder">{"".join(scenes)}</ul></section></div>"""
