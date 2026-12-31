"""Resolvers: they read the state and return effects. They never write."""

import json
import random
import re
import sqlite3
from dataclasses import dataclass

from valar import approach, bonds, climate, continent, drift, graduation, hearing, places, rules, schedule, table, travel, weeks
from valar.content import CastMember, Content, edges_text

from valar.db import npc_attributes, player_attributes
from valar.models import (
    CONSEQUENCES,
    AskReturn,
    AnswerOffer,
    AskFinal,
    CloseCharges,
    CloseFinal,
    SitFinal,
    NoteOffence,
    Plead,
    Action,
    AddCondition,
    AddDeed,
    AddLore,
    AddWay,
    KeepStory,
    SetStory,
    SetNpcState,
    AddPlace,
    KeepLore,
    NoteCondition,
    NoteDeed,
    NoteState,
    SpreadWord,
    CloseNight,
    AddWord,
    MarkSpread,
    BorrowMoney,
    BuyItem,
    EarnWage,
    PickUp,
    AddDebt,
    ReduceDebt,
    OpenPlace,
    WakePlaces,
    AddFact,
    AddItems,
    AddMoney,
    AddScarcity,
    AddFormula,
    AddAppointment,
    AddMark,
    AddTalk,
    Appoint,
    ChangeThread,
    LoseNpc,
    MoveRealm,
    Decree,
    RepealDecree,
    Abdicate,
    SetNpcGone,
    SetRealms,
    FindNpc,
    SetNpcBack,
    Duel,
    SetDuel,
    SetThreadOutcome,
    AwardPoints,
    GivePoints,
    SetAppointment,
    SetDemerits,
    SneakMove,
    Unlock,
    AdjustAttribute,
    AdjustFormula,
    AdjustSkill,
    AdvanceTime,
    Cast,
    LearnFormula,
    LowerAttribute,
    SetBurn,
    SetCharge,
    AttemptAction,
    CheckResult,
    ClearOpenRoll,
    Contest,
    CreateCampaignPage,
    CreateNpc,
    CreatePage,
    DayChange,
    DifficultyId,
    Effect,
    EnterLocation,
    Examine,
    Gather,
    GiveItem,
    GiveMoney,
    JoinCircle,
    JoinNpc,
    PassTime,
    LetPass,
    Grow,
    Milestone,
    SetMilestone,
    LeaveNpc,
    MoveNpc,
    SetCircle,
    NotePlace,
    ReceiveGift,
    SetFollows,
    RememberNpc,
    GrantAttributePoints,
    LearnKnowledge,
    MarkScarcity,
    MarkSkillScene,
    MeetNpc,
    Move,
    NpcRoll,
    OpenRoll,
    PlayerDay,
    PayMoney,
    RaiseAttribute,
    SetBond,
    AddPlaceMemory,
    RecordFact,
    RejectCode,
    LoseKeepsake,
    RemoveItems,
    Rest,
    Way,
    Wear,
    RollConsequence,
    SetQuestStatus,
    Sleep,
    SubmitQuestItems,
    SubmitRoll,
    Talk,
    FUND,
    Gain,
    DeepenNpc,
    KeepSecret,
    SetDepth,
    SetSecret,
    Stake,
    TakeFromNpc,
    Sentence,
)
from valar.ui import u
from valar.wiki import GameFields, ItemDef, Occurrence, Page, Wiki, default_wiki, slug, with_pages


@dataclass(frozen=True)
class Accepted:
    effects: list[Effect]
    check: CheckResult | None = None


@dataclass(frozen=True)
class AwaitingRoll:
    """The attempt is accepted and has opened an open roll. The action is on hold."""

    effects: list[Effect]


@dataclass(frozen=True)
class Rejected:
    code: RejectCode
    message: str


Resolution = Accepted | AwaitingRoll | Rejected


def resolve(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    player_id: str,
    action: Action,
    content: Content,
    wiki: Wiki | None = None,
) -> Resolution:
    """`wiki` is missing only where the world wiki counts; it is loaded only when an action needs it.

    If time passes midnight, the code adds every change of day (decisions 57 and 101).
    """
    resolution = _resolve(conn, campaign_id, player_id, action, content, wiki)
    if isinstance(resolution, Accepted):
        days = _day_changes(conn, campaign_id, player_id, content, resolution.effects)
        moves = _cast_moves(conn, campaign_id, content, resolution.effects, _talking(conn, campaign_id, player_id, action, resolution.effects),
                            _in_the_act(conn, campaign_id, player_id, action, resolution.effects))
        moves += _own_way(conn, campaign_id, player_id, content, resolution.effects)
        calendar = _calendar(conn, campaign_id, player_id, content, resolution.effects)
        calendar += _marks(conn, campaign_id, player_id, content, resolution.effects, resolution.check)
        calendar += graduation.after(conn, campaign_id, player_id, content, [*resolution.effects, *calendar])  # decision 392
        calendar += _duel_exchange(conn, campaign_id, player_id, content, resolution.check)
        calendar += _duel_left(conn, campaign_id, player_id, content, resolution.effects)
        calendar += _talk(conn, campaign_id, player_id, content, [*resolution.effects, *calendar])
        if days or moves or calendar:
            return Accepted([*resolution.effects, *days, *moves, *calendar], resolution.check)
    return resolution


APPOINTMENT_MINUTES = 60  # how long someone waits (decision 265)
APPOINTMENT_EARLY = 15  # arriving this early counts
MAX_APPOINTMENTS = 6  # open at once
APPOINTMENT_DAYS = 14  # how far ahead


def appointment_minute(day: int, start: int, content: Content) -> int:
    """The game minute an appointment begins."""
    return (day - 1) * rules.MINUTES_PER_DAY + start - content.start_minute_of_day


def _calendar(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content,
              effects: list[Effect]) -> list[Effect]:
    """Demerits and detention, kept and missed appointments (decision 265)."""
    out: list[Effect] = []
    player = conn.execute("SELECT location_id, circle, demerits FROM player WHERE campaign_id = ? AND player_id = ?",
                          (campaign_id, player_id)).fetchone()
    if player is None:
        return out
    now = _game_minutes(conn, campaign_id)
    then = now + sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))
    detention = content.detention
    lost = [e for e in effects if isinstance(e, AwardPoints) and detention is not None and e.points <= -detention.points]
    if lost and schedule.BINDS:  # what a teacher takes for a deed is taken; the code adds no detention to it (404)
        count = player["demerits"] + len(lost)
        if count >= detention.demerits:
            day, _ = rules.clock(then, content.start_minute_of_day)
            out += [SetDemerits(demerits=0),
                    AddAppointment(npc_id=detention.npc_id, location_id=detention.location_id, day=day + 1,
                                   start=schedule.minute_of(detention.start), what=detention.what, kind="detention")]
        else:
            out.append(SetDemerits(demerits=count))
    before = content.anchor(player["location_id"])  # a corner grown off the place is the place (343)
    after = content.anchor(next((e.location_id for e in reversed(effects) if isinstance(e, EnterLocation)), before))
    for row in conn.execute(
        "SELECT appointment_id, npc_id, location_id, day, start, what, kind FROM appointment"
        " WHERE campaign_id = ? AND player_id = ? AND status = 'open'", (campaign_id, player_id)
    ).fetchall():
        begins = appointment_minute(row["day"], row["start"], content)
        ends = begins + APPOINTMENT_MINUTES
        place = content.anchor(row["location_id"])
        on = lambda minute: begins - APPOINTMENT_EARLY <= minute < ends  # noqa: E731
        if (before == place and on(now)) or (after == place and on(then)) or (
                before == place == after and now < begins and then >= ends):
            out.append(SetAppointment(appointment_id=row["appointment_id"], status="kept", what=row["what"]))
        elif then >= ends:
            out.append(SetAppointment(appointment_id=row["appointment_id"], status="missed", what=row["what"]))
            if row["kind"] == "hearing":  # nobody spoke for them (decision 343)
                out += hearing.judged_away(conn, campaign_id, player_id, content, rules.clock(then, content.start_minute_of_day)[0])
            elif row["kind"] == "final":  # decision 392
                out += graduation.missed(rules.clock(then, content.start_minute_of_day)[0])
            elif row["kind"] == "detention" and (not schedule.BINDS or not hearing.enrolled(conn, campaign_id, player_id)):
                pass
            elif row["kind"] == "detention" and detention is not None and player["circle"] in content.circles:
                out.append(AwardPoints(circle_id=player["circle"], points=-2 * detention.points,
                                       reason=u("missed detention")))
            elif row["npc_id"]:
                bond = conn.execute("SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?",
                                    (campaign_id, row["npc_id"], player_id)).fetchone()
                attitude = bond["attitude"] if bond else 0
                out.append(SetBond(npc_id=row["npc_id"], attitude=max(-2, attitude - 1),
                                   text=u("Waited in vain for the character: {what}", what=row["what"])[:200]))
    if after != before and hearing.in_session(conn, campaign_id, player_id, content) and not any(
            isinstance(e, CloseCharges) for e in effects):  # they walked out of the hearing
        out += hearing.judged_away(conn, campaign_id, player_id, content, rules.clock(then, content.start_minute_of_day)[0])
    if after != before and graduation.in_session(conn, campaign_id, player_id, content) and not any(isinstance(e, CloseFinal) for e in effects):
        out += graduation.missed(rules.clock(then, content.start_minute_of_day)[0])  # they left the examiners sitting (392)
    return out


SCORES = {"critical_success": 4, "success": 3, "near_miss": 2, "failure": 1, "fumble": 0}  # decision 266


def _of_the_lesson(entry, check: CheckResult) -> bool:
    """Whether a roll in the room is about what is taught there: the subject's own skill, magic or learning. Whoever talks somebody
    round, reads a face or slips a note in the back row earns no mark for it, good or bad (measured: looking for a boy in Crystal
    Lore, and what they read in his face was the grade, decision 412)."""
    return check.skill_id == entry.skill or check.formula_id is not None or (
        check.skill_id in rules.SKILLS and rules.SKILLS[check.skill_id].group not in ("People", "Mischief"))


def _marks(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, effects: list[Effect],
           check: CheckResult | None) -> list[Effect]:
    """Marks (decision 266): a roll during a class or exam where it is held counts for its subject; being there marks
    the class attended. Only where the timetable binds (404) does a class that ends without them mark them absent, and an exam
    missed score 0."""
    if not content.timetable or not hearing.enrolled(conn, campaign_id, player_id):  # no student, no marks (343, 392)
        return []
    player = conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?",
                          (campaign_id, player_id)).fetchone()
    if player is None:
        return []
    now = _game_minutes(conn, campaign_id)
    then = now + sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))
    before = player["location_id"]
    after = next((e.location_id for e in reversed(effects) if isinstance(e, EnterLocation)), before)
    first, _ = rules.clock(now, content.start_minute_of_day)
    last, _ = rules.clock(then, content.start_minute_of_day)
    present = {(row[0], row[1]) for row in conn.execute(
        "SELECT day, subject FROM mark WHERE campaign_id = ? AND player_id = ? AND kind IN ('present', 'absent', 'exam', 'class')"
        " AND day BETWEEN ? AND ?", (campaign_id, player_id, first, last))}
    present |= {(effect.day, effect.subject) for effect in effects if isinstance(effect, AddMark)}  # weeks that passed at once (393)
    out: list[Effect] = []
    for day in range(first, last + 1):
        for entry in schedule.on_day(content, day):
            if entry.kind not in ("class", "exam"):
                continue
            begins = (day - 1) * rules.MINUTES_PER_DAY + schedule.minute_of(entry.start) - content.start_minute_of_day
            ends = (day - 1) * rules.MINUTES_PER_DAY + schedule.minute_of(entry.end) - content.start_minute_of_day
            name, place = schedule.subject(entry), entry.location_id
            on = lambda minute: begins <= minute < ends  # noqa: E731
            if check is not None and check.die is not None and before == place and on(now) and (entry.kind == "exam" or _of_the_lesson(entry, check)):
                out.append(AddMark(subject=name, day=day, kind=entry.kind, score=SCORES[check.outcome]))
                present.add((day, name))
            there = (before == place and on(now)) or (after == place and on(then)) or (
                before == place == after and now < begins and then >= ends)
            if there and (day, name) not in present:
                out.append(AddMark(subject=name, day=day, kind="present"))
                present.add((day, name))
            elif schedule.BINDS and not there and (day, name) not in present and now < ends <= then:
                out.append(AddMark(subject=name, day=day, kind="exam" if entry.kind == "exam" else "absent"))
                present.add((day, name))
    return out


THREAD_TRUTH_AFTER = 2  # notes on a thread before its truth is in reach (decision 262)
TALK_POINTS = 20  # a gain or loss of this many Circle points at once is talked about (decision 267)


