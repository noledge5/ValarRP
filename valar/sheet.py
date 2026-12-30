"""The character sheet (decisions 379 and 381): who the character is, what they carry and what they can do, as three pages of
the panel beside the story. Built by the server like every part of the page."""

import html
import math
from collections.abc import Callable, Iterable

from valar import cli, drift, queries, regard, rules, schedule
from valar.resolve import campaign_wiki
from valar.setting import said_bare
from valar.ui import u
from valar.wiki import default_wiki

e = html.escape
CRYSTAL = '<svg aria-hidden="true" class="kristall{cls}" viewBox="0 0 15 24"><path d="M7.5 1 14 8 11 22 4 22 1 8Z"/></svg>'
MOST_DRAWN = 24  # crystals side by side; a larger store is told in numbers


def _key(key: str) -> str:
    """A key by which the script sees what a turn has changed; not the side panel's own."""
    return f' data-k="sheet-{e(key)}"'


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def _signed(value: int) -> str:
    return f"+{value}" if value > 0 else f"−{-value}" if value < 0 else "0"


def _crystals(lit: int, of: int) -> str:
    return "".join(CRYSTAL.format(cls=" voll" if n < lit else "") for n in range(min(of, MOST_DRAWN)))


def _line(value: int, most: int = 100) -> str:
    """How far something has grown. An SVG, because the page's rules allow no inline widths."""
    return (f'<svg aria-hidden="true" class="wuchs" viewBox="0 0 {most} 4" preserveAspectRatio="none"><rect class="weg" width="{most}" height="4"/>'
            f'<rect class="stand" width="{max(0, min(value, most))}" height="4"/></svg>')


def _part(key: str, title: str, body: str, note: str = "") -> str:
    return (f'<section class="teil" id="sheet-{key}">' + (f"<h3>{title}</h3>" if title else "")
            + (f'<p class="wozu">{note}</p>' if note else "") + body + "</section>")


def _attributes(status: queries.StatusResult) -> str:
    rows = "".join(
        f"<li{_key('attr-' + a)}><span>{e(u(rules.ATTRIBUTE_NAMES[a]))}</span><small>{v}</small>"
        f"<b>{_signed(rules.attribute_modifier(v))}</b></li>" for a, v in status.attributes.items())
    pool = (f'<p class="wozu"{_key("punkte")}>' + u("{count} points to give out.", count=status.attribute_points) + "</p>"
            if status.attribute_points else "")
    return _part("nature", u("Nature"), f'<div class="wesen">{crystal(status.attributes)}<ul class="zahlen">{rows}</ul></div>{pool}')


def crystal(attributes: dict[str, int], least: int = 6, most: int = 18) -> str:
    """The six attributes as the cut of a crystal (decision 408): each corner stands out as far as its value. The numbers stand
    beside it as words; the script draws it anew while a character is made."""
    corners = [(math.sin(math.tau * n / len(attributes)), -math.cos(math.tau * n / len(attributes))) for n in range(len(attributes))]

    def ring(sizes) -> str:
        return " ".join(f"{100 + 70 * size * x:.1f},{100 + 70 * size * y:.1f}" for size, (x, y) in zip(sizes, corners, strict=True))

    sizes = [min(1, max(0.12, (value - least) / (most - least))) for value in attributes.values()]
    names = "".join(f'<text x="{100 + 86 * x:.1f}" y="{104.5 + 86 * y:.1f}">{e(name)}</text>' for name, (x, y) in zip(attributes, corners, strict=True))
    rays = "".join(f'<path d="M100 100 {point.replace(",", " ")}"/>' for point in ring([1] * len(corners)).split())
    cuts = "".join(f'<path d="M100 100 {point.replace(",", " ")}"/>' for point in ring(sizes).split())
    return (f'<svg class="wesen-kristall" viewBox="0 0 200 200" aria-hidden="true" focusable="false" data-kristall data-von="{least}" data-bis="{most}">'
            f'<g class="netz"><polygon points="{ring([1] * len(corners))}"/><polygon points="{ring([.5] * len(corners))}"/>{rays}</g>'
            f'<polygon class="schliff" points="{ring(sizes)}"/><g class="kanten">{cuts}</g>{names}</svg>')


