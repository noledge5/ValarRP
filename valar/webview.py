"""Teile der Spielseite für die Weboberfläche (Entscheidungen 186, 190, 191 und 206).

Jede Funktion baut fertiges HTML aus dem Spielstand und maskiert jeden Text. Die Seite und der JSON-Weg für das Skript
nutzen dieselben Funktionen, so gibt es die Anzeige nur einmal. Hier wird nur gelesen: Die Funktionen laufen auf einer
Verbindung im Lesemodus.
"""

import html
import io
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from valar import cli, days, gm, journal, queries, rules, schedule
from valar.models import TurnResult
from valar.turns import stored_result

STORY_EXCHANGES = 20  # so viele Wechsel zeigt die Spielseite auf einmal
MAX_STORY_EXCHANGES = 200  # ohne Skript: so weit reicht „Ältere Züge“
# Reiter der Seitenleiste
TABS = {"status": "Status", "schau": "Look", "karte": "Map", "personen": "People", "notizen": "Notes", "hilfe": "Help"}
# Harte Folgen: Zeilen der Sitzung, die so beginnen, bekommen ein Etikett; die Zeile selbst bleibt ganz stehen.
CONSEQUENCE_LABELS = (
    ("Arrived:", "Place"),
    ("Now:", "Time"),
    ("d20 ", "Check"),
    ("Routine ", "Check"),
    ("Comes with you:", "Person"),
    ("Stays behind:", "Person"),
    ("Correction:", "Correction"),
    ("Open check:", "Check"),
    ("Check called:", "Check"),
    ("Opposed roll:", "Check"),
    ("No ticks:", "Check"),
    ("Reason:", "Reason"),
    ("Stake:", "Stake"),
    ("Received:", "Money"),
    ("Paid:", "Money"),
    ("Gathered:", "Pack"),
    ("Learned:", "Knowledge"),
    ("New:", "New"),
    ("Remembered by", "Person"),
    ("Place changed:", "Place"),
    ("New campaign page:", "New"),
    ("Noted", "Note"),
    ("Marked:", "Note"),
    ("Midnight:", "Day"),
    ("Slept.", "Sleep"),
    ("Quest done:", "Quest"),
    ("Level up:", "Level"),
    ("Warning:", "Budget"),
    ("Rejected:", "Rejected"),
    ("(Narration missing", "Error"),
    ("Game master unreachable", "Error"),
)
BAD_LABELS = {"Rejected", "Error", "Budget", "Correction"}
ROLL_CARD_LINES = ("Open check:", "Opposed roll:", "Reason:", "Stake:", "Roll now:")  # stehen schon im Würfelfeld
MAX_SUGGESTED_EXITS = 4
MAX_SUGGESTED_THINGS = 2
SLEEP_FROM_HOUR, SLEEP_UNTIL_HOUR = 20, 6  # ab dann schlägt die Seite Schlafen vor
# Eingabe im Modus Rede (Entscheidung 192); older saves hold the German form
SPEECH = re.compile(r"I say: “(.*)”|Ich sage: „(.*)“", re.S)
ROLL_INPUT = re.compile(r"(?:wurf|roll) (\d+)")  # a roll as the session stores it

e = html.escape


@dataclass(frozen=True)
class Reports:
    """Für den Melde-Knopf an jedem Zug: neue request_ids und je Zug die Art der letzten Meldung."""

    new_request_id: Callable[[], str]
    reported: Callable[[Iterable[str]], dict[str, str]]


# --- Kopf ---


