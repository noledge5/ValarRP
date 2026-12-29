"""The page of the engine room that shows how each turn went between the player, the storyteller and the engine
(decision 347). Everything on it is escaped; the full prompts, which hold the story's secrets, stay folded."""

from __future__ import annotations

import html
import io
import re
from typing import Callable
from urllib.parse import quote

from valar import cli, gm, insight, librarian, queries, rules, speech, webview
from valar.resolve import campaign_wiki
from valar.ui import u
from valar.wiki import default_wiki

e = html.escape
MAX_BARS = 8
MARKS = {"taken": ("✓", "Taken over"), "dice": ("⚄", "The die decides"), "refused": ("✕", "Refused"),
         "nothing": ("–", "No effect")}
KINDS = {  # a proposed change, in a word or two
    "move": "Walk", "joins": "Comes along", "leaves": "Goes off", "pay": "Pay", "receive": "Receive", "hand_over": "Hand over",
    "sleep": "Sleep", "new_person": "New person", "bond": "Remembers", "note": "Note", "time": "Time passes",
    "circle": "Join a Circle", "learn": "Learn a formula", "points": "Circle points", "appointment": "Appointment",
    "thread": "Storyline", "gone": "Disappears", "found": "Found again", "duel": "Duel", "place": "The place changes",
    "lore": "Truth of the world", "new_place": "New place", "story": "Story under way", "borrow": "Borrow", "buy": "Buy", "sentence": "Punishment", "condition": "Injury or state",
    "state": "Where someone stands", "deed": "Deed others talk about", "realm": "A realm changes", "ruler": "A ruler falls",
    "decree": "Decree", "repeal": "Decree taken back", "abdicate": "Gives up the rule", "offer": "Answers an offer", "roll": "Roll",
    "growth": "Learned", "milestone": "A level from the story",
}
STEPS = {  # an action the engine took on its own
    "move": "Walk", "sneak_move": "Sneak", "open_place": "New place", "pass_time": "Time passes", "let_pass": "Weeks pass", "sleep": "Sleep",
    "give_money": "Pay", "receive_gift": "Receive", "buy_item": "Buy", "pick_up": "Pick up", "earn_wage": "Wage", "submit_roll": "Your die", "attempt": "Roll",
    "contest": "Roll", "plead": "Your defence", "ask_final": "Asks for the final examination", "sit_final": "Your examination", "answer_offer": "Answers an offer", "note_offence": "Offence noted", "appoint": "Appointment",
    "remember_npc": "Remembers", "keep_secret": "Tells a secret", "deepen_npc": "Better known", "note_condition": "Injury or state", "note_deed": "Deed others talk about",
    "note_state": "Where someone stands", "learn_formula": "Learn a formula", "give_points": "Circle points",
    "ask_return": "Asks for a new hearing", "meet_npc": "New person", "introduce_npc": "New person", "record_fact": "Note",
    "keep_lore": "Truth of the world", "keep_story": "Story under way", "note_place": "The place changes", "duel": "Duel", "talk": "Talk",
    "change_thread": "Storyline", "move_realm": "A realm changes", "decree": "Decree",
    "repeal_decree": "Decree taken back", "abdicate": "Gives up the rule", "join_npc": "Comes along", "leave_npc": "Goes off",
    "grow": "Learned", "milestone": "A level from the story",
}
SECTIONS = {  # the headings of what the storyteller reads (turn_pipeline._messages)
    "system": "Its craft and the world", "Task": "The forms it may fill in", "So far": "The last turns",
    "People here": "Who is there", "Hidden threads": "Hidden storylines", "Remembered": "Memories that fit",
    "Earlier days": "Earlier days", "What stays with the character": "Lasting facts", "State": "Your state",
    "Place": "The place", "The character": "Your character", "School roster": "Who else there is",
    "From the library": "From the library", "Player input": "Your input", "Result of the code": "The engine's result",
}
CALLS = {"zug": "tells the turn", "ausgang": "tells how the roll came out", "einstieg": "opens the story", "tag": "sums up the day",
         "kapitel": "keeps the long memory", "eigene": "writes your own storyline",
         "geheimnis": "invents a secret", "fragen": "answers a question", "night": "the world moves on overnight"}