def _condition(status: queries.StatusResult) -> str:
    c, m = status.condition, status.magic
    lines = [("erschoepfung", u("{state}, awake for {hours} hours", state=c.exhaustion_name, hours=c.awake_hours))]
    if not rules.MEALS_PROVIDED:
        lines.append(("hunger", c.hunger_name))
    if m is not None and m.burn:
        lines.append(("burn", u("Storm-burn: −{burn} on every roll until you have slept", burn=m.burn)))
    if m is not None and m.marks:
        lines.append(("marks", u("{count} frost-marks that stay", count=m.marks) if m.marks > 1 else u("One frost-mark that stays")))
    if c.malus:
        lines.append(("malus", u("{malus} on every roll, from tiredness, hunger and weather", malus=_signed(c.malus))))
    if status.standing != "student":
        lines.append(("standing", {"probation": u("On probation at the academy"), "expelled": u("Expelled from the academy"),
                                   "graduate": u("Done with school")}[status.standing]))
    if status.demerits and schedule.BINDS:  # kept from before the timetable was let go (404), and leading nowhere
        lines.append(("demerits", u("{count} demerits", count=status.demerits) if status.demerits > 1 else u("One demerit")))
    return _part("condition", u("Condition"), '<ul class="zeilen">' + "".join(f"<li{_key(k)}>{e(text)}</li>" for k, text in lines) + "</ul>")


RULE = {"harvest": "Bread", "order": "Roads", "treasury": "Treasury", "hold": "Your hold"}
NEAR = {"war": "At war with {realm}", "hostile": "On bad terms with {realm}", "pact": "Allied with {realm}"}


def _rule(session: cli.Session, status: queries.StatusResult) -> str:
    """The realms the character rules (decision 391): how they stand in words, and what is decreed. Ruling itself is said, not clicked."""
    world = drift.load(session.conn, session.campaign_id)
    parts = []
    for realm in drift.ruled_by(world, status.name):
        name = drift.called(realm)
        rows = "".join(
            f'<li{_key(f"rule-{realm}-{what}")}><span class="name">{u(RULE[what])}</span>{_line(drift.grade(world, realm, what) + 1, 5)}'
            f"<small>{e(_capital(u(drift.GRADES[what][drift.grade(world, realm, what)])))}</small></li>" for what in drift.CONDITIONS)
        around = "".join(f"<li>{e(u(NEAR[kind], realm=drift.called(other)))}</li>" for other, kind in drift.neighbours(world, realm))
        standing = "".join(
            f'<li><button type="button" class="nehmen" data-eingabe="{e(u("I take back my decree: {decree}", decree=decree.text))}">'
            f'<span class="name">{e(decree.text)}</span><small>{u("Since day {day}. Tap to take it back.", day=decree.since)}</small></button></li>'
            for decree in world.decrees if decree.realm == realm)
        parts.append(f"<h4>{e(_capital(name))}</h4><ul class=\"koennen herrschaft\">{rows}</ul>"
                     + (f'<ul class="zeilen">{around}</ul>' if around else "")
                     + (f'<h4>{u("What you have decreed")}</h4><ul class="habe">{standing}</ul>' if standing else ""))
    return _part("rule", u("Your rule"), "".join(parts), u("Say in the story what you decide. Somebody always pays for it.")) if parts else ""