def render_situation(status: queries.StatusResult, url: str) -> str:
    """Kopf des Chats: Name und die harten Werte, die sich mit jedem Zug ändern können."""
    c = status.condition
    chips = [
        (None, f"Day {status.clock.day}, {e(status.clock.time)}"),
        ("ort", e(status.location_name)),
        ("geld", e(rules.format_money(status.money_pennies))),
        ("wetter", e(c.weather)),
    ]
    if status.circle:  # the academy (decision 254)
        chips.append(("circle", f"Circle: {e(status.circle)}"))
    if status.magic is not None:  # decision 255
        chips.append(("charge", f"Charge {status.magic.charge}/{status.magic.cap}"))
    own = next((p for name, p in status.cup if name == status.circle), None)
    if own is not None:  # decision 256
        chips.append(("cup", f"{e(status.circle)} {own} pts"))
    warn = []
    if status.magic is not None and status.magic.burn:
        warn.append(("burn", f"Storm-burn −{status.magic.burn}"))
    if c.hunger and not rules.MEALS_PROVIDED:  # the academy feeds everyone
        warn.append(("hunger", e(c.hunger_name)))
    if c.exhaustion:
        warn.append(("erschoepfung", e(c.exhaustion_name)))
    if c.malus:
        warn.append(("malus", f"Malus {signed(c.malus)}"))
    if status.open_roll:
        warn.append(("probe", "Roll pending"))
    spans = "".join(f"<span{key_attr(k)}>{text}</span>" for k, text in chips)
    spans += "".join(f'<span class="warn"{key_attr(k)}>{text}</span>' for k, text in warn)
    return (
        f'<h1>{e(status.name)}</h1><p class="chips">{spans}</p>'
        f'<a class="seite-auf" href="{e(url)}?zeige=status#seite" data-seite-auf>Status</a>'
    )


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
) -> str:
    """Die Wechsel vor `before` (sonst die neuesten), älteste zuerst, mit harten Folgen und Kapiteln.

    Der Zug `current` zeigt die Ausgabe der Sitzung, wie sie gerade kam; frühere Züge zeigen ihre gespeicherten Folgen.
    Mit `reports` bekommt jeder Zug einen Melde-Knopf (Entscheidung 206)."""
    rows = session.conn.execute(
        "SELECT exchange_id, request_id, player_input, turn_request_id, narration FROM exchange"
        " WHERE campaign_id = ? AND player_id = ? AND (? IS NULL OR exchange_id < ?) ORDER BY exchange_id DESC LIMIT ?",
        (session.campaign_id, session.player_id, before, before, limit + 1),
    ).fetchall()
    more, rows = len(rows) > limit, rows[:limit]
    reported = reports.reported([row["request_id"] for row in rows]) if reports else {}
    story, shown = [], False
    for row in reversed(rows):
        turn = stored_result(session.conn, session.campaign_id, row["turn_request_id"]) if row["turn_request_id"] else None
        if output is not None and row["request_id"] == current:
            consequences, shown = consequence_lines(output, row["narration"]), True
        else:
            consequences = history_lines(session, row["request_id"], turn)
        report = (
            render_report(url, row["request_id"], reported.get(row["request_id"]), reports.new_request_id())
            if reports else ""
        )
        story.append(
            render_exchange(row["player_input"], row["narration"], consequences, newest=row["request_id"] == current, report=report,
                            cast=session.content.cast)
        )
        last = (steps_after(session, row["request_id"]) or [turn])[-1] if turn else None  # Kapitel nach dem letzten Schritt
        story.append(render_chapter(session, last))
    if output and not shown:  # ohne Spielleiter, Befehle, Fehler: die Ausgabe der Sitzung als eigener Eintrag
        story.append(render_output(said, output))
    if more and before is None:  # decision 264: a returning player reads the last day's summary first
        diary = days.journal(session.conn, session.campaign_id, session.player_id)
        if diary:
            story.insert(0, f'<aside class="bisher"><small>Previously, day {diary[0][0]}</small>'
                            f'<p>{e(diary[0][1])}</p></aside>')
    if more:
        oldest = rows[-1]["exchange_id"]
        story.insert(
            0,
            f'<p class="aelter"><a href="{e(url)}?verlauf={min(limit + STORY_EXCHANGES, MAX_STORY_EXCHANGES)}"'
            f' data-aelter="{oldest}">Older turns</a></p>',
        )
    return "".join(story)


def render_exchange(
    player_input: str, narration: str | None, consequences: list[str] | None, *, newest: bool, report: str = "",
    cast: Iterable = (),
) -> str:
    """Ein Wechsel im Verlauf: Eingabe, Erzählung des Modells, darunter getrennt die harten Folgen und der Melde-Knopf."""
    roll = ROLL_INPUT.fullmatch(player_input)
    spoken = SPEECH.fullmatch(player_input)
    words = spoken and (spoken.group(1) if spoken.group(1) is not None else spoken.group(2))
    said = f"Rolled: {roll.group(1)}" if roll else (f"“{words}”" if spoken else player_input)
    told = (
        '<div class="erzaehlung">' + "".join(render_paragraph(p, cast) for p in paragraphs(narration)) + "</div>"
        if narration else '<p class="klein">(no narration)</p>'
    )
    you = "" if player_input == gm.OPENING_INPUT else f'<p class="du{" rede" if spoken else ""}">{e(said)}</p>'
    return f'<article class="wechsel{" neu" if newest else ""}">{you}{told}{render_consequences(consequences or [])}{report}</article>'