ABOUT = ("Every turn, newest first: what you wrote, what the storyteller (the language model) was given to read, what it"
         " proposed, and what the engine (the game's code) made of it. The storyteller only proposes; only the engine changes"
         " the game.")
NO_CALLS = "The log holds no calls for this turn: it was made without the storyteller, or it is older than the log keeps."


def _number(value: float, digits: int = 0) -> str:
    text = f"{value:,.{digits}f}"
    return text


def _bars(parts: list[tuple[str, int]]) -> str:
    """What the storyteller read, largest first: one bar each, with its share in words and number."""
    whole = sum(size for _, size in parts) or 1
    summed: dict[str, int] = {}
    for name, size in parts:
        label = u(SECTIONS[name]) if name in SECTIONS else name
        summed[label] = summed.get(label, 0) + size
    rows = sorted(summed.items(), key=lambda row: -row[1])
    if len(rows) > MAX_BARS:
        rows = rows[:MAX_BARS - 1] + [(u("Everything else"), sum(size for _, size in rows[MAX_BARS - 1:]))]
    most = rows[0][1] if rows else 1
    return '<table class="fluss-balken">' + "".join(
        f'<tr><th scope="row">{e(name)}</th><td><svg viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">'
        f'<rect width="{max(1, round(100 * size / most))}" height="8"/></svg></td><td>{round(100 * size / whole)} %</td></tr>'
        for name, size in rows) + "</table>"


class _Names:
    """IDs in an action as the reader knows them."""

    def __init__(self, session: cli.Session) -> None:
        self.names = {key: place.name for key, place in session.content.locations.items()}
        self.names |= {npc.npc_id: npc.name for npc in queries.npcs(session.conn, campaign_id=session.campaign_id, wiki=session.wiki)}
        self.names |= {key: skill.name for key, skill in rules.SKILLS.items()}
        self.names |= {key: formula.name for key, formula in rules.FORMULAS.items()}
        self.session = session
        self.world = campaign_wiki(session.conn, session.campaign_id, session.wiki or default_wiki())
        self.titles = {page.title for page in self.world.pages.values()}

    def meant(self, said: str) -> dict[str, tuple[str, ...]]:
        """The entries these words mean without naming them, by title, with the words that led there."""
        return {self.world.pages[hit.page_id].title: hit.words for hit in librarian.shelf(self.world).find(said)}

    def values(self, values: dict) -> str:
        shown = []
        for key, value in values.items():
            if value in (None, "", False, [], {}, 0) or key in ("type", "duration", "worth", "win"):
                continue
            if key == "pennies":
                value = rules.format_money(value)
            elif key == "minutes":
                value = f"{value} min"
            elif isinstance(value, str):
                value = self.names.get(value) or (u(value.replace("_", " ")) if re.fullmatch(r"[a-z]+(_[a-z]+)*", value) else value)
            elif isinstance(value, bool):
                value = key.replace("_", " ")
            elif not isinstance(value, (int, float)):
                continue
            shown.append(str(value))
        return " · ".join(shown)

    def lines(self, step: insight.Step) -> list[str]:
        """What the step changed, in the words of the game; the numbers hidden in play are shown here."""
        if step.result.status == "rejected":
            return [step.result.message or step.result.reject_code or ""]
        if step.result.status == "awaiting_roll":
            roll = next((x for x in step.result.effects if x.type == "open_roll"), None)
            if roll is None:
                return []
            skill = rules.SKILLS[roll.skill_id].name if roll.skill_id in rules.SKILLS else roll.skill_id
            return [u("{skill}: {bonus} against {dc}", skill=skill, bonus=f"d20 {roll.bonus:+d}", dc=roll.dc)]
        out, self.session.out = self.session.out, io.StringIO()
        try:
            self.session.show_result(step.result)
            text = self.session.out.getvalue()
        finally:
            self.session.out = out
        lines = [line.strip() for line in text.splitlines() if line.strip() and not line.startswith("Now:")]
        passed = sum(x.minutes for x in step.result.effects if x.type == "advance_time")
        return lines + ([u("{minutes} min pass", minutes=passed)] if passed else [])


