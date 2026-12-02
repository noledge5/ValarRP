"""The engine room's pages (decision 301): built from the room, every text escaped. The routes are in valar.web."""

from __future__ import annotations

import html
from urllib.parse import quote

from valar import engine, pictures, setting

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


def _banner(notice: str | None, error: str | None) -> str:
    return (f'<p class="hinweis" role="status">{e(notice)}</p>' if notice else "") + (
        f'<p class="fehler" role="alert">{e(error)}</p>' if error else "")


def _mine(yes: bool) -> str:
    return ' <span class="werk-eigen">yours</span>' if yes else ""


def _count(notes: list[dict], key: str) -> str:
    n = sum(1 for note in notes if note["key"] == key and not note.get("done"))
    return f' <span class="werk-zahl" title="open notes for Claude">{n} note{"s" if n != 1 else ""}</span>' if n else ""


def _note_list(notes: list[dict], back: str, with_aspect: bool = False) -> str:
    rows = []
    for note in notes:
        aspect = f'<b>{e(engine.label(note["key"]))}</b> ' if with_aspect else ""
        state = "done" if note.get("done") else "open"
        toggle = "offen" if note.get("done") else "erledigt"
        rows.append(
            f'<li class="werk-notiz {state}">{aspect}<span class="klein">#{note["id"]}, {e(str(note.get("at", ""))[:10])}</span>'
            f'<p>{e(note["text"])}</p>'
            f'<form method="post" action="/werkstatt/notiz/{note["id"]}" class="zeile">'
            f'<input type="hidden" name="zurueck" value="{e(back)}">'
            f'<button class="leise klein" name="aktion" value="{toggle}">{"Open again" if note.get("done") else "Done"}</button>'
            f'<button class="leise klein" name="aktion" value="loeschen">Delete</button></form></li>')
    return f'<ul class="werk-notizen">{"".join(rows)}</ul>' if rows else ""


def _note_form(key: str | None, back: str, choices: list[tuple[str, str]] = ()) -> str:
    pick = ""
    if key is None:
        options = "".join(f'<option value="{e(k)}">{e(title)}</option>' for k, title in choices)
        pick = f'<label>About <select name="key"><option value="{engine.GENERAL}">General</option>{options}</select></label>'
    else:
        pick = f'<input type="hidden" name="key" value="{e(key)}">'
    return (f'<form method="post" action="/werkstatt/notiz" class="werk-notiz-neu">'
            f'<input type="hidden" name="zurueck" value="{e(back)}">{pick}'
            '<label>Note for Claude<textarea name="text" rows="3" maxlength="4000" placeholder="What should change, and'
            ' why: what happened in play, what you want instead."></textarea></label>'
            '<p class="zeile"><button>Keep the note</button></p></form>')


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
                state = f'<span class="klein"> · {e(DATA_STATES[room.data_state(key)].split(";")[0].rstrip(":."))}</span>'
            rows.append(f'<li><a href="/werkstatt/text/{quote(key)}">{e(item.title)}</a>{_mine(key in own_texts)}'
                        f'{_count(notes, key)}{state}<p class="klein">{e(item.about)}</p></li>')
        return f'<ul class="werk-liste">{"".join(rows)}</ul>'

    messages_changed = sum(1 for k in own_texts if engine.TEXTS[k].group == "Messages")
    rule_notes = sum(1 for n in notes if n["key"] in engine.KNOBS and not n.get("done"))
    restart = (
        '<form method="post" action="/werkstatt/neustart" class="zeile"><button class="leise">Restart the game server'
        '</button></form><p class="klein">Takes a few seconds; the page answers again after it.</p>'
        if can_restart else '<p class="klein">Restart the game server to apply a saved data file.</p>')
    if setting.own_data_dir() is None:
        restart += ('<p class="klein">This server was started without VALAR_DATEN, so it reads no data files of its'
                    ' own; the server in Docker does.</p>')
    open_notes = [n for n in notes if not n.get("done")]
    done = [n for n in notes if n.get("done")]
    choices = [(k, f"{i.group}: {i.title}") for k, i in engine.TEXTS.items()] + \
              [(k, f"Rules: {i.title}") for k, i in engine.KNOBS.items()]
    trouble = "".join(f"<li>{e(p)}</li>" for p in problems)
    return f"""<div class="blatt werkstatt">
<h1>Engine room</h1>
{_banner(notice, error)}
<p>Everything the code tells the model, everything it says in its own words, and the numbers and switches it decides by.
Change any of it here: your version is kept in the data folder, stays through updates, and <i>Back to built-in</i> undoes
it. Or leave a note for Claude on any of it: open notes are what Claude reads and works on next time.</p>
<p class="klein">Prompts, messages and rules apply from the next turn. The data files apply after a restart. Ask Claude
to run the bench after a prompt change: it plays fixed scenes against the model and checks what the world did.</p>
{f'<div class="fehler" role="alert"><p>Not used at this start:</p><ul>{trouble}</ul></div>' if trouble else ""}
<p class="werk-sprung"><a href="#prompts">Prompts</a><a href="#pictures">Pictures</a><a href="/werkstatt/regeln">Rules</a><a href="#messages">Messages</a><a
href="#data">Data</a><a href="#notes">Notes for Claude ({len(open_notes)})</a></p>
<section id="prompts"><h2>Prompts</h2><p class="klein">What the model is told.</p>{items("Prompts")}</section>
<section id="pictures"><h2>Pictures</h2><p class="klein">Portraits and places painted by your ComfyUI while you
play (<a href="/werkstatt/regeln#rule.comfy_url">its address</a>: {e(pictures.COMFY_URL or "not set, so no pictures")}).
<a href="/werkstatt/bilder">The pictures painted so far</a>.</p>{items("Pictures")}</section>
<section id="rules"><h2>Rules</h2><p><a href="/werkstatt/regeln">Numbers, switches and word lists</a>
({len(engine.KNOBS)}, {len(own_values)} yours{f", {rule_notes} notes" if rule_notes else ""}): what counts as an assault,
how many points, fines, what the night passes on, what the storyteller sees.</p></section>
<section id="messages"><h2>Messages</h2><details><summary>All {sum(1 for i in engine.TEXTS.values() if i.group == "Messages")}
sentences the code writes itself ({messages_changed} yours)</summary>{items("Messages")}</details></section>
<section id="data"><h2>Data (after a restart)</h2>{items("Data (after a restart)")}{restart}</section>
<section id="notes"><h2>Notes for Claude</h2>
<p class="klein">Claude reads them from <a href="/werkstatt/notizen.md">notizen.md</a> (also in the data folder, werkstatt/notes.json).
Mark a note done once it is dealt with.</p>
{_note_form(None, "/werkstatt#notes", choices)}
{_note_list(open_notes, "/werkstatt#notes", with_aspect=True)}
{f'<details><summary>Done ({len(done)})</summary>{_note_list(done, "/werkstatt#notes", with_aspect=True)}</details>' if done else ""}
</section></div>"""