def threads_of(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> dict:
    """The school's questlines, by note subject. The character has none of their own any more (decision 373)."""
    return dict(content.threads)


def _resolve_change_thread(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: ChangeThread,
                           content: Content) -> Resolution:
    """Only a thread the character has found out enough about (decision 267)."""
    if action.thread not in threads_of(conn, campaign_id, player_id, content):
        return Rejected("unknown_thread", "There is no such thread.")
    found = conn.execute("SELECT COUNT(*) FROM fact WHERE campaign_id = ? AND player_id = ? AND subject = ?",
                         (campaign_id, player_id, action.thread)).fetchone()[0]
    if found < THREAD_TRUTH_AFTER:
        return Rejected("truth_unknown", "The character does not know enough about it yet.")
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    return Accepted([SetThreadOutcome(thread=action.thread, day=day, text=action.text),
                     AddTalk(day=day, text=action.text)])


def _circle_named(content: Content, name: str | None) -> str | None:
    """A Circle by id or name, as the story calls it ("Wardstone", "wardstone", "the Wardstone Circle")."""
    if not name:
        return None
    wanted = name.casefold().replace("the ", "").replace(" circle", "").strip()
    return next((key for key, circle in content.circles.items() if wanted in (key, circle.name.casefold())), None)


def _resolve_find_npc(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: FindNpc,
                      content: Content) -> Resolution:
    """A vanished person found again (decision 284), where the character is. The dead stay dead; that a roll was won
    first, the turn checks before it asks."""
    row = conn.execute("SELECT name, gone FROM npc WHERE campaign_id = ? AND npc_id = ?",
                       (campaign_id, action.npc_id)).fetchone()
    if row is None:
        return Rejected("unknown_npc", "There is no such person.")
    if row["gone"] != "vanished":
        return Rejected("not_vanished", "Only someone who vanished can be found again.")
    here = _check_player(conn, campaign_id, player_id)
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    return Accepted([SetNpcBack(npc_id=action.npc_id, location_id=here["location_id"]),
                     AddTalk(day=day, text=f"{row['name']} has been found: {action.why}"[:300])])


def _resolve_lose_npc(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: LoseNpc,
                      content: Content) -> Resolution:
    """Someone dies or vanishes (decision 282): only someone here or of a questline the character is on. That a
    failure came first, the turn checks before it asks."""
    row = conn.execute("SELECT name, location_id, gone FROM npc WHERE campaign_id = ? AND npc_id = ?",
                       (campaign_id, action.npc_id)).fetchone()
    if row is None:
        return Rejected("unknown_npc", "There is no such person.")
    if row["gone"] is not None:
        return Rejected("already_gone", "That person is already gone.")
    here = _check_player(conn, campaign_id, player_id)
    on = {r[0] for r in conn.execute("SELECT DISTINCT subject FROM fact WHERE campaign_id = ? AND player_id = ?",
                                     (campaign_id, player_id))}
    linked = any(action.npc_id in thread.people
                 for key, thread in threads_of(conn, campaign_id, player_id, content).items() if key in on)
    if row["location_id"] != (here["location_id"] if here else None) and not linked:
        return Rejected("not_at_stake", "Only someone here or in a questline the character is on.")
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    said = "is dead" if action.how == "dead" else "has vanished"
    effects = [SetNpcGone(npc_id=action.npc_id, how=action.how, why=action.why),
               AddTalk(day=day, text=f"{row['name']} {said}: {action.why}"[:300])]
    if action.how == "dead":  # whoever ruled a realm leaves it to the next (388)
        world = drift.load(conn, campaign_id)
        after = drift.dies(world, row["name"], day=day, year_days=drift.season_of(content, day)[1],
                           dice=_realm_dice(conn, campaign_id, day, row["name"]))
        if after is not None:
            effects.append(SetRealms(world=drift.effect(world, after), said=tuple(drift.came_of(world, after))))
    return Accepted(effects)


def _realm_dice(conn: sqlite3.Connection, campaign_id: str, day: int, what: str) -> random.Random:
    seed = conn.execute("SELECT seed FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]
    return random.Random(f"valar:{seed}:deed:{day}:{what}")


def _resolve_move_realm(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: MoveRealm,
                        content: Content) -> Resolution:
    """What the character did changes how a realm stands (decision 388). The storyteller says what and for whom; how far it goes
    and what comes of it is reckoned here."""
    here = _check_player(conn, campaign_id, player_id)
    if here is None:
        return Rejected("unknown_player", "There is no such character.")
    world = drift.load(conn, campaign_id)
    if action.realm not in world.rulers or action.other and action.other not in world.rulers:
        return Rejected("unknown_realm", "There is no such realm.")
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    at = drift.home(drift.realm_at(content, here["location_id"]))
    after = drift.deed(world, action, near=at in (action.realm, action.other), day=day, year_days=drift.season_of(content, day)[1],
                       dice=_realm_dice(conn, campaign_id, day, f"{action.realm}:{action.what}:{len(world.deeds)}"))
    if isinstance(after, str):
        return Rejected("no_such_deed", after)
    effects: list[Effect] = [SetRealms(world=drift.effect(world, after), said=tuple(drift.came_of(world, after)))]
    if action.what == "ruler" and action.fate == "dead":  # met in play as a person: then that one is dead too
        row = conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ? AND gone IS NULL AND name = ? COLLATE NOCASE",
                           (campaign_id, world.rulers[action.realm].name)).fetchone()
        if row is not None:
            effects.append(SetNpcGone(npc_id=row["npc_id"], how="dead", why=action.why[:200]))
    return Accepted(effects)


def _resolve_rule(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Decree | RepealDecree | Abdicate,
                  content: Content) -> Resolution:
    """What a character who rules a realm decides for it (decision 391). Only who rules there may; what it does is reckoned."""
    here = conn.execute("SELECT name, location_id FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    if here is None:
        return Rejected("unknown_player", "There is no such character.")
    world = drift.load(conn, campaign_id)
    if action.realm not in drift.ruled_by(world, here["name"]):
        return Rejected("not_the_ruler", "The character does not rule there.")
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    then = {"day": day, "year_days": drift.season_of(content, day)[1],
            "dice": _realm_dice(conn, campaign_id, day, f"{action.realm}:{action.type}:{len(world.deeds)}")}
    if isinstance(action, RepealDecree):
        after = drift.takes_back(world, action.realm, action.number)
    elif isinstance(action, Abdicate):
        after = drift.gives_up(world, action.realm, action.to, **then)
    else:
        if action.other and action.other not in world.rulers:
            return Rejected("unknown_realm", "There is no such realm.")
        near = drift.home(drift.realm_at(content, here["location_id"])) == action.realm
        after = drift.decree(world, action, near=near, **then)
    if isinstance(after, str):
        return Rejected("no_such_decree", after)
    effects: list[Effect] = [SetRealms(world=drift.effect(world, after), said=tuple(drift.came_of(world, after)), decreed=True)]
    if isinstance(action, Decree) and action.helps == "purse":
        effects.append(AddMoney(pennies=action.pennies))
    return Accepted(effects)


def _absent(conn: sqlite3.Connection, campaign_id: str, content: Content, world: drift.World) -> frozenset[str]:
    """The realms whose ruler, a character, lives elsewhere (decision 391)."""
    rows = conn.execute("SELECT name, location_id FROM player WHERE campaign_id = ?", (campaign_id,))
    return frozenset(realm for name, where in rows for realm in drift.ruled_by(world, name)
                     if drift.home(drift.realm_at(content, where)) != realm)


def _talk(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content,
          effects: list[Effect]) -> list[Effect]:
    """The character's deeds others see become talk of the castle (decision 267)."""
    if not content.circles:
        return []
    name = conn.execute("SELECT name FROM player WHERE campaign_id = ? AND player_id = ?",
                        (campaign_id, player_id)).fetchone()
    if name is None:
        return []
    name = name[0]
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    out: list[Effect] = []
    for effect in effects:
        if isinstance(effect, AwardPoints) and abs(effect.points) >= TALK_POINTS and effect.circle_id in content.circles:
            circle = content.circles[effect.circle_id].name
            told = ("{circle} won {points} points because of {name}: {reason}" if effect.points > 0
                    else "{circle} lost {points} points because of {name}: {reason}")
            out.append(AddTalk(day=day, text=u(told, circle=circle, points=abs(effect.points), name=name,
                                               reason=effect.reason)[:300]))
        elif isinstance(effect, AddAppointment) and effect.kind == "detention":
            out.append(AddTalk(day=day, text=u("{name} has earned a detention.", name=name)))
        elif isinstance(effect, SetAppointment) and effect.status == "missed" and (effect.what.startswith("Detention")
                or (content.detention is not None and effect.what == content.detention.what)):
            out.append(AddTalk(day=day, text=f"{name} skipped detention."))
        elif isinstance(effect, AddMark) and effect.kind == "exam" and effect.score in (0, 4):
            word = "did brilliantly in" if effect.score == 4 else "failed"
            out.append(AddTalk(day=day, text=f"{name} {word} the {effect.subject} exam."))
    return out


def _duel_end(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, npc_id: str,
              won: bool, how: str, score: tuple[int, int] = (0, 0)) -> list[Effect]:
    names = dict(conn.execute("SELECT npc_id, name FROM npc WHERE campaign_id = ?", (campaign_id,)).fetchall())
    player = conn.execute("SELECT name FROM player WHERE campaign_id = ? AND player_id = ?",
                          (campaign_id, player_id)).fetchone()[0]
    bond = conn.execute("SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?",
                        (campaign_id, npc_id, player_id)).fetchone()
    day, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    other = names.get(npc_id, npc_id)
    text = f"{player} beat {other} in a duel" if won else f"{other} beat {player} in a duel"
    return [SetDuel(npc_id=npc_id, wins=score[0], losses=score[1], over=True),
            AddTalk(day=day, text=f"{text} ({how})."[:300]),
            SetBond(npc_id=npc_id, attitude=bond["attitude"] if bond else 0,
                    text=("Lost a duel to the character" if won else "Beat the character in a duel")[:200])]


def _resolve_duel(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Duel,
                  content: Content) -> Resolution:
    """A duel begins with someone here; without anyone, the character yields (decision 268)."""
    on = conn.execute("SELECT npc_id, wins, losses FROM duel WHERE campaign_id = ? AND player_id = ?",
                      (campaign_id, player_id)).fetchone()
    if action.npc_id is None:
        if on is None:
            return Rejected("no_duel", "There is no duel to yield.")
        return Accepted(_duel_end(conn, campaign_id, player_id, content, on["npc_id"], False, "the character yielded"))
    if on is not None:
        return Rejected("duel_on", "A duel is already on.")
    player = _check_player(conn, campaign_id, player_id)
    npc = conn.execute("SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ?",
                       (campaign_id, action.npc_id)).fetchone()
    if player is None or npc is None or npc["location_id"] != player["location_id"]:
        return Rejected("not_here", "Only someone here can be challenged.")
    return Accepted([SetDuel(npc_id=action.npc_id)])


NO_BLOW = ("Persuasion", "Deception", "Intimidation", "Insight")  # rolled in a duel, these win no exchange of it (402)
DUEL_PAUSE = 60  # minutes: when this long passes at once, nobody is fighting any more (decision 338)


def _breaks_duel(effects: list[Effect]) -> bool:
    return any(isinstance(effect, EnterLocation) for effect in effects) or DUEL_PAUSE <= sum(
        effect.minutes for effect in effects if isinstance(effect, AdvanceTime))


def _duel_left(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content,
               effects: list[Effect]) -> list[Effect]:
    """Whoever walks away from a duel ends it (measured: it went on after a nap, and a theft won a round, decision 336).
    Before the first exchange nobody has lost anything."""
    if not _breaks_duel(effects):
        return []
    on = conn.execute("SELECT npc_id, wins, losses FROM duel WHERE campaign_id = ? AND player_id = ?",
                      (campaign_id, player_id)).fetchone()
    if on is None or any(isinstance(effect, MoveNpc) and effect.npc_id == on["npc_id"] for effect in effects):
        return []  # the rival comes along: they fight on elsewhere
    if on["wins"] or on["losses"]:
        return _duel_end(conn, campaign_id, player_id, content, on["npc_id"], False, "the character walked away")
    return [SetDuel(npc_id=on["npc_id"], over=True)]


def _duel_exchange(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content,
                   check: CheckResult | None) -> list[Effect]:
    """Every real roll during a duel is an exchange, but for words (402): success or better wins it; two exchanges win the duel."""
    if check is None or check.die is None or check.skill_id in rules.SKILLS and rules.SKILLS[check.skill_id].name in NO_BLOW:
        return []
    on = conn.execute("SELECT npc_id, wins, losses FROM duel WHERE campaign_id = ? AND player_id = ?",
                      (campaign_id, player_id)).fetchone()
    if on is None:
        return []
    won = check.outcome in ("success", "critical_success")
    wins, losses = on["wins"] + won, on["losses"] + (not won)
    if wins >= 2 or losses >= 2:
        return _duel_end(conn, campaign_id, player_id, content, on["npc_id"], wins >= 2, f"{wins} to {losses}",
                         (wins, losses))
    return [SetDuel(npc_id=on["npc_id"], wins=wins, losses=losses)]


def _resolve_appoint(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Appoint,
                     content: Content) -> Resolution:
    if action.location_id not in content.locations:
        return Rejected("unknown_location", "There is no such place.")
    if action.npc_id is not None and conn.execute(
            "SELECT 1 FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)).fetchone() is None:
        return Rejected("unknown_npc", "There is no such person.")
    now = _game_minutes(conn, campaign_id)
    begins = appointment_minute(action.day, action.start, content)
    if begins <= now or begins > now + APPOINTMENT_DAYS * rules.MINUTES_PER_DAY:
        return Rejected("bad_appointment", "An appointment lies ahead, within two weeks.")
    if action.npc_id is not None and conn.execute(  # the same meeting said again (measured: Lene twice at six, 335)
            "SELECT 1 FROM appointment WHERE campaign_id = ? AND player_id = ? AND status = 'open' AND npc_id = ?"
            " AND location_id = ? AND day = ? AND ABS(start - ?) <= 60",
            (campaign_id, player_id, action.npc_id, action.location_id, action.day, action.start)).fetchone() is not None:
        return Rejected("already_agreed", "That is agreed already.")
    count = conn.execute("SELECT COUNT(*) FROM appointment WHERE campaign_id = ? AND player_id = ? AND status = 'open'",
                         (campaign_id, player_id)).fetchone()[0]
    if count >= MAX_APPOINTMENTS:
        return Rejected("bad_appointment", "The character already has enough appointments.")
    return Accepted([AddAppointment(npc_id=action.npc_id, location_id=action.location_id, day=action.day,
                                    start=action.start, what=action.what)])


def met_cast(content: Content, rows) -> tuple[CastMember, ...]:
    """The people met in play who have a role at school (decision 284), as cast the timetable can move."""
    written = {member.npc_id for member in content.cast}
    return tuple(
        CastMember.model_construct(  # from the save, checked when it was written; ids of people met carry hyphens
            npc_id=row["npc_id"], name=row["name"], template=row["template_id"], role=row["role"],
            description=(row["description"] or row["name"])[:300], circle=row["circle"],
            home=row["home"] or row["location_id"])
        for row in rows if row["role"] and row["npc_id"] not in written)


TALK_MINUTES = 15  # so long a talk holds somebody whom nothing calls away


def _talking(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Action, effects: list[Effect]) -> set[str]:
    """Who is in the middle of a talk with the character, who stays where they are: those who speak in the story of this turn or
    of the last (decision 398; measured: five minutes after his last word an opponent was across the lake). Over longer hours only
    those the action names: who sat at the fire with them when the player's words came to the evening (412)."""
    if any(isinstance(effect, EnterLocation) for effect in effects):
        return set()
    if sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime)) > TALK_MINUTES:
        return set(action.talking) if isinstance(action, PassTime) else set()
    last = conn.execute("SELECT narration FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 1",
                        (campaign_id, player_id)).fetchone()
    story = (last["narration"] or "") if last is not None else ""
    named = set(action.talking) if isinstance(action, PassTime) else set()
    return {row["npc_id"] for row in conn.execute(
        "SELECT n.npc_id, n.name FROM npc n JOIN player p ON p.campaign_id = n.campaign_id AND p.location_id = n.location_id"
        " WHERE n.campaign_id = ? AND p.player_id = ?", (campaign_id, player_id)) if row["npc_id"] in named or f"[[{row['name']}]]" in story}


def _in_the_act(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Action, effects: list[Effect]) -> set[str]:
    """Who is part of what the die decides just now: nobody whom the run-up names walks off between the throw and its outcome.
    Measured: whoever was goaded into a duel was in the next hall when he took it up, and a beaten one lay in the sand of one
    room and stood in another (decision 402)."""
    if not isinstance(action, SubmitRoll) or any(isinstance(effect, EnterLocation) for effect in effects) \
            or sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime)) > TALK_MINUTES:
        return set()
    last = conn.execute("SELECT player_input, narration FROM exchange WHERE campaign_id = ? AND player_id = ? ORDER BY exchange_id DESC LIMIT 1",
                        (campaign_id, player_id)).fetchone()
    told = f"{last['player_input']}\n{last['narration'] or ''}" if last is not None else ""
    opened = conn.execute("SELECT npc_roll_json FROM open_roll WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
    against = json.loads(opened[0])["npc_id"] if opened is not None and opened[0] else None
    return {row["npc_id"] for row in conn.execute(
        "SELECT n.npc_id, n.name FROM npc n JOIN player p ON p.campaign_id = n.campaign_id AND p.location_id = n.location_id"
        " WHERE n.campaign_id = ? AND p.player_id = ?", (campaign_id, player_id))
        if row["npc_id"] == against or any(re.search(rf"\b{re.escape(part)}\b", told) for part in table.name_parts(row["name"]))}


def _cast_moves(conn: sqlite3.Connection, campaign_id: str, content: Content, effects: list[Effect],
                talking: set[str] | frozenset[str] = frozenset(), busy: set[str] | frozenset[str] = frozenset()) -> list[MoveNpc]:
    """When time passes, the written cast goes where the timetable puts them (decision 254). Companions stay along, and so does who is
    talking with the character: no bell ends a talk (404; before, a lesson, a meal or the curfew did, 398), only an appointment.
    `busy` stay whatever calls."""
    minutes = sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))
    if not minutes or not (content.cast or content.template_roles):
        return []
    now = conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]
    day, minute = rules.clock(now + minutes, content.start_minute_of_day)
    rows = {
        row["npc_id"]: row
        for row in conn.execute("SELECT npc_id, template_id, name, description, location_id, follows, gone, role, home,"
                                " circle FROM npc WHERE campaign_id = ?", (campaign_id,))
    }
    moved_along = {effect.npc_id for effect in effects if isinstance(effect, MoveNpc)} | busy
    if not _breaks_duel(effects):  # nobody leaves a duel for a lesson (decision 338)
        moved_along |= {row["npc_id"] for row in conn.execute("SELECT npc_id FROM duel WHERE campaign_id = ?", (campaign_id,))}
    meeting = {  # decision 265: whoever has an appointment with the character waits there
        row["npc_id"]: row["location_id"]
        for row in conn.execute("SELECT npc_id, location_id, day, start FROM appointment WHERE campaign_id = ?"
                                " AND status = 'open' AND npc_id IS NOT NULL", (campaign_id,))
        if appointment_minute(row["day"], row["start"], content) - APPOINTMENT_EARLY <= now + minutes
        < appointment_minute(row["day"], row["start"], content) + APPOINTMENT_MINUTES
    }
    if content.hearing is not None and content.hearing.npc_id in meeting \
            and meeting[content.hearing.npc_id] == content.hearing.location_id:  # those it was done to are heard too (343)
        for row in conn.execute("SELECT npc_id FROM charge WHERE campaign_id = ? AND npc_id IS NOT NULL"
                                " AND status IN ('called', 'appeal')", (campaign_id,)):
            meeting.setdefault(row["npc_id"], content.hearing.location_id)
    if content.final is not None and meeting.get(content.final.npc_id) == content.final.location_id and conn.execute(
            "SELECT 1 FROM appointment WHERE campaign_id = ? AND status = 'open' AND kind = 'final' AND day = ?", (campaign_id, day)).fetchone():
        for member in content.cast:  # all teachers examine (392)
            if member.role == "teacher":
                meeting.setdefault(member.npc_id, content.final.location_id)
    moves = []
    for member in content.cast + met_cast(content, rows.values()):
        row = rows.get(member.npc_id)
        if row is None or row["follows"] is not None or row["gone"] is not None or member.npc_id in moved_along:
            continue
        target = meeting.get(member.npc_id) or schedule.where(content, member, day, minute)
        if member.npc_id in talking and member.npc_id not in meeting and not (schedule.BINDS and (
                schedule.curfew(content, minute) or schedule.called(content, member, day, minute) is not None)):
            continue
        if target != row["location_id"]:
            moves.append(MoveNpc(npc_id=member.npc_id, location_id=target))
    return moves