def _said(player_input: str) -> str:
    if player_input == gm.OPENING_INPUT:
        return u("(the opening)")
    return webview.rolled(player_input) or player_input


def _row(kind: str, detail: str, fate: str, lines: list[str]) -> str:
    mark, word = MARKS[fate]
    return (f'<li class="f-{fate}"><div class="fluss-was"><b>{e(kind)}</b> {e(detail)}</div>'
            f'<div class="fluss-urteil"><span class="fluss-zeichen" aria-hidden="true">{mark}</span> <b>{u(word)}</b>'
            + "".join(f"<span>{e(line)}</span>" for line in lines if line) + "</div></li>")


def _library(call: insight.Call, names: _Names, said: str) -> str:
    """What was looked up for this turn: which entries, why, and who there could speak of them (decision 385)."""
    entries, memories = insight.library(call.messages, names.titles)
    if not entries and not memories:
        return ""
    rows = []
    for title, who in entries:
        if title == librarian.NOTHING.rstrip(":"):
            rows.append(f"<li><b>{u('Nothing is written about')}</b> {e(who)}</li>")
            continue
        words = names.meant(said).get(title)
        why = u("by the words: {words}", words=", ".join(words)) if words else u("named")
        rows.append(f'<li><b>{e(title)}</b> <span class="klein">{e(why)}</span>' + (f"<span>{e(who)}</span>" if who else "") + "</li>")
    rows += [f'<li><b>{u("From memory")}</b> <span>{e(line[:200])}{"…" if len(line) > 200 else ""}</span></li>' for line in memories]
    return f'<details><summary>{u("What the librarian brought")} ({len(rows)})</summary><ul class="fluss-buch">{"".join(rows)}</ul></details>'


def _call(call: insight.Call, names: _Names, cost: Callable[[str, int, int], int | None], said: str = "") -> str:
    facts = [call.model, f"{_number(call.seconds, 1)}\u00a0s", u("{count} tokens read", count=_number(call.input_tokens)),
             u("{count} written", count=_number(call.output_tokens))]
    price = cost(call.model, call.input_tokens, call.output_tokens)
    if price is not None:
        facts.append(f"{_number(price / 10_000, 2)}\u00a0ct")
    head = u(CALLS[call.purpose]) if call.purpose in CALLS else call.purpose
    if call.outcome != "ok":
        problem = {"invalid": u("The reply could not be read"), "quota": u("Quota used up")}.get(call.outcome, u("Error"))
        return (f'<li class="station st-schlecht"><h3>{u("Storyteller")} <small>{e(head)}</small></h3>'
                f'<p class="klein">{e(" · ".join(facts))}</p><p><b>{e(problem)}</b> {e((call.error or "")[:300])}</p></li>')
    texts = "".join(f'<h4>{e(str(m.get("role", "")))}</h4><pre class="werk-pre">{e(str(m.get("content", "")))}</pre>'
                    for m in call.messages)
    rows = "".join(_row(u(KINDS.get(p.kind, p.kind)), names.values(p.values), p.fate, names.lines(p.step) if p.step else [])
                   for p in call.proposals)
    return (
        f'<li class="station st-liest"><h3>{u("Storyteller")} <small>{e(head)}</small></h3>'
        f'<p class="klein">{e(" · ".join(facts))}</p>'
        f'{_library(call, names, said)}'
        f'<details><summary>{u("What it read")}</summary>{_bars(call.sections)}</details>'
        f'<details><summary>{u("Word for word (holds secrets of the story)")}</summary>{texts}'
        f'<h4>{u("Reply")}</h4><pre class="werk-pre">{e(call.reply or "")}</pre></details></li>'
        f'<li class="station st-prueft"><h3>{u("The engine")} <small>{u("checks the proposals")}</small></h3>'
        + (f'<ul class="fluss-liste">{rows}</ul>' if rows else f'<p class="klein">{u("Nothing proposed, only told.")}</p>') + "</li>")