def _after_school(status: queries.StatusResult) -> str:
    """The final examination passed, and who wants the character (decision 392). Answering is said, not clicked: a tap only fills in the words."""
    now = status.schooling
    if not now.result:
        return ""

    def capital(offer) -> str:
        return e(_capital(offer.name))

    def tap(offer, words: str, small: str) -> str:
        return (f'<li><button type="button" class="nehmen" data-eingabe="{e(words)}"{_key(f"offer-{offer.offer_id}")}><span class="name">{capital(offer)}</span>'
                f"<small>{small}</small></button></li>")

    parts = [f'<p class="wozu">{e(u("Passed with distinction on day {day}.", day=now.day) if now.result == "distinction" else u("Passed on day {day}.", day=now.day))}'
             + (" " + e(u("Your bed and your place at table are yours until day {day}.", day=now.bed_until)) if now.bed_until else "") + "</p>"]
    if now.service is not None:
        o = now.service
        parts.append(f'<h4>{u("Your service")}</h4><ul class="habe">' + tap(o, u("I leave the service of {name}.", name=o.name), e(
            f"{_capital(o.post)}. {o.place}. ") + e(u("In return: {asks}.", asks=o.asks)) + " " + u("Tap to leave it.")) + "</ul>")
    if now.offers:
        rows = "".join(tap(o, u("I accept the offer of {name}.", name=o.name), "<br>".join(filter(None, (
            e(f"{_capital(o.post)}. {_capital(o.place)}."), e(u("In return: {asks}.", asks=o.asks)),
            e(u("Why you: {why}.", why=o.why)) if not o.claim else "",
            e(u("It paid {money} for your place at school and wants you, or the money.", money=rules.format_money(o.claim))) if o.claim else "",
            e(u("Open until day {day}.", day=o.until_day)) if o.until_day else "")))) for o in now.offers)
        parts.append(f'<h4>{u("Letters")}</h4><ul class="habe">{rows}</ul>')
    if now.owed:
        parts.append('<ul class="zeilen">' + "".join(
            f"<li>{e(u('{name} wants {money} back for your place.', name=_capital(o.name), money=rules.format_money(o.claim)))}</li>" for o in now.owed) + "</ul>")
    note = u("You need not answer. Tap a letter to put your yes into words, or say anything else.") if now.offers else (
        u("Nobody has written to you.") if now.unasked else "")
    return _part("after", u("After school"), "".join(parts), note)


def _skills(status: queries.StatusResult, titled: bool) -> str:
    known = {s.skill_id: s for s in status.skills}
    groups: dict[str, list[str]] = {}
    for skill_id, skill in sorted(rules.SKILLS.items(), key=lambda row: -(known[row[0]].value if row[0] in known else 0)):
        own = known.get(skill_id)
        value = own.value if own else 0
        bonus = rules.check_bonus(skill_id, value, status.attributes)
        of = " or ".join(u(rules.ATTRIBUTE_NAMES[a]) for a in skill.attributes)
        if value:
            grown = u("{value} of 100", value=value)
            if value < rules.MAX_SKILL:
                grown += ", " + u("{ticks} of {need} XP to {next}", ticks=own.ticks, need=rules.ticks_per_point(value + 1), next=value + 1)
        else:
            grown = u("never learned")
        groups.setdefault(skill.group, []).append(
            f'<li{_key("skill-" + skill_id)}{"" if value else ' class="fremd"'}><span class="name">{e(u(skill.name))}</span>'
            f"<b>{_signed(bonus)}</b>{_line(value)}<small>{e(grown)}</small><small class=\"von\">{e(of)}</small></li>")
    columns = "".join(f"<div><h4>{e(u(group))}</h4><ul class=\"koennen\">{''.join(rows)}</ul></div>" for group, rows in groups.items())
    return _part("skills", u("Skills") if titled else "", f'<div class="gruppen">{columns}</div>',
                 u("The number on the right is added to your d20. A check teaches the more the harder it is, a failed one half as much; the better you are, the more the next point needs."))