def _own_way(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, effects: list[Effect]) -> list[SetFollows]:
    """Whoever came along to where their own day has them now is there for that: they have arrived and are nobody's shadow
    (decision 397; measured: asked along at the landing, a classmate stuck to the character's side all through the feast)."""
    minutes = sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))
    if not minutes or not content.cast:
        return []
    now = conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]
    was = conn.execute("SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]
    place = next((effect.location_id for effect in reversed(effects) if isinstance(effect, EnterLocation)), was)
    before, after = (rules.clock(minute, content.start_minute_of_day) for minute in (now, now + minutes))
    company = {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ? AND follows = ? AND gone IS NULL", (campaign_id, player_id))}
    settled = {effect.npc_id for effect in effects if isinstance(effect, SetFollows)}
    return [SetFollows(npc_id=member.npc_id, follows=False) for member in content.cast
            if member.npc_id in company - settled and schedule.called(content, member, *after) == place
            and not (was == place and schedule.called(content, member, *before) == place)]


def places_after(conn: sqlite3.Connection, campaign_id: str, content: Content, minutes: int) -> dict[str, str]:
    """Where everyone who can be met is once `minutes` have passed: who is there when the character arrives (328)."""
    places = {row["npc_id"]: row["location_id"] for row in conn.execute(
        "SELECT npc_id, location_id FROM npc WHERE campaign_id = ? AND gone IS NULL", (campaign_id,))}
    if minutes:
        places |= {move.npc_id: move.location_id for move in _cast_moves(
            conn, campaign_id, content, [AdvanceTime(minutes=minutes)]) if move.npc_id in places}
    return places


def _resolve(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: Action,
    content: Content,
    wiki: Wiki | None,
) -> Resolution:
    open_roll = conn.execute(
        "SELECT player_id, skill_id, dc, bonus, ticks_on_success, minutes, scene, on_success_json, npc_roll_json, cast_json"
        " FROM open_roll WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchone()
    if isinstance(action, SubmitRoll):
        return _resolve_submit_roll(conn, campaign_id, player_id, action, open_roll, content)
    if open_roll is not None:
        return Rejected("roll_pending", "A check is open. Roll first.")
    match action:
        case SubmitQuestItems():
            return _resolve_submit_quest_items(conn, campaign_id, player_id, action, content)
        case AttemptAction():
            return _resolve_attempt(conn, campaign_id, player_id, action, content, wiki)
        case Move():
            return _resolve_move(conn, campaign_id, player_id, action, content)
        case SneakMove():
            return _resolve_move(conn, campaign_id, player_id, Move(destination_id=action.destination_id), content,
                                 unseen=True)
        case Examine():
            world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
            return _resolve_examine(conn, campaign_id, player_id, action, content, world)
        case Gather():
            world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
            return _resolve_gather(conn, campaign_id, player_id, action, content, world)
        case MeetNpc():
            return _resolve_meet_npc(conn, campaign_id, player_id, action, content, wiki or default_wiki())
        case Talk():
            return _resolve_talk(conn, campaign_id, player_id, action, content)
        case Contest():
            return _resolve_contest(conn, campaign_id, player_id, action, content, wiki)
        case Sleep():
            return _resolve_sleep(conn, campaign_id, player_id, content)
        case MarkScarcity():
            world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
            return _resolve_mark_scarcity(conn, campaign_id, player_id, action, content, world)
        case RecordFact():
            return _resolve_record_fact(conn, campaign_id, player_id, action)
        case CreatePage():
            world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
            return _resolve_create_page(conn, campaign_id, player_id, action, content, world)
        case RaiseAttribute():
            return _resolve_raise_attribute(conn, campaign_id, player_id, action)
        case GiveMoney():
            return _resolve_give_money(conn, campaign_id, player_id, action)
        case RememberNpc():
            return _resolve_remember_npc(conn, campaign_id, player_id, action)
        case NotePlace():
            return _resolve_note_place(conn, campaign_id, player_id, action)
        case JoinNpc() | LeaveNpc():
            return _resolve_follow(conn, campaign_id, player_id, action)
        case JoinCircle():
            return _resolve_join_circle(conn, campaign_id, player_id, action, content)
        case LearnFormula():
            return _resolve_learn_formula(conn, campaign_id, player_id, action, content)
        case GivePoints():
            return _resolve_give_points(conn, campaign_id, player_id, action, content)
        case Appoint():  # decision 265
            return _resolve_appoint(conn, campaign_id, player_id, action, content)
        case Duel():  # decision 268
            return _resolve_duel(conn, campaign_id, player_id, action, content)
        case ChangeThread():  # decision 267
            return _resolve_change_thread(conn, campaign_id, player_id, action, content)
        case LoseNpc():  # decision 282
            return _resolve_lose_npc(conn, campaign_id, player_id, action, content)
        case MoveRealm():  # decision 388
            return _resolve_move_realm(conn, campaign_id, player_id, action, content)
        case Decree() | RepealDecree() | Abdicate():  # decision 391
            return _resolve_rule(conn, campaign_id, player_id, action, content)
        case FindNpc():  # decision 284
            return _resolve_find_npc(conn, campaign_id, player_id, action, content)
        case LetPass():  # decision 393
            return weeks.pass_by(conn, campaign_id, player_id, action, content)
        case Grow():  # decision 400
            return _resolve_grow(conn, campaign_id, player_id, action, content)
        case Milestone():
            return _resolve_milestone(conn, campaign_id, player_id, action)
        case PassTime():
            if _check_player(conn, campaign_id, player_id) is None:
                return Rejected("unknown_player", "There is no such character.")
            return Accepted([AdvanceTime(minutes=action.minutes)])
        case ReceiveGift():
            return _resolve_receive_gift(conn, campaign_id, player_id, action, wiki)
        case EarnWage():  # decision 360
            return _resolve_earn(conn, campaign_id, player_id, action, content, wiki)
        case PickUp():  # decision 348
            words = set(re.findall(r"\w+", action.item.casefold()))
            if any(price.pennies > action.worth and re.findall(r"\w+", re.split(r",|\bof\b|\bfor\b", price.what)[0].casefold())[-1] in words for price in content.prices):
                return Rejected("nothing_to_give", f"{action.item} is no trifle.")  # no horse for a kind word (394)
            ware = _ware(conn, campaign_id, Gain(kind="ware", source=FUND, item=action.item, pennies=action.worth), action.worth,
                         "picked up" if action.worth == 1 else "given", wiki)
            return Accepted(list(ware[1])) if ware else Rejected("nothing_to_give", f"{action.item} is no trifle.")
        case BuyItem():  # decision 335
            return _resolve_buy(conn, campaign_id, player_id, action, wiki)
        case GiveItem():
            return _resolve_give_item(conn, campaign_id, player_id, action)
        case KeepSecret():
            return _resolve_keep_secret(conn, campaign_id, action)
        case DeepenNpc():  # decision 372
            return _resolve_deepen_npc(conn, campaign_id, action)
        case OpenPlace():  # decision 289
            return _resolve_open_place(conn, campaign_id, player_id, action, content)
        case WakePlaces():  # decision 382
            return _resolve_wake(conn, campaign_id, player_id, action, content)
        case KeepLore():  # decision 289
            return _resolve_keep_lore(conn, campaign_id, player_id, action)
        case KeepStory():  # decision 361
            return _resolve_keep_story(conn, campaign_id, player_id, action, content)
        case NoteCondition():  # decision 294
            return _resolve_note_condition(conn, campaign_id, player_id, action)
        case NoteState():
            return _resolve_note_state(conn, campaign_id, player_id, action)
        case NoteOffence():  # decision 343
            return hearing.note_offence(conn, campaign_id, player_id, action, content)
        case Plead():
            return hearing.plead(conn, campaign_id, player_id, content)
        case AskReturn():
            return hearing.ask_return(conn, campaign_id, player_id, content)
        case AskFinal():  # decision 392
            return graduation.ask(conn, campaign_id, player_id, content)
        case SitFinal():
            return graduation.sit(conn, campaign_id, player_id, action, content)
        case AnswerOffer():
            return graduation.answer(conn, campaign_id, player_id, action, content)
        case NoteDeed():
            return _resolve_note_deed(conn, campaign_id, player_id, action)
        case SpreadWord():  # decision 295
            return _resolve_spread_word(conn, campaign_id, player_id, action, content)
        case CloseNight():
            return Accepted([MarkSpread(upto_deed=action.upto_deed, pressed=action.pressed, away=action.away)])
        case BorrowMoney():  # decision 297
            return _resolve_borrow(conn, campaign_id, player_id, action, content)
        case Sentence():  # decision 298
            return _resolve_sentence(conn, campaign_id, player_id, action, content)
        case _:
            raise TypeError(f"No resolver for action {type(action).__name__}")


def _resolve_submit_quest_items(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: SubmitQuestItems,
    content: Content,
) -> Resolution:
    quest = content.quests.get(action.quest_id)
    if quest is None:
        return Rejected("unknown_quest", "There is no such quest.")

    player = conn.execute(
        "SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchone()
    if player is None:
        return Rejected("unknown_player", "There is no such character.")

    state = conn.execute(
        "SELECT status FROM quest_state WHERE campaign_id = ? AND player_id = ? AND quest_id = ?",
        (campaign_id, player_id, quest.quest_id),
    ).fetchone()
    if state is None or state["status"] != "active":
        return Rejected("quest_not_active", "This quest is not active.")

    if player["location_id"] != quest.turn_in_location_id:
        return Rejected("wrong_location", "The quest cannot be turned in here.")

    owned = conn.execute(
        "SELECT quantity FROM inventory WHERE campaign_id = ? AND player_id = ? AND item_id = ?",
        (campaign_id, player_id, quest.item_id),
    ).fetchone()
    if owned is None or owned["quantity"] < quest.quantity:
        return Rejected("not_enough_items", "Items for the quest are missing.")

    return Accepted(
        [
            RemoveItems(item_id=quest.item_id, quantity=quest.quantity),
            AddMoney(pennies=quest.reward_pennies),
            SetQuestStatus(quest_id=quest.quest_id, status="completed"),
            AdvanceTime(minutes=content.action_minutes[action.type]),
        ]
    )


def _game_minutes(conn: sqlite3.Connection, campaign_id: str) -> int:
    return conn.execute(
        "SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)
    ).fetchone()["game_minutes"]



def _resolve_move(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Move, content: Content, *, unseen: bool = False
) -> Resolution:
    player = conn.execute(
        "SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchone()
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.destination_id not in content.locations:
        return Rejected("unknown_location", "There is no such place.")
    if action.destination_id == player["location_id"]:
        return Rejected("already_there", "The character is already there.")
    here_id = player["location_id"]
    if content.route_between(here_id, action.destination_id) is None and not rules.MULTI_HOP_MOVES:
        return Rejected("not_connected", "No way leads straight there from here.")
    # The weather of the day of departure lengthens the journey (decision 101).
    outside = content.away(action.destination_id) or content.away(here_id) or not content.grounds  # not from hall to hall
    weather = _weather_today(conn, campaign_id, content, here_id).travel if outside or action.way == "broom" else 1.0
    journey = travel.plan(content, here_id, action.destination_id, action.way, weather)  # decision 376: with its nights
    if journey is None:
        return Rejected("not_connected", f"No way leads there {travel.NAMES[action.way]}.")
    minutes, camps, last_leg = journey.minutes, journey.camps, journey.last_leg
    if outside and action.told is not None:  # the storyteller tells the journey; the map keeps it honest (decision 378)
        minutes = travel.settled(journey, action.told)
        camps = minutes // rules.MINUTES_PER_DAY
    if outside and camps and journey.afloat <= rules.MINUTES_PER_DAY // 2:  # a ship makes land when it does
        minutes = travel.by_day(minutes, rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)[1])
        camps = max(1, minutes // rules.MINUTES_PER_DAY)
    last_leg = min(last_leg, minutes)

    # Arriving begins a new scene (decision 53).
    arrived_at = _game_minutes(conn, campaign_id) + minutes
    guarded = _guarded_move(conn, campaign_id, player_id, action.destination_id, minutes, arrived_at, content,
                            unseen=unseen)
    if guarded is not None:  # a lock or the curfew patrol stands between (decision 256)
        return guarded
    # decision 298: the ferry and the toll are paid on the way; without the money the way is closed
    fare = 0 if getattr(action, "free", False) else journey.fare
    money = conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
                         (campaign_id, player_id)).fetchone()[0]
    if fare > money:
        return Rejected("no_fare", f"The way costs {rules.format_money(fare)} (ferry or toll); the character has"
                                   f" {rules.format_money(money)}.")
    # Companions come along (decision 252).
    companions = conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND (follows = ? OR npc_id IS ?) AND location_id = ? ORDER BY npc_id",
        (campaign_id, player_id, getattr(action, "along", None), player["location_id"]),
    ).fetchall()
    return Accepted(
        [
            *([PayMoney(pennies=fare)] if fare else []),
            AdvanceTime(minutes=minutes),
            *([Rest(debt=0, awake_since=arrived_at - last_leg)] if camps else []),
            EnterLocation(location_id=action.destination_id, arrived_at=arrived_at),
            *(MoveNpc(npc_id=row["npc_id"], location_id=action.destination_id) for row in companions),
        ]
    )


def _resolve_attempt(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: AttemptAction,
    content: Content,
    wiki: Wiki | None = None,
) -> Resolution:
    if action.skill_id not in rules.SKILLS:
        return Rejected("unknown_skill", "There is no such skill.")
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    difficulty, extra, cast = _magic(conn, campaign_id, player, action)
    stake = _stake(conn, campaign_id, player, action, difficulty, None, wiki)

    def opened(difficulty: DifficultyId) -> OpenRoll:
        return _open_roll(conn, campaign_id, player, content, skill_id=action.skill_id, difficulty=difficulty, reason=action.reason,
                          minutes=rules.ATTEMPT_MINUTES[action.duration], on_success=stake, extra_bonus=extra, cast=cast)

    roll = opened(difficulty)
    if action.practice and roll.dc - roll.bonus <= rules.ROUTINE_NEEDED:  # an exercise is never routine (decision 400)
        roll = opened(rules.practice_difficulty(roll.bonus))
    if roll.dc - roll.bonus <= rules.ROUTINE_NEEDED:
        # Routine is not rolled (decision 252): it succeeds, without ticks, and takes its time.
        won = [effect for part in stake if "success" in part.outcomes for effect in part.effects]
        drawn = _cast_effects(conn, campaign_id, player, cast, content, gained=0) if cast else []
        check = CheckResult(die=None, bonus=roll.bonus, total=None, dc=roll.dc, outcome="success", ticks=0, skill_points=0,
                            drawn=cast.cost if cast else 0)
        return Accepted([*won, *drawn, AdvanceTime(minutes=roll.minutes)], check)
    return AwaitingRoll([roll])


# --- Magic (decision 255) ---


def known_formulas(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> dict[str, sqlite3.Row]:
    rows = conn.execute(
        "SELECT formula_id, mastery, ticks FROM player_formula WHERE campaign_id = ? AND player_id = ? ORDER BY formula_id",
        (campaign_id, player_id),
    ).fetchall()
    return {row["formula_id"]: row for row in rows}


def teachable_formulas(content: Content, location_id: str, game_minutes: int) -> tuple[str, ...]:
    """Formulas a lesson going on here now teaches, then those a book here teaches."""
    day, minute = rules.clock(game_minutes, content.start_minute_of_day)
    found = [f for entry in schedule.active(content, day, minute) if entry.location_id == location_id for f in entry.teaches]
    found += [key for key, formula in rules.FORMULAS.items() if location_id in formula.books]
    return tuple(dict.fromkeys(f for f in found if f in rules.FORMULAS))


def _magic(
    conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, action: AttemptAction
) -> tuple[DifficultyId, int, Cast | None]:
    """Difficulty, extra bonus and cast of a check (decision 255). An effect skill draws charge: a known formula of
    that effect adds its mastery and costs its charge; without one the character draws raw, one step harder and at
    the raw cost."""
    if not rules.effect_skill(action.skill_id):
        return action.difficulty, 0, None
    campaign = conn.execute("SELECT seed, revision FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    die = rules.turn_rng(campaign["seed"], campaign["revision"] + 255).randint(1, 20)
    formula = rules.FORMULAS.get(action.formula_id or "")
    known = known_formulas(conn, campaign_id, player["player_id"])
    if formula is not None and formula.effect == action.skill_id and action.formula_id in known:
        mastery = known[action.formula_id]["mastery"]
        return action.difficulty, rules.formula_bonus(mastery), Cast(formula_id=action.formula_id, cost=formula.cost, burn_die=die)
    return rules.harder(action.difficulty), 0, Cast(cost=rules.MAGIC.raw_cost, burn_die=die)


def _cast_effects(
    conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, cast: Cast, content: Content, *, gained: int
) -> list[Effect]:
    """What a cast does to the caster, whatever the outcome: charge drawn, a storm-burn when overdrawn; a success
    with ticks also trains the formula."""
    now = _game_minutes(conn, campaign_id)
    attributes = player_attributes(conn, campaign_id, player["player_id"])
    cap = rules.charge_cap(attributes)
    current = rules.charge_now(player["charge"], player["charge_at"], now, cap)
    effects: list[Effect] = [SetCharge(charge=max(0, current - cast.cost), at=now)]
    over = cast.cost - current
    if over > 0:
        magic = rules.MAGIC
        row = rules.burn_row(rules.burn_total(cast.burn_die, over, attributes))
        if row is None:
            effects.append(SetBurn(malus=player["burn"], label="held it: overdrawn, but no burn"))
        else:
            effects.append(SetBurn(malus=max(player["burn"], row.malus), marks=int(row.mark), label=f"{row.name}: {row.text}"))
            effects += [LowerAttribute(attribute=a, points=n) for a, n in row.lose.items()]
            if row.collapse and magic.collapse_location in content.locations:
                arrive = now + magic.collapse_minutes
                if player["location_id"] != magic.collapse_location:
                    effects.append(EnterLocation(location_id=magic.collapse_location, arrived_at=arrive))
                if magic.collapse_minutes:
                    effects.append(AdvanceTime(minutes=magic.collapse_minutes))
    effects += _formula_growth(conn, campaign_id, player["player_id"], cast.formula_id, gained)
    return effects


def _formula_growth(conn: sqlite3.Connection, campaign_id: str, player_id: str, formula_id: str | None, gained: int) -> list[Effect]:
    """What a cast teaches of its formula: the same as of the skill."""
    row = known_formulas(conn, campaign_id, player_id).get(formula_id) if formula_id and gained else None
    if row is None:
        return []
    mastery, new_ticks, points = rules.add_ticks(row["mastery"], row["ticks"], gained)
    if not points and new_ticks == row["ticks"]:
        return []
    return [AdjustFormula(formula_id=formula_id, points=points, ticks=new_ticks - row["ticks"], mastery=mastery)]


# --- The Circle Cup, locks and the curfew patrol (decision 256) ---

POINTS_PER_CHANGE = 20  # a teacher's award or penalty, at most
SUCCEEDED = ("success", "critical_success")
CAUGHT = ("near_miss", "failure", "fumble")


def cup(conn: sqlite3.Connection, campaign_id: str, content: Content) -> list[tuple[str, int]]:
    """The Circle Cup standings, highest first."""
    rows = dict(conn.execute("SELECT circle_id, points FROM circle_points WHERE campaign_id = ?", (campaign_id,)).fetchall())
    return sorted(((c.name, rows.get(key, 0)) for key, c in content.circles.items()), key=lambda item: (-item[1], item[0]))


def _resolve_give_points(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: GivePoints, content: Content
) -> Resolution:
    player = conn.execute("SELECT location_id, circle FROM player WHERE campaign_id = ? AND player_id = ?",
                          (campaign_id, player_id)).fetchone()
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if player["circle"] not in content.circles:
        return Rejected("unknown_circle", "The character belongs to no Circle yet.")
    if not hearing.enrolled(conn, campaign_id, player_id):
        return Rejected("not_a_student", "The character is no student any more; nobody gives or takes their points.")
    member = next((m for m in content.cast if m.npc_id == action.npc_id and m.role in ("teacher", "staff")), None)
    here = conn.execute("SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ?",
                        (campaign_id, action.npc_id)).fetchone()
    if member is None or here is None or here["location_id"] != player["location_id"]:
        return Rejected("no_teacher_here", "Only a teacher or prefect who is here gives or takes points.")
    points = max(-POINTS_PER_CHANGE, min(POINTS_PER_CHANGE, action.points))
    if not points:
        return Accepted([])
    return Accepted([AwardPoints(circle_id=player["circle"], points=points, reason=f"{action.reason} ({member.name})")])


def _guarded_move(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, destination: str, minutes: int, arrived_at: int,
    content: Content, *, unseen: bool = False,
) -> Resolution | None:
    """A move into a locked place, or one during curfew that does not end in the character's own common room (only where the
    timetable binds, 404), is a roll: a lock on the best of its skills, the patrol on stealth. Caught by the patrol costs Circle points and ends in
    the common room."""
    player = _check_player(conn, campaign_id, player_id)
    circle_id = conn.execute("SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?",
                             (campaign_id, player_id)).fetchone()["circle"]
    # decision 289: a place grown in play lies behind the written place it hangs off; within one written place and
    # the places off it there is neither a lock nor a corridor to cross
    within = content.anchor(player["location_id"]) == content.anchor(destination)
    gate = destination if within else content.anchor(destination)
    target = content.locations[gate]
    lock = target.lock if target.lock is not None and not within and conn.execute(
        "SELECT 1 FROM unlocked WHERE campaign_id = ? AND location_id = ?", (campaign_id, gate)
    ).fetchone() is None else None
    now = _game_minutes(conn, campaign_id)
    today, minute = rules.clock(now, content.start_minute_of_day)
    circle = content.circles.get(circle_id or "")
    out = hearing.expelled(conn, campaign_id, player_id)  # decision 343: the gate is closed to them, by day too
    if out and content.patrol is not None and not content.away(destination) and not within and not unseen \
            and content.anchor(destination) != content.hearing.gate and not hearing.let_in(conn, campaign_id, player_id, today):
        place = content.locations[destination].name
        back = content.locations[content.hearing.outside].name
        roll = _open_roll(conn, campaign_id, player, content, skill_id=content.patrol.skill,
                          difficulty=content.patrol.difficulty, reason=u("Slip into {place} unseen", place=place),
                          minutes=minutes, on_success=(
                              Stake(outcomes=SUCCEEDED, effects=(EnterLocation(location_id=destination, arrived_at=arrived_at),),
                                    label=u("you reach {place} unseen", place=place)),
                              Stake(outcomes=CAUGHT, effects=(EnterLocation(location_id=content.hearing.outside,
                                                                            arrived_at=arrived_at),),
                                    label=u("you are caught and put on the ferry to {place}", place=back))))
        return AwaitingRoll([roll])
    if out or not hearing.enrolled(conn, campaign_id, player_id):
        circle = None  # no patrol for someone with no bed here, no curfew for whoever is done with school (392)
    patrol = content.patrol if (schedule.BINDS and content.patrol is not None and circle is not None and schedule.curfew(content, minute)
                                and content.anchor(destination) != circle.common_room and not within
                                and not unseen
                                # decision 298: the patrol walks the college, not the towns
                                and not (content.away(player["location_id"]) and content.away(destination))) else None
    if lock is None and patrol is None:
        return None
    enter = EnterLocation(location_id=destination, arrived_at=arrived_at)
    if lock is not None:
        skill_id = max(lock.skills, key=lambda s: player_bonus(conn, campaign_id, player, s))
        difficulty, reason = lock.difficulty, u("Get past {lock}", lock=lock.text)
        won: tuple = (Unlock(location_id=gate), enter)
        label = u("you get into {place}, and the way stays open", place=target.name)
    else:
        skill_id, difficulty = patrol.skill, patrol.difficulty
        place = content.locations[destination].name
        reason, won, label = u("Slip through the dark corridors to {place} after curfew", place=place), (enter,), u(
            "you reach {place} unseen", place=place)
    stakes = [Stake(outcomes=SUCCEEDED, effects=won, label=label)]
    if patrol is not None:
        caught = (EnterLocation(location_id=circle.common_room, arrived_at=arrived_at),
                  AwardPoints(circle_id=circle.circle_id, points=-patrol.points, reason=u("out after curfew, caught by {who}", who=patrol.by)))
        stakes.append(Stake(outcomes=CAUGHT, effects=caught,
                            label=u("{who} catches you: −{points} points for {circle}, back to bed", who=patrol.by,
                                    points=patrol.points, circle=circle.name)))
    roll = _open_roll(conn, campaign_id, player, content, skill_id=skill_id, difficulty=difficulty, reason=reason,
                      minutes=minutes, on_success=tuple(stakes))
    if roll.dc - roll.bonus <= rules.ROUTINE_NEEDED:
        check = CheckResult(die=None, bonus=roll.bonus, total=None, dc=roll.dc, outcome="success", ticks=0, skill_points=0)
        return Accepted([AdvanceTime(minutes=minutes), *won], check)
    return AwaitingRoll([roll])


def _resolve_learn_formula(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: LearnFormula, content: Content
) -> Resolution:
    if action.formula_id not in rules.FORMULAS:
        return Rejected("unknown_formula", "There is no such formula.")
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.formula_id in known_formulas(conn, campaign_id, player_id):
        return Rejected("formula_known", "The character already knows this formula.")
    if action.formula_id not in teachable_formulas(content, player["location_id"], _game_minutes(conn, campaign_id)):
        return Rejected("not_taught_here", "No lesson and no book here teaches it now.")
    return Accepted([AddFormula(formula_id=action.formula_id, mastery=rules.MAGIC.learned_mastery)])


def _stake(
    conn: sqlite3.Connection,
    campaign_id: str,
    player: sqlite3.Row,
    action: AttemptAction | Contest,
    difficulty: DifficultyId,
    against: str | None,
    wiki: Wiki | None,
) -> tuple[Stake, ...]:
    """The stake of a roll by the world laws source and scale (decisions 196 and 231). The model proposes
    freely; the code trims to what is credible instead of rejecting: at most what the NPC here has in their purse, and
    at most the tier's upper limit, exactly that without a number from the model. A failure costs half if the
    model names a loss. An unknown source or an empty purse drops only the win."""
    cap = rules.STAKE_CAP[difficulty]
    stakes: list[Stake] = []
    value, giver = 0, None
    gain = action.gain if action.gain is not None and action.gain.kind != "nichts" else None
    if gain is not None:
        purse, label = cap, "in wages" if gain.wage else "as a find"
        if gain.source != FUND:
            npc = conn.execute(
                "SELECT name, location_id, money_pennies FROM npc WHERE campaign_id = ? AND npc_id = ?",
                (campaign_id, gain.source),
            ).fetchone()
            purse = npc["money_pennies"] if npc is not None and npc["location_id"] == player["location_id"] else 0
            giver, label = (gain.source, f"from {npc['name']}") if purse else (None, "")
        value = min(gain.pennies or cap, cap, purse)
        if value and (gain.kind == "geld" or not gain.item):
            taken = (TakeFromNpc(npc_id=giver, pennies=value),) if giver else ()
            stakes.append(Stake(outcomes=("success", "critical_success"), effects=(AddMoney(pennies=value), *taken),
                                label=f"{rules.format_money(value)} {label}"))
            extra = min(value, purse - value) if giver else value
            if extra:
                taken = (TakeFromNpc(npc_id=giver, pennies=extra),) if giver else ()
                stakes.append(Stake(outcomes=("critical_success",), effects=(AddMoney(pennies=extra), *taken),
                                    label=rules.format_money(extra)))
        elif value:
            ware = _ware(conn, campaign_id, gain, value, action.reason, wiki)
            if ware is None:
                value = 0
            else:
                value, effects = ware
                taken = (TakeFromNpc(npc_id=giver, pennies=value),) if giver else ()
                stakes.append(Stake(outcomes=("success", "critical_success"), effects=(*effects, *taken),
                                    label=f"{gain.item} (worth {rules.format_money(value)}) {label}"))
    money = conn.execute(
        "SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player["player_id"])
    ).fetchone()["money_pennies"]
    loss = min((value or cap) // 2, money) if action.loss else 0
    if loss:
        to = against or giver
        name = conn.execute("SELECT name FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, to)).fetchone() if to else None
        stakes.append(Stake(outcomes=("near_miss", "failure", "fumble"), effects=(PayMoney(pennies=loss, npc_id=to),),
                            label=f"you lose {rules.format_money(loss)}" + (f" to {name['name']}" if name else "")))
    return tuple(stakes)


def _ware(
    conn: sqlite3.Connection, campaign_id: str, gain: Gain, most: int, reason: str, wiki: Wiki | None
) -> tuple[int, tuple[Effect, ...]] | None:
    """A ware as a win: a known ware with its value from the wiki (too valuable: dropped), else a new
    campaign page whose value the code limits to `most`. That value counts from then on, in trade too."""
    world = campaign_wiki(conn, campaign_id, wiki or default_wiki())
    page_id = slug(gain.item) or "ware"
    # the world's own entry by its title too: "Sleep nettle" has the page sleepnettle, and a second one was made (395)
    page_id = page_id if page_id in world.pages else next(
        (key for key, other in world.pages.items() if other.game.item is not None and slug(other.title) == page_id), page_id)
    page = world.pages.get(page_id)
    if page is not None and page.game.item is not None and page.game.item.value_pennies is not None:
        known = page.game.item.value_pennies
        return (known, (AddItems(item_id=page_id, quantity=1),)) if 0 < known <= most else None
    base, number = page_id, 1
    while page_id in world.pages:
        number += 1
        page_id = f"{base}-{number}"
    page = CreateCampaignPage(
        page_id=page_id, template=rules.WARE_TEMPLATE, page_type="Gegenstand", title=gain.item,
        text=f"{gain.item}. Received: {reason}", value_pennies=most,
    )
    return most, (page, AddItems(item_id=page_id, quantity=1))


def _check_player(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> sqlite3.Row | None:
    """What a roll needs to know of the character: place, arrival, hunger, sleep. Attributes: player_bonus."""
    return conn.execute(
        "SELECT player_id, location_id, arrived_at, hunger, fatigue_debt, awake_since, charge, charge_at, burn FROM player"
        " WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchone()


def body_conditions(conn: sqlite3.Connection, campaign_id: str, player_id: str, now: int) -> list[tuple[str, bool]]:
    """The character's conditions that hold now (decision 294): (kind, serious)."""
    return [(row[0], bool(row[1])) for row in conn.execute(
        "SELECT kind, serious FROM body_condition WHERE campaign_id = ? AND player_id = ? AND npc_id IS NULL"
        " AND since <= ? AND until > ?", (campaign_id, player_id, now, now))]


def player_bonus(conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, skill_id: str) -> int:
    """The character's bonus in a skill (MECH-01 without a roll), with skill value 0 without a row of its own."""
    row = conn.execute(
        "SELECT value FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
        (campaign_id, player["player_id"], skill_id),
    ).fetchone()
    attributes = player_attributes(conn, campaign_id, player["player_id"])
    return rules.check_bonus(skill_id, row["value"] if row else 0, attributes)


def _open_roll(
    conn: sqlite3.Connection,
    campaign_id: str,
    player: sqlite3.Row,
    content: Content,
    *,
    skill_id: str,
    difficulty: DifficultyId,
    reason: str,
    minutes: int,
    on_success: tuple[RollConsequence, ...] = (),
    npc_roll: NpcRoll | None = None,
    extra_bonus: int = 0,
    cast: Cast | None = None,
) -> OpenRoll:
    """The open roll with everything the player sees before (decision 44).

    In a contest the NPC's total is the DC; tier and ticks follow from it (decision 63).
    """
    now = _game_minutes(conn, campaign_id)
    # Hunger, exhaustion and weather are in the bonus when it opens (decision 101).
    stage = rules.exhaustion(player["fatigue_debt"], player["awake_since"], now)
    malus = rules.check_malus(skill_id, player["hunger"], stage, _weather_today(conn, campaign_id, content, player["location_id"]))
    malus -= player["burn"]  # storm-burn weighs on every check until the next sleep (decision 255)
    malus -= rules.body_malus(body_conditions(conn, campaign_id, player["player_id"], now))  # decision 294
    bonus = player_bonus(conn, campaign_id, player, skill_id) + malus + extra_bonus
    # The scene when it opened counts (decision 58).
    scene = rules.scene_start(player["arrived_at"], now, content.start_minute_of_day)
    ticked = conn.execute(
        "SELECT ticked_scene FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
        (campaign_id, player["player_id"], skill_id),
    ).fetchone()
    # magic has its price each time, the charge: whoever pays it learns from every cast (decision 400)
    ticked_this_scene = cast is None and ticked is not None and ticked["ticked_scene"] == scene
    if npc_roll is None:
        dc = rules.DIFFICULTIES[difficulty].dc
        ticks = rules.ticks_on_success(difficulty, bonus, ticked_this_scene=ticked_this_scene)
    else:
        dc = max(npc_roll.total, 1)
        ticks = rules.contest_ticks(npc_roll.total, bonus, ticked_this_scene=ticked_this_scene)
    return OpenRoll(
        skill_id=skill_id,
        difficulty=difficulty,
        dc=dc,
        bonus=bonus,
        ticks_on_success=ticks,
        reason=reason,
        minutes=minutes,
        scene=scene,
        on_success=on_success,
        npc_roll=npc_roll,
        cast=cast,
    )


# --- examining and gathering (decisions 64 and 92) ---


@dataclass(frozen=True)
class StageView:
    """A level of knowledge from the character's view."""

    skill_id: str
    difficulty: DifficultyId
    dc: int
    text: str
    learned: bool  # learned by examining, for good
    passive: bool  # visible without a roll: 10 + bonus reaches the DC

    @property
    def known(self) -> bool:
        return self.learned or self.passive


def stages_for(conn: sqlite3.Connection, campaign_id: str, player: sqlite3.Row, page: Page) -> list[StageView]:
    """All levels of a page, by DC, in the page's order when equal."""
    learned = {
        (row["skill_id"], row["difficulty"])
        for row in conn.execute(
            "SELECT skill_id, difficulty FROM player_knowledge"
            " WHERE campaign_id = ? AND player_id = ? AND page_id = ?",
            (campaign_id, player["player_id"], page.page_id),
        )
    }
    stages = []
    for stage in page.game.knowledge:
        dc = rules.DIFFICULTIES[stage.difficulty].dc
        bonus = player_bonus(conn, campaign_id, player, stage.skill)
        stages.append(
            StageView(
                skill_id=stage.skill,
                difficulty=stage.difficulty,
                dc=dc,
                text=stage.text,
                learned=(stage.skill, stage.difficulty) in learned,
                passive=rules.passive_known(bonus, dc),
            )
        )
    return sorted(stages, key=lambda s: s.dc)


def pages_here(wiki: Wiki, content: Content, location_id: str) -> dict[str, Page]:
    """All pages that belong to the place: place, regions, landscapes and what occurs there."""
    if location_id not in content.locations:
        return {}
    around = wiki.surroundings(content, location_id)
    pages = [*([around.location] if around.location else []), *around.regions, *around.landscapes]
    pages += [page for page, _ in around.occurring]
    return {page.page_id: page for page in pages}


def _page_here(
    wiki: Wiki, content: Content, player: sqlite3.Row, page_id: str
) -> Page | Rejected:
    if page_id not in wiki.pages:
        return Rejected("unknown_page", "The world knows nothing of that.")
    page = pages_here(wiki, content, player["location_id"]).get(page_id)
    if page is None:
        return Rejected("not_here", "That is not here.")
    return page


def _resolve_examine(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: Examine,
    content: Content,
    wiki: Wiki,
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    page = _page_here(wiki, content, player, action.page_id)
    if isinstance(page, Rejected):
        return page
    stages = stages_for(conn, campaign_id, player, page)
    unknown = [stage for stage in stages if not stage.known]
    if not unknown:
        return Rejected("nothing_to_learn", "There is nothing new to learn here.")
    # Roll in the skill of the next unknown level. A success can open all levels of this skill not yet
    # learned, up to the height of the total (decision 64).
    target = unknown[0]
    consequences = tuple(
        LearnKnowledge(page_id=page.page_id, skill_id=s.skill_id, difficulty=s.difficulty, dc=s.dc)
        for s in stages
        if s.skill_id == target.skill_id and not s.learned
    )
    return AwaitingRoll(
        [
            _open_roll(
                conn,
                campaign_id,
                player,
                content,
                skill_id=target.skill_id,
                difficulty=target.difficulty,
                reason=f"examine {page.title}",
                minutes=content.action_minutes[action.type],
                on_success=consequences,
            )
        ]
    )


def _resolve_gather(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: Gather,
    content: Content,
    wiki: Wiki,
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    page = wiki.pages.get(action.page_id)
    if page is None:
        return Rejected("unknown_page", "The world knows nothing of that.")
    if page.game.item is None or page.game.item.gather_skill is None:
        return Rejected("not_gatherable", "That cannot be gathered.")
    occurring = {} if player["location_id"] not in content.locations else {
        p.page_id: frequency for p, frequency in wiki.surroundings(content, player["location_id"]).occurring
    }
    frequency = occurring.get(page.page_id)
    if frequency is None or content.locations[player["location_id"]].indoors:
        return Rejected("not_here", "That is not here.")

    difficulty, most = rules.GATHER[frequency]
    # Told scarcity makes it only harder or impossible (decision 123).
    place = wiki.surroundings(content, player["location_id"]).location
    level = _scarcity(conn, campaign_id, place.page_id if place else None, page.page_id)
    if level == "gone":
        return Rejected("scarce", "There is none of it to be found here right now.")
    if level == "scarce":
        difficulty = rules.harder(difficulty)
    # The code rolls the quantity when it opens; it stands in the open roll and in the turn.
    campaign = conn.execute(
        "SELECT seed, revision FROM campaign WHERE campaign_id = ?", (campaign_id,)
    ).fetchone()
    quantity = rules.turn_rng(campaign["seed"], campaign["revision"]).randint(1, most)
    return AwaitingRoll(
        [
            _open_roll(
                conn,
                campaign_id,
                player,
                content,
                skill_id=page.game.item.gather_skill,
                difficulty=difficulty,
                reason=f"gather {page.title}",
                minutes=content.action_minutes[action.type],
                on_success=(AddItems(item_id=page.page_id, quantity=quantity),),
            )
        ]
    )


# --- NPCs, weicher Zustand, Kampagnen-Seiten (Schritt 1f) ---


def _resolve_meet_npc(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: MeetNpc,
    content: Content,
    wiki: Wiki,
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    template_page = wiki.pages.get(action.template_id)
    if template_page is None or template_page.game.template is None:
        return Rejected("unknown_template", "There is no such NPC template.")
    # The author writes important people (decision 11): no NPC with their name.
    wanted = slug(action.name)
    if any(p.type == "Person" and wanted in (p.page_id, slug(p.title)) for p in wiki.pages.values()):
        return Rejected("important_figure", "Only the author creates this figure.")
    same = conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND location_id = ? AND name = ? COLLATE NOCASE",
        (campaign_id, player["location_id"], action.name),
    ).fetchone()
    if same is not None:
        return Rejected("npc_exists", f"This NPC is already here: {same['npc_id']}.")

    taken = {row["npc_id"] for row in conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ?", (campaign_id,))}
    base = npc_id = wanted or "npc"
    number = 1
    while npc_id in taken:
        number += 1
        npc_id = f"{base}-{number}"

    # The code rolls values within the template's ranges; they stand in the turn (decision 62).
    template = template_page.game.template
    campaign = conn.execute("SELECT seed, revision FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    rng = rules.turn_rng(campaign["seed"], campaign["revision"])
    attributes = {name: rng.randint(*span) for name, span in template.attributes.items()}
    skills = {skill_id: rng.randint(*span) for skill_id, span in template.skills.items()}
    # decision 284: whoever is met at school becomes cast: the timetable moves them, home is their Circle's common room
    role = content.template_roles.get(template_page.page_id)
    circle = _circle_named(content, action.circle) if role == "student" else None
    home = content.circles[circle].common_room if circle else player["location_id"]
    return Accepted(
        [
            CreateNpc(
                npc_id=npc_id,
                template_id=template_page.page_id,
                name=action.name,
                description=action.description,
                location_id=player["location_id"],
                attributes=attributes,
                skills=skills,
                money_pennies=rng.randint(*template.money_pennies),
                wants=action.wants.strip(),
                fears=action.fears.strip(),
                role=role,
                home=home if role else None,
                circle=circle,
                edges=edges_text(action.gender, action.temperament, action.lines, action.pull),
                origin=" ".join(action.origin.split()),
            ),
            # Whoever appears only in the narration (introduce_npc) costs no time of their own.
            *([AdvanceTime(minutes=content.action_minutes["talk"])] if action.type == "meet_npc" else []),
        ]
    )


def _resolve_talk(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Talk, content: Content
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    npc = conn.execute(
        "SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)
    ).fetchone()
    if npc is None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["location_id"] != player["location_id"]:
        return Rejected("not_here", "This NPC is not here.")
    return Accepted([AdvanceTime(minutes=content.action_minutes["talk"])])


def _resolve_contest(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Contest, content: Content, wiki: Wiki | None = None
) -> Resolution:
    if action.skill_id not in rules.SKILLS:
        return Rejected("unknown_skill", "There is no such skill.")
    against = rules.CONTEST_PAIRS.get(action.skill_id)
    if against is None:
        return Rejected("no_counter_skill", "Nobody rolls against this skill; that is an attempt.")
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    npc = conn.execute(
        "SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ?",
        (campaign_id, action.npc_id),
    ).fetchone()
    if npc is None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["location_id"] != player["location_id"]:
        return Rejected("not_here", "This NPC is not here.")

    # The NPC rolls when it opens, with the code's randomness; only the sum counts (decision 63).
    skill = conn.execute(
        "SELECT value FROM npc_skill WHERE campaign_id = ? AND npc_id = ? AND skill_id = ?",
        (campaign_id, action.npc_id, against),
    ).fetchone()
    attributes = npc_attributes(conn, campaign_id, action.npc_id)
    npc_bonus = rules.check_bonus(against, skill["value"] if skill else 0, attributes)
    campaign = conn.execute("SELECT seed, revision FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    die = rules.turn_rng(campaign["seed"], campaign["revision"]).randint(1, 20)
    npc_roll = NpcRoll(npc_id=action.npc_id, skill_id=against, die=die, bonus=npc_bonus, total=die + npc_bonus)
    difficulty = rules.contest_difficulty(npc_roll.total) or "DIFF-01"
    return AwaitingRoll(
        [
            _open_roll(
                conn,
                campaign_id,
                player,
                content,
                skill_id=action.skill_id,
                difficulty=difficulty,
                reason=action.reason,
                minutes=rules.ATTEMPT_MINUTES[action.duration],
                on_success=_stake(conn, campaign_id, player, action, difficulty, action.npc_id, wiki),
                npc_roll=npc_roll,
                # the NPC's attitude to the character, -2 to 2 (decision 197): goodwill makes it easier, enmity harder
                extra_bonus=attitude(conn, campaign_id, action.npc_id, player_id),
            )
        ]
    )


# --- Tageswechsel, Schlaf, Knappheit (Schritt 1h) ---


def _weather_today(conn: sqlite3.Connection, campaign_id: str, content: Content, location_id: str) -> rules.Weather:
    row = conn.execute("SELECT seed, game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    day, _ = rules.clock(row["game_minutes"], content.start_minute_of_day)
    return climate.weather(content, default_wiki(), location_id, row["seed"], day)  # decision 362


def _day_changes(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content, effects: list[Effect]
) -> list[DayChange]:
    """One change of day per midnight that this turn's time passes, for all characters of the campaign.

    Exactly once per midnight: eat a ration, else hunger; and the new day's weather.
    Rations the acting character's turn gives or takes count already.
    """
    minutes = sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))
    if not minutes:
        return []
    campaign = conn.execute("SELECT seed, game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()
    first, _ = rules.clock(campaign["game_minutes"], content.start_minute_of_day)
    last, _ = rules.clock(campaign["game_minutes"] + minutes, content.start_minute_of_day)
    if last == first:
        return []
    where = next((e.location_id for e in reversed(effects) if isinstance(e, EnterLocation)), None) or conn.execute(
        "SELECT location_id FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()[0]

    rows = conn.execute(
        "SELECT p.player_id, p.hunger, p.family, COALESCE(i.quantity, 0) AS rations FROM player p"
        " LEFT JOIN inventory i ON i.campaign_id = p.campaign_id AND i.player_id = p.player_id AND i.item_id = ?"
        " WHERE p.campaign_id = ? ORDER BY p.player_id",
        (rules.RATION, campaign_id),
    ).fetchall()
    hunger = {row["player_id"]: row["hunger"] for row in rows}
    family = {row["player_id"]: row["family"] for row in rows}
    rations = {row["player_id"]: row["rations"] for row in rows}
    if player_id in rations:
        rations[player_id] += sum(e.quantity for e in effects if isinstance(e, AddItems) and e.item_id == rules.RATION)
        rations[player_id] -= sum(e.quantity for e in effects if isinstance(e, RemoveItems) and e.item_id == rules.RATION)

    done = {row[0]: row[1] or 0 for row in conn.execute(
        "SELECT player_id, until_day FROM standing WHERE campaign_id = ? AND standing = 'graduate'", (campaign_id,))}
    world = drift.load(conn, campaign_id) if any(map(drift.moves, range(first + 1, last + 1))) else None
    days = []
    for day in range(first + 1, last + 1):
        players = []
        for who in hunger:
            ate = rules.MEALS_PROVIDED or rations[who] > 0
            if rules.MEALS_PROVIDED:
                rations[who] += 1  # nothing is eaten from the pack
            rations[who] -= int(ate)
            hunger[who] = rules.hunger_after_midnight(hunger[who], ate)
            # decision 297: money from home at the start of the week, as the family can spare it
            home = content.families.get(family[who] or "")
            if who in done and day > done[who]:  # whoever is done with school earns their own (392)
                home = None
            allowance = home.allowance_pennies if home and content.weekdays and schedule.weekday(content, day) == 1 else 0
            players.append(PlayerDay(player_id=who, ate=ate, hunger=hunger[who], allowance=allowance))
        # decision 321: the cast has its own money again at the start of the week, so there is something to borrow or win
        purses = {m.npc_id: m.money_pennies for m in content.cast if m.money_pennies} \
            if content.weekdays and schedule.weekday(content, day) == 1 else {}
        roll = rules.weather_roll(campaign["seed"], day)
        weather = climate.weather(content, default_wiki(), where, campaign["seed"], day)  # decision 362
        # the other students win and lose points too, so the Cup lives (decision 256)
        others = rules.turn_rng(campaign["seed"], 1_000_003 * day)
        points = {key: others.randint(0, 12) for key in content.circles}
        if schedule.term_of(content, day) is None:  # no points in the holidays (decision 266)
            points = {}
        year, inside = schedule.year_of(content, day)
        cup_year = cup_winner = None
        if content.year is not None and inside == 1 and year > 1 and content.circles:  # a new school year
            standings = cup(conn, campaign_id, content)
            cup_year = year - 1
            cup_winner = next((key for key, c in content.circles.items() if c.name == standings[0][0]), None) \
                if standings and standings[0][1] > 0 else None
        moved = None
        if world is not None and world.values and drift.moves(day):  # decision 386
            after = drift.step(world, content, campaign["seed"], day, _absent(conn, campaign_id, content, world))
            moved, world = drift.effect(world, after), after
            world.stored = True
        days.append(DayChange(day=day, weather_roll=roll, weather=weather.name, players=tuple(players), purses=purses,
                              points={k: v for k, v in points.items() if v}, cup_year=cup_year, cup_winner=cup_winner,
                              world=moved))
    return days


def _resolve_join_circle(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: JoinCircle, content: Content
) -> Resolution:
    """Once per character, a Circle the content knows (decision 254). No time, no roll: the player chooses."""
    row = conn.execute(
        "SELECT circle FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()
    if row is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.circle_id not in content.circles:
        return Rejected("unknown_circle", f"There is no Circle {action.circle_id!r}.")
    if row["circle"] is not None:
        name = content.circles[row["circle"]].name if row["circle"] in content.circles else row["circle"]
        return Rejected("already_in_circle", f"The character already belongs to {name}.")
    return Accepted([SetCircle(circle_id=action.circle_id)])


def _resolve_sleep(conn: sqlite3.Connection, campaign_id: str, player_id: str, content: Content) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    now = _game_minutes(conn, campaign_id)
    # decision 316: nobody wakes into the curfew, or the way to breakfast is a crime (measured)
    wake = rules.WAKE_MINUTE_OF_DAY
    if content.curfew is not None and schedule.curfew(content, wake):
        wake = schedule.minute_of(content.curfew[1])
    minutes = rules.sleep_minutes(now, content.start_minute_of_day, wake)
    woken = (rules.clock(now, content.start_minute_of_day)[1] + minutes) % rules.MINUTES_PER_DAY
    if content.curfew is not None and schedule.curfew(content, woken):  # early to bed: twelve hours end before dawn (325)
        minutes += (wake - woken) % rules.MINUTES_PER_DAY
    stage = rules.exhaustion(player["fatigue_debt"], player["awake_since"], now)
    effects: list[Effect] = [
        AdvanceTime(minutes=minutes),
        Rest(debt=rules.debt_after_sleep(stage, minutes), awake_since=now + minutes),
    ]
    if content.circles:  # at school everyone sleeps in their own bed: companions part for the night (decision 263)
        effects += [SetFollows(npc_id=row["npc_id"], follows=False) for row in conn.execute(
            "SELECT npc_id FROM npc WHERE campaign_id = ? AND follows = ? ORDER BY npc_id", (campaign_id, player_id))]
    if rules.MAGIC is not None:  # a night's sleep fills the charge and ends a storm-burn (decision 255)
        cap = rules.charge_cap(player_attributes(conn, campaign_id, player_id))
        effects.append(SetCharge(charge=cap, at=now + minutes))
        if player["burn"]:
            effects.append(SetBurn(malus=0, label="the burn has passed"))
    return Accepted(effects)


def _scarcity(conn: sqlite3.Connection, campaign_id: str, location_page: str | None, page_id: str) -> str | None:
    """The strongest told scarcity that counts now: "gone", "scarce" or None."""
    if location_page is None:
        return None
    rows = conn.execute(
        "SELECT level FROM scarcity WHERE campaign_id = ? AND location_page = ? AND page_id = ?"
        " AND until > (SELECT game_minutes FROM campaign WHERE campaign_id = ?)",
        (campaign_id, location_page, page_id, campaign_id),
    ).fetchall()
    levels = {row["level"] for row in rows}
    return "gone" if "gone" in levels else "scarce" if levels else None


def _resolve_mark_scarcity(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: MarkScarcity,
    content: Content,
    wiki: Wiki,
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.page_id not in wiki.pages:
        return Rejected("unknown_page", "The world knows nothing of that.")
    around = wiki.surroundings(content, player["location_id"]) if player["location_id"] in content.locations else None
    if around is None or around.location is None or action.page_id not in {p.page_id for p, _ in around.occurring}:
        return Rejected("not_here", "That is not here.")
    until = _game_minutes(conn, campaign_id) + rules.SCARCITY_MINUTES[action.duration]
    return Accepted(
        [
            AddScarcity(
                location_page=around.location.page_id,
                page_id=action.page_id,
                level=action.level,
                until=until,
                reason=action.reason,
            )
        ]
    )


def _resolve_record_fact(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: RecordFact
) -> Resolution:
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.source_npc_id is not None:
        known = conn.execute(
            "SELECT 1 FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.source_npc_id)
        ).fetchone()
        if known is None:
            return Rejected("unknown_npc", "There is no such NPC.")
    # Only soft state, no time: noting is bookkeeping, no act.
    return Accepted(
        [AddFact(kind=action.kind, text=action.text, subject=action.subject, source_npc_id=action.source_npc_id)]
    )


def _resolve_give_money(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: GiveMoney) -> Resolution:
    player = conn.execute(
        "SELECT location_id, money_pennies FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.npc_id is not None:
        npc = conn.execute(
            "SELECT location_id FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)
        ).fetchone()
        if npc is None:
            return Rejected("unknown_npc", "There is no such NPC.")
        if npc["location_id"] != player["location_id"]:
            return Rejected("wrong_location", "This NPC is not here.")
    if action.pennies > player["money_pennies"]:
        return Rejected("not_enough_money", f"The character does not have that much money ({rules.format_money(player['money_pennies'])}).")
    effects: list[Effect] = [PayMoney(pennies=action.pennies, npc_id=action.npc_id)]
    if action.npc_id is not None and conn.execute(  # decision 297: paying a lender pays the debt down
            "SELECT 1 FROM debt WHERE campaign_id = ? AND player_id = ? AND npc_id = ? AND owed > 0",
            (campaign_id, player_id, action.npc_id)).fetchone() is not None:
        effects.append(ReduceDebt(npc_id=action.npc_id, pennies=action.pennies))
    return Accepted(effects)


MAX_DEBT_DAYS = 120  # a loan is due within this many days (decision 297)
MAX_INTEREST = 3  # at most this many times what was lent is owed
SAME_LOAN_MINUTES = 60  # the same sum from the same lender within this is the loan already made


MAX_FINE = 200  # decision 298: two Gulden, twenty days' wages
MAX_STOCKS_HOURS = 12
MAX_CELL_HOURS = 7 * 24
CELL_HOURS_PER_GROSCHEN = 24  # a fine that cannot be paid is sat out, a day for every Groschen short
SENTENCE_GUARD_MINUTES = 60


def _resolve_sentence(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Sentence,
                      content: Content) -> Resolution:
    """The town watch sentences the character (decision 298). Only where a watch keeps the law; the code sets the
    bounds, takes the fine, keeps the time and the cell, and the deed is seen by those here."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    law = content.law_at(player["location_id"])
    if law is None:
        return Rejected("no_law", "No watch keeps the law here; whoever is wronged settles it themselves.")
    now = _game_minutes(conn, campaign_id)
    if conn.execute("SELECT 1 FROM deed WHERE campaign_id = ? AND player_id = ? AND text LIKE 'Sentenced by %'"
                    " AND game_minutes >= ?", (campaign_id, player_id, now - SENTENCE_GUARD_MINUTES)).fetchone():
        return Rejected("sentenced_already", "The sentence is passed already.")
    money = conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
                         (campaign_id, player_id)).fetchone()[0]
    effects: list[Effect] = []
    hours, cell = 0, action.penalty == "cell"
    if action.penalty == "fine":
        fine = min(max(action.pennies, 1), MAX_FINE)
        paid = min(fine, money)
        if paid:
            effects.append(PayMoney(pennies=paid))
        short = fine - paid
        if short:
            hours, cell = min(MAX_CELL_HOURS, -(-short // 10) * CELL_HOURS_PER_GROSCHEN), True
        said = f"fined {rules.format_money(fine)}" + (f", and {hours} hours in the cell for the {rules.format_money(short)}"
                                                      f" that could not be paid" if short else "")
    elif action.penalty == "stocks":
        hours = min(max(action.hours, 1), MAX_STOCKS_HOURS)
        said = f"put in the stocks for {hours} hours"
    else:
        hours = min(max(action.hours, 1), MAX_CELL_HOURS)
        said = f"locked in the cell for {hours} hours"
    witnesses = tuple(row[0] for row in conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND location_id = ? AND gone IS NULL ORDER BY npc_id",
        (campaign_id, player["location_id"])))
    town = content.locations[content.top(player["location_id"])].name
    effects.append(AddDeed(text=f"Sentenced by {law.watch} in {town}: {said}, for {' '.join(action.reason.split())}",
                           location_id=player["location_id"], witnesses=witnesses, at=now))
    if hours:
        effects.append(AdvanceTime(minutes=hours * 60))
        if cell:  # released from the cell when the time is served
            effects.append(EnterLocation(location_id=law.cell, arrived_at=now + hours * 60))
    return Accepted(effects)


RECENT_TURNS = 12  # the turns a loan looks back on for money already handed over


def _handed_over(conn: sqlite3.Connection, campaign_id: str, player_id: str, npc_id: str, now: int) -> int:
    """Money this person handed the character in the last turns that no recent debt to them covers (decision 297)."""
    taken = 0
    for action, effects in conn.execute("SELECT action_json, effects_json FROM turn WHERE campaign_id = ? AND player_id = ?"
                                        " AND status = 'accepted' ORDER BY turn_id DESC LIMIT ?",
                                        (campaign_id, player_id, RECENT_TURNS)):
        if json.loads(action).get("type") == "borrow_money":
            continue  # a loan's own money is its debt
        taken += sum(e.get("pennies", 0) for e in json.loads(effects)
                     if e.get("type") == "take_from_npc" and e.get("npc_id") == npc_id)
    # loans already made on money handed over before them (paid) cover it
    lent = conn.execute("SELECT COALESCE(SUM(lent), 0) FROM debt WHERE campaign_id = ? AND player_id = ? AND npc_id = ?"
                        " AND game_minutes >= ?", (campaign_id, player_id, npc_id, now - SAME_LOAN_MINUTES)).fetchone()[0]
    return max(0, taken - lent)


def _resolve_borrow(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: BorrowMoney,
                    content: Content) -> Resolution:
    """A loan from a person here who has the money (decision 297): it moves from their purse, and they remember it."""
    npc = _npc_here(conn, campaign_id, player_id, action.npc_id)
    if isinstance(npc, Rejected):
        return npc
    if not action.paid and action.pennies > npc["money_pennies"]:
        return Rejected("bad_loan", f"{npc['name']} does not have that much to lend.")
    today, _ = rules.clock(_game_minutes(conn, campaign_id), content.start_minute_of_day)
    if not today < action.due_day <= today + MAX_DEBT_DAYS:
        return Rejected("bad_loan", "A loan is due on a day ahead.")
    now = _game_minutes(conn, campaign_id)
    unowed = _handed_over(conn, campaign_id, player_id, action.npc_id, now)
    if not action.paid and unowed > 0:  # measured: the stake paid, and the loan on the next input paid again
        action = action.model_copy(update={"paid": True, "pennies": unowed,
                                           "owed": max(unowed, action.owed * unowed // action.pennies)})
    if conn.execute("SELECT 1 FROM debt WHERE campaign_id = ? AND player_id = ? AND npc_id = ? AND lent = ?"
                    " AND game_minutes >= ?", (campaign_id, player_id, action.npc_id, action.pennies,
                                               now - SAME_LOAN_MINUTES)).fetchone() is not None:
        return Rejected("bad_loan", "That loan is made already.")  # measured: the promise after it proposed it again
    owed = min(max(action.owed, action.pennies), action.pennies * MAX_INTEREST)
    moved: list[Effect] = [] if action.paid else [AddMoney(pennies=action.pennies),
                                                   TakeFromNpc(npc_id=action.npc_id, pennies=action.pennies)]
    return Accepted([*moved,
                     AddDebt(npc_id=action.npc_id, lent=action.pennies, owed=owed, due_day=action.due_day,
                             terms=" ".join(action.terms.split()), at=_game_minutes(conn, campaign_id))])


def _npc_here(conn: sqlite3.Connection, campaign_id: str, player_id: str, npc_id: str) -> sqlite3.Row | Rejected:
    """The NPC row if it stands where the character stands, else the reason why not."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    npc = conn.execute(
        "SELECT npc_id, name, location_id, money_pennies, follows FROM npc WHERE campaign_id = ? AND npc_id = ?",
        (campaign_id, npc_id),
    ).fetchone()
    if npc is None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["location_id"] != player["location_id"]:
        return Rejected("not_here", "This NPC is not here.")
    return npc


def _resolve_follow(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: JoinNpc | LeaveNpc) -> Resolution:
    """Decision 252: whoever joins comes along on every move until they leave. No roll, no time."""
    npc = _npc_here(conn, campaign_id, player_id, action.npc_id)
    if isinstance(npc, Rejected):
        return npc
    joining = isinstance(action, JoinNpc)
    if joining and npc["follows"] == player_id:
        return Rejected("already_following", f"{npc['name']} is already with the character.")
    if not joining and npc["follows"] != player_id:
        return Rejected("not_following", f"{npc['name']} is not with the character.")
    return Accepted([SetFollows(npc_id=action.npc_id, follows=joining)])


def _resolve_receive_gift(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: ReceiveGift, wiki: Wiki | None
) -> Resolution:
    """A gift from an NPC here (decision 252), trimmed by the world laws source and scale instead of rejected: at most
    what the NPC has, at most GIFT_CAP, and at most the model's number if it gave one."""
    npc = _npc_here(conn, campaign_id, player_id, action.npc_id)
    if isinstance(npc, Rejected):
        return npc
    most = min(action.pennies or rules.GIFT_CAP, rules.GIFT_CAP, npc["money_pennies"])
    if most <= 0:
        return Rejected("nothing_to_give", f"{npc['name']} has nothing worth giving.")
    if action.kind == "money" or not action.item:
        return Accepted([AddMoney(pennies=most), TakeFromNpc(npc_id=action.npc_id, pennies=most)])
    gain = Gain(kind="ware", source=action.npc_id, item=action.item, pennies=most)
    ware = _ware(conn, campaign_id, gain, most, action.reason, wiki)
    if ware is None:
        return Rejected("nothing_to_give", f"{action.item} is worth more than {npc['name']} can give.")
    value, effects = ware
    return Accepted([*effects, TakeFromNpc(npc_id=action.npc_id, pennies=value)])


FULL_DAY = 5 * 60  # minutes of work that count as a day's
WORKDAY = 8 * 60  # of several, each has so many
WEEK_OF_WORK = 6 * WORKDAY


def _resolve_earn(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: EarnWage, content: Content,
                  wiki: Wiki | None) -> Resolution:
    """What work or a sale brings (decision 360): the game master's sum, kept to what the payer has. Someone without a
    name has no purse in the game, and weeks of wages come out of the trade, not out of a pocket (413): there only gross
    nonsense is caught, by the two bounds of the price list, and for a thing sold by twice its known value."""
    pennies, taken = action.pennies, 0
    shop = action.sold is None and action.minutes >= WEEK_OF_WORK  # two weeks at a merchant's desk had brought the nine Pfennig he had on him (413)
    if action.npc_id is not None and isinstance(npc := _npc_here(conn, campaign_id, player_id, action.npc_id), Rejected):
        return npc
    if action.npc_id is not None and not shop:
        pennies = taken = min(pennies, npc["money_pennies"])
    elif action.sold is not None:
        page = campaign_wiki(conn, campaign_id, wiki or default_wiki()).pages.get(action.sold)
        value = page.game.item.value_pennies if page is not None and page.game.item is not None else None
        pennies = min(pennies, 2 * value * action.quantity if value else rules.GIFT_CAP)
    else:
        bounds = {price.bound: price.pennies for price in content.prices if price.bound}
        if "hour_most" in bounds:
            pennies = min(pennies, max(1, bounds["hour_most"] * action.minutes // 60))
        if action.minutes >= FULL_DAY:
            pennies = max(pennies, bounds.get("day_least", 0) * max(1, action.minutes // WORKDAY))
    if pennies <= 0:
        return Rejected("nothing_to_give", "Nothing is paid.")
    return Accepted([AddMoney(pennies=pennies), *(
        [TakeFromNpc(npc_id=action.npc_id, pennies=taken)] if taken else [])])


def _resolve_buy(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: BuyItem, wiki: Wiki | None) -> Resolution:
    """Money for a thing (decision 335). A known ware costs at least its value, so nothing is bought to be sold dearer."""
    if action.npc_id is not None:
        npc = _npc_here(conn, campaign_id, player_id, action.npc_id)
        if isinstance(npc, Rejected):
            return npc
    has = conn.execute("SELECT money_pennies FROM player WHERE campaign_id = ? AND player_id = ?",
                       (campaign_id, player_id)).fetchone()
    if has is None:
        return Rejected("unknown_player", "There is no such character.")
    page = campaign_wiki(conn, campaign_id, wiki or default_wiki()).pages.get(slug(action.item) or "ware")
    known = page.game.item.value_pennies if page is not None and page.game.item is not None else None
    price = max(action.pennies, (known or 0) * action.quantity)
    if price > has["money_pennies"]:
        return Rejected("not_enough_money", f"It costs {rules.format_money(price)}; the character has"
                                            f" {rules.format_money(has['money_pennies'])}.")
    each = max(1, price // action.quantity)
    ware = _ware(conn, campaign_id, Gain(kind="ware", source=action.npc_id or FUND, item=action.item, pennies=each), each,
                 f"bought for {rules.format_money(price)}", wiki)
    if ware is None:
        return Rejected("nothing_to_give", f"{action.item} is not to be had for that.")
    effects = [e.model_copy(update={"quantity": action.quantity}) if e.type == "add_items" else e for e in ware[1]]
    return Accepted([PayMoney(pennies=price, npc_id=action.npc_id), *effects])


KEEPSAKE = "keepsake"  # what stands for it in GiveItem (397)


def _resolve_give_item(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: GiveItem) -> Resolution:
    """The character hands over or leaves something it carries (decision 252). NPC inventories are not kept."""
    if action.npc_id is not None:
        npc = _npc_here(conn, campaign_id, player_id, action.npc_id)
        if isinstance(npc, Rejected):
            return npc
    if action.item_id == KEEPSAKE:
        kept = conn.execute("SELECT keepsake FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone()
        return Accepted([LoseKeepsake(item=kept["keepsake"])]) if kept is not None and kept["keepsake"] else Rejected(
            "not_enough_items", "The character does not carry that many.")
    row = conn.execute(
        "SELECT quantity FROM inventory WHERE campaign_id = ? AND player_id = ? AND item_id = ?",
        (campaign_id, player_id, action.item_id),
    ).fetchone()
    if row is None or row["quantity"] < action.quantity:
        return Rejected("not_enough_items", "The character does not carry that many.")
    return Accepted([RemoveItems(item_id=action.item_id, quantity=action.quantity)])


def attitude(conn: sqlite3.Connection, campaign_id: str, npc_id: str, player_id: str) -> int:
    """The NPC's attitude to the character, -2 to 2; neutral without an entry (decision 197)."""
    row = conn.execute(
        "SELECT attitude FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?", (campaign_id, npc_id, player_id)
    ).fetchone()
    return row["attitude"] if row else 0


def _resolve_remember_npc(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: RememberNpc) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    npc = conn.execute("SELECT location_id, description FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)).fetchone()
    if npc is None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["location_id"] != player["location_id"] and not action.was_here:
        return Rejected("not_here", "This NPC is not here.")
    old = attitude(conn, campaign_id, action.npc_id, player_id)
    new = max(-2, min(2, old + action.step))
    # decision 401: what the attitude does not bear is not kept; the memory of it is
    was = conn.execute("SELECT tie FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?",
                       (campaign_id, action.npc_id, player_id)).fetchone()
    tie = bonds.change(was[0] if was else "", action.tie, new, npc["description"])
    if new == old and not action.text.strip() and tie is None:
        return Rejected("nothing_to_learn", "Nothing to remember.")
    return Accepted([SetBond(npc_id=action.npc_id, attitude=new, text=action.text.strip(), tie=tie)])


def _resolve_keep_secret(conn: sqlite3.Connection, campaign_id: str, action: KeepSecret) -> Resolution:
    """A secret counts once and is fixed afterwards (decision 239). No roll, no time."""
    npc = conn.execute("SELECT secret FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)).fetchone()
    if npc is None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["secret"]:
        return Rejected("nothing_to_learn", "This NPC already has a secret.")
    return Accepted([SetSecret(npc_id=action.npc_id, text=action.text.strip())])


def _resolve_deepen_npc(conn: sqlite3.Connection, campaign_id: str, action: DeepenNpc) -> Resolution:
    """Wishes, fears, lines and pull for a person who was a stranger until now, once (decision 372). Gender and temper
    stay as they were met. No roll, no time."""
    npc = conn.execute("SELECT wants, fears, edges, gone FROM npc WHERE campaign_id = ? AND npc_id = ?",
                       (campaign_id, action.npc_id)).fetchone()
    if npc is None or npc["gone"] is not None:
        return Rejected("unknown_npc", "There is no such NPC.")
    if npc["wants"] or npc["fears"]:
        return Rejected("nothing_to_learn", "This NPC is known better already.")
    edges = " ".join(part for part in (npc["edges"], edges_text(lines=action.lines, pull=action.pull)) if part)
    return Accepted([SetDepth(npc_id=action.npc_id, wants=action.wants.strip(), fears=action.fears.strip(), edges=edges[:600])])


def encounters(conn: sqlite3.Connection, campaign_id: str, npc_id: str) -> int:
    """In how many turns the character dealt with this NPC: made, spoken to, roll, money, memory.
    Every turn counts once, by the part of the request_id before the first `/`."""
    return conn.execute(
        "SELECT COUNT(DISTINCT CASE WHEN instr(request_id, '/') THEN substr(request_id, 1, instr(request_id, '/') - 1)"
        " ELSE request_id END) FROM turn WHERE campaign_id = ? AND status != 'rejected' AND ("
        " json_extract(action_json, '$.npc_id') = ?"
        " OR EXISTS (SELECT 1 FROM json_each(turn.effects_json) WHERE json_extract(value, '$.npc_id') = ?))",
        (campaign_id, npc_id, npc_id),
    ).fetchone()[0]


def _resolve_open_place(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: OpenPlace,
                        content: Content) -> Resolution:
    """A place the story imagined (decision 289): off a written place, never off another grown one, never behind a
    lock the character has not opened, and with a name no place has yet. Takes no time; the move there does."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    here = content.anchor(player["location_id"])
    parent = here if action.near is None else content.anchor(action.near)
    if parent not in content.locations:
        return Rejected("unknown_location", "There is no such place.")
    name = " ".join(action.name.split())
    if action.minutes is not None:
        return _found_place(name, action, places.trailhead(content, parent), content)
    if any(slug(location.name) == slug(name) for location in content.locations.values()):
        return Rejected("place_known", "That place is there already.")
    lock = content.locations[parent].lock
    if parent != here and lock is not None and conn.execute(
            "SELECT 1 FROM unlocked WHERE campaign_id = ? AND location_id = ?", (campaign_id, parent)).fetchone() is None:
        return Rejected("locked", "It lies behind a lock.")
    off = sum(1 for location in content.locations.values() if location.grown and location.parent_id == parent)
    if off >= places.MAX_PER_PLACE or sum(1 for location in content.locations.values() if location.grown) >= places.MAX_GROWN:
        return Rejected("no_room", "There is no room for another place there.")
    return Accepted([AddPlace(location_id=places.new_id(name, content.locations), parent_id=parent, name=name,
                              description=" ".join(action.description.split()))])


def _resolve_wake(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: WakePlaces, content: Content) -> Resolution:
    """Sleeping towns of the continent the game knows from now on (decision 382)."""
    player, earth = _check_player(conn, campaign_id, player_id), continent.of(content)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    fresh = earth.asleep(action.places, content) if earth is not None else []
    if not fresh:
        return Rejected("place_known", "Nothing new was named.")
    return Accepted([_woken(key, places.trailhead(content, player["location_id"]), earth) for key in fresh])


def _woken(key: str, parent: str, earth: "continent.Continent") -> AddPlace:
    place = earth.place(key)
    return AddPlace(location_id=key, parent_id=parent, name=place.name, description=place.description, x=place.x, y=place.y)


def _found_place(name: str, action: OpenPlace, start: str, content: Content) -> Resolution:
    """A place of its own out in the world (decision 361), so far on foot off `start`. Told of again from elsewhere, a
    founded place gets a second way; how the written places connect stays as written."""
    minutes = max(places.WALK_LEAST, min(places.WALK_MOST, action.minutes))
    known = next((key for key, location in content.locations.items() if slug(location.name) == slug(name)), None)
    if known is not None:
        other = content.top(known)
        if other == start or content.locations[other].kind is not None or content.route_between(other, start) is not None or not (
                content.locations[other].founded or content.locations[start].founded):
            return Rejected("place_known", "That place is there already.")
        return Accepted([AddWay(a=start, b=other, minutes=max(minutes, places.least_minutes(content, start, other)))])
    earth = continent.of(content)
    if earth is not None and (site := earth.meant(name, content.locations[start].point, minutes)) is not None:
        return Accepted([_woken(site, start, earth)])  # decision 382: that town is on the map already, where the map has it
    if sum(1 for location in content.locations.values() if location.founded and location.kind is None) >= places.MAX_FOUNDED:
        return Rejected("no_room", "There is no room for another place there.")
    x, y = places.spot(content, start, minutes, action.direction)
    key = places.new_id(name, content.locations)
    return Accepted([AddPlace(location_id=key, parent_id=start, name=name, description=" ".join(action.description.split()),
                              x=x, y=y), AddWay(a=start, b=key, minutes=minutes)])


def _resolve_keep_story(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: KeepStory,
                        content: Content) -> Resolution:
    """A storyline as it stands now (decision 361). It is the game master's to begin and to move; the written hidden
    threads are not: they have their own steps."""
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    title = " ".join(action.title.split())
    key = slug(title)
    if not key:
        return Rejected("no_title", "The story has no name.")
    known = conn.execute("SELECT now, over FROM storyline WHERE campaign_id = ? AND story_id = ?", (campaign_id, key)).fetchone()
    now = " ".join(action.now.split())
    if known is None and conn.execute("SELECT count(*) FROM storyline WHERE campaign_id = ?",
                                      (campaign_id,)).fetchone()[0] >= places.MAX_STORIES:
        return Rejected("no_room", "Enough stories are under way.")
    if known is not None and (known[0], bool(known[1])) == (now, action.over):
        return Rejected("lore_known", "That is known already.")
    return Accepted([SetStory(story_id=key, title=title, now=now, over=action.over,
                              location_id=action.location_id if action.location_id in content.locations else None)])


def _resolve_keep_lore(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: KeepLore) -> Resolution:
    """A line of lore (decision 289), once: the same sentence again is not kept twice."""
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    text = " ".join(action.text.split())
    rows = conn.execute("SELECT text FROM lore WHERE campaign_id = ?", (campaign_id,)).fetchall()
    if any(slug(row[0]) == slug(text) for row in rows):
        return Rejected("lore_known", "That is known already.")
    if len(rows) >= places.MAX_LORE:
        return Rejected("no_room", "Enough is known.")
    return Accepted([AddLore(about=" ".join(action.about.split()), text=text)])


ONE_STATE = ("exhaustion", "drink")  # these grow worse; they do not add up


def _resolve_note_condition(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: NoteCondition) -> Resolution:
    """A condition for the character or a person here (decision 294). The same condition twice at once is kept once."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.npc_id is not None:
        npc = conn.execute("SELECT location_id, gone FROM npc WHERE campaign_id = ? AND npc_id = ?",
                           (campaign_id, action.npc_id)).fetchone()
        if npc is None or npc["gone"] is not None:
            return Rejected("unknown_npc", "There is no such person.")
        if npc["location_id"] != player["location_id"]:
            return Rejected("npc_not_here", "That person is not here.")
    now = _game_minutes(conn, campaign_id)
    text = re.sub(r"\s*\(serious\)$", "", " ".join(action.text.split())) or "hurt"  # copied from the state (measured, 343)
    same = conn.execute("SELECT 1 FROM body_condition WHERE campaign_id = ? AND npc_id IS ? AND player_id = ?"
                        " AND until > ? AND lower(text) = lower(?)", (campaign_id, action.npc_id, player_id, now, text))
    if same.fetchone() is not None:
        return Rejected("condition_known", "That is known already.")
    until, instead = now + action.hours * 60, action.kind in ONE_STATE
    if instead:  # measured: a duel wore the character out three times, and every roll after it cost four points (402)
        on = conn.execute("SELECT max(serious) AS serious, max(until) AS until FROM body_condition WHERE campaign_id = ? AND npc_id IS ?"
                          " AND player_id = ? AND kind = ? AND until > ?", (campaign_id, action.npc_id, player_id, action.kind, now)).fetchone()
        if on["serious"] and not action.serious:
            return Rejected("condition_known", "They are worse off than that already.")
        until = max(until, on["until"] or 0) if action.serious == bool(on["serious"]) else until
    return Accepted([AddCondition(npc_id=action.npc_id, kind=action.kind, text=text, serious=action.serious, since=now,
                                  until=until, instead=instead)])


def _resolve_note_state(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: NoteState) -> Resolution:
    """Where a person stands now (decision 294); anyone known, here or not (a catch-up tells of them)."""
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    npc = conn.execute("SELECT gone FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, action.npc_id)).fetchone()
    if npc is None or npc["gone"] is not None:
        return Rejected("unknown_npc", "There is no such person.")
    return Accepted([SetNpcState(npc_id=action.npc_id, text=" ".join(action.text.split()), at=_game_minutes(conn, campaign_id))])


def _resolve_note_deed(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: NoteDeed) -> Resolution:
    """A deed of the character (decision 294): those here saw it, as the code knows who is here."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    witnesses = tuple(row[0] for row in conn.execute(
        "SELECT npc_id FROM npc WHERE campaign_id = ? AND location_id = ? AND gone IS NULL ORDER BY npc_id",
        (campaign_id, player["location_id"])))
    return Accepted([AddDeed(text=" ".join(action.text.split()), location_id=player["location_id"], witnesses=witnesses,
                             at=_game_minutes(conn, campaign_id))])


def _resolve_spread_word(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: SpreadWord,
                         content: Content) -> Resolution:
    """Reputation (decision 295): held by a person not gone, a Circle of the content, or the whole school."""
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    def alive(npc_id: str) -> bool:
        row = conn.execute("SELECT gone FROM npc WHERE campaign_id = ? AND npc_id = ?", (campaign_id, npc_id)).fetchone()
        return row is not None and row["gone"] is None
    holder = action.holder
    known = holder == "school" or (holder.startswith("circle:") and holder[7:] in content.circles) or alive(holder)
    if not known or not alive(action.teller_id):
        return Rejected("unknown_holder", "Nobody to hold it.")
    return Accepted([AddWord(holder=holder, teller_id=action.teller_id, text=" ".join(action.text.split()),
                             at=_game_minutes(conn, campaign_id))])


def _resolve_note_place(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: NotePlace) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    return Accepted([AddPlaceMemory(location_id=player["location_id"], text=action.text.strip())])


def _resolve_raise_attribute(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, action: RaiseAttribute
) -> Resolution:
    """Points only from the pool, no attribute above 20 (decision 49). Costs no time."""
    player = conn.execute(
        "SELECT attribute_points FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    ).fetchone()
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.points > player["attribute_points"]:
        return Rejected(
            "no_attribute_points", f"There are only {player['attribute_points']} attribute points in the pool."
        )
    if player_attributes(conn, campaign_id, player_id)[action.attribute] + action.points > rules.MAX_ATTRIBUTE:
        return Rejected("attribute_max", f"No attribute rises above {rules.MAX_ATTRIBUTE}.")
    return Accepted([AdjustAttribute(attribute=action.attribute, points=action.points)])


def _resolve_create_page(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: CreatePage,
    content: Content,
    wiki: Wiki,
) -> Resolution:
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    template = rules.PAGE_TEMPLATES.get(action.template)
    if template is None:
        return Rejected("unknown_template", "There is no such page template.")
    page_id = slug(action.title) or "seite"
    if page_id in wiki.pages:
        return Rejected("page_exists", f"The page {page_id!r} already exists.")
    where = None
    if template.frequency is not None:
        around = (
            wiki.surroundings(content, player["location_id"]) if player["location_id"] in content.locations else None
        )
        if around is None or around.location is None:
            return Rejected("not_here", "There is no place in the wiki here where it could occur.")
        where = around.location.page_id
    return Accepted(
        [
            CreateCampaignPage(
                page_id=page_id,
                template=action.template,
                page_type=template.type,
                title=action.title,
                text=action.text,
                where=where,
                frequency=template.frequency,
                value_pennies=template.value_pennies,
                gather_skill=template.gather_skill,
            )
        ]
    )


def campaign_wiki(conn: sqlite3.Connection, campaign_id: str, base: Wiki) -> Wiki:
    """The wiki as it counts in this campaign: canon and campaign pages (decision 108)."""
    rows = conn.execute(
        "SELECT * FROM campaign_page WHERE campaign_id = ? ORDER BY page_id", (campaign_id,)
    ).fetchall()
    return with_pages(base, [campaign_page(campaign_id, row) for row in rows])


def campaign_page(campaign_id: str, row: sqlite3.Row) -> Page:
    occurs = (Occurrence(where=row["location_page"], frequency=row["frequency"]),) if row["frequency"] else ()
    item = (
        ItemDef(value_pennies=row["value_pennies"], gather_skill=row["gather_skill"])
        if row["value_pennies"] is not None
        else None
    )
    meta = {
        "type": row["type"],
        "title": row["title"],
        "status": "draft",
        "generated": {"by": f"kampagne:{campaign_id}"},
    }
    return Page(
        page_id=row["page_id"],
        path=f"kampagne/{row['page_id']}.md",
        type=row["type"],
        title=row["title"],
        description=None,
        status="draft",
        game=GameFields(occurs=occurs, item=item),
        body=row["text"],
        meta=meta,
    )


def _ways(conn: sqlite3.Connection, campaign_id: str, player_id: str, open_roll: sqlite3.Row,
          consequences: tuple[RollConsequence, ...], cast: Cast | None) -> tuple[Way, ...]:
    """How this roll can be gone about (decision 389), as the page showed it."""
    held = None
    if cast is not None:
        player = _check_player(conn, campaign_id, player_id)
        held = rules.charge_now(player["charge"], player["charge_at"], _game_minutes(conn, campaign_id),
                                rules.charge_cap(player_attributes(conn, campaign_id, player_id)))
    duel = conn.execute("SELECT 1 FROM duel WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone() is not None
    return approach.offered(approach.weighty(open_roll["npc_roll_json"] is not None, consequences, cast, held), consequences, duel)


def _resolve_submit_roll(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    action: SubmitRoll,
    open_roll: sqlite3.Row | None,
    content: Content,
) -> Resolution:
    if open_roll is None or open_roll["player_id"] != player_id:
        return Rejected("no_open_roll", "No check is open.")

    consequences = CONSEQUENCES.validate_json(open_roll["on_success_json"])
    cast = Cast.model_validate_json(open_roll["cast_json"]) if open_roll["cast_json"] else None
    # decision 389: how the character goes about it, chosen before the die, where this roll offers it
    ways = _ways(conn, campaign_id, player_id, open_roll, consequences, cast)
    way = action.way if action.way in ways else "plain"
    charge = min(action.charge, approach.CHARGE_MOST) if ways and cast is not None else 0
    # DC and bonus count as they were when it opened.
    bonus = open_roll["bonus"] + approach.bonus(way, charge)
    total = action.value + bonus
    result = approach.outcome(action.value, total, open_roll["dc"], way)

    effects: list[Effect] = [ClearOpenRoll()]
    # The consequences as fixed when it opened. A level counts if the total reaches it;
    # the roll's own level counts on every success, on the natural 20 too. The stake counts by outcome.
    reach = max(total, open_roll["dc"])
    for consequence in consequences:
        if isinstance(consequence, Stake):
            effects += consequence.effects if result in consequence.outcomes and not approach.broken_off(way, result) else ()
        elif result in ("success", "critical_success") and (
            not isinstance(consequence, LearnKnowledge) or consequence.dc <= reach
        ):
            effects.append(consequence)
    # decision 400: a check teaches by how hard it was, a failed one half as much. The storyteller may have the last word on it:
    # then it waits for Grow.
    worth = open_roll["ticks_on_success"]
    gained = 0 if action.hold else rules.xp_for(worth, result)
    grown = _growth(conn, campaign_id, player_id, open_roll["skill_id"], gained, open_roll["scene"])
    effects += grown
    points = sum(effect.points for effect in grown if isinstance(effect, AdjustSkill))
    if cast is not None:  # magic: drawn at every outcome, storm-burn when overdrawn (decision 255)
        player = _check_player(conn, campaign_id, player_id)
        effects += _cast_effects(conn, campaign_id, player, cast.model_copy(update={"cost": cast.cost + charge}), content, gained=gained)
    if way == "all_in" and approach.ALL_IN_HOURS:
        effects.append(Wear(minutes=60 * approach.ALL_IN_HOURS))
    # Time passes whatever the outcome (decisions 59, 60).
    # Where the outcome takes the character later than the roll lasts, the clock goes along (measured: they were on the
    # ferry before they had left, decision 343).
    now = _game_minutes(conn, campaign_id)
    spent = sum(effect.minutes for effect in effects if isinstance(effect, AdvanceTime))  # a collapse counts its own hours
    arrivals = [effect.arrived_at - now - spent for effect in effects if isinstance(effect, EnterLocation)]
    minutes = open_roll["minutes"] * (2 if way == "careful" else 1)
    effects.append(AdvanceTime(minutes=max(minutes, *arrivals, 0)))

    check = CheckResult(
        die=action.value,
        bonus=bonus,
        total=total,
        dc=open_roll["dc"],
        outcome=result,
        ticks=gained,
        skill_points=points,
        skill_id=open_roll["skill_id"],
        way=way,
        charge=charge,
        drawn=cast.cost + charge if cast is not None else 0,
        worth=worth if action.hold else 0,
        formula_id=cast.formula_id if cast is not None else None,
        scene=open_roll["scene"],
    )
    return Accepted(effects, check)


def _growth(conn: sqlite3.Connection, campaign_id: str, player_id: str, skill_id: str, gained: int, scene: int) -> list[Effect]:
    """The experience a skill gathers, the points it rises by and the levels that come of them."""
    if gained <= 0:
        return []
    skill = conn.execute(
        "SELECT value, ticks FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
        (campaign_id, player_id, skill_id),
    ).fetchone()
    value, ticks = (skill["value"], skill["ticks"]) if skill else (0, 0)
    new_value, new_ticks, points = rules.add_ticks(value, ticks, gained)
    effects: list[Effect] = []
    if points or new_ticks != ticks:
        effects.append(AdjustSkill(skill_id=skill_id, points=points, ticks=new_ticks - ticks, gained=gained, value=new_value, now=new_ticks))
    if points:
        ups = conn.execute(
            "SELECT COALESCE(SUM(ups), 0) FROM player_skill WHERE campaign_id = ? AND player_id = ?",
            (campaign_id, player_id),
        ).fetchone()[0]
        if levels := rules.level(ups + points) - rules.level(ups):
            effects.append(GrantAttributePoints(points=levels))  # 1 attribute point per level
    effects.append(MarkSkillScene(skill_id=skill_id, scene=scene))  # the same again in this scene teaches less (decisions 58 and 400)
    return effects


def _resolve_grow(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Grow, content: Content) -> Resolution:
    """What the storyteller says was learned, in experience (decision 400). From a check: what it was worth when it opened, never
    twice. Without one: a lesson or something shown, once for every skill and scene."""
    player = _check_player(conn, campaign_id, player_id)
    if player is None:
        return Rejected("unknown_player", "There is no such character.")
    if action.skill_id not in rules.SKILLS:
        return Rejected("unknown_skill", "There is no such skill.")
    if action.roll is not None:
        row = conn.execute("SELECT check_json FROM turn WHERE campaign_id = ? AND player_id = ? AND request_id = ? AND status = 'accepted'",
                           (campaign_id, player_id, action.roll)).fetchone()
        check = CheckResult.model_validate_json(row["check_json"]) if row and row["check_json"] else None
        if check is None or not check.worth or check.skill_id != action.skill_id:
            return Rejected("nothing_to_learn", "This check has nothing to teach.")
        if conn.execute("SELECT 1 FROM turn WHERE campaign_id = ? AND player_id = ? AND status = 'accepted'"
                        " AND json_extract(action_json, '$.type') = 'grow' AND json_extract(action_json, '$.roll') = ?",
                        (campaign_id, player_id, action.roll)).fetchone():
            return Rejected("nothing_to_learn", "This check has taught what it had to teach.")
        gained, scene, formula_id = rules.xp_for(check.worth, check.outcome, action.much), check.scene, check.formula_id
    else:
        scene = rules.scene_start(player["arrived_at"], _game_minutes(conn, campaign_id), content.start_minute_of_day)
        taught = conn.execute("SELECT ticked_scene FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
                              (campaign_id, player_id, action.skill_id)).fetchone()
        if taught is not None and taught["ticked_scene"] == scene:
            return Rejected("nothing_to_learn", "This skill has been taught here already.")
        gained, formula_id = {"none": 0, "step": 1, "leap": rules.XP_LEAP}[action.much] * rules.XP_LESSON, None
    effects = _growth(conn, campaign_id, player_id, action.skill_id, gained, scene)
    if action.roll is not None and not gained:  # the page says so: silence after a roll looked like a fault
        own = conn.execute("SELECT value, ticks FROM player_skill WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
                           (campaign_id, player_id, action.skill_id)).fetchone()
        effects.append(AdjustSkill(skill_id=action.skill_id, points=0, ticks=0, value=own["value"] if own else 0, now=own["ticks"] if own else 0))
    effects += _formula_growth(conn, campaign_id, player_id, formula_id, gained)
    return Accepted(effects)


def milestones(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> tuple[int, int | None]:
    """How many levels the story has given, and when the last one was."""
    return tuple(conn.execute("SELECT COUNT(*), MAX(at) FROM milestone WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)).fetchone())


def milestone_ready(conn: sqlite3.Connection, campaign_id: str, player_id: str, now: int) -> bool:
    last = milestones(conn, campaign_id, player_id)[1]
    return last is None or now - last >= rules.MILESTONE_DAYS * rules.MINUTES_PER_DAY


def _resolve_milestone(conn: sqlite3.Connection, campaign_id: str, player_id: str, action: Milestone) -> Resolution:
    if _check_player(conn, campaign_id, player_id) is None:
        return Rejected("unknown_player", "There is no such character.")
    now = _game_minutes(conn, campaign_id)
    if not milestone_ready(conn, campaign_id, player_id, now):
        return Rejected("too_soon", "The last level of this kind is too near.")
    return Accepted([SetMilestone(at=now, why=action.why), GrantAttributePoints(points=1)])