def _turn(turn: insight.Turn, names: _Names, cost: Callable[[str, int, int], int | None]) -> str:
    calls = "".join(_call(call, names, cost, turn.said) for call in turn.calls) or (
        f'<li class="station"><p class="klein">{u(NO_CALLS)}</p></li>')
    own = "".join(
        f'<li><b>{e(u(STEPS.get(step.kind, step.kind)))}</b> {e(names.values(step.action))}'
        + "".join(f"<span>{e(line)}</span>" for line in names.lines(step) if line) + "</li>" for step in turn.own)
    own = f'<li class="station st-selbst"><h3>{u("The engine")} <small>{u("on its own, from your words and the rules")}</small></h3><ul>{own}</ul></li>' if own else ""
    refused = "".join(f"<li>{e(line)}</li>" for line in turn.corrections)
    refused = (f'<li class="station st-schlecht"><h3>{u("Told to the storyteller for the next turn")}</h3><ul>{refused}</ul></li>'
               if refused else "")
    told = " ".join(speech.unmarked(turn.narration or "").split())
    told = f'<li class="station st-erzaehlt"><h3>{u("Story")}</h3><p>{e(told[:260])}{"…" if len(told) > 260 else ""}</p></li>' if told else ""
    return (f'<article class="fluss" id="z{turn.number}"><p class="klein">{e(turn.clock if turn.clock.startswith("Day") else "")}</p>'
            f'<ol><li class="station st-du"><h3>{u("You")}</h3><p>{e(_said(turn.said))}</p></li>{calls}{own}{refused}{told}</ol></article>')


def _tiles(turns: list[insight.Turn], cost: Callable[[str, int, int], int | None]) -> str:
    called = [turn for turn in turns if turn.calls]
    if not called:
        return ""
    fates = [p.fate for turn in called for call in turn.calls for p in call.proposals]
    prices = [cost(call.model, call.input_tokens, call.output_tokens) for turn in called for call in turn.calls]
    tiles = [(f"{_number(sum(call.seconds for turn in called for call in turn.calls) / len(called), 1)} s", u("the storyteller takes per turn")),
             (f'{sum(fate in ("taken", "dice") for fate in fates)} / {len(fates)}', u("proposals that had an effect")),
             (str(fates.count("refused")), u("refused"))]
    if None not in prices:
        tiles.append((f"{_number(sum(prices) / len(called) / 10_000, 2)} ct", u("per turn")))
    return '<div class="fluss-zahlen">' + "".join(f"<p><b>{e(value)}</b> {e(label)}</p>" for value, label in tiles) + "</div>"


def page(session: cli.Session, turns: list[insight.Turn], more: int | None, *, players: dict[str, str],
         cost: Callable[[str, int, int], int | None]) -> str:
    names = _Names(session)
    here = f"/werkstatt/zuege?figur={quote(session.player_id)}"
    pick = "".join(f'<a href="/werkstatt/zuege?figur={quote(key)}"{" aria-current=\"page\"" if key == session.player_id else ""}>{e(name)}</a>'
                   for key, name in players.items()) if len(players) > 1 else ""
    return f"""<div class="blatt werkstatt">
<p class="klein"><a href="/werkstatt">{u("Engine room")}</a> › {u("Turns")}</p>
<h1>{u("How the turns went")}</h1>
<p>{u(ABOUT)}</p>
{f'<p class="werk-sprung">{pick}</p>' if pick else ""}
{_tiles(turns, cost)}
{"".join(_turn(turn, names, cost) for turn in turns) or f'<p>{u("Nothing has happened yet.")}</p>'}
{f'<p><a href="{here}&amp;vor={more}">{u("Older turns")}</a></p>' if more else ""}</div>"""