def render_report(url: str, turn: str, reported: str | None, request_id: str) -> str:
    """Melde-Knopf an einem Zug: Was war (Fehler, unlogisch, zu hart, zu leicht, toll), dazu ein Satz.

    Ohne Skript ein Formular in einem aufklappbaren Kasten; das Skript schickt es ohne Neuladen. Gemeldet wird ins
    Protokoll, nie in den Spielstand."""
    kinds = "".join(
        f'<label><input type="radio" name="was" value="{key}" required><span>{e(label)}</span></label>'
        for key, label in journal.REPORT_KINDS.items()
    )
    summary = f"Reported: {journal.REPORT_KINDS[reported]}" if reported in journal.REPORT_KINDS else "Report"
    return (
        f'<details class="melden"><summary{" class=\"gemeldet\"" if reported else ""}>{e(summary)}</summary>'
        f'<form method="post" action="{e(url)}/melden" data-melden>'
        f'<input type="hidden" name="request_id" value="{e(request_id)}"><input type="hidden" name="zug" value="{e(turn)}">'
        f'<fieldset class="melde-art"><legend>What was it about this turn?</legend>{kinds}</fieldset>'
        f'<div class="melde-satz"><input name="satz" maxlength="{journal.MAX_NOTE}" autocomplete="off"'
        ' placeholder="A sentence about it (optional)" aria-label="A sentence about it"><button>Report</button></div></form></details>'
    )


def render_chapter(session: cli.Session, turn: TurnResult | None) -> str:
    """Kapitel-Trenner nach einem Zug, der einen neuen Tag oder einen neuen Ort bringt."""
    if turn is None or turn.status != "accepted":
        return ""
    parts = []
    days = [effect.day for effect in turn.effects if effect.type == "day_change"]
    if days:
        parts.append(f"Day {max(days)}")
    places = [effect.location_id for effect in turn.effects if effect.type == "enter_location"]
    if places and places[-1] in session.content.locations:
        parts.append(session.content.locations[places[-1]].name)
    return f'<h2 class="kapitel"><span>{e(" · ".join(parts))}</span></h2>' if parts else ""


def render_output(said: str | None, output: str) -> str:
    """Ausgabe der Sitzung ohne Wechsel des Spielleiters: Befehle, Abfragen, Ablehnung, Fehler."""
    lines = [line for line in output.splitlines() if not line.startswith("Roll now:")]
    text = "\n".join(lines).strip("\n")
    said_html = f'<p class="du">{e(said)}</p>' if said else ""
    return f'<article class="wechsel neu system">{said_html}<div class="ausgabe">{e(text)}</div></article>'


def consequence_lines(output: str, narration: str | None) -> list[str]:
    """Die Ausgabe der Sitzung ohne die Erzählung: das, was der Code bestimmt hat."""
    if narration and narration in output:
        output = output.replace(narration, "", 1)
    return [line.strip() for line in output.splitlines() if line.strip() and not line.startswith(ROLL_CARD_LINES)]


def history_lines(session: cli.Session, request_id: str, turn: TurnResult | None) -> list[str]:
    """Die Folgen eines früheren Zugs aus dem gespeicherten Spielzug, mit denselben Zeilen wie beim Spielen.

    Die Uhrzeit danach fehlt (sie stünde nur als heutiger Stand da); die angesagte Probe steht in einer Zeile."""
    lines = []
    for step in [turn, *steps_after(session, request_id)] if turn is not None else []:  # Entscheidung 225
        if step.status == "awaiting_roll":
            roll = next((effect for effect in step.effects if effect.type == "open_roll"), None)
            if roll is not None:
                name = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
                lines.append(f"Check called: {name}, DC {roll.dc}. Reason: {roll.reason}")
            continue
        out, session.out = session.out, io.StringIO()
        try:
            session.show_result(step)
            text = session.out.getvalue()
        finally:
            session.out = out
        lines += [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("Now:")]
    for number in range(1, gm.MAX_NPCS + 1):
        npc = stored_result(session.conn, session.campaign_id, f"{request_id}/p{number}")
        for effect in npc.effects if npc and npc.status == "accepted" else ():
            if effect.type == "create_npc":
                lines.append(f"New: {effect.name} ({session.title(effect.template_id)})")
    extra = [stored_result(session.conn, session.campaign_id, f"{request_id}/{s}") for s in ("h1", "h2", "o1")]
    lines += cli.bond_and_place_lines(session, [r for r in extra if r is not None and r.status == "accepted"])
    for number in range(1, gm.MAX_NOTES + 1):
        note = stored_result(session.conn, session.campaign_id, f"{request_id}/n{number}")
        for effect in note.effects if note and note.status == "accepted" else ():
            if effect.type == "add_fact":
                lines.append(f"Noted{' (rumor)' if effect.kind == 'rumor' else ''}: {effect.text}")
    return lines


# --- Portraits beside spoken lines (decision 271) ---

PORTRAIT_DIR = Path(__file__).parent / "static" / "bilder"
PORTRAIT_TYPES = {".webp": "image/webp", ".png": "image/png", ".jpg": "image/jpeg"}
NAME_SKIP = {"Rector", "Magister", "Magistra", "Brother", "Mother", "von"}
SPEECH_OPENS = re.compile(r"(?:^|(?<=[\s(—–-]))[\"“‘'](?=\w)")