def _skill_lines(status: queries.StatusResult) -> str:
    """Every skill on a line of its own (decision 401); how it grows stands on the page Skills."""
    known = {s.skill_id: s.value for s in status.skills}
    groups: dict[str, list[str]] = {skill.group: [] for skill in rules.SKILLS.values()}
    for skill_id, skill in sorted(rules.SKILLS.items(), key=lambda row: -known.get(row[0], 0)):
        value = known.get(skill_id, 0)
        bonus = rules.check_bonus(skill_id, value, status.attributes)
        groups[skill.group].append(
            f'<li{_key("line-" + skill_id)}{"" if value else ' class="fremd"'}><span class="name">{e(u(skill.name))}</span>{_line(value)}'
            f"<small>{value}</small><b>{_signed(bonus)}</b></li>")
    body = "".join(f"<div><h4>{e(u(group))}</h4><ul class=\"zeile\">{''.join(rows)}</ul></div>" for group, rows in groups.items())
    return _part("allskills", u("All skills"), f'<div class="gruppen schmale">{body}</div>',
                 u("First how far you have come, of 100, then what you add to the d20."))


def _taught(session: cli.Session, status: queries.StatusResult) -> dict[str, str]:
    """Where each formula is to be had: the lessons that teach it, and books in rooms the character knows of."""
    content = session.content
    been = queries.places_been(session.conn, session.campaign_id, session.player_id) | {status.location_id}
    found: dict[str, str] = {}
    for formula_id, formula in rules.FORMULAS.items():
        lessons: dict[str, list[str]] = {}
        for entry in content.timetable:
            if formula_id in entry.teaches:
                days = [content.weekdays[day - 1] for day in entry.weekdays] if content.weekdays else []
                lessons.setdefault(entry.what, []).append(" ".join([*days, entry.start]))
        said = [u("taught in {lessons}", lessons="; ".join(f"{what}, {', '.join(times)}" for what, times in lessons.items()))] if lessons else []
        said += [u("a book in the {place}", place=content.locations[key].name) for key in formula.books
                 if key in content.locations and (not content.locations[key].secret or key in been)]  # nothing gives a hidden room away (345)
        if said:
            found[formula_id] = _capital("; ".join(said))
    return found


def _magic(session: cli.Session, status: queries.StatusResult) -> str:
    """All magic at a glance (decision 401): the spells there are, with roll and price, what goes without one, and what is still to learn."""
    m = status.magic
    if m is None:
        return ""
    values = {s.skill_id: s.value for s in status.skills}

    def bonus(skill_id: str) -> int:
        return rules.check_bonus(skill_id, values.get(skill_id, 0), status.attributes)

    def price(cost: int) -> str:
        return f'<span class="kosten" role="img" aria-label="{u("Costs {cost} charge", cost=cost)}">{_crystals(cost, cost)}</span>'

    known = {f.formula_id: f for f in m.formulas}
    spells = "".join(
        f'<li{_key("spell-" + key)}><button type="button" class="nehmen" data-eingabe="{e(u("I cast {formula}.", formula=f.name))}">'
        f'<span class="name">{e(f.name)}</span>{price(f.cost)}<small>{e(u(rules.FORMULAS[key].description))}</small>'
        f'<small>{e(u("{effect}, {bonus} on the d20, mastery {value} of 100", effect=u(f.effect), bonus=_signed(bonus(rules.FORMULAS[key].effect) + rules.formula_bonus(f.mastery)), value=f.mastery))}'
        f'{" " + u("Not enough charge: you would overdraw.") if f.cost > m.charge else ""}</small></button></li>' for key, f in known.items())
    raw = "".join(
        f'<li{_key("raw-" + key)}><button type="button" class="nehmen roh" data-eingabe="{e(u("I use {effect} to ", effect=u(rules.SKILLS[key].name)))}">'
        f'<span class="name">{e(u(rules.SKILLS[key].name))}</span><b>{_signed(bonus(key))}</b></button></li>' for key in rules.MAGIC.effect_skills)
    taught = _taught(session, status)
    open_ones = [(key, f) for key, f in rules.FORMULAS.items() if key not in known]
    missing = "".join(
        f'<li{_key("unknown-" + key)}><span class="name">{e(f.name)}</span>{price(f.cost)}<small>{e(u(f.description))}</small>'
        f'<small>{e(u(rules.SKILLS[f.effect].name))}. {e(taught[key] if key in taught else u("No lesson teaches it, and no book you know of"))}.</small></li>'
        for key, f in open_ones)
    body = f'<h4>{u("Spells you can cast")}</h4>' + (f'<ul class="formeln">{spells}</ul>' if spells else f'<p>{u("None yet. Lessons, books and people teach them.")}</p>')
    if m.taught_here:
        body += f'<p class="hier">{u("To be learned here now: {names}", names=e(", ".join(m.taught_here)))}</p>'
    body += (f'<h4>{u("Without a spell")}</h4><p class="wozu">{u("The five powers work raw as well: one step harder, and {cost} charge each time.", cost=rules.MAGIC.raw_cost)}</p>'
             f'<ul class="rohes">{raw}</ul>')
    if missing:
        body += (f'<details class="offen"><summary>{u("Spells still to learn ({count})", count=len(open_ones))}</summary>'
                 f'<ul class="lernbar">{missing}</ul></details>')
    return _part("magic", u("Magic and spells"), body, u("Tap one to put it into your words. The crystals are what it costs."))


