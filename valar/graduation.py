"""The end of school (decision 392): the final examination, and what the powers of the realm offer whoever has passed it.

Nobody is sent out by the calendar. Whoever feels ready asks for the examination and shows one thing of their own choice; good marks
and years at the college make it easier. Who writes afterwards follows from the Circle, the marks, the people who speak for the
character, their name and their deeds. Nothing has to be answered, and whoever leaves school without it lives on as they like.
"""

from __future__ import annotations

import re
import sqlite3
from functools import cache

from pydantic import BaseModel, ConfigDict

import valar.resolve as resolve  # it imports this module too: used only inside the functions
from valar import drift, hearing, rules, schedule
from valar.content import Content
from valar.models import (
    AddAppointment, AddOffers, AddTalk, AnswerOffer, AttemptAction, CloseFinal, OfferNow, PayMoney, SetOffer, SetStanding, SitFinal, Stake,
)
from valar.ui import u

LEVELS = tuple(f"DIFF-0{n}" for n in range(1, 8))
HARDEST = 6  # index into LEVELS, for somebody without marks in their first year
EASIEST = 2
YEARS = 3  # so many years at the college count
MARKS = 6  # fewer marks than that say nothing yet
EXCELLENT, GOOD = 3.4, 2.7
CHEATING = 4  # how hard a trick is under the eyes of all teachers, whoever tries it
AGAIN_NEAR, AGAIN, AGAIN_CAUGHT = 14, 28, 56  # days until the next try

ENOUGH = 2  # from so many points on a power writes
MOST = 4  # letters
LETTER_DAYS = 28  # how long an offer stands

CHEATS = re.compile(r"\b(?:cheat\w*|cribs?|crib sheet|hidden notes?|notes? (?:up|in|under|inside) my|copy (?:it )?from|swap(?:ped)?|a trick)\b", re.IGNORECASE)
OUTLOOK = ((0.7, "you would very likely pass"), (0.5, "more likely than not"), (0.3, "it could go wrong"), (0.15, "a long shot"),
           (0.0, "far too early"))


class OfferView(BaseModel):
    model_config = ConfigDict(frozen=True)

    offer_id: int
    power: str
    name: str
    place: str
    post: str
    asks: str
    why: str
    claim: int
    day: int
    until_day: int | None
    status: str


class Schooling(BaseModel):
    """Where the character stands with their schooling, for the storyteller and the page."""

    model_config = ConfigDict(frozen=True)

    result: str = ""  # "passed" or "distinction", once it is over
    day: int = 0
    bed_until: int | None = None  # while they still have a bed and a place at table
    again_day: int | None = None  # failed: not before this day
    offers: tuple[OfferView, ...] = ()
    service: OfferView | None = None
    owed: tuple[OfferView, ...] = ()  # what a power paid for them and wants back
    unasked: bool = False  # passed, and nobody has written or will


# --- the examination ---