def portrait(npc_id: str) -> Path | None:
    """The picture of a person, if one lies in static/bilder as <npc_id>.webp, .png or .jpg."""
    for suffix in PORTRAIT_TYPES:
        path = PORTRAIT_DIR / f"{npc_id}{suffix}"
        if path.is_file():
            return path
    return None


def speaker(paragraph: str, cast: Iterable) -> tuple[str, str] | None:
    """Who speaks in a paragraph with a spoken line: the person named nearest to the first quote, before it if any.

    A guess from the text, only for the picture; it decides nothing."""
    quote = SPEECH_OPENS.search(paragraph)
    if quote is None:
        return None
    best, best_distance = None, None
    for npc in cast:
        names = [n for n in npc.name.split() if n not in NAME_SKIP]
        for found in re.finditer(r"\b(?:" + "|".join(map(re.escape, names)) + r")\b", paragraph):
            before = found.start() < quote.start()
            distance = quote.start() - found.end() if before else (found.start() - quote.start()) * 1.5
            if best_distance is None or distance < best_distance:
                best, best_distance = (npc.npc_id, npc.name), distance
    return best


def render_paragraph(text: str, cast: Iterable = ()) -> str:
    who = speaker(text, cast) if cast else None
    if who is None:
        return f"<p>{emphasis(e(text))}</p>"
    if portrait(who[0]) is None:  # not painted yet: an empty frame keeps the place
        picture = f'<span class="bild leer" title="{e(who[1])}" aria-hidden="true"></span>'
    else:
        picture = f'<img class="bild" src="/bild/{e(who[0])}" alt="{e(who[1])}" title="{e(who[1])}" width="56" height="56">'
    return f'<p class="spricht">{picture}{emphasis(e(text))}</p>'


def emphasis(escaped: str) -> str:
    """*kursiv* oder **fett** aus der Erzählung als Kursivschrift; der Text ist schon maskiert."""
    return re.sub(r"\*{1,2}([^*\n]+?)\*{1,2}", r"<em>\1</em>", escaped)


def steps_after(session: cli.Session, request_id: str) -> list[TurnResult]:
    """Die gespeicherten weiteren Schritte eines Zugs (Entscheidung 225), in ihrer Reihenfolge."""
    results = (stored_result(session.conn, session.campaign_id, t) for t in gm.follow_up_ids(session.conn, session.campaign_id, request_id))
    return [result for result in results if result is not None]


def render_consequences(lines: list[str]) -> str:
    if not lines:
        return ""
    items = []
    for line in lines:
        label = next((label for prefix, label in CONSEQUENCE_LABELS if line.startswith(prefix)), None)
        bad = ' class="schlecht"' if label in BAD_LABELS else ""
        items.append(f"<li{bad}>" + (f"<b>{label}</b> " if label else "") + f"{e(line)}</li>")
    return f'<ul class="folgen" aria-label="Consequences">{"".join(items)}</ul>'


# --- Eingabe ---


def render_roll(session: cli.Session, roll: queries.OpenRollView, url: str, new_id: str) -> str:
    """Würfelfeld bei offener Probe: Skill, SG und Grund stehen vor dem Wurf da (Entscheidung 10)."""
    name = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
    against = ""
    if roll.npc_roll:
        npc = roll.npc_roll
        who = {n.npc_id: n.name for n in queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki)}
        against = (
            f'<p class="klein">Opposed roll: {e(who.get(npc.npc_id, npc.npc_id))} rolls {npc.die} {npc.bonus:+d} = {npc.total};'
            " that is the DC, you win a tie.</p>"
        )
    ticks = f"{roll.ticks_on_success} ticks on success" if roll.ticks_on_success else "no ticks"
    stakes = "".join(f'<p class="einsatz">{e(line)}</p>' for line in roll.stakes)  # Entscheidung 231
    return (
        f'<form method="post" action="{e(url)}" data-zug class="wurf"><div>'
        f"<p class=\"probe-titel\">Open check: <strong>{e(name)}</strong>, DC {roll.dc}, bonus {roll.bonus:+d},"
        f" need {max(roll.dc - roll.bonus, 1)}+</p>"
        f'<p class="grund">Reason: {e(roll.reason)}</p>{stakes}{against}<p class="klein">{ticks}, takes {roll.minutes} min</p></div>'
        f'<input type="hidden" name="request_id" value="{new_id}">'
        # decision 252: one tap per number instead of typing (244: the die stays analog)
        '<fieldset class="wuerfel"><legend>Your d20</legend>'
        + "".join(f'<button type="submit" name="wurf" value="{n}">{n}</button>' for n in range(1, 21))
        + "</fieldset></form>"
    )