def _formulas(status: queries.StatusResult) -> str:
    m = status.magic
    if m is None:
        return ""
    rows = "".join(
        f'<li{_key("formula-" + f.formula_id)}><button type="button" class="nehmen" data-eingabe="{e(u("I cast {formula}.", formula=f.name))}">'
        f'<span class="name">{e(f.name)}</span><span class="kosten" role="img" aria-label="{u("Costs {cost} charge", cost=f.cost)}">'
        f'{_crystals(f.cost, f.cost)}</span>{_line(f.mastery)}<small>{e(u(f.effect))}, {u("mastery {value} of 100", value=f.mastery)}</small></button></li>'
        for f in m.formulas)
    body = f'<ul class="formeln">{rows}</ul>' if rows else (
        f'<p>{u("You know no spell yet. Lessons, books and people teach them; without one you draw raw, which is harder.")}</p>')
    if m.taught_here:
        body += f'<p class="hier"{_key("taught")}>{u("To be learned here now: {names}", names=e(", ".join(m.taught_here)))}</p>'
    return _part("formulas", u("Spells"), body, u("Tap one to put it into your words. The crystals are what it costs.") if rows else "")


def _belongings(session: cli.Session, status: queries.StatusResult) -> str:
    world = campaign_wiki(session.conn, session.campaign_id, session.wiki or default_wiki())
    rows = []
    for item, count in status.inventory.items():
        page = world.pages.get(session.content.page_id(item))
        title = page.title if page else session.content.titles.get(item, item)
        text = f"<small>{e(page.description)}</small>" if page and page.description else ""
        rows.append(f'<li{_key("item-" + item)}><button type="button" class="nehmen" data-eingabe="{e(u("I take out {item}.", item=_the(item, title)))}">'
                    f'<span class="name">{e(title[:1].upper() + title[1:])}</span>{f"<b>{count}</b>" if count != 1 else ""}{text}</button></li>')
    if status.keepsake:
        rows.append(f'<li class="andenken"><span class="name">{e(status.keepsake)}</span><small>{u("Your keepsake")}</small></li>')
    debts = "".join(
        f'<li{_key(f"debt-{n}")}>' + e(u("You owe {name} {money}, due on day {day}", name=d.name, money=rules.format_money(d.owed), day=d.due_day)
                                        + (u(" ({days} days late)", days=d.overdue) if d.overdue else "")) + "</li>"
        for n, d in enumerate(status.debts))
    return ((f'<ul class="zeilen">{debts}</ul>' if debts else "")
            + (f'<ul class="habe">{"".join(rows)}</ul>' if rows else f'<p>{u("Your pack is empty.")}</p>'))


def _the(item: str, title: str) -> str:
    if item in said_bare() or title.split(" ")[0].casefold() in ("a", "an", "the", "my", "some", "your"):
        return title
    return f"the {title[:1].lower() + title[1:]}"


