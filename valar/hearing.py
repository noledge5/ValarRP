"""Hearings before the Rector (decision 343): what the school does about a grave deed it knows of.

A blade drawn on someone, a serious injury or a death by the character's hand calls them before the Rector the next day;
a brawl or a theft only when it happens again. Only what somebody saw is known. The character's own words are the defence
and the die decides, harder the more people saw it: acquitted, on probation or expelled. Whoever is expelled lives on
outside, and someone at the school who speaks for them, amends to the one they hurt or a great deed win a new hearing.
"""

from __future__ import annotations

import json
import sqlite3

import valar.resolve as resolve  # it imports this module too: used only inside the functions
from valar import rules, schedule
from valar.content import Content
from valar.models import (
    AddAppointment, AddCharge, CloseCharges, EnterLocation, NoteOffence, ReopenCharges, SetStanding, Stake,
)
from valar.ui import u

GRAVE = ("death", "weapon", "injury")
LEVELS = ("DIFF-01", "DIFF-02", "DIFF-03", "DIFF-04", "DIFF-05")
BASE = {"death": 4, "weapon": 3, "injury": 2, "brawl": 2, "theft": 2}  # index into LEVELS
MANY_WITNESSES = 3  # besides the one it was done to: nobody can talk it away
REPEAT_DAYS = 28  # a second brawl or theft within this many days is a repetition
PROBATION_DAYS = 28
APPEAL_DAYS = 7  # before that nobody at the school hears of a return
PACKING_MINUTES = 120  # an hour for the trunk, then the last ferry
LOST = ("near_miss", "failure", "fumble")


def standing(conn: sqlite3.Connection, campaign_id: str, player_id: str, day: int) -> str:
    """"student", "probation", "expelled" or "graduate"; a probation ends by itself."""
    row = conn.execute("SELECT standing, until_day FROM standing WHERE campaign_id = ? AND player_id = ?",
                       (campaign_id, player_id)).fetchone()
    if row is None or (row["standing"] == "probation" and row["until_day"] is not None and day > row["until_day"]):
        return "student"
    return row["standing"]