def render_suggestions(
    session: cli.Session, status: queries.StatusResult, with_master: bool, from_model: Iterable[gm.Idea] = ()
) -> str:
    """Knöpfe über dem Eingabefeld. Sie füllen nur das Feld; was geschieht, entscheidet der Zug. Hat der Spielleiter
    Vorschläge gemacht, stehen sie zwischen Umsehen und den Wegen statt Reden, Sammeln und Schlafen (Entscheidung 201)."""
    seen = session.look()
    ideas: list[tuple[str, str, str]] = [("Look around", "I look around." if with_master else "look", "handlung")]
    model_ideas = [(f"“{i.text}”" if i.kind == "rede" else i.text, i.text, i.kind) for i in from_model]
    ideas += model_ideas
    if not model_ideas:
        for npc in seen.npcs:
            ideas.append((f"Talk to {npc.name}", f"I talk to {npc.name}." if with_master else f"talk {npc.name}", "handlung"))
    for exit_ in sorted(seen.exits, key=lambda x: x.minutes)[:MAX_SUGGESTED_EXITS]:
        ideas.append((f"→ {exit_.name}", go_prompt(exit_.name, with_master), "handlung"))
    hour = int(status.clock.time[:2])
    if not model_ideas:
        for thing in [t for t in seen.things if t.gatherable][:MAX_SUGGESTED_THINGS]:
            ideas.append((f"Gather {thing.title}", f"I gather {thing.title}." if with_master else f"gather {thing.title}", "handlung"))
        if status.condition.exhaustion or hour >= SLEEP_FROM_HOUR or hour < SLEEP_UNTIL_HOUR:
            ideas.append(("Sleep", "I lie down to sleep." if with_master else "sleep", "handlung"))
    buttons = "".join(
        f'<button type="button" class="vorschlag" data-eingabe="{e(text)}" data-art="{kind}">{e(label)}</button>'
        for label, text, kind in ideas
    )
    return f'<div class="vorschlaege nur-js" aria-label="Suggestions">{buttons}</div>'


# --- Seitenleiste ---


def render_status(session: cli.Session, status: queries.StatusResult) -> str:
    c = status.condition
    values = "".join(
        f'<div{key_attr("attr-" + a)}><span>{a}</span><b>{v}</b><small>{signed(rules.attribute_modifier(v))}</small></div>'
        for a, v in status.attributes.items()
    )
    fields = [("geld", "Money", rules.format_money(status.money_pennies))]
    if status.circle:  # the academy (decision 254)
        fields.append(("circle", "Circle", status.circle))
    if status.magic is not None:  # decision 255
        m = status.magic
        fields.append(("charge", "Charge", f"{m.charge} of {m.cap} (one back every {m.regen_minutes} min)"))
        if m.burn:
            fields.append(("burn", "Storm-burn", f"−{m.burn} on all checks until you sleep"))
        if m.marks:
            fields.append(("marks", "Frost-marks", str(m.marks)))
    if not rules.MEALS_PROVIDED:  # the academy feeds everyone: no hunger to show
        fields.append(("hunger", "Hunger", c.hunger_name))
    fields += [
        ("erschoepfung", "Exhaustion", f"{c.exhaustion_name} ({c.awake_hours} h awake)"),
        ("wetter", "Weather", c.weather),
    ]
    if c.malus:
        fields.append(("malus", "Malus on checks", signed(c.malus)))
    if status.attribute_points:
        fields.append(("punkte", "Attribute points in the pool", str(status.attribute_points)))
    if status.duel:  # decision 268
        fields.append(("duel", "Duel", status.duel))
    if status.demerits and session.content.detention is not None:  # decision 265
        fields.append(("demerits", "Demerits", f"{status.demerits} of {session.content.detention.demerits}"
                                                " (then detention)"))
    agenda = render_day(session, status)
    skills = "".join(
        f"<li{key_attr('skill-' + s.skill_id)}><span>{e(s.name)}{' <small>· ticks this scene</small>' if s.ticked_this_scene else ''}</span>"
        f"<span>{s.value} <small>({s.ticks} ticks)</small></span></li>"
        for s in status.skills
    )
    formulas = "".join(
        f"<li{key_attr('formula-' + f.formula_id)}><span>{e(f.name)} <small>· {e(f.effect)}, {f.cost} charge</small></span>"
        f"<span>{f.mastery}</span></li>"
        for f in (status.magic.formulas if status.magic else ())
    )
    taught = ", ".join(status.magic.taught_here) if status.magic else ""
    cup = "".join(f"<li{key_attr('cup-' + str(n))}><span>{e(name)}</span><span>{points}</span></li>"
                  for n, (name, points) in enumerate(status.cup))
    grades = "".join(  # decision 266
        f"<li{key_attr('grade-' + str(n))}><span>{e(g.subject)}"
        + (f" <small>· exam {e(g.exam)}</small>" if g.exam else "")
        + (f" <small>· absent {g.absent}</small>" if g.absent else "")
        + f"</span><span>{e(g.grade)}</span></li>"
        for n, g in enumerate(status.grades))
    pack = "".join(
        f"<li{key_attr('item-' + item)}><span>{e(session.title(item))}</span><span>{q}</span></li>"
        for item, q in status.inventory.items()
    )
    quests = "".join(
        f"<li{key_attr('quest-' + quest)}><span>{e(session.title(quest))}</span><span>{'active' if state == 'active' else 'done'}</span></li>"
        for quest, state in status.quests.items()
    )
    return (
        f'<h2>{e(status.name)}</h2><p class="klein">Level {status.level}, {e(status.location_name)}</p>'
        f'<div class="werte">{values}</div>'
        f'<dl class="felder">{"".join(f"<dt>{e(label)}:</dt><dd{key_attr(k)}>{e(v)}</dd>" for k, label, v in fields)}</dl>'
        + agenda
        + (f'<h3>Grades</h3><ul class="liste">{grades}</ul>' if grades else "")
        + (f'<h3>Circle Cup</h3><ul class="liste">{cup}</ul>' if cup else "")
        + (f'<h3>Formulas</h3><ul class="liste">{formulas}</ul>' if formulas else "")
        + (f'<p class="klein">Taught here now: {e(taught)}</p>' if taught else "")
        + (f'<h3>Skills</h3><ul class="liste">{skills}</ul>' if skills else "")
        + (f'<h3>Pack</h3><ul class="liste">{pack}</ul>' if pack else "")
        + (f'<h3>Quests</h3><ul class="liste">{quests}</ul>' if quests else "")
        + (f"<h3>Keepsake</h3><p>{e(status.keepsake)}</p>" if status.keepsake else "")
        + (f"<h3>Background</h3><p>{e(status.background)}</p>" if status.background else "")
    )