def _origin(session: cli.Session, status: queries.StatusResult) -> str:
    family = session.content.families.get(status.family)
    texts: Iterable[str] = (family.name if family else "", status.background)
    body = "".join(f"<p>{e(text)}</p>" for text in texts if text)
    return _part("origin", u("Where you come from"), body) if body else ""


def _jumps(parts: Iterable[tuple[str, str]]) -> str:
    """To the parts of a long page, one tap each."""
    return '<nav class="sprung" aria-label="' + u("On this page") + '">' + "".join(f'<a href="#sheet-{key}">{title}</a>' for key, title in parts) + "</nav>"


def _own_picture(face: str, own: bool) -> tuple[str, str]:
    """The character's face, and the author's own picture for it (decision 401). Only the script can load one: it cuts and shrinks it."""
    return (f'<div class="figurbild">{face}</div>', f'<p class="bildwahl nur-js"><label class="leise"><input type="file" accept="image/jpeg,image/png,image/webp" data-bildwahl>'
            f'<span>{u("Load your own picture")}</span></label><button type="button" class="leise" data-bild-weg{"" if own else " hidden"}>{u("Remove it")}</button></p>'
            f'<dialog class="zuschnitt" aria-label="{u("Cut out the picture")}"><p>{u("Move the picture until the face sits right.")}</p>'
            f'<canvas width="768" height="768" tabindex="0"></canvas><label>{u("Closer")}<input type="range" min="100" max="400" value="100" data-naeher></label>'
            f'<p class="fehler" role="alert" hidden></p><p class="knoepfe"><button type="button" data-bild-nehmen>{u("Take this picture")}</button>'
            f'<button type="button" class="leise" data-bild-lassen>{u("Cancel")}</button></p>'
            f"</dialog>")


def panels(session: cli.Session, status: queries.StatusResult, *, face: str = "", own_picture: bool = False,
           small_face: Callable[[str], str] = lambda npc_id: "") -> dict[str, str]:
    """The pages Character, Bag and Skills, by the key of their tab. `face` and `small_face`: the pictures of the character and of others."""
    m = status.magic
    circle = next((key for key, c in session.content.circles.items() if c.name == status.circle), "")
    who = u("{circle}, level {level}", circle=status.circle, level=status.level) if status.circle else u("Level {level}", level=status.level)
    charge = ""
    if m is not None:
        told = u("{charge} of {cap} charge, one back every {minutes} minutes", charge=m.charge, cap=m.cap, minutes=m.regen_minutes)
        charge = f'<div class="ladung"{_key("charge")}><span class="kristalle" aria-hidden="true">{_crystals(m.charge, m.cap)}</span><p>{told}</p></div>'

    def sheet(title: str, body: str, beside: str = "") -> str:
        return f'<div class="figurblatt"{tint}><header class="blattkopf"><h2>{e(title)}</h2>{beside}</header>{body}</div>'

    tint = f' data-circle="{e(circle)}"' if circle else ""
    picture, choose = _own_picture(face, own_picture)
    jumps = _jumps([("regard", u("People")), *([("magic", u("Magic"))] if m is not None else []), ("allskills", u("Skills"))])
    character_page = (
        f'<div class="figurblatt"{tint}><header class="figurkopf">{picture}<div><h2>{e(status.name)}</h2><p>{e(who)}</p>{choose}</div></header>'
        + charge + jumps + _rule(session, status) + _after_school(status) + _attributes(status) + _condition(status)
        + _part("regard", u("What people think of you"), regard.overview(session, status, small_face),
                u("How somebody feels also counts when you roll against them, from −2 to +2."))
        + _magic(session, status) + _skill_lines(status) + _origin(session, status) + "</div>")

    return {
        "bogen": character_page,
        "tasche": sheet(u("Bag"), _belongings(session, status), f'<p class="geld"{_key("geld")}>{e(rules.format_money(status.money_pennies))}</p>'),
        "koennen": sheet(u("Spells and skills") if m is not None else u("Skills"), _formulas(status) + _skills(status, m is not None)),
    }