def text_page(room: engine.Room, key: str, *, notice: str | None = None, error: str | None = None,
              draft: str | None = None, version: str | None = None) -> str:
    item = engine.TEXTS[key]
    own = room.own_text(key)
    back = f"/werkstatt/text/{quote(key)}"
    loaded = room.version(key, version) if version else None
    if loaded is not None and draft is None:
        draft = loaded
        notice = notice or f"The version of {engine.when(version)} is in the editor. Save to use it again."
    current = draft if draft is not None else room.text(key)
    if item.restart:
        state = room.data_state(key)
        status = DATA_STATES[state]
        if state == "problem":
            status += " " + setting.OWN_PROBLEMS.get(item.file, "")
    else:
        status = f"Your version, since {room.since(key)}." if own is not None else "Built-in."
    rows = min(40, max(4, current.count("\n") + 3)) if len(current) < 4000 else 30
    versions = room.versions(key)
    history = "".join(f'<li>{e(engine.when(s))} <a href="{back}?version={s}">Load into the editor</a></li>'
                      for s in versions)
    notes = [n for n in room.notes() if n["key"] == key]
    reset = (f'<form method="post" action="{back}" class="zeile"><input type="hidden" name="aktion" value="zuruecksetzen">'
             '<button class="leise">Back to built-in</button></form>' if own is not None else "")
    group = "messages" if item.group == "Messages" else ("data" if item.restart else "prompts")
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">Engine room</a> › <a href="/werkstatt#{group}">{e(item.group)}</a></p>
<h1>{e(item.title)}{_mine(own is not None)}</h1>
{_banner(notice, error)}
<p>{e(item.about)}</p>
<p class="klein">{e(status)} Decisions: {e(item.decisions or "-")}. Key: <code>{e(key)}</code>.</p>
<form method="post" action="{back}"><input type="hidden" name="aktion" value="speichern">
<textarea name="text" class="werk-text" rows="{rows}" spellcheck="false" autocapitalize="off" autocomplete="off"
aria-label="{e(item.title)}">{e(current)}</textarea>
<p class="zeile"><button>Save</button></p></form>
{reset}
<details><summary>The built-in version</summary><pre class="werk-pre">{e(item.builtin())}</pre></details>
{f'<details><summary>Earlier versions ({len(versions)})</summary><ul class="werk-liste">{history}</ul></details>' if versions else ""}
<section><h2>Notes for Claude</h2>
<p class="klein">For what you cannot or do not want to change yourself: Claude reads it next time and works on it.</p>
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
            field = (f'<select name="wert" id="{field_id}"><option value="an"{" selected" if value else ""}>on</option>'
                     f'<option value="aus"{"" if value else " selected"}>off</option></select>')
        elif knob.kind == "language":  # decision 305
            field = (f'<select name="wert" id="{field_id}">' + "".join(
                f'<option value="{name}"{" selected" if value == name else ""}>{name}</option>' for name in setting.LANGUAGES)
                + '</select>')
        elif knob.kind == "words":
            field = f'<textarea name="wert" id="{field_id}" rows="3" spellcheck="false">{e(raw)}</textarea>'
        else:
            mode = ' inputmode="numeric"' if knob.kind == "int" else ""
            field = f'<input name="wert" id="{field_id}" value="{e(raw)}"{mode} autocomplete="off">'
        builtin = engine.shown(knob, knob.default)
        if len(builtin) > 120:
            builtin = builtin[:117] + "…"
        reset = ('<button class="leise" name="aktion" value="zuruecksetzen">Back to built-in</button>' if key in own else "")
        wrong = f'<p class="fehler" role="alert">{e(error)}</p>' if failed and failed[0] == key and error else ""
        groups.setdefault(knob.group, []).append(
            f'<form method="post" action="/werkstatt/regel/{quote(key)}" class="werk-regel" id="{e(key)}">'
            f'<label for="{field_id}"><b>{e(knob.title)}</b>{_mine(key in own)}{_count(notes, key)}</label>'
            f'<p class="klein">{e(knob.about)} Built-in: {e(builtin)}.'
            f'{f" Decision {e(knob.decisions)}." if knob.decisions else ""}</p>{wrong}'
            f'<div class="zeile">{field}<button name="aktion" value="speichern">Save</button>{reset}</div></form>')
    sections = "".join(f"<section><h2>{e(name)}</h2>{''.join(rows)}</section>" for name, rows in groups.items())
    changes = "".join(f'<li>{e(engine.when(c.get("at", "")))}: {e(engine.label(c.get("key", "")))}: '
                      f'{e(str(c.get("before", "")))[:80]} → {e(str(c.get("after", "")))[:80]}</li>'
                      for c in room.rule_history())
    open_notes = [n for n in notes if n["key"] in engine.KNOBS and not n.get("done")]
    choices = [(k, i.title) for k, i in engine.KNOBS.items()]
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">Engine room</a></p>
<h1>Rules</h1>
{_banner(notice, None if failed else error)}
<p>The numbers, switches and word lists the code decides by. A change applies from the next turn. Logic itself (when a
rule fires, what it does) is code: leave a note for Claude at the end.</p>
{sections}
{f'<section><h2>Recent changes</h2><ul class="werk-liste">{changes}</ul></section>' if changes else ""}
<section id="notes"><h2>Notes for Claude</h2>{_note_form(None, "/werkstatt/regeln#notes", choices)}
{_note_list(open_notes, "/werkstatt/regeln#notes", with_aspect=True)}</section></div>"""


def pictures_page(painter: pictures.Painter, *, notice: str | None = None, reach: str | None = None) -> str:
    """What ComfyUI painted (decision 302), each with its prompt, to paint again or delete."""
    state = ("ComfyUI answers." if reach is None else reach)
    waiting = painter.busy()
    cards = []
    for kind, key, about in painter.all():
        path = painter.path(kind, key)
        src = f"/bild/ort/{key}" if kind == "orte" else f"/bild/{key}"
        cards.append(
            f'<li class="werk-bild {kind}"><img src="{e(src)}?v={int(path.stat().st_mtime)}" alt="" loading="lazy">'
            f'<div><b>{e(key)}</b> <span class="klein">{e(about.get("at", ""))}</span>'
            f'<details><summary class="klein">Prompt</summary><p class="klein">{e(about.get("prompt", ""))}</p></details>'
            f'<form method="post" action="/werkstatt/bild/{kind}/{e(key)}" class="zeile">'
            f'<button class="leise klein" name="aktion" value="nochmal">Paint again</button>'
            f'<button class="leise klein" name="aktion" value="loeschen">Delete</button></form></div></li>')
    people = [c for c in cards if ' leute"' in c]
    places = [c for c in cards if ' orte"' in c]
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">Engine room</a> › <a href="/werkstatt#pictures">Pictures</a></p>
<h1>Pictures</h1>
{_banner(notice, None)}
<p>After every turn the game asks your ComfyUI for whoever is there and the place, if they have no picture yet. It never
waits for it: a picture shows from the turn after it is done. Portraits made by hand in the code's folder win over
painted ones.</p>
<p class="klein">{e(state)} Waiting: {len(waiting)}. Painted since the start: {painter.painted}.
{e("Last problem: " + painter.last_problem) if painter.last_problem else ""}</p>
<section><h2>People ({len(people)})</h2><ul class="werk-bilder">{"".join(people)}</ul></section>
<section><h2>Places ({len(places)})</h2><ul class="werk-bilder">{"".join(places)}</ul></section></div>"""