def render_day(session: cli.Session, status: queries.StatusResult) -> str:
    """The whole day's timetable (decision 261): what is over is pale, what is on now is marked; after the day's last
    entry comes what is next and the curfew. Without a timetable the agenda lines as before."""
    content = session.content
    if not content.timetable:
        lines = "".join(f"<li{key_attr(f'agenda-{n}')}>{e(line)}</li>" for n, line in enumerate(status.agenda))
        return f'<h3>Timetable</h3><ul class="punkte agenda">{lines}</ul>' if lines else ""
    minute = schedule.minute_of(status.clock.time)
    names = {member.npc_id: member.name for member in content.cast}
    rows = []
    for n, entry in enumerate(schedule.on_day(content, status.clock.day)):
        start, end = schedule.minute_of(entry.start), schedule.minute_of(entry.end)
        state = ' class="vorbei"' if end <= minute else (' class="jetzt"' if start <= minute else "")
        rows.append(f"<li{key_attr(f'plan-{n}')}{state}>{e(schedule.describe(entry, content, names))}</li>")
    for n, a in enumerate(status.appointments):  # decision 265
        when = "now" if a.now else (a.time if a.day == status.clock.day else f"day {a.day}, {a.time}")
        who = f" with {a.who}" if a.who else ""
        rows.append(f"<li{key_attr(f'termin-{n}')} class=\"termin{' jetzt' if a.now else ''}\">"
                    f"{e(when)}: {e(a.what)}{e(who)} ({e(a.place)})</li>")
    later = [line for line in status.agenda if line.startswith("Curfew") or (
        line.startswith("Next:") and not any(' class="vorbei"' not in row for row in rows))]
    rows += [f"<li{key_attr(f'agenda-{n}')}>{e(line)}</li>" for n, line in enumerate(later)]
    title = f"{schedule.weekday_name(content, status.clock.day)}, day {status.clock.day}"
    term = "".join(f'<p class="klein">{e(line)}</p>' for line in status.calendar[1:])  # decision 266
    return f'<h3>Timetable</h3><p class="klein">{e(title)}</p>{term}<ul class="punkte agenda tag">{"".join(rows)}</ul>'


def render_look(session: cli.Session, with_master: bool) -> str:
    seen = session.look()
    parent = session.content.locations.get(seen.parent_id) if seen.parent_id else None
    parts = [f'<h2{key_attr("ort")}>{e(seen.name)}</h2>']
    if parent:
        parts.append(f'<p class="klein">in {e(parent.name)}</p>')
    parts.append(f"<p>{e(seen.description)}</p>")
    if seen.others_here:
        parts.append(f'<p><b class="etikett">Here:</b> {e(", ".join(seen.others_here))}</p>')
    if seen.npcs:
        people = "".join(f"<li><b>{e(n.name)}</b> ({e(n.template_title)}): {e(n.description)}</li>" for n in seen.npcs)
        parts.append(f'<p class="etikett">People:</p><ul class="punkte">{people}</ul>')
    parts.append(f'<p class="etikett">Ways:</p>{render_exits(seen, with_master)}')
    if seen.regions:
        landscapes = [f"Landscape: {', '.join(seen.landscapes)}"] if seen.landscapes else []
        parts.append(f'<p class="klein">{e(" · ".join([f"Region: {seen.regions[0]}", *landscapes, *seen.standing]))}</p>')
    for text in seen.known_here:
        parts.append(f'<p><b class="etikett">You know:</b> {e(text)}</p>')
    if seen.things:
        things = "".join(
            f"<li><span>{e(t.title)} <small>({e(t.type)}, {cli.FREQUENCY_NAMES[t.frequency]}{', gatherable' if t.gatherable else ''})</small></span></li>"
            for t in seen.things
        )
        parts.append(f'<p class="etikett">Found here:</p><ul class="liste">{things}</ul>')
    return "".join(parts)


