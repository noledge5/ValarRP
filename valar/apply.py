"""The only code that writes: game state and turn log.

The functions run in a transaction the caller has opened:
`turns.submit_turn` for turns, the caller itself when a campaign is set up.
"""

import json
import secrets
import sqlite3
from collections.abc import Mapping

from valar import bonds, character, rules, schedule
from valar.content import CONTENT, Content, edges_text
from valar.setting import SETTING, other_name
from valar.db import DEFAULT_ATTRIBUTE
from valar.rules import ATTRIBUTES
from valar.models import (
    AddCharge,
    AddOffers,
    CloseCharges,
    CloseFinal,
    SetOffer,
    ReopenCharges,
    SetStanding,
    AddCondition,
    AddDeed,
    AddLore,
    AddWay,
    SetStory,
    AddWord,
    MarkSpread,
    AddDebt,
    ReduceDebt,
    SetNpcState,
    AddPlace,
    AddAppointment,
    AddMark,
    AddTalk,
    SetDuel,
    SetThreadOutcome,
    WeeksPassed,
    SetNpcGone,
    SetRealms,
    SetNpcBack,
    AwardPoints,
    SetAppointment,
    SetDemerits,
    Unlock,
    AddFormula,
    AdjustFormula,
    LowerAttribute,
    SetBurn,
    SetCharge,
    CONSEQUENCES,
    EFFECTS,
    AddFact,
    AddItems,
    AddScarcity,
    AddMoney,
    AdjustAttribute,
    AdjustSkill,
    AdvanceTime,
    ClearOpenRoll,
    CreateCampaignPage,
    CreateNpc,
    DayChange,
    Effect,
    EnterLocation,
    GrantAttributePoints,
    SetMilestone,
    LearnKnowledge,
    MarkSkillScene,
    MoveNpc,
    AddPlaceMemory,
    OpenRoll,
    PayMoney,
    SetSecret,
    SetDepth,
    TakeFromNpc,
    WorldDrift,
    SetBond,
    LoseKeepsake,
    RemoveItems,
    Rest,
    Wear,
    SetCircle,
    SetFollows,
    SetQuestStatus,
    TurnResult,
)
from valar.rules import MAX_ATTRIBUTE, MEALS_PROVIDED, RATION, SKILLS


class ApplyError(RuntimeError):
    """An effect does not fit the state. The transaction is rolled back."""


def create_campaign(
    conn: sqlite3.Connection, campaign_id: str, *, seed: int | None = None, content: Content = CONTENT
) -> None:
    """Creates a campaign. Without `seed` one is drawn at random; tests set it.

    The written cast of the setting is created with it, each where the timetable puts them at the start (254)."""
    if seed is None:
        seed = secrets.randbits(62)
    own = not conn.in_transaction
    if own:
        conn.execute("BEGIN IMMEDIATE")
    try:
        conn.execute("INSERT INTO campaign (campaign_id, seed, setting) VALUES (?, ?, ?)", (campaign_id, seed, SETTING.name))
        day, minute = 1, content.start_minute_of_day
        for member in content.cast:
            _create_member(conn, campaign_id, member, content, day, minute)
        if own:
            conn.execute("COMMIT")
    except BaseException:
        if own:
            conn.execute("ROLLBACK")
        raise


def _create_member(conn: sqlite3.Connection, campaign_id: str, member, content: Content, day: int, minute: int) -> None:
    _create_npc(conn, campaign_id, CreateNpc(
        npc_id=member.npc_id, template_id=member.template, name=member.name, description=member.description,
        location_id=schedule.where(content, member, day, minute), attributes=member.attributes,
        skills=member.skills, money_pennies=member.money_pennies, wants=member.wants, fears=member.fears,
        edges=edges_text("", member.temperament, member.lines, member.pull),  # decision 293
        origin=member.origin,
    ))
    if member.secret:
        _set_secret(conn, campaign_id, SetSecret(npc_id=member.npc_id, text=member.secret))


def create_player(
    conn: sqlite3.Connection,
    campaign_id: str,
    player_id: str,
    *,
    name: str,
    location_id: str,
    money_pennies: int = 0,
    attributes: Mapping[str, int] | None = None,
    skills: Mapping[str, int] | None = None,
    background: str = "",
    keepsake: str = "",
    family: str = "",
    gender: str = "",
) -> None:
    """Creates a player character. Attributes not named are 10, skills not named are 0.

    The character arrives at their place at the current game time and is rested; their first scene begins then.
    """
    unknown = set(attributes or {}) - set(ATTRIBUTES)
    if unknown:
        raise ValueError(f"Unbekannte Attribute: {sorted(unknown)}")
    unknown = set(skills or {}) - set(SKILLS)
    if unknown:
        raise ValueError(f"Unbekannte Skills: {sorted(unknown)}")
    conn.execute(
        "INSERT INTO player (campaign_id, player_id, name, location_id, money_pennies, background, keepsake, family,"
        " gender, arrived_at, awake_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?,"
        " (SELECT game_minutes FROM campaign WHERE campaign_id = ?),"
        " (SELECT game_minutes FROM campaign WHERE campaign_id = ?))",
        (campaign_id, player_id, name, location_id, money_pennies, background, keepsake, family, gender, campaign_id,
         campaign_id),
    )
    values = dict.fromkeys(ATTRIBUTES, DEFAULT_ATTRIBUTE) | dict(attributes or {})
    conn.executemany(
        "INSERT INTO player_attribute (campaign_id, player_id, attribute_id, value) VALUES (?, ?, ?, ?)",
        [(campaign_id, player_id, attribute, value) for attribute, value in values.items()],
    )
    for skill_id, value in (skills or {}).items():
        conn.execute(
            "INSERT INTO player_skill (campaign_id, player_id, skill_id, value) VALUES (?, ?, ?, ?)",
            (campaign_id, player_id, skill_id, value),
        )
    if rules.MAGIC is not None:  # a new student arrives with a full charge (decision 255)
        conn.execute(
            "UPDATE player SET charge = ?, charge_at = arrived_at WHERE campaign_id = ? AND player_id = ?",
            (rules.charge_cap(values), campaign_id, player_id),
        )


def create_campaign_from_content(
    conn: sqlite3.Connection, campaign_id: str, content: Content, *, seed: int | None = None
) -> str:
    """A new campaign with the test character from the content, in one transaction. Returns the player_id."""
    start = content.start_player
    conn.execute("BEGIN IMMEDIATE")
    try:
        create_campaign(conn, campaign_id, seed=seed)
        create_player(
            conn,
            campaign_id,
            start.player_id,
            name=start.name,
            location_id=start.location_id,
            money_pennies=start.money_pennies,
            attributes=start.attributes,
            skills=start.skills,
        )
        effects: list[Effect] = [AddItems(item_id=i, quantity=q) for i, q in start.items.items()]
        effects += [SetQuestStatus(quest_id=q, status="active") for q in start.active_quests]
        apply_effects(conn, campaign_id, start.player_id, effects)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return start.player_id