def expelled(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> bool:
    return conn.execute("SELECT 1 FROM standing WHERE campaign_id = ? AND player_id = ? AND standing = 'expelled'",
                        (campaign_id, player_id)).fetchone() is not None


def enrolled(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> bool:
    """A student of the college: neither expelled nor done with school (decision 392)."""
    return conn.execute("SELECT 1 FROM standing WHERE campaign_id = ? AND player_id = ? AND standing IN ('expelled', 'graduate')",
                        (campaign_id, player_id)).fetchone() is None


OUT = ("expelled", "graduate")  # as `standing` says it


def charges(conn: sqlite3.Connection, campaign_id: str, player_id: str, *statuses: str) -> list[sqlite3.Row]:
    marks = ", ".join("?" * len(statuses))
    return conn.execute(f"SELECT * FROM charge WHERE campaign_id = ? AND player_id = ? AND status IN ({marks})"
                        " ORDER BY charge_id", (campaign_id, player_id, *statuses)).fetchall()


def _appointment(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM appointment WHERE campaign_id = ? AND player_id = ? AND kind = 'hearing'"
                        " ORDER BY appointment_id DESC LIMIT 1", (campaign_id, player_id)).fetchone()


def in_session(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> bool:
    """The character stands before the Rector now, and the verdict is not spoken."""
    if content.hearing is None or not charges(conn, campaign_id, player_id, "called", "appeal"):
        return False
    row = _appointment(conn, campaign_id, player_id)
    here = conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?",
                        (campaign_id, player_id)).fetchone()
    # a corner of the hall the story made up is the hall (measured: "the high table" as a place of its own)
    return row is not None and row["status"] == "kept" and here is not None \
        and content.anchor(here["location_id"]) == row["location_id"]


def let_in(conn: sqlite3.Connection, campaign_id: str, player_id: str, day: int) -> bool:
    """On the day of a new hearing the gate is open to someone expelled."""
    row = _appointment(conn, campaign_id, player_id)
    return row is not None and row["day"] == day and bool(charges(conn, campaign_id, player_id, "appeal"))


def _school(conn: sqlite3.Connection, campaign_id: str, content: Content, npc_id: str | None) -> bool:
    if npc_id is None:
        return False
    member = next((m for m in content.cast if m.npc_id == npc_id), None)
    if member is not None:
        return member.role != "townsfolk"
    row = conn.execute("SELECT role FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, npc_id)).fetchone()
    return row is not None and row["role"] is not None


def note_offence(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: NoteOffence, content: Content):
    """What the character did, if the school learns of it: somebody alive saw it, and it was done in the college or to
    one of its people."""
    player = resolve._check_player(conn, campaign_id, player_id)
    if player is None:
        return resolve.Rejected("unknown_player", "There is no such character.")
    if content.hearing is None or not enrolled(conn, campaign_id, player_id) or (
            content.away(player["location_id"]) and not _school(conn, campaign_id, content, action.npc_id)):
        return resolve.Rejected("no_charge", "That is no matter for the school.")
    witnesses = [row[0] for row in conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND location_id = ? AND gone IS NULL ORDER BY npc_id",
        (campaign_id, player["location_id"]))]
    if not witnesses:
        return resolve.Rejected("no_charge", "Nobody saw it.")
    now = resolve._game_minutes(conn, campaign_id)
    day, _ = rules.clock(now, content.start_minute_of_day)
    before = conn.execute("SELECT kind, npc_id, game_minutes FROM charge WHERE campaign_id = ? AND player_id = ?",
                          (campaign_id, player_id)).fetchall()
    if any(row["npc_id"] == action.npc_id and now - row["game_minutes"] < 60
           and (row["kind"] == action.kind or action.kind not in GRAVE) for row in before):
        return resolve.Rejected("no_charge", "That is known already.")
    again = any(now - row["game_minutes"] < REPEAT_DAYS * rules.MINUTES_PER_DAY for row in before)
    called = action.kind in GRAVE or again
    effects: list = [AddCharge(npc_id=action.npc_id, kind=action.kind, text=" ".join(action.text.split()),
                               witnesses=tuple(witnesses), at=now, status="called" if called else "known")]
    if called and not charges(conn, campaign_id, player_id, "called"):
        effects.append(_call(content, day + 1))
    return resolve.Accepted(effects)


def _call(content: Content, day: int) -> AddAppointment:
    hearing = content.hearing
    return AddAppointment(npc_id=hearing.npc_id, location_id=hearing.location_id, day=day,
                          start=schedule.minute_of(hearing.start), what=hearing.what, kind="hearing")


def support(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> int:
    """What speaks for a return: teachers and staff who like the character, amends to those they hurt, a great deed."""
    roles = {m.npc_id: m.role for m in content.cast}
    bonds = {row["npc_id"]: row["attitude"] for row in conn.execute(
        "SELECT b.npc_id, b.attitude FROM npc_bond b JOIN npc n ON n.campaign_id = b.campaign_id AND n.npc_id = b.npc_id"
        " WHERE b.campaign_id = ? AND b.player_id = ? AND n.gone IS NULL", (campaign_id, player_id))}
    points = sum(attitude for npc_id, attitude in bonds.items() if attitude > 0 and roles.get(npc_id) in ("teacher", "staff"))
    hurt = {row["npc_id"] for row in charges(conn, campaign_id, player_id, "expelled", "appeal") if row["npc_id"]}
    if hurt and all(bonds.get(npc_id, -1) >= 0 for npc_id in hurt):
        points += 1
    row = conn.execute("SELECT since_day FROM standing WHERE campaign_id = ? AND player_id = ? AND standing = 'expelled'",
                       (campaign_id, player_id)).fetchone()
    if row is not None and conn.execute("SELECT 1 FROM thread_outcome WHERE campaign_id = ? AND day >= ?",
                                        (campaign_id, row["since_day"])).fetchone():
        points += 2
    return points


def ask_return(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content):
    if content.hearing is None or not expelled(conn, campaign_id, player_id):
        return resolve.Rejected("not_expelled", "The character is not expelled.")
    if charges(conn, campaign_id, player_id, "appeal"):
        return resolve.Rejected("hearing_set", "The day of the new hearing is set already.")
    day, _ = rules.clock(resolve._game_minutes(conn, campaign_id), content.start_minute_of_day)
    since = conn.execute("SELECT since_day FROM standing WHERE campaign_id = ? AND player_id = ?",
                         (campaign_id, player_id)).fetchone()["since_day"]
    if day - since < APPEAL_DAYS:
        return resolve.Rejected("too_soon", f"The Rector hears nothing of it before day {since + APPEAL_DAYS}.")
    if support(conn, campaign_id, player_id, content) < 1:
        return resolve.Rejected("no_advocate", "Nobody at the school speaks for the character, and nothing is made good yet.")
    return resolve.Accepted([ReopenCharges(), _call(content, day + 2)])


def plead(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content):
    """The defence: a roll on the best skill of words, and the verdict each outcome brings."""
    if not in_session(conn, campaign_id, player_id, content):
        return resolve.Rejected("no_hearing", "No hearing is held here now.")
    player = resolve._check_player(conn, campaign_id, player_id)
    hearing = content.hearing
    now = resolve._game_minutes(conn, campaign_id)
    day, _ = rules.clock(now, content.start_minute_of_day)
    skill_id = max(hearing.skills, key=lambda s: resolve.player_bonus(conn, campaign_id, player, s))
    again = (CloseCharges(verdict="expelled"), SetStanding(standing="expelled", day=day))
    if charges(conn, campaign_id, player_id, "appeal"):
        level = 4 - support(conn, campaign_id, player_id, content)
        stakes = [
            Stake(outcomes=("success", "critical_success"), label=u("you are taken back, on probation for {days} days", days=PROBATION_DAYS),
                  effects=(CloseCharges(verdict="probation"), _probation(day))),
            Stake(outcomes=LOST, label=u("you stay expelled"), effects=again),
        ]
        reason = u("Ask the Rector to be taken back")
    else:
        open_ = charges(conn, campaign_id, player_id, "called")
        others = {w for row in open_ for w in json.loads(row["witnesses"])} - {row["npc_id"] for row in open_}
        watched = standing(conn, campaign_id, player_id, day) == "probation"
        grave = any(row["kind"] in GRAVE for row in open_)
        level = max(BASE[row["kind"]] for row in open_) + watched + (len(others) >= MANY_WITNESSES) - (not others)
        out = (*again, EnterLocation(location_id=hearing.outside, arrived_at=now + hearing.minutes + PACKING_MINUTES))
        free = Stake(outcomes=("success", "critical_success") if not grave or not others else ("critical_success",),
                     label=u("you are acquitted"), effects=(CloseCharges(verdict="acquitted"),))
        mild = (CloseCharges(verdict="probation"), _probation(day))
        label = u("you may stay, on probation for {days} days", days=PROBATION_DAYS)
        thrown = u("you are expelled and leave Sturmfels today")
        if grave:
            kept = ("near_miss",) if "success" in free.outcomes else ("success", "near_miss")
            stakes = [free, Stake(outcomes=kept, label=label, effects=mild),
                      Stake(outcomes=("failure", "fumble"), label=thrown, effects=out)]
        elif watched:
            stakes = [free, Stake(outcomes=("near_miss",), label=label, effects=mild),
                      Stake(outcomes=("failure", "fumble"), label=thrown, effects=out)]
        else:
            stakes = [free, Stake(outcomes=LOST, label=label, effects=mild)]
        reason = u("Defend yourself before the Rector")
    return resolve.AwaitingRoll([resolve._open_roll(conn, campaign_id, player, content, skill_id=skill_id,
                                    difficulty=LEVELS[min(max(level, 0), len(LEVELS) - 1)], reason=reason,
                                    minutes=hearing.minutes, on_success=tuple(stakes))])


def _probation(day: int) -> SetStanding:
    return SetStanding(standing="probation", day=day, until_day=day + PROBATION_DAYS)


def judged_away(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, day: int) -> list:
    """The verdict on someone who did not come, or who walked out: nobody spoke for them."""
    if charges(conn, campaign_id, player_id, "appeal"):
        return [CloseCharges(verdict="expelled"), SetStanding(standing="expelled", day=day)]
    open_ = charges(conn, campaign_id, player_id, "called")
    if not open_:
        return []
    if any(row["kind"] in GRAVE for row in open_) or standing(conn, campaign_id, player_id, day) == "probation":
        return [CloseCharges(verdict="expelled"), SetStanding(standing="expelled", day=day)]
    return [CloseCharges(verdict="probation"), _probation(day)]


def state_lines(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, day: int, away: bool) -> list[str]:
    """What the storyteller has to know of it."""
    if content.hearing is None:
        return []
    out = []
    now = standing(conn, campaign_id, player_id, day)
    if now == "probation":
        until = conn.execute("SELECT until_day FROM standing WHERE campaign_id = ? AND player_id = ?",
                             (campaign_id, player_id)).fetchone()[0]
        out.append(f"On probation until day {until}: one more grave deed and the character is likely expelled; those in"
                   " charge watch them.")
    elif now == "expelled":
        why = "; ".join(row["text"] for row in charges(conn, campaign_id, player_id, "expelled", "appeal")[-2:])
        out.append(f"EXPELLED from Sturmfels, for: {why}. The character is no student any more: no lessons, no bed, no meals,"
                   " no Circle points there. They live outside and pay for bed and food; work, trouble and friends are to be"
                   " found in the towns. " + ("" if away else "They may not be here: whoever is in charge and sees them"
                                              " brings them to the ferry. ") +
                   "Someone at the school who speaks for them, amends to the one they hurt or a great deed can win a new"
                   " hearing.")
    called = charges(conn, campaign_id, player_id, "called")
    if called:
        names = {row[0]: row[1] for row in conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (campaign_id,))}
        for row in called:
            saw = [names.get(w, w) for w in json.loads(row["witnesses"])][:6]
            out.append(f"Charge against the character, to be heard by the Rector: {row['text']} (seen by {', '.join(saw)})."
                       " They have been told, or are told now, when and where to appear.")
    return out