def render_exits(seen: queries.LookResult, with_master: bool) -> str:
    exits = []
    for exit_ in seen.exits:
        direction = f"{exit_.direction}, " if exit_.direction else ""
        prompt = go_prompt(exit_.name, with_master)
        exits.append(
            f"<li><span>{e(exit_.name)} <small>({e(direction)}{e(cli.format_distance(exit_.distance_m))},"
            f" {exit_.minutes} min)</small></span>"
            f'<button type="button" class="leise klein nur-js" data-eingabe="{e(prompt)}">Go</button></li>'
        )
    return f'<ul class="liste">{"".join(exits) or "<li>none</li>"}</ul>'


def render_map(session: cli.Session, with_master: bool) -> str:
    """Karte des Gebiets aus dem Inhalt (Entscheidung 191): Orte, Wege, Standort. Unterorte stehen in der Liste darunter.

    Ein Tipp auf einen erreichbaren Ort füllt nur das Eingabefeld."""
    content = session.content
    seen = session.look()
    here = seen.location_id
    while content.locations[here].parent_id:
        here = content.locations[here].parent_id
    reachable = {}
    for exit_ in seen.exits:
        target = exit_.location_id
        if content.locations[target].parent_id is None:
            reachable[target] = go_prompt(exit_.name, with_master)
    places = [loc for loc in content.locations.values() if loc.parent_id is None]
    points = [(loc.x, loc.y) for loc in places] + [p for route in content.routes for p in content.route_points(route)]
    min_x, max_x = min(x for x, _ in points), max(x for x, _ in points)
    min_y, max_y = min(y for _, y in points), max(y for _, y in points)
    span = max(max_x - min_x, max_y - min_y, 1000)
    pad_x, pad_y = span // 5, span // 8  # Platz für Namen am Rand
    width, height = max_x - min_x + 2 * pad_x, max_y - min_y + 2 * pad_y
    unit = max(width, height) / 100  # 1 Einheit = 1 % der längeren Seite

    def at(x: int, y: int) -> str:
        return f"{x - min_x + pad_x},{max_y - y + pad_y}"  # Norden oben

    lines = []
    for route in content.routes:
        a, b = content.locations[route.a], content.locations[route.b]
        if a.parent_id or b.parent_id:
            continue
        coords = " ".join(at(x, y) for x, y in content.route_points(route))
        lines.append(f'<polyline class="weg weg-{e(route.kind)}" points="{coords}"/>')
    marks = []
    for loc in places:
        cx, cy = at(loc.x, loc.y).split(",")
        kind = "hier" if loc.location_id == here else ("ziel" if loc.location_id in reachable else "ort")
        fill = f' data-eingabe="{e(reachable[loc.location_id])}" role="button" tabindex="0"' if kind == "ziel" else ""
        label = loc.name + (f" ({seen.name})" if kind == "hier" and seen.location_id != here else "")
        marks.append(
            f'<g class="karte-{kind}"{fill}><circle cx="{cx}" cy="{cy}" r="{unit * (2.2 if kind == "hier" else 1.6):.0f}"/>'
            f'<text x="{cx}" y="{float(cy) - unit * 3.4:.0f}" font-size="{unit * 4.2:.0f}">{e(label)}</text></g>'
        )
    svg = (
        f'<svg class="karte" viewBox="0 0 {width} {height}" role="img" aria-label="Map: you are at {e(seen.name)}">'
        f'<g stroke-width="{unit * 0.7:.0f}">{"".join(lines)}</g>{"".join(marks)}</svg>'
    )
    return (
        f'<h2>Map</h2>{svg}<p class="klein">North is up. Red: you; ringed: reachable from here.'
        f'{" Tap a place to fill the input field." if reachable else ""}</p>'
        f'<p class="etikett">Ways from {e(seen.name)}:</p>{render_exits(seen, with_master)}'
    )