def _marks(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> tuple[float, int, dict[str, float]]:
    """The mark of the whole time at school, how many there are, and each subject's: an examination counts three times, an absence as
    a 1 (as in the grades of a term, decision 266), but only where the timetable binds (404)."""
    weights = {"class": 1, "absent": 1, "exam": 3}
    sums: dict[str, list[int]] = {}
    count = 0
    for subject, kind, score in conn.execute(
            "SELECT subject, kind, score FROM mark WHERE campaign_id = ? AND player_id = ? AND kind != 'present'", (campaign_id, player_id)):
        if kind == "absent" and not schedule.BINDS:
            continue
        total = sums.setdefault(subject, [0, 0])
        total[0] += weights[kind] * (1 if kind == "absent" else score)
        total[1] += weights[kind]
        count += 1
    weight = sum(total[1] for total in sums.values())
    return (sum(total[0] for total in sums.values()) / weight if weight else 0.0, count,
            {subject: total / weighed for subject, (total, weighed) in sums.items() if weighed >= 3})


def _today(conn: sqlite3.Connection, campaign_id: str, content: Content) -> int:
    return rules.clock(resolve._game_minutes(conn, campaign_id), content.start_minute_of_day)[0]


def level(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> int:
    """How hard the examination is: from hopeless for a newcomer down to fair for whoever has years and good marks behind them."""
    average, count, _ = _marks(conn, campaign_id, player_id)
    years = min(YEARS, schedule.year_of(content, _today(conn, campaign_id, content))[0] - 1)
    good = 0 if count < MARKS else 2 if average >= EXCELLENT else 1 if average >= GOOD else 0
    return max(min(EASIEST, HARDEST), HARDEST - years - good)


def _mastered(conn: sqlite3.Connection, campaign_id: str, player_id: str, skill_id: str) -> str | None:
    """The formula of this effect the character knows best."""
    known = [(row["mastery"], key) for key, row in resolve.known_formulas(conn, campaign_id, player_id).items()
             if key in rules.FORMULAS and rules.FORMULAS[key].effect == skill_id]
    return max(known)[1] if known else None


def _piece(conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, skill_id: str, formula_id: str | None, at: int):
    """Difficulty, extra bonus and magic of a piece of work; magic draws charge as anywhere (255)."""
    return resolve._magic(conn, campaign_id, player, AttemptAction(
        skill_id=skill_id, difficulty=LEVELS[at], duration="moment", reason="examination", formula_id=formula_id))


def best(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> tuple[str, str | None, float]:
    """What the character does best of all that counts here: the skill, the formula, and the chance to pass with it."""
    player = resolve._check_player(conn, campaign_id, player_id)
    at = level(conn, campaign_id, player_id, content)
    found = []
    for skill_id in content.final.pieces:
        formula_id = _mastered(conn, campaign_id, player_id, skill_id)
        difficulty, extra, _ = _piece(conn, campaign_id, player, skill_id, formula_id, at)
        needed = rules.DIFFICULTIES[difficulty].dc - resolve.player_bonus(conn, campaign_id, player, skill_id) - extra
        found.append((min(0.95, max(0.05, (21 - needed) / 20)), skill_id, formula_id))
    chance, skill_id, formula_id = max(found, key=lambda one: one[0])
    return skill_id, formula_id, chance


def outlook(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> str:
    """How the examination would go today, in words: never a number (296)."""
    chance = best(conn, campaign_id, player_id, content)[2]
    return next(word for floor, word in OUTLOOK if chance >= floor)


@cache
def _words(content_pieces: tuple[tuple[str, tuple[str, ...]], ...]) -> list[tuple[str, re.Pattern[str]]]:
    return [(skill_id, re.compile(r"\b(?:" + "|".join(map(re.escape, words)) + ")", re.IGNORECASE)) for skill_id, words in content_pieces]


def meant(text: str, content: Content) -> str | None:
    """The skill the player's words show: the one spoken of first."""
    found = [(match.start(), skill_id) for skill_id, words in _words(tuple(content.final.pieces.items())) if (match := words.search(text))]
    return min(found)[1] if found else None


def _appointment(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> sqlite3.Row | None:
    """The examination that is set or on, and not over."""
    row = conn.execute("SELECT * FROM appointment WHERE campaign_id = ? AND player_id = ? AND kind = 'final'"
                       " ORDER BY appointment_id DESC LIMIT 1", (campaign_id, player_id)).fetchone()
    if row is None or conn.execute("SELECT 1 FROM final_exam WHERE campaign_id = ? AND player_id = ? AND day >= ?",
                                   (campaign_id, player_id, row["day"])).fetchone():
        return None
    return row


def awaited(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> sqlite3.Row | None:
    """The examination that is set and still to come."""
    row = _appointment(conn, campaign_id, player_id)
    return row if row is not None and row["status"] == "open" else None


def in_session(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> bool:
    """The character stands before the examiners now, and has not shown anything yet."""
    if content.final is None:
        return False
    row = _appointment(conn, campaign_id, player_id)
    here = conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    return row is not None and row["status"] == "kept" and here is not None and content.anchor(here["location_id"]) == row["location_id"]


def _again(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> int | None:
    row = conn.execute("SELECT again_day FROM final_exam WHERE campaign_id = ? AND player_id = ? ORDER BY day DESC LIMIT 1",
                       (campaign_id, player_id)).fetchone()
    return row["again_day"] if row else None


def ask(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content):
    """The Rector sets the day; nobody is refused for being too young."""
    if content.final is None or not hearing.enrolled(conn, campaign_id, player_id):
        return resolve.Rejected("not_a_student", "The character is no student of Sturmfels.")
    if hearing.charges(conn, campaign_id, player_id, "called"):
        return resolve.Rejected("no_final", "First the hearing: nobody is examined while a charge stands against them.")
    if (row := _appointment(conn, campaign_id, player_id)) is not None and row["status"] != "missed":
        return resolve.Rejected("final_set", f"The day is set already: day {row['day']}.")
    day = _today(conn, campaign_id, content)
    if (again := _again(conn, campaign_id, player_id)) is not None and day < again:
        return resolve.Rejected("too_soon", f"Whoever has failed waits: not before day {again}.")
    day += content.final.days
    while schedule.term_of(content, day) is None:  # nobody examines in the holidays
        day += 1
    return resolve.Accepted([AddAppointment(npc_id=content.final.npc_id, location_id=content.final.location_id, day=day,
                                            start=schedule.minute_of(content.final.start), what=content.final.what, kind="final")])


def sit(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: SitFinal, content: Content):
    """One roll on what they show. A trick is as hard for everybody, and whoever is caught pays for it."""
    if not in_session(conn, campaign_id, player_id, content):
        return resolve.Rejected("no_final", "No examination is held here now.")
    final = content.final
    if action.skill_id not in {*final.pieces, *(final.cheats if action.cheats else ())}:
        return resolve.Rejected("unknown_skill", "That is nothing one is examined in.")
    player = resolve._check_player(conn, campaign_id, player_id)
    day = _today(conn, campaign_id, content)
    difficulty, extra, cast = _piece(conn, campaign_id, player, action.skill_id, action.formula_id,
                                     CHEATING if action.cheats else level(conn, campaign_id, player_id, content))
    average, count, _ = _marks(conn, campaign_id, player_id)
    fine = count >= MARKS and average >= EXCELLENT and not action.cheats
    free = SetStanding(standing="graduate", day=day, until_day=day + final.bed_days)
    stakes = [Stake(outcomes=("success", "critical_success"),
                    label=u("you pass with distinction") if fine else u("you pass, and nobody has noticed anything") if action.cheats else u("you pass"),
                    effects=(CloseFinal(result="distinction" if fine else "passed", day=day), free))]
    if not fine and not action.cheats:
        stakes.append(Stake(outcomes=("critical_success",), label=u("with distinction"), effects=(CloseFinal(result="distinction", day=day),)))
    if action.cheats:
        caught = CloseFinal(result="failed", day=day, again_day=day + AGAIN_CAUGHT)
        stakes.append(Stake(outcomes=hearing.LOST, effects=(caught, hearing._probation(day)),
                            label=u("you are caught: on probation, and no examination before day {day}", day=day + AGAIN_CAUGHT)))
    else:
        stakes += [Stake(outcomes=("near_miss",), label=u("not yet; you may come again from day {day}", day=day + AGAIN_NEAR),
                         effects=(CloseFinal(result="failed", day=day, again_day=day + AGAIN_NEAR),)),
                   Stake(outcomes=("failure", "fumble"), label=u("you fail and may come again from day {day}", day=day + AGAIN),
                         effects=(CloseFinal(result="failed", day=day, again_day=day + AGAIN),))]
    return resolve.AwaitingRoll([resolve._open_roll(
        conn, campaign_id, player, content, skill_id=action.skill_id, difficulty=difficulty, reason=u("Show the examiners what you can do"),
        minutes=final.minutes, on_success=tuple(stakes), extra_bonus=extra, cast=cast)])


def missed(day: int) -> list:
    """They did not come, or walked out."""
    return [CloseFinal(result="failed", day=day, again_day=day + AGAIN)]


# --- who wants them ---


def letters(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, day: int, fine: bool) -> list[AddOffers]:
    """The powers that write to whoever has just passed, the keenest first, one every other day."""
    player = conn.execute("SELECT name, circle, family FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    world = drift.load(conn, campaign_id)
    average, count, subjects = _marks(conn, campaign_id, player_id)
    bonds = {row["npc_id"]: row for row in conn.execute(
        "SELECT n.npc_id, n.name, b.attitude FROM npc_bond b JOIN npc n ON n.campaign_id = b.campaign_id AND n.npc_id = b.npc_id"
        " WHERE b.campaign_id = ? AND b.player_id = ? AND n.gone IS NULL", (campaign_id, player_id))}
    guilty = len(hearing.charges(conn, campaign_id, player_id, "probation", "expelled"))
    famous = conn.execute("SELECT 1 FROM thread_outcome WHERE campaign_id = ?", (campaign_id,)).fetchone() is not None
    wanted = []
    for power, offer in content.offers.items():
        if power in drift.ruled_by(world, player["name"]):
            continue  # nobody writes to themselves
        points, why = 2 * fine - guilty * (2 if offer.wary else 1), []
        claim = offer.claims.get(player["family"] or "", 0)
        if claim:
            why.append("the money it paid for the place")
        if offer.circle and offer.circle == player["circle"]:
            points += 2
            why.append(f"the {content.circles[offer.circle].name} Circle")
        if player["family"] in offer.families:
            points += 2
            why += [] if claim else ["old ties to the family"]
        for subject in offer.subjects:
            if (mark := subjects.get(subject, 0)) >= GOOD:
                points += 1 + (mark >= EXCELLENT)
                why.append(f"the marks in {subject}")
        if offer.school and count >= MARKS and average >= GOOD:
            points += 1 + (average >= EXCELLENT)
            why.append("good marks")
        spoken = [bonds[npc_id] for npc_id in offer.friends if npc_id in bonds and bonds[npc_id]["attitude"]]
        points += max(-2, min(2, sum(bond["attitude"] for bond in spoken)))
        why += [f"a word from {bond['name']}" for bond in spoken if bond["attitude"] > 0][:2]
        if done := sum(deed.shift for deed in world.deeds if deed.realm == power and deed.known):
            points += 2 if done > 0 else -3
            why += [f"what was done for {drift.called(power)}"] if done > 0 else []
        if famous:
            points += 1
            why.append("what people tell")
        if offer.warlike and any(kind == "war" and power in (a, b) for kind, a, b in world.going):
            points += 1
            why.append("the war")
        if fine:
            why.append("the distinction")
        if claim or points >= ENOUGH:
            wanted.append((points, power, offer, claim, why))
    wanted.sort(key=lambda one: (-one[0], one[1]))
    found = []
    for number, (_, power, offer, claim, why) in enumerate(wanted[:MOST]):
        comes = day + 1 + 2 * number
        found.append(OfferNow(power=power, name=offer.name, place=offer.place, post=offer.fine if fine else offer.post, asks=offer.asks,
                              why=", ".join(why)[:240], claim=claim, day=comes, until_day=None if claim else comes + LETTER_DAYS))
    return [AddOffers(offers=tuple(found))] if found else []


def after(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, effects: list) -> list:
    """What follows by itself once the examination is over: letters for whoever passed, and talk."""
    results = [effect for effect in effects if isinstance(effect, CloseFinal)]
    if not results:
        return []
    last = results[-1]
    name = conn.execute("SELECT name FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    caught = any(isinstance(effect, SetStanding) and effect.standing == "probation" for effect in effects)
    told = {"distinction": f"{name} has passed the final examination with distinction.", "passed": f"{name} has passed the final examination.",
            "failed": f"{name} was caught cheating in the final examination." if caught else f"{name} has failed the final examination."}
    out: list = [AddTalk(day=last.day, text=told[last.result][:300])]
    if last.result != "failed":
        out += letters(conn, campaign_id, player_id, content, last.day, last.result == "distinction")
    return out


# --- afterwards ---


def schooling(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, day: int) -> Schooling:
    if content.final is None:
        return Schooling()
    row = conn.execute("SELECT * FROM final_exam WHERE campaign_id = ? AND player_id = ? ORDER BY day DESC LIMIT 1",
                       (campaign_id, player_id)).fetchone()
    if row is None:
        return Schooling()
    if row["result"] == "failed":
        return Schooling(again_day=row["again_day"] if row["again_day"] and day < row["again_day"] else None)
    until = conn.execute("SELECT until_day FROM standing WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    rows = [OfferView(**{key: one[key] for key in OfferView.model_fields}) for one in conn.execute(
        "SELECT * FROM offer WHERE campaign_id = ? AND player_id = ? ORDER BY day, offer_id", (campaign_id, player_id))]
    return Schooling(
        result=row["result"], day=row["day"], bed_until=until["until_day"] if until and until["until_day"] and day <= until["until_day"] else None,
        offers=tuple(o for o in rows if o.status == "open" and o.day <= day and (o.until_day is None or day <= o.until_day)),
        service=next((o for o in rows if o.status == "taken"), None),
        owed=tuple(o for o in rows if o.claim and o.status in ("declined", "left")), unasked=not rows)


def answer(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: AnswerOffer, content: Content):
    """The character takes service, turns it down, leaves it, or buys themselves out of what a power paid for them."""
    day = _today(conn, campaign_id, content)
    now = schooling(conn, campaign_id, player_id, content, day)
    offer = next((o for o in (*now.offers, *now.owed, *([now.service] if now.service else [])) if o.offer_id == action.offer_id), None)
    if offer is None:
        return resolve.Rejected("no_such_offer", "There is no such offer.")
    serving = now.service is not None and now.service.offer_id == offer.offer_id
    if action.answer == "leave" and not serving:
        return resolve.Rejected("no_such_offer", "The character is not in that service.")
    if action.answer in ("take", "decline") and serving:
        return resolve.Rejected("no_such_offer", "The character is in that service already.")
    if action.answer == "pay":
        if not offer.claim:
            return resolve.Rejected("no_such_offer", "Nothing was paid for the character there.")
        money = conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
        if money < offer.claim:
            return resolve.Rejected("not_enough_money", f"It wants {rules.format_money(offer.claim)} back.")
        return resolve.Accepted([PayMoney(pennies=offer.claim), SetOffer(offer_id=offer.offer_id, status="settled", day=day)])
    effects = []
    if action.answer == "take" and now.service is not None:  # nobody serves two masters
        effects.append(SetOffer(offer_id=now.service.offer_id, status="left", day=day))
    effects.append(SetOffer(offer_id=offer.offer_id, status={"take": "taken", "decline": "declined", "leave": "left"}[action.answer], day=day))
    return resolve.Accepted(effects)


def arrived(conn: sqlite3.Connection, campaign_id: str, player_id: str, day: int) -> list[str]:
    """From whom a letter comes on this day."""
    return [row[0] for row in conn.execute("SELECT name FROM offer WHERE campaign_id = ? AND player_id = ? AND day = ? ORDER BY offer_id",
                                           (campaign_id, player_id, day))]


def name_of(conn: sqlite3.Connection, campaign_id: str, offer_id: int) -> str:
    row = conn.execute("SELECT name FROM offer WHERE campaign_id = ? AND offer_id = ?", (campaign_id, offer_id)).fetchone()
    return row[0] if row else ""


def _paid_for(offer: OfferView) -> str:
    return f"It paid {rules.format_money(offer.claim)} for their place and wants them, or the money."


def state_lines(now: Schooling, day: int) -> list[str]:
    """What the storyteller has to know of it."""
    if now.again_day:
        return [f"The character has failed the final examination and may try again from day {now.again_day}."]
    if not now.result:
        return []
    out = [f"The character has passed the final examination{' with distinction' if now.result == 'distinction' else ''} on day {now.day} and is a"
           " finished drawer, no student any more: no lessons, no curfew, no Circle points. "
           + (f"They keep their bed and their place at table at the college until day {now.bed_until}." if now.bed_until else
              "They have no bed and no place at table there any more; by day they come and go as a guest.")]
    if now.service is not None:
        out.append(f"In the service of {now.service.name}: {now.service.post} ({now.service.place}). In return: {now.service.asks}. Pay, masters and"
                   " what happens there are for the story.")
    for offer in now.offers:
        ends = f" Open until day {offer.until_day}." if offer.until_day else ""
        out.append(f"Letter from {offer.name} ({offer.place}), come on day {offer.day}: it offers {offer.post}. In return: {offer.asks}. It writes because"
                   f" of {offer.why}.{' ' + _paid_for(offer) if offer.claim else ''}{ends}")
    if now.offers:
        out.append("They need not answer; bring a letter up only when the player does or somebody comes for the answer.")
    for offer in now.owed:
        out.append(f"{offer.name[:1].upper()}{offer.name[1:]} paid {rules.format_money(offer.claim)} for the character's place at the academy. They did not"
                   " enter its service; it wants the money back and sends people for it.")
    if now.unasked:
        out.append("No power has written to them.")
    return out