def delete_character(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> bool:
    """Removes a character (decision 278). Alone in its game, the whole game goes; in a shared game only what is the
    character's own (the world and the others stay). Returns True when the whole game went. The caller keeps a copy."""
    others = conn.execute(
        "SELECT COUNT(*) FROM player WHERE campaign_id = ? AND player_id != ?", (campaign_id, player_id)
    ).fetchone()[0]
    tables = [
        (name, {row[1] for row in conn.execute(f"PRAGMA table_info({name})")})
        for (name,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")
    ]
    conn.execute("PRAGMA foreign_keys = OFF")  # deleted together; checked below
    try:
        with conn:
            for name, columns in tables:
                if "campaign_id" not in columns:
                    continue
                if not others:
                    conn.execute(f"DELETE FROM {name} WHERE campaign_id = ?", (campaign_id,))
                elif "player_id" in columns:
                    conn.execute(f"DELETE FROM {name} WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id))
            broken = conn.execute("PRAGMA foreign_key_check").fetchall()
            if broken:
                raise ApplyError(f"deleting {player_id!r} would leave {len(broken)} broken references")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    return not others


MAX_NARRATION = 2000  # as the CHECK on exchange.narration


def edit_narration(conn: sqlite3.Connection, campaign_id: str, player_id: str, request_id: str, text: str) -> bool:
    """The player rewrites a narration by hand (decision 275): from now on the model reads this version as what
    happened. Only the story text changes; for changes to the game, the input is taken back. False: no such turn."""
    text = text.replace("\r\n", "\n").strip()
    if not 1 <= len(text) <= MAX_NARRATION:
        raise ValueError(f"The story text needs 1 to {MAX_NARRATION} characters.")
    with conn:
        changed = conn.execute(
            "UPDATE exchange SET narration = ?, ideas = '', sight = '' WHERE campaign_id = ? AND player_id = ? AND request_id = ?",
            (text, campaign_id, player_id, request_id),
        ).rowcount
    return changed == 1


def create_character(
    conn: sqlite3.Connection, campaign_id: str, sheet: character.CharacterSheet, content: Content
) -> str:
    """Creates a newly made character in one transaction (step 1i). Returns the player_id.

    The sheet is checked first; every deviation is a `CharacterError`, and nothing changes.
    No turn: like setting up a campaign, this raises neither time nor revision (decision 149).
    """
    character.check_sheet(sheet, content)
    kit = content.start_kits[sheet.kit_id]
    player_id = sheet.player_id
    conn.execute("BEGIN IMMEDIATE")
    try:
        if conn.execute("SELECT 1 FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone() is None:
            raise character.CharacterError("unknown_campaign", "There is no such campaign.")
        taken = conn.execute(
            "SELECT 1 FROM player WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
        ).fetchone()
        if taken:
            raise character.CharacterError("player_exists", f"There is already a character named {sheet.name!r}.")
        create_player(
            conn,
            campaign_id,
            player_id,
            name=sheet.name,
            location_id=content.start_location_id,
            money_pennies=kit.money_pennies,
            attributes=character.check_attributes(sheet.attributes),
            skills=character.check_skills(sheet.main_skills, sheet.side_skills),
            background=sheet.background,
            keepsake=sheet.keepsake,
            family=sheet.family_id or "",
            gender=sheet.gender,
        )
        effects: list[Effect] = [AddItems(item_id=i, quantity=q) for i, q in kit.items.items()]
        if sheet.formula_id is not None and rules.MAGIC is not None:  # decision 277: known from home
            effects.append(AddFormula(formula_id=sheet.formula_id, mastery=rules.MAGIC.learned_mastery))
        apply_effects(conn, campaign_id, player_id, effects)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return player_id


def apply_effects(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effects: list[Effect]
) -> None:
    for effect in effects:
        match effect:
            case RemoveItems():
                _remove_items(conn, campaign_id, player_id, effect)
            case LoseKeepsake():
                conn.execute("UPDATE player SET keepsake = '' WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id))
            case AddItems():
                _add_items(conn, campaign_id, player_id, effect)
            case AddMoney():
                _add_money(conn, campaign_id, player_id, effect)
            case PayMoney():
                _pay_money(conn, campaign_id, player_id, effect)
            case TakeFromNpc():
                _take_from_npc(conn, campaign_id, effect)
            case SetQuestStatus():
                _set_quest_status(conn, campaign_id, player_id, effect)
            case AdvanceTime():
                _advance_time(conn, campaign_id, effect)
            case EnterLocation():
                _enter_location(conn, campaign_id, player_id, effect)
            case OpenRoll():
                _open_roll(conn, campaign_id, player_id, effect)
            case ClearOpenRoll():
                _clear_open_roll(conn, campaign_id, player_id)
            case AdjustSkill():
                _adjust_skill(conn, campaign_id, player_id, effect)
            case MarkSkillScene():
                _mark_skill_scene(conn, campaign_id, player_id, effect)
            case GrantAttributePoints():
                _grant_attribute_points(conn, campaign_id, player_id, effect)
            case SetMilestone():
                conn.execute("INSERT INTO milestone (campaign_id, player_id, at, why) VALUES (?, ?, ?, ?)", (campaign_id, player_id, effect.at, effect.why))
            case LearnKnowledge():
                _learn_knowledge(conn, campaign_id, player_id, effect)
            case CreateNpc():
                _create_npc(conn, campaign_id, effect)
            case SetBond():
                _set_bond(conn, campaign_id, player_id, effect)
            case SetSecret():
                _set_secret(conn, campaign_id, effect)
            case SetDepth():
                _set_depth(conn, campaign_id, effect)
            case AddPlaceMemory():
                _add_place_memory(conn, campaign_id, effect)
            case AddFact():
                _add_fact(conn, campaign_id, player_id, effect)
            case CreateCampaignPage():
                _create_campaign_page(conn, campaign_id, effect)
            case DayChange():
                _day_change(conn, campaign_id, effect)
            case Wear():
                conn.execute("UPDATE player SET awake_since = MAX(0, awake_since - ?) WHERE campaign_id = ? AND player_id = ?",
                             (effect.minutes, campaign_id, player_id))
            case Rest():
                _rest(conn, campaign_id, player_id, effect)
            case AddScarcity():
                _add_scarcity(conn, campaign_id, effect)
            case AdjustAttribute():
                _adjust_attribute(conn, campaign_id, player_id, effect)
            case SetFollows():
                _npc_update(conn, campaign_id, effect.npc_id, "follows", player_id if effect.follows else None)
            case MoveNpc():
                _npc_update(conn, campaign_id, effect.npc_id, "location_id", effect.location_id)
            case AwardPoints():
                _award_points(conn, campaign_id, effect.circle_id, effect.points)
            case AddAppointment():  # decision 265
                conn.execute(
                    "INSERT INTO appointment (campaign_id, player_id, npc_id, location_id, day, start, what, kind)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (campaign_id, player_id, effect.npc_id, effect.location_id, effect.day, effect.start, effect.what,
                     effect.kind),
                )
            case SetAppointment():
                cursor = conn.execute(
                    "UPDATE appointment SET status = ? WHERE campaign_id = ? AND player_id = ? AND appointment_id = ?"
                    " AND status = 'open'", (effect.status, campaign_id, player_id, effect.appointment_id))
                if cursor.rowcount != 1:
                    raise ApplyError(f"appointment {effect.appointment_id} is not open")
            case AddMark():  # decision 266
                conn.execute("INSERT INTO mark (campaign_id, player_id, subject, day, kind, score) VALUES (?, ?, ?, ?, ?, ?)",
                             (campaign_id, player_id, effect.subject, effect.day, effect.kind, effect.score))
            case SetThreadOutcome():  # decision 267
                conn.execute("INSERT OR REPLACE INTO thread_outcome (campaign_id, thread, day, text) VALUES (?, ?, ?, ?)",
                             (campaign_id, effect.thread, effect.day, effect.text))
            case SetRealms():  # decision 388
                _world(conn, campaign_id, effect.world)
            case SetNpcGone():  # decision 282
                conn.execute("UPDATE npc SET gone = ?, gone_why = ?, location_id = ?, follows = NULL"
                             " WHERE campaign_id = ? AND npc_id = ?",
                             (effect.how, effect.why, schedule.GONE, campaign_id, effect.npc_id))
            case SetNpcBack():  # decision 284
                conn.execute("UPDATE npc SET gone = NULL, gone_why = '', location_id = ? WHERE campaign_id = ?"
                             " AND npc_id = ?", (effect.location_id, campaign_id, effect.npc_id))
            case AddTalk():
                conn.execute("INSERT INTO talk (campaign_id, day, text) VALUES (?, ?, ?)",
                             (campaign_id, effect.day, effect.text))
            case SetDuel():  # decision 268
                if effect.over:
                    conn.execute("DELETE FROM duel WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id))
                else:
                    conn.execute("INSERT OR REPLACE INTO duel (campaign_id, player_id, npc_id, wins, losses)"
                                 " VALUES (?, ?, ?, ?, ?)", (campaign_id, player_id, effect.npc_id, effect.wins,
                                                             effect.losses))
            case AddCharge():  # decision 343
                conn.execute("INSERT INTO charge (campaign_id, player_id, kind, npc_id, text, witnesses, game_minutes, status)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (campaign_id, player_id, effect.kind, effect.npc_id, effect.text,
                              json.dumps(list(effect.witnesses)), effect.at, effect.status))
            case CloseCharges():
                conn.execute("UPDATE charge SET status = ? WHERE campaign_id = ? AND player_id = ?"
                             " AND status IN ('called', 'appeal')", (effect.verdict, campaign_id, player_id))
            case ReopenCharges():
                conn.execute("UPDATE charge SET status = 'appeal' WHERE campaign_id = ? AND player_id = ?"
                             " AND status = 'expelled'", (campaign_id, player_id))
            case SetStanding():
                conn.execute("INSERT INTO standing (campaign_id, player_id, standing, since_day, until_day)"
                             " VALUES (?, ?, ?, ?, ?) ON CONFLICT (campaign_id, player_id) DO UPDATE SET"
                             " standing = excluded.standing, since_day = excluded.since_day, until_day = excluded.until_day",
                             (campaign_id, player_id, effect.standing, effect.day, effect.until_day))
            case CloseFinal():  # decision 392; a critical success also passes: the better result stands
                conn.execute("INSERT INTO final_exam (campaign_id, player_id, day, result, again_day) VALUES (?, ?, ?, ?, ?)"
                             " ON CONFLICT (campaign_id, player_id, day) DO UPDATE SET result = excluded.result, again_day = excluded.again_day",
                             (campaign_id, player_id, effect.day, effect.result, effect.again_day))
            case AddOffers():
                conn.executemany("INSERT INTO offer (campaign_id, player_id, power, name, place, post, asks, why, claim, day, until_day)"
                                 " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                 [(campaign_id, player_id, o.power, o.name, o.place, o.post, o.asks, o.why, o.claim, o.day, o.until_day)
                                  for o in effect.offers])
            case SetOffer():
                cursor = conn.execute("UPDATE offer SET status = ?, status_day = ? WHERE campaign_id = ? AND player_id = ? AND offer_id = ?",
                                      (effect.status, effect.day, campaign_id, player_id, effect.offer_id))
                if cursor.rowcount != 1:
                    raise ApplyError(f"there is no offer {effect.offer_id}")
            case SetDemerits():
                conn.execute("UPDATE player SET demerits = ? WHERE campaign_id = ? AND player_id = ?",
                             (effect.demerits, campaign_id, player_id))
            case Unlock():
                conn.execute("INSERT OR IGNORE INTO unlocked (campaign_id, location_id) VALUES (?, ?)",
                             (campaign_id, effect.location_id))
            case AddPlace():  # decision 289
                conn.execute("INSERT INTO grown_place (campaign_id, location_id, parent_id, name, description,"
                             " game_minutes) VALUES (?, ?, ?, ?, ?, ?)",
                             (campaign_id, effect.location_id, effect.parent_id, effect.name, effect.description,
                              _game_minutes_now(conn, campaign_id)))
                if effect.x is not None and effect.y is not None:  # decision 361
                    conn.execute("INSERT INTO grown_spot (campaign_id, location_id, x, y) VALUES (?, ?, ?, ?)",
                                 (campaign_id, effect.location_id, effect.x, effect.y))
            case AddWay():  # decision 361
                conn.execute("INSERT OR IGNORE INTO grown_way (campaign_id, a, b, minutes) VALUES (?, ?, ?, ?)",
                             (campaign_id, effect.a, effect.b, effect.minutes))
            case SetStory():
                now = _game_minutes_now(conn, campaign_id)
                conn.execute("INSERT INTO storyline (campaign_id, story_id, title, now, location_id, over, begun, touched)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (campaign_id, story_id) DO UPDATE SET"
                             " now = excluded.now, location_id = coalesce(excluded.location_id, location_id),"
                             " over = excluded.over, touched = excluded.touched",
                             (campaign_id, effect.story_id, effect.title, effect.now, effect.location_id, int(effect.over),
                              now, now))
            case AddCondition():  # decision 294
                if effect.instead:
                    conn.execute("UPDATE body_condition SET until = ? WHERE campaign_id = ? AND npc_id IS ? AND player_id = ?"
                                 " AND kind = ? AND until > ?", (effect.since, campaign_id, effect.npc_id, player_id, effect.kind, effect.since))
                conn.execute("INSERT INTO body_condition (campaign_id, npc_id, player_id, kind, text, serious, since, until)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (campaign_id, effect.npc_id, player_id, effect.kind,
                                                                  effect.text, int(effect.serious), effect.since, effect.until))
            case SetNpcState():
                conn.execute("UPDATE npc SET state = ?, state_at = ? WHERE campaign_id = ? AND npc_id = ?",
                             (effect.text[:200], effect.at, campaign_id, effect.npc_id))
            case AddDeed():
                conn.execute("INSERT INTO deed (campaign_id, player_id, text, location_id, witnesses, game_minutes)"
                             " VALUES (?, ?, ?, ?, ?, ?)", (campaign_id, player_id, effect.text, effect.location_id,
                                                            json.dumps(list(effect.witnesses)), effect.at))
            case AddWord():  # decision 295
                conn.execute("INSERT INTO word (campaign_id, player_id, holder, teller_id, text, game_minutes)"
                             " VALUES (?, ?, ?, ?, ?, ?)", (campaign_id, player_id, effect.holder, effect.teller_id,
                                                            effect.text, effect.at))
            case MarkSpread():
                conn.execute("UPDATE deed SET spread = 1 WHERE campaign_id = ? AND player_id = ? AND deed_id <= ?",
                             (campaign_id, player_id, effect.upto_deed))
                for debt_id in effect.pressed:  # decision 297
                    conn.execute("UPDATE debt SET pressed = 1 WHERE campaign_id = ? AND debt_id = ?", (campaign_id, debt_id))
                if effect.away is not None:  # decision 298
                    conn.execute("UPDATE player SET away_pressed = ? WHERE campaign_id = ? AND player_id = ?",
                                 (int(effect.away), campaign_id, player_id))
            case AddDebt():
                conn.execute("INSERT INTO debt (campaign_id, player_id, npc_id, lent, owed, due_day, terms, game_minutes)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (campaign_id, player_id, effect.npc_id, effect.lent,
                                                                  effect.owed, effect.due_day, effect.terms[:120], effect.at))
            case ReduceDebt():
                _reduce_debt(conn, campaign_id, player_id, effect)
            case AddLore():  # decision 289
                conn.execute("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, ?, ?, ?)",
                             (campaign_id, effect.about, effect.text, _game_minutes_now(conn, campaign_id)))
            case SetCharge():
                _player_update(conn, campaign_id, player_id, "charge = ?, charge_at = ?", (effect.charge, effect.at))
            case SetBurn():
                _player_update(conn, campaign_id, player_id, "burn = ?, storm_marks = storm_marks + ?",
                               (effect.malus, effect.marks))
            case LowerAttribute():
                conn.execute(
                    "UPDATE player_attribute SET value = MAX(1, value - ?)"
                    " WHERE campaign_id = ? AND player_id = ? AND attribute_id = ?",
                    (effect.points, campaign_id, player_id, effect.attribute),
                )
            case AddFormula():
                conn.execute(
                    "INSERT INTO player_formula (campaign_id, player_id, formula_id, mastery, learned_at)"
                    " VALUES (?, ?, ?, ?, (SELECT game_minutes FROM campaign WHERE campaign_id = ?))",
                    (campaign_id, player_id, effect.formula_id, effect.mastery, campaign_id),
                )
            case AdjustFormula():
                cursor = conn.execute(
                    "UPDATE player_formula SET mastery = MIN(100, mastery + ?), ticks = ticks + ?"
                    " WHERE campaign_id = ? AND player_id = ? AND formula_id = ?",
                    (effect.points, effect.ticks, campaign_id, player_id, effect.formula_id),
                )
                if cursor.rowcount != 1:
                    raise ApplyError(f"Formula {effect.formula_id!r} is not learned")
            case SetCircle():
                conn.execute("UPDATE player SET circle = ? WHERE campaign_id = ? AND player_id = ?",
                             (effect.circle_id, campaign_id, player_id))
            case WeeksPassed():  # decision 393: told, not kept
                pass
            case _:
                raise TypeError(f"Nothing applies the effect {type(effect).__name__}")


def bump_revision(conn: sqlite3.Connection, campaign_id: str) -> int:
    """Raises the revision by 1 and returns the new value."""
    row = conn.execute(
        "UPDATE campaign SET revision = revision + 1 WHERE campaign_id = ? RETURNING revision",
        (campaign_id,),
    ).fetchone()
    if row is None:
        raise ApplyError(f"Campaign {campaign_id!r} does not exist")
    return row["revision"]


def record_turn(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    player_id: str,
    action_json: str,
    revision_before: int,
    result: TurnResult,
    context_json: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO turn (campaign_id, request_id, player_id, action_json, status,"
        " reject_code, message, effects_json, check_json, revision_before, revision_after, context_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            campaign_id,
            result.request_id,
            player_id,
            action_json,
            result.status,
            result.reject_code,
            result.message,
            EFFECTS.dump_json(result.effects).decode(),
            result.check.model_dump_json() if result.check else None,
            revision_before,
            result.revision,
            context_json,
        ),
    )


# --- single effects; each checks by its row count that it really hit something ---


def _remove_items(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: RemoveItems
) -> None:
    cursor = conn.execute(
        "UPDATE inventory SET quantity = quantity - ?"
        " WHERE campaign_id = ? AND player_id = ? AND item_id = ? AND quantity >= ?",
        (effect.quantity, campaign_id, player_id, effect.item_id, effect.quantity),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Too few {effect.item_id!r} to remove")


def _add_items(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: AddItems
) -> None:
    conn.execute(
        "INSERT INTO inventory (campaign_id, player_id, item_id, quantity) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (campaign_id, player_id, item_id)"
        " DO UPDATE SET quantity = quantity + excluded.quantity",
        (campaign_id, player_id, effect.item_id, effect.quantity),
    )


def _add_money(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: AddMoney
) -> None:
    cursor = conn.execute(
        "UPDATE player SET money_pennies = money_pennies + ?"
        " WHERE campaign_id = ? AND player_id = ?",
        (effect.pennies, campaign_id, player_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Spielfigur {player_id!r} existiert nicht")


def _pay_money(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: PayMoney) -> None:
    cursor = conn.execute(
        "UPDATE player SET money_pennies = money_pennies - ? WHERE campaign_id = ? AND player_id = ? AND money_pennies >= ?",
        (effect.pennies, campaign_id, player_id, effect.pennies),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Character {player_id!r} is missing or has too little money")
    if effect.npc_id is not None:
        conn.execute(
            "UPDATE npc SET money_pennies = money_pennies + ? WHERE campaign_id = ? AND npc_id = ?",
            (effect.pennies, campaign_id, effect.npc_id),
        )


def _take_from_npc(conn: sqlite3.Connection, campaign_id: str, effect: TakeFromNpc) -> None:
    cursor = conn.execute(
        "UPDATE npc SET money_pennies = money_pennies - ? WHERE campaign_id = ? AND npc_id = ? AND money_pennies >= ?",
        (effect.pennies, campaign_id, effect.npc_id, effect.pennies),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"NPC {effect.npc_id!r} is missing or has too little")


def _game_minutes_now(conn: sqlite3.Connection, campaign_id: str) -> int:
    return conn.execute("SELECT game_minutes FROM campaign WHERE campaign_id = ?", (campaign_id,)).fetchone()[0]


def _set_bond(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: SetBond) -> None:
    conn.execute(
        "INSERT INTO npc_bond (campaign_id, npc_id, player_id, attitude) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (campaign_id, npc_id, player_id) DO UPDATE SET attitude = excluded.attitude",
        (campaign_id, effect.npc_id, player_id, effect.attitude),
    )
    key = (campaign_id, effect.npc_id, player_id)
    old = conn.execute("SELECT tie FROM npc_bond WHERE campaign_id = ? AND npc_id = ? AND player_id = ?", key).fetchone()[0]
    tie = old if effect.tie is None else "" if effect.tie == bonds.OVER else effect.tie
    if tie and not bonds.holds(tie, effect.attitude):  # decision 401: no friend who has come to hate the character
        tie = ""
    if tie != old:
        conn.execute("UPDATE npc_bond SET tie = ?, tie_since = ? WHERE campaign_id = ? AND npc_id = ? AND player_id = ?",
                     (tie, _game_minutes_now(conn, campaign_id) if tie else None, *key))
    if effect.text:
        conn.execute(
            "INSERT INTO npc_memory (campaign_id, npc_id, player_id, text, game_minutes) VALUES (?, ?, ?, ?, ?)",
            (campaign_id, effect.npc_id, player_id, effect.text, _game_minutes_now(conn, campaign_id)),
        )


def _set_secret(conn: sqlite3.Connection, campaign_id: str, effect: SetSecret) -> None:
    cursor = conn.execute(
        "UPDATE npc SET secret = ? WHERE campaign_id = ? AND npc_id = ? AND secret = ''",
        (effect.text, campaign_id, effect.npc_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"NPC {effect.npc_id!r} is missing or has a secret already")


def _set_depth(conn: sqlite3.Connection, campaign_id: str, effect: SetDepth) -> None:
    """Decision 372: only a person still thin gets depth; what is there already stays."""
    cursor = conn.execute(
        "UPDATE npc SET wants = ?, fears = ?, edges = ? WHERE campaign_id = ? AND npc_id = ? AND wants = '' AND fears = ''",
        (effect.wants, effect.fears, effect.edges, campaign_id, effect.npc_id))
    if cursor.rowcount != 1:
        raise ApplyError(f"NPC {effect.npc_id!r} is missing or known better already")


def _add_place_memory(conn: sqlite3.Connection, campaign_id: str, effect: AddPlaceMemory) -> None:
    conn.execute(
        "INSERT INTO place_memory (campaign_id, location_id, text, game_minutes) VALUES (?, ?, ?, ?)",
        (campaign_id, effect.location_id, effect.text, _game_minutes_now(conn, campaign_id)),
    )


def _set_quest_status(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: SetQuestStatus
) -> None:
    conn.execute(
        "INSERT INTO quest_state (campaign_id, player_id, quest_id, status) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (campaign_id, player_id, quest_id) DO UPDATE SET status = excluded.status",
        (campaign_id, player_id, effect.quest_id, effect.status),
    )


def _advance_time(conn: sqlite3.Connection, campaign_id: str, effect: AdvanceTime) -> None:
    cursor = conn.execute(
        "UPDATE campaign SET game_minutes = game_minutes + ? WHERE campaign_id = ?",
        (effect.minutes, campaign_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Campaign {campaign_id!r} does not exist")


def _enter_location(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: EnterLocation
) -> None:
    cursor = conn.execute(
        "UPDATE player SET location_id = ?, arrived_at = ? WHERE campaign_id = ? AND player_id = ?",
        (effect.location_id, effect.arrived_at, campaign_id, player_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Spielfigur {player_id!r} existiert nicht")
    # Companions go wherever the character goes: also when the patrol sends them to bed or a collapse ends in the
    # infirmary (measured by the long-run harness, decision 263).
    conn.execute("UPDATE npc SET location_id = ? WHERE campaign_id = ? AND follows = ?",
                 (effect.location_id, campaign_id, player_id))


def _open_roll(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: OpenRoll) -> None:
    # If a roll is open already, this violates the primary key: IntegrityError, rollback.
    conn.execute(
        "INSERT INTO open_roll (campaign_id, player_id, skill_id, difficulty, dc, bonus,"
        " ticks_on_success, reason, minutes, scene, on_success_json, npc_roll_json, cast_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            campaign_id,
            player_id,
            effect.skill_id,
            effect.difficulty,
            effect.dc,
            effect.bonus,
            effect.ticks_on_success,
            effect.reason,
            effect.minutes,
            effect.scene,
            CONSEQUENCES.dump_json(effect.on_success).decode(),
            effect.npc_roll.model_dump_json() if effect.npc_roll else None,
            effect.cast.model_dump_json() if effect.cast else None,
        ),
    )


def _clear_open_roll(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> None:
    cursor = conn.execute(
        "DELETE FROM open_roll WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id)
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"No open roll of {player_id!r}")


def _adjust_skill(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: AdjustSkill
) -> None:
    if not effect.points and not effect.ticks:
        return  # only for the page: nothing new this time (decision 400)
    # First UPDATE, then INSERT: an upsert would check the CHECKs on the new value alone,
    # and the change in ticks can be negative.
    cursor = conn.execute(
        "UPDATE player_skill SET value = value + ?, ticks = ticks + ?, ups = ups + ?"
        " WHERE campaign_id = ? AND player_id = ? AND skill_id = ?",
        (effect.points, effect.ticks, effect.points, campaign_id, player_id, effect.skill_id),
    )
    if cursor.rowcount == 0:
        conn.execute(
            "INSERT INTO player_skill (campaign_id, player_id, skill_id, value, ticks, ups)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (campaign_id, player_id, effect.skill_id, effect.points, effect.ticks, effect.points),
        )


def _mark_skill_scene(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: MarkSkillScene
) -> None:
    conn.execute(
        "INSERT INTO player_skill (campaign_id, player_id, skill_id, ticked_scene) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (campaign_id, player_id, skill_id) DO UPDATE SET ticked_scene = excluded.ticked_scene",
        (campaign_id, player_id, effect.skill_id, effect.scene),
    )


def _grant_attribute_points(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: GrantAttributePoints
) -> None:
    cursor = conn.execute(
        "UPDATE player SET attribute_points = attribute_points + ?"
        " WHERE campaign_id = ? AND player_id = ?",
        (effect.points, campaign_id, player_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Spielfigur {player_id!r} existiert nicht")


def _learn_knowledge(
    conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: LearnKnowledge
) -> None:
    # What is known stays known; learning twice changes nothing.
    conn.execute(
        "INSERT OR IGNORE INTO player_knowledge (campaign_id, player_id, page_id, skill_id, difficulty)"
        " VALUES (?, ?, ?, ?, ?)",
        (campaign_id, player_id, effect.page_id, effect.skill_id, effect.difficulty),
    )


def _create_npc(conn: sqlite3.Connection, campaign_id: str, effect: CreateNpc) -> None:
    unknown = set(effect.attributes) - set(ATTRIBUTES)
    if unknown:
        raise ApplyError(f"Unbekannte Attribute: {sorted(unknown)}")
    values = dict.fromkeys(ATTRIBUTES, DEFAULT_ATTRIBUTE) | effect.attributes
    conn.execute(
        "INSERT INTO npc (campaign_id, npc_id, template_id, name, description, location_id, wants, fears,"
        " money_pennies, role, home, circle, edges, origin) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            campaign_id,
            effect.npc_id,
            effect.template_id,
            effect.name,
            effect.description,
            effect.location_id,
            effect.wants,
            effect.fears,
            effect.money_pennies,
            effect.role,
            effect.home,
            effect.circle,
            effect.edges,
            effect.origin,
        ),
    )
    conn.executemany(
        "INSERT INTO npc_attribute (campaign_id, npc_id, attribute_id, value) VALUES (?, ?, ?, ?)",
        [(campaign_id, effect.npc_id, attribute, value) for attribute, value in values.items()],
    )
    for skill_id, value in effect.skills.items():
        conn.execute(
            "INSERT INTO npc_skill (campaign_id, npc_id, skill_id, value) VALUES (?, ?, ?, ?)",
            (campaign_id, effect.npc_id, skill_id, value),
        )


def _npc_update(conn: sqlite3.Connection, campaign_id: str, npc_id: str, column: str, value: str | None) -> None:
    """Companions (decision 252): who an NPC follows, and where it is."""
    if column not in ("follows", "location_id"):
        raise ApplyError(f"Column {column!r} is not written like this")
    cursor = conn.execute(f"UPDATE npc SET {column} = ? WHERE campaign_id = ? AND npc_id = ?", (value, campaign_id, npc_id))
    if cursor.rowcount != 1:
        raise ApplyError(f"NPC {npc_id!r} existiert nicht")


def _add_fact(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: AddFact) -> None:
    conn.execute(
        "INSERT INTO fact (campaign_id, player_id, kind, text, subject, source_npc_id, game_minutes)"
        " VALUES (?, ?, ?, ?, ?, ?, (SELECT game_minutes FROM campaign WHERE campaign_id = ?))",
        (campaign_id, player_id, effect.kind, effect.text, effect.subject, effect.source_npc_id, campaign_id),
    )


def _create_campaign_page(conn: sqlite3.Connection, campaign_id: str, effect: CreateCampaignPage) -> None:
    conn.execute(
        "INSERT INTO campaign_page (campaign_id, page_id, template, type, title, text, location_page, frequency,"
        " value_pennies, gather_skill) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            campaign_id,
            effect.page_id,
            effect.template,
            effect.page_type,
            effect.title,
            effect.text,
            effect.where,
            effect.frequency,
            effect.value_pennies,
            effect.gather_skill,
        ),
    )


def _award_points(conn: sqlite3.Connection, campaign_id: str, circle_id: str, points: int) -> None:
    conn.execute(
        "INSERT INTO circle_points (campaign_id, circle_id, points) VALUES (?, ?, ?)"
        " ON CONFLICT (campaign_id, circle_id) DO UPDATE SET points = points + excluded.points",
        (campaign_id, circle_id, points),
    )


def _reduce_debt(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: ReduceDebt) -> None:
    """Oldest debt to this lender first; what is paid beyond all of them is a gift (decision 297)."""
    left = effect.pennies
    for debt_id, owed in conn.execute("SELECT debt_id, owed FROM debt WHERE campaign_id = ? AND player_id = ? AND npc_id = ?"
                                      " AND owed > 0 ORDER BY debt_id", (campaign_id, player_id, effect.npc_id)).fetchall():
        paid = min(owed, left)
        conn.execute("UPDATE debt SET owed = owed - ? WHERE debt_id = ?", (paid, debt_id))
        left -= paid
        if not left:
            break


def _world(conn: sqlite3.Connection, campaign_id: str, moved: WorldDrift) -> None:
    """How the realms stand after a step of the drift (decision 386)."""
    conn.executemany("INSERT OR REPLACE INTO world_condition (campaign_id, what, value) VALUES (?, ?, ?)",
                     [(campaign_id, what, value) for what, value in moved.values.items()])
    conn.executemany("INSERT OR REPLACE INTO world_ruler (campaign_id, realm, name, age, since) VALUES (?, ?, ?, ?, ?)",
                     [(campaign_id, realm, ruler.name, ruler.age, ruler.since) for realm, ruler in moved.rulers.items()])
    conn.executemany("INSERT OR REPLACE INTO world_happening (campaign_id, kind, realm, other, day, ended, who) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     [(campaign_id, h.kind, h.realm, h.other, h.day, h.ended, h.who) for h in moved.happenings])
    conn.executemany("INSERT INTO realm_deed (campaign_id, day, realm, other, what, shift, reach, text, known)"
                     " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                     [(campaign_id, d.day, d.realm, d.other, d.what, d.shift, d.reach, d.text, int(d.known)) for d in moved.deeds])
    conn.executemany("UPDATE realm_decree SET over = 1 WHERE campaign_id = ? AND realm = ? AND text = ? AND since = ?",
                     [(campaign_id, d.realm, d.text, d.since) for d in moved.ended])  # decision 391
    conn.executemany("INSERT INTO realm_decree (campaign_id, realm, helps, costs, other, text, since) VALUES (?, ?, ?, ?, ?, ?, ?)",
                     [(campaign_id, d.realm, d.helps, d.costs, d.other, d.text, d.since) for d in moved.decrees])


def set_world(conn: sqlite3.Connection, campaign_id: str, moved: WorldDrift) -> None:
    """The author moves the realms in the engine room (374), in one transaction."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        _world(conn, campaign_id, moved)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _day_change(conn: sqlite3.Connection, campaign_id: str, effect: DayChange) -> None:
    if effect.cup_year is not None:  # decision 266: the year's Cup is awarded, the new year starts at nothing
        if effect.cup_winner is not None:
            points = conn.execute("SELECT points FROM circle_points WHERE campaign_id = ? AND circle_id = ?",
                                  (campaign_id, effect.cup_winner)).fetchone()
            conn.execute("INSERT OR REPLACE INTO cup_winner (campaign_id, year, circle_id, points) VALUES (?, ?, ?, ?)",
                         (campaign_id, effect.cup_year, effect.cup_winner, points[0] if points else 0))
        conn.execute("UPDATE circle_points SET points = 0 WHERE campaign_id = ?", (campaign_id,))
    if effect.world is not None:
        _world(conn, campaign_id, effect.world)
    for npc_id, pennies in effect.purses.items():  # decision 321
        conn.execute("UPDATE npc SET money_pennies = MAX(money_pennies, ?) WHERE campaign_id = ? AND npc_id = ?",
                     (pennies, campaign_id, npc_id))
    for circle_id, points in effect.points.items():  # decision 256
        _award_points(conn, campaign_id, circle_id, points)
    for day in effect.players:
        if day.ate and not MEALS_PROVIDED:  # the academy feeds everyone (decision 254)
            _remove_items(conn, campaign_id, day.player_id, RemoveItems(item_id=RATION, quantity=1))
        cursor = conn.execute(
            "UPDATE player SET hunger = ?, money_pennies = money_pennies + ? WHERE campaign_id = ? AND player_id = ?",
            (day.hunger, day.allowance, campaign_id, day.player_id),  # decision 297: the week's money from home
        )
        if cursor.rowcount != 1:
            raise ApplyError(f"Spielfigur {day.player_id!r} existiert nicht")


def _player_update(conn: sqlite3.Connection, campaign_id: str, player_id: str, assignments: str, values: tuple) -> None:
    cursor = conn.execute(
        f"UPDATE player SET {assignments} WHERE campaign_id = ? AND player_id = ?", (*values, campaign_id, player_id)
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Spielfigur {player_id!r} existiert nicht")


def _rest(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: Rest) -> None:
    cursor = conn.execute(
        "UPDATE player SET fatigue_debt = ?, awake_since = ? WHERE campaign_id = ? AND player_id = ?",
        (effect.debt, effect.awake_since, campaign_id, player_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Spielfigur {player_id!r} existiert nicht")


def _add_scarcity(conn: sqlite3.Connection, campaign_id: str, effect: AddScarcity) -> None:
    conn.execute(
        "INSERT INTO scarcity (campaign_id, location_page, page_id, level, until, reason) VALUES (?, ?, ?, ?, ?, ?)",
        (campaign_id, effect.location_page, effect.page_id, effect.level, effect.until, effect.reason),
    )


def _adjust_attribute(conn: sqlite3.Connection, campaign_id: str, player_id: str, effect: AdjustAttribute) -> None:
    conn.execute(  # an attribute the setting added later has no row yet
        "INSERT OR IGNORE INTO player_attribute (campaign_id, player_id, attribute_id, value) VALUES (?, ?, ?, ?)",
        (campaign_id, player_id, effect.attribute, DEFAULT_ATTRIBUTE),
    )
    points = conn.execute(
        "UPDATE player SET attribute_points = attribute_points - ?"
        " WHERE campaign_id = ? AND player_id = ? AND attribute_points >= ?",
        (effect.points, campaign_id, player_id, effect.points),
    )
    value = conn.execute(
        "UPDATE player_attribute SET value = value + ?"
        " WHERE campaign_id = ? AND player_id = ? AND attribute_id = ? AND value + ? <= ?",
        (effect.points, campaign_id, player_id, effect.attribute, effect.points, MAX_ATTRIBUTE),
    )
    if points.rowcount != 1 or value.rowcount != 1:
        raise ApplyError(f"Attribute {effect.attribute} cannot be raised by {effect.points}")


def record_model_call(
    conn: sqlite3.Connection,
    *,
    month: str,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost_micro_eur: int,
    outcome: str,
) -> None:
    """Logs a call to the model with its cost (step 2a). No game state."""
    conn.execute(
        "INSERT INTO model_call (month, provider, model, input_tokens, output_tokens, cost_micro_eur, outcome)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (month, provider, model, input_tokens, output_tokens, cost_micro_eur, outcome),
    )


def record_exchange(
    conn: sqlite3.Connection,
    *,
    campaign_id: str,
    request_id: str,
    player_id: str,
    player_input: str,
    turn_request_id: str | None,
    narration: str | None,
    chronicle: str | None,
    corrections: tuple[str, ...] = (),
) -> None:
    """An exchange with the game master (step 2b): the model's memory, no hard state. `corrections`: what
    the code refused or trimmed from the model's proposals, one line each (decision 252)."""
    conn.execute(
        "INSERT INTO exchange (campaign_id, request_id, player_id, player_input, turn_request_id, narration, chronicle,"
        " corrections) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (campaign_id, request_id, player_id, player_input, turn_request_id, narration, chronicle,
         "\n".join(line.replace("\n", " ").strip() for line in corrections)),
    )


def record_day_summary(
    conn: sqlite3.Connection, *, campaign_id: str, player_id: str, day: int, upto: int, text: str,
    lasting: tuple[str, ...] = (),
) -> None:
    """A summary of the exchanges up to `upto` (decision 264). Memory of the model, not hard state."""
    conn.execute(
        "INSERT OR REPLACE INTO day_summary (campaign_id, player_id, day, upto, text, lasting) VALUES (?, ?, ?, ?, ?, ?)",
        (campaign_id, player_id, day, upto, text.strip(),
         "\n".join(line.replace("\n", " ").strip() for line in lasting if line.strip())),
    )


def record_chapter(
    conn: sqlite3.Connection, *, campaign_id: str, player_id: str, upto: int, day: int, text: str, lasting: tuple[str, ...],
) -> None:
    """The story so far up to `upto` (decision 315). Memory of the model, not hard state."""
    conn.execute(
        "INSERT OR REPLACE INTO chapter (campaign_id, player_id, upto, day, text, lasting) VALUES (?, ?, ?, ?, ?, ?)",
        (campaign_id, player_id, upto, day, text.strip()[:4000],
         "\n".join(" ".join(line.split()) for line in lasting if line.strip())),
    )


def add_corrections(conn: sqlite3.Connection, *, campaign_id: str, request_id: str, lines: tuple[str, ...]) -> None:
    """Adds correction lines to a stored exchange (decision 252). Memory of the model, not hard state."""
    if not lines:
        return
    text = "\n".join(line.replace("\n", " ").strip() for line in lines)
    cursor = conn.execute(
        "UPDATE exchange SET corrections = CASE WHEN corrections = '' THEN ? ELSE corrections || char(10) || ? END"
        " WHERE campaign_id = ? AND request_id = ?",
        (text, text, campaign_id, request_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Exchange {request_id!r} fehlt")


def amend_narration(conn: sqlite3.Connection, *, campaign_id: str, request_id: str, note: str) -> None:
    """Appends a correction from the code to a stored narration (decision 251), shortening the narration if the
    2000-character limit needs it. Memory of the model, not hard state."""
    suffix = "\n\n" + note.strip()
    cursor = conn.execute(
        "UPDATE exchange SET narration = substr(narration, 1, ?) || ?"
        " WHERE campaign_id = ? AND request_id = ? AND narration IS NOT NULL",
        (max(0, 2000 - len(suffix)), suffix, campaign_id, request_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Exchange {request_id!r} has no narration")


def keep_ideas(conn: sqlite3.Connection, *, campaign_id: str, request_id: str, ideas: str) -> None:
    """What the player might say or do next (decision 414), with the turn it grew out of. For the page only."""
    conn.execute("UPDATE exchange SET ideas = ? WHERE campaign_id = ? AND request_id = ?", (ideas, campaign_id, request_id))


def keep_sight(conn: sqlite3.Connection, *, campaign_id: str, request_id: str, sight: str) -> None:
    """What stands before the character's eyes at the end of a turn (decision 415). For pictures only."""
    conn.execute("UPDATE exchange SET sight = ? WHERE campaign_id = ? AND request_id = ?", (sight, campaign_id, request_id))


def set_narration(conn: sqlite3.Connection, *, campaign_id: str, request_id: str, narration: str) -> None:
    """Adds a narration that failed before. An existing one is never overwritten."""
    cursor = conn.execute(
        "UPDATE exchange SET narration = ? WHERE campaign_id = ? AND request_id = ? AND narration IS NULL",
        (narration, campaign_id, request_id),
    )
    if cursor.rowcount != 1:
        raise ApplyError(f"Exchange {request_id!r} has a narration already or is missing")


def set_seats(conn: sqlite3.Connection, *, campaign_id: str, player_id: str, seats: dict | None) -> None:
    """Who sits next to the character (decision 397); None: they have walked away from the table."""
    if seats is None:
        conn.execute("DELETE FROM table_seats WHERE campaign_id = ? AND player_id = ?", (campaign_id, player_id))
    else:
        conn.execute("INSERT INTO table_seats (campaign_id, player_id, data) VALUES (?, ?, ?)"
                     " ON CONFLICT (campaign_id, player_id) DO UPDATE SET data = excluded.data",
                     (campaign_id, player_id, json.dumps(seats)))


# --- the vault (decision 291): the author's edits between sessions, checked by vault.py ---


def _vault_write(conn: sqlite3.Connection, statements: list[tuple[str, tuple]]) -> None:
    conn.execute("BEGIN IMMEDIATE")
    try:
        for sql, values in statements:
            conn.execute(sql, values)
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def vault_cast(conn: sqlite3.Connection, campaign_id: str, changes: list[tuple]) -> None:
    """The written cast as the author edited it: (npc_id, name, description, wants, fears, secret)."""
    _vault_write(conn, [("UPDATE npc SET name = ?, description = ?, wants = ?, fears = ?, secret = ?"
                         " WHERE campaign_id = ? AND npc_id = ?", (*change[1:], campaign_id, change[0]))
                        for change in changes])


def add_cast(conn: sqlite3.Connection, content: Content) -> None:
    """At the start: someone written after a save began joins it, where they are by now (decision 342)."""
    for campaign_id, minutes in conn.execute("SELECT campaign_id, game_minutes FROM campaign").fetchall():
        there = {row[0] for row in conn.execute("SELECT npc_id FROM npc WHERE campaign_id = ?", (campaign_id,))}
        new = [member for member in content.cast if member.npc_id not in there]
        if not new:
            continue
        day, minute = rules.clock(minutes, content.start_minute_of_day)
        conn.execute("BEGIN IMMEDIATE")
        try:
            for member in new:
                _create_member(conn, campaign_id, member, content, day, minute)
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise


def cast_names(conn: sqlite3.Connection, content: Content) -> None:
    """At the start: saves begun with the other language's names take the ones of the game's language (decision 340). A
    name the author gave stays."""
    names = {member.npc_id: member.name for member in content.cast}
    old = [(names[row[1]], row[0], row[1]) for row in conn.execute("SELECT campaign_id, npc_id, name FROM npc").fetchall()
           if row[1] in names and row[2] != names[row[1]] and other_name(row[1], row[2]) == names[row[1]]]
    if old:
        _vault_write(conn, [("UPDATE npc SET name = ? WHERE campaign_id = ? AND npc_id = ?", values) for values in old])


VAULT_NPC_FIELDS = ("name", "description", "wants", "fears", "secret", "role", "circle", "home", "location_id")


def vault_npc(conn: sqlite3.Connection, campaign_id: str, npc_id: str, **fields) -> None:
    """A person met in play as the author edited them."""
    fields = {key: value for key, value in fields.items() if key in VAULT_NPC_FIELDS}
    if fields:
        sets = ", ".join(f"{key} = ?" for key in fields)
        _vault_write(conn, [(f"UPDATE npc SET {sets} WHERE campaign_id = ? AND npc_id = ?",
                             (*fields.values(), campaign_id, npc_id))])


def vault_place(conn: sqlite3.Connection, campaign_id: str, location_id: str, name: str, description: str) -> None:
    _vault_write(conn, [("UPDATE grown_place SET name = ?, description = ? WHERE campaign_id = ? AND location_id = ?",
                         (name, description, campaign_id, location_id))])


def vault_lore(conn: sqlite3.Connection, campaign_id: str, keep: dict[int, tuple[str, str]],
               new: list[tuple[str, str]]) -> None:
    """Lore as the author left it: lines kept (changed or not) by id, new lines; every other line is forgotten."""
    rows = {row[0]: (row[1], row[2]) for row in conn.execute(
        "SELECT lore_id, about, text FROM lore WHERE campaign_id = ?", (campaign_id,))}
    now = _game_minutes_now(conn, campaign_id)
    statements = [("DELETE FROM lore WHERE lore_id = ?", (lore_id,)) for lore_id in rows if lore_id not in keep]
    statements += [("UPDATE lore SET about = ?, text = ? WHERE lore_id = ?", (*keep[lore_id], lore_id))
                   for lore_id in rows if lore_id in keep and keep[lore_id] != rows[lore_id]]
    statements += [("INSERT INTO lore (campaign_id, about, text, game_minutes) VALUES (?, ?, ?, ?)",
                    (campaign_id, about, text, now)) for about, text in new]
    if statements:
        _vault_write(conn, statements)