def render_people(session: cli.Session, status: queries.StatusResult) -> str:
    """Alle bekannten NPCs: Wer, wo, wie beschrieben und was über sie notiert ist."""
    people = queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki, player_id=session.player_id)
    notes = queries.facts(session.conn, campaign_id=session.campaign_id, player_id=session.player_id)
    cast = {member.npc_id: member for member in session.content.cast}
    circles = session.content.circles
    items = []
    for npc in sorted(people, key=lambda n: (n.location_id != status.location_id, n.name)):
        place = session.content.locations.get(npc.location_id)
        where = "here" if npc.location_id == status.location_id else (place.name if place else npc.location_id)
        about = [
            n.text for n in notes
            if n.source_npc_id == npc.npc_id or (n.subject and n.subject.casefold() in npc.name.casefold())
        ]
        known = "".join(f"<li>{e(text)}</li>" for text in [*npc.memories, *about])
        mood = rules.ATTITUDE_NAMES[npc.attitude]
        member = cast.get(npc.npc_id)  # decision 261: who they are at school, and their Circle
        role = member.title if member and member.title else npc.template_title
        circle = circles[member.circle].name if member and member.circle in circles else ""
        tags = " · ".join(part for part in (role, circle, where, mood) if part)
        items.append(
            f'<li{key_attr("npc-" + npc.npc_id)}><b>{e(npc.name)}</b> <small>{e(tags)}</small><br>{e(npc.description)}'
            + (f'<ul class="punkte">{known}</ul>' if known else "") + "</li>"
        )
    return "<h2>People</h2>" + (
        f'<ul class="personen">{"".join(items)}</ul>' if items else "<p>You have not met anyone yet.</p>"
    )


def render_notes(session: cli.Session) -> str:
    notes = queries.facts(session.conn, campaign_id=session.campaign_id, player_id=session.player_id)
    items = []
    for number, note in enumerate(notes):
        day, minute = rules.clock(note.game_minutes, session.content.start_minute_of_day)
        kind = "Rumor" if note.kind == "rumor" else "Fact"
        items.append(
            f'<li{key_attr(f"note-{number}")}><small>Day {day}, {minute // 60:02d}:{minute % 60:02d} · {kind}</small>'
            f"<br>{e(note.text)}</li>"
        )
    notes_html = f'<ul class="notizen">{"".join(items)}</ul>' if items else "<p>Nothing noted yet.</p>"
    diary = days.journal(session.conn, session.campaign_id, session.player_id)  # decision 264
    diary_html = "<h2>Diary</h2>" + "".join(
        f'<p class="tagebuch"><small>Day {day}</small><br>{e(text)}</p>' for day, text in diary) if diary else ""
    return "<h2>Notes</h2>" + notes_html + diary_html


def render_help(with_master: bool) -> str:
    intro = f"<p>{e(cli.MODEL_HELP)}</p>" if with_master else "<p>Without a game master these commands apply directly.</p>"
    return f'<h2>Help</h2>{intro}<pre class="hilfe">{e(cli.HELP)}</pre>'


def render_side(session: cli.Session, status: queries.StatusResult, url: str, show: str, with_master: bool) -> str:
    """Seitenleiste mit Reitern. Ohne Skript schalten Links um; das Skript markiert Reiter mit Neuem."""
    tabs = "".join(
        f'<a href="{e(url)}?zeige={key}#seite" data-reiter="{key}"'
        + (' class="aktiv" aria-current="true"' if key == show else "")
        + f">{label}</a>"
        for key, label in TABS.items()
    )
    panels = {
        "status": render_status(session, status),
        "schau": render_look(session, with_master),
        "karte": render_map(session, with_master),
        "personen": render_people(session, status),
        "notizen": render_notes(session),
        "hilfe": render_help(with_master),
    }
    body = "".join(
        f'<section class="tafel" data-tafel="{key}"{"" if key == show else " hidden"}>{panel}</section>'
        for key, panel in panels.items()
    )
    return (
        f'<nav class="reiter" aria-label="Side panel">{tabs}</nav>'
        f'<button type="button" class="schliessen nur-js" data-seite-zu aria-label="Close">×</button>{body}'
        '<p class="seite-fuss"><a href="/">Characters</a><a href="/einstellungen">Settings</a></p>'  # reachable on a phone
    )


# --- Hilfen ---


def speech(text: str) -> str:
    """Rede statt Handlung: so steht die Eingabe für das Modell eindeutig als wörtliche Rede da."""
    return f"I say: “{text}”"


def go_prompt(place: str, with_master: bool) -> str:
    """What a way button puts in the input field: a sentence for the game master, else the command."""
    return f"I go to {place}." if with_master else f"go {place}"


def key_attr(key: str | None) -> str:
    """Schlüssel, an dem das Skript nach einem Zug erkennt, was sich geändert hat."""
    return f' data-k="{e(key)}"' if key else ""


def signed(number: int) -> str:
    """Vorzeichen mit echtem Minus, wie das Skript es zeigt."""
    return f"+{number}" if number >= 0 else f"−{-number}"


def paragraphs(text: str) -> list[str]:
    return [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
