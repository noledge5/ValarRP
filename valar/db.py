"""Schema and connection. Game state is written only in apply.py."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime
from pathlib import Path

from valar.rules import ATTRIBUTES

SCHEMA_VERSION = 50
# Saves from this version on are migrated, older ones are set aside (decision 250).
FIRST_MIGRATABLE = 13
# The app sets saves from before this version aside and starts afresh, though they could be migrated (decisions 365 and 383).
FRESH_START = 42
# MIGRATIONS[n] brings a save from version n to n + 1, as SQL in one transaction (decision 250).
MIGRATIONS: dict[int, str] = {
    # decision 252: companions and corrections
    13: "ALTER TABLE npc ADD COLUMN follows TEXT;"
        " ALTER TABLE exchange ADD COLUMN corrections TEXT NOT NULL DEFAULT ''",
    # decision 254: the setting a campaign belongs to, and the player's Circle
    14: "ALTER TABLE campaign ADD COLUMN setting TEXT NOT NULL DEFAULT 'valar1';"
        " ALTER TABLE player ADD COLUMN circle TEXT",
    # decision 255: magic
    15: "ALTER TABLE player ADD COLUMN charge INTEGER NOT NULL DEFAULT 0 CHECK (charge >= 0);"
        " ALTER TABLE player ADD COLUMN charge_at INTEGER NOT NULL DEFAULT 0 CHECK (charge_at >= 0);"
        " ALTER TABLE player ADD COLUMN burn INTEGER NOT NULL DEFAULT 0 CHECK (burn BETWEEN 0 AND 6);"
        " ALTER TABLE player ADD COLUMN storm_marks INTEGER NOT NULL DEFAULT 0 CHECK (storm_marks >= 0);"
        " ALTER TABLE open_roll ADD COLUMN cast_json TEXT;"
        " CREATE TABLE IF NOT EXISTS player_formula (campaign_id TEXT NOT NULL, player_id TEXT NOT NULL,"
        " formula_id TEXT NOT NULL, mastery INTEGER NOT NULL CHECK (mastery BETWEEN 0 AND 100),"
        " ticks INTEGER NOT NULL DEFAULT 0 CHECK (ticks >= 0), learned_at INTEGER NOT NULL DEFAULT 0,"
        " PRIMARY KEY (campaign_id, player_id, formula_id),"
        " FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT",
    # decision 256: the Circle Cup and opened locks
    16: "CREATE TABLE IF NOT EXISTS circle_points (campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id),"
        " circle_id TEXT NOT NULL, points INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (campaign_id, circle_id)) STRICT;"
        " CREATE TABLE IF NOT EXISTS unlocked (campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id),"
        " location_id TEXT NOT NULL, PRIMARY KEY (campaign_id, location_id)) STRICT",
    # decision 264: day summaries
    17: "CREATE TABLE IF NOT EXISTS day_summary (campaign_id TEXT NOT NULL, player_id TEXT NOT NULL,"
        " day INTEGER NOT NULL CHECK (day >= 1), upto INTEGER NOT NULL, text TEXT NOT NULL CHECK (length(text) BETWEEN 1"
        " AND 1500), lasting TEXT NOT NULL DEFAULT '', PRIMARY KEY (campaign_id, player_id, upto),"
        " FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT",
    # decision 265: appointments, demerits
    18: "ALTER TABLE player ADD COLUMN demerits INTEGER NOT NULL DEFAULT 0 CHECK (demerits >= 0);"
        " CREATE TABLE IF NOT EXISTS appointment (appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, npc_id TEXT, location_id TEXT NOT NULL,"
        " day INTEGER NOT NULL CHECK (day >= 1), start INTEGER NOT NULL CHECK (start BETWEEN 0 AND 1439),"
        " what TEXT NOT NULL CHECK (length(what) BETWEEN 1 AND 120),"
        " kind TEXT NOT NULL DEFAULT 'meeting' CHECK (kind IN ('meeting', 'detention')),"
        " status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'kept', 'missed')),"
        " FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT",
    # decision 266: marks and the Cup's past winners
    19: "CREATE TABLE IF NOT EXISTS mark (mark_id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id TEXT NOT NULL,"
        " player_id TEXT NOT NULL, subject TEXT NOT NULL, day INTEGER NOT NULL CHECK (day >= 1),"
        " kind TEXT NOT NULL CHECK (kind IN ('class', 'exam', 'present', 'absent')),"
        " score INTEGER NOT NULL DEFAULT 0 CHECK (score BETWEEN 0 AND 4),"
        " FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT;"
        " CREATE TABLE IF NOT EXISTS cup_winner (campaign_id TEXT NOT NULL, year INTEGER NOT NULL,"
        " circle_id TEXT NOT NULL, points INTEGER NOT NULL, PRIMARY KEY (campaign_id, year)) STRICT",
    # decision 267: threads that take the character's outcome, and talk of the castle
    20: "CREATE TABLE IF NOT EXISTS thread_outcome (campaign_id TEXT NOT NULL, thread TEXT NOT NULL,"
        " day INTEGER NOT NULL CHECK (day >= 1), text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300),"
        " PRIMARY KEY (campaign_id, thread)) STRICT;"
        " CREATE TABLE IF NOT EXISTS talk (talk_id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id TEXT NOT NULL,"
        " day INTEGER NOT NULL CHECK (day >= 1), text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300)) STRICT",
    # decision 268: duels
    21: "CREATE TABLE IF NOT EXISTS duel (campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, npc_id TEXT NOT NULL,"
        " wins INTEGER NOT NULL DEFAULT 0 CHECK (wins BETWEEN 0 AND 2),"
        " losses INTEGER NOT NULL DEFAULT 0 CHECK (losses BETWEEN 0 AND 2), PRIMARY KEY (campaign_id, player_id)) STRICT",
    # decision 280: the family a student comes from
    22: "ALTER TABLE player ADD COLUMN family TEXT NOT NULL DEFAULT ''",
    # decision 282: someone dies or vanishes after a failure
    23: "ALTER TABLE npc ADD COLUMN gone TEXT CHECK (gone IN ('dead', 'vanished'));"
        " ALTER TABLE npc ADD COLUMN gone_why TEXT NOT NULL DEFAULT '' CHECK (length(gone_why) <= 200)",
}

DEFAULT_ATTRIBUTE = 10  # an attribute without its own row

# All rows belong to a campaign; players also have a player_id.
# Money in Pfennig as a whole number (1 Gulden = 100 Pfennig).
SCHEMA = """
-- `seed`: basis for the code's randomness (decision 62), set at creation.
CREATE TABLE IF NOT EXISTS campaign (
    campaign_id  TEXT NOT NULL PRIMARY KEY,
    revision     INTEGER NOT NULL DEFAULT 0 CHECK (revision >= 0),
    game_minutes INTEGER NOT NULL DEFAULT 0 CHECK (game_minutes >= 0),
    seed         INTEGER NOT NULL,
    setting      TEXT NOT NULL DEFAULT 'valar1'  -- valar/settings/<name> (decision 254)
) STRICT;

CREATE TABLE IF NOT EXISTS player (
    campaign_id   TEXT NOT NULL REFERENCES campaign (campaign_id),
    player_id     TEXT NOT NULL,
    name          TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    money_pennies INTEGER NOT NULL DEFAULT 0 CHECK (money_pennies >= 0),
    attribute_points INTEGER NOT NULL DEFAULT 0 CHECK (attribute_points >= 0),
    arrived_at    INTEGER NOT NULL DEFAULT 0 CHECK (arrived_at >= 0),
    hunger        INTEGER NOT NULL DEFAULT 0 CHECK (hunger BETWEEN 0 AND 4),
    fatigue_debt  INTEGER NOT NULL DEFAULT 0 CHECK (fatigue_debt BETWEEN 0 AND 4),
    awake_since   INTEGER NOT NULL DEFAULT 0 CHECK (awake_since >= 0),
    background    TEXT NOT NULL DEFAULT '' CHECK (length(background) <= 600),
    keepsake      TEXT NOT NULL DEFAULT '' CHECK (length(keepsake) <= 80),
    gender        TEXT NOT NULL DEFAULT '' CHECK (length(gender) <= 30),  -- set at creation (decision 293)
    away_pressed  INTEGER NOT NULL DEFAULT 0,  -- decision 298: a night away from the college was answered
    circle        TEXT,  -- the academy Circle chosen at the Trial, else NULL (decision 254)
    demerits      INTEGER NOT NULL DEFAULT 0 CHECK (demerits >= 0),  -- toward the next detention (decision 265)
    -- magic (decision 255): charge as of game minute charge_at (it comes back by itself), storm-burn malus until the
    -- next sleep, lasting frost-marks
    charge        INTEGER NOT NULL DEFAULT 0 CHECK (charge >= 0),
    charge_at     INTEGER NOT NULL DEFAULT 0 CHECK (charge_at >= 0),
    burn          INTEGER NOT NULL DEFAULT 0 CHECK (burn BETWEEN 0 AND 6),
    storm_marks   INTEGER NOT NULL DEFAULT 0 CHECK (storm_marks >= 0),
    family        TEXT NOT NULL DEFAULT '',  -- a key of the content's families, or '' (decision 280)
    PRIMARY KEY (campaign_id, player_id)
) STRICT;

-- The Circle Cup (decision 256): points per Circle; a missing row means 0.
CREATE TABLE IF NOT EXISTS circle_points (
    campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id),
    circle_id   TEXT NOT NULL,
    points      INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (campaign_id, circle_id)
) STRICT;

-- Locked places opened for good (decision 256).
CREATE TABLE IF NOT EXISTS unlocked (
    campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id),
    location_id TEXT NOT NULL,
    PRIMARY KEY (campaign_id, location_id)
) STRICT;

-- Formulas the character has learned (decision 255), mastery 0 to 100 with ticks like a skill.
CREATE TABLE IF NOT EXISTS player_formula (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    formula_id  TEXT NOT NULL,
    mastery     INTEGER NOT NULL CHECK (mastery BETWEEN 0 AND 100),
    ticks       INTEGER NOT NULL DEFAULT 0 CHECK (ticks >= 0),
    learned_at  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (campaign_id, player_id, formula_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Attributes as rows (decision 250): which attributes exist is setting data, not schema. A missing row means 10.
CREATE TABLE IF NOT EXISTS player_attribute (
    campaign_id  TEXT NOT NULL,
    player_id    TEXT NOT NULL,
    attribute_id TEXT NOT NULL,
    value        INTEGER NOT NULL CHECK (value BETWEEN 1 AND 20),
    PRIMARY KEY (campaign_id, player_id, attribute_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- `background` and `keepsake` (a personal thing) are soft state from character creation
-- (decisions 30 and 33): the model tells with them, rules do not read them.

-- `hunger`: level 0 to 4, changes only at midnight. Exhaustion is not stored but worked out from
-- `fatigue_debt` (levels left after the last sleep) and the hours since `awake_since`.

-- Told scarcity (decision 123): a thing at a place (its page) is scarce or gone until `until`.
CREATE TABLE IF NOT EXISTS scarcity (
    scarcity_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id   TEXT NOT NULL REFERENCES campaign (campaign_id),
    location_page TEXT NOT NULL,
    page_id       TEXT NOT NULL,
    level         TEXT NOT NULL CHECK (level IN ('scarce', 'gone')),
    until         INTEGER NOT NULL CHECK (until >= 0),
    reason        TEXT NOT NULL
) STRICT;

-- `arrived_at`: game minute of arrival at the place. From it and the last midnight
-- the code derives the current scene (rules.scene_start); nothing is written at midnight.

-- No row = skill value 0. `ticks` (experience since decision 400) count towards the next point, `ups` are the raises
-- (level = 1 + sum of raises / 10 + the milestones, not stored).
-- `ticked_scene`: the scene (its start in game minutes) in which the skill last brought ticks.
CREATE TABLE IF NOT EXISTS player_skill (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    skill_id    TEXT NOT NULL,
    value       INTEGER NOT NULL DEFAULT 0 CHECK (value BETWEEN 0 AND 100),
    ticks       INTEGER NOT NULL DEFAULT 0 CHECK (ticks >= 0),
    ups         INTEGER NOT NULL DEFAULT 0 CHECK (ups >= 0),
    ticked_scene INTEGER CHECK (ticked_scene >= 0),
    PRIMARY KEY (campaign_id, player_id, skill_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Cost log of the model client (step 2a, decisions 5 and 153): one entry per call, no
-- game state. `month` (YYYY-MM, UTC) counts for the monthly budget; cost in millionths of a euro. No key.
CREATE TABLE IF NOT EXISTS model_call (
    call_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    month          TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    provider       TEXT NOT NULL,
    model          TEXT NOT NULL,
    input_tokens   INTEGER NOT NULL CHECK (input_tokens >= 0),
    output_tokens  INTEGER NOT NULL CHECK (output_tokens >= 0),
    cost_micro_eur INTEGER NOT NULL CHECK (cost_micro_eur >= 0),
    outcome        TEXT NOT NULL CHECK (outcome IN ('ok', 'invalid', 'quota', 'error'))
) STRICT;

-- Exchanges with the game master (step 2b, decisions 158 to 166): input, narration and chronicle line.
-- The model's memory, no hard state. `turn_request_id`: the turn of the action, if there was one.
-- `narration` is missing if telling it failed; the same request_id adds it.
-- An appointment the character made, or a detention (decision 265): `start` in minutes after midnight of `day`.
CREATE TABLE IF NOT EXISTS appointment (
    appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id    TEXT NOT NULL,
    player_id      TEXT NOT NULL,
    npc_id         TEXT,
    location_id    TEXT NOT NULL,
    day            INTEGER NOT NULL CHECK (day >= 1),
    start          INTEGER NOT NULL CHECK (start BETWEEN 0 AND 1439),
    what           TEXT NOT NULL CHECK (length(what) BETWEEN 1 AND 120),
    kind           TEXT NOT NULL DEFAULT 'meeting' CHECK (kind IN ('meeting', 'detention', 'hearing', 'final')),
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'kept', 'missed')),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Marks (decision 266): a roll in class or exam (score 0 to 4), and attendance (present, absent) per class.
CREATE TABLE IF NOT EXISTS mark (
    mark_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    subject     TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day >= 1),
    kind        TEXT NOT NULL CHECK (kind IN ('class', 'exam', 'present', 'absent')),
    score       INTEGER NOT NULL DEFAULT 0 CHECK (score BETWEEN 0 AND 4),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Who won the Circle Cup of a school year (decision 266).
CREATE TABLE IF NOT EXISTS cup_winner (
    campaign_id TEXT NOT NULL,
    year        INTEGER NOT NULL,
    circle_id   TEXT NOT NULL,
    points      INTEGER NOT NULL,
    PRIMARY KEY (campaign_id, year)
) STRICT;

-- How the character changed a hidden thread (decision 267); later events of the thread follow from this.
CREATE TABLE IF NOT EXISTS thread_outcome (
    campaign_id TEXT NOT NULL,
    thread      TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day >= 1),
    text        TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
    PRIMARY KEY (campaign_id, thread)
) STRICT;

-- What the castle talks about: the character's deeds others saw (decision 267).
CREATE TABLE IF NOT EXISTS talk (
    talk_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day >= 1),
    text        TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300)
) STRICT;

-- A duel going on (decision 268): best of three exchanges against one NPC.
CREATE TABLE IF NOT EXISTS duel (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    npc_id      TEXT NOT NULL,
    wins        INTEGER NOT NULL DEFAULT 0 CHECK (wins BETWEEN 0 AND 2),
    losses      INTEGER NOT NULL DEFAULT 0 CHECK (losses BETWEEN 0 AND 2),
    PRIMARY KEY (campaign_id, player_id)
) STRICT;

-- A summary of the exchanges up to `upto` (an exchange_id), written by the model at the end of a day (decision 264).
-- `lasting`: what will still matter weeks later, one line each. Memory of the model, not hard state.
CREATE TABLE IF NOT EXISTS day_summary (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    day         INTEGER NOT NULL CHECK (day >= 1),
    upto        INTEGER NOT NULL,
    text        TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 1500),
    lasting     TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (campaign_id, player_id, upto),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

CREATE TABLE IF NOT EXISTS exchange (
    exchange_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id     TEXT NOT NULL REFERENCES campaign (campaign_id),
    request_id      TEXT NOT NULL,
    player_id       TEXT NOT NULL,
    player_input    TEXT NOT NULL CHECK (length(player_input) BETWEEN 1 AND 500),
    turn_request_id TEXT,
    narration       TEXT CHECK (narration IS NULL OR length(narration) BETWEEN 1 AND 2000),
    chronicle       TEXT,
    corrections     TEXT NOT NULL DEFAULT '',  -- what the code refused or trimmed, one line each (decision 252)
    ideas           TEXT NOT NULL DEFAULT '',  -- what the player might say or do next, JSON (decision 414)
    sight           TEXT NOT NULL DEFAULT '',  -- what the character sees at the end of it, for a picture (decision 415)
    UNIQUE (campaign_id, request_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- The open roll. The primary key enforces it: at most one per character (decision 250; before: per campaign).
-- `minutes` are credited at the roll, `scene` is the scene when it was opened.
-- `on_success_json`: consequences of a success, fixed when opened (decision 61).
-- `npc_roll_json`: in a contest the NPC's roll; its total is `dc` (decision 63).
CREATE TABLE IF NOT EXISTS open_roll (
    campaign_id      TEXT NOT NULL REFERENCES campaign (campaign_id),
    player_id        TEXT NOT NULL,
    skill_id         TEXT NOT NULL,
    difficulty       TEXT NOT NULL CHECK (difficulty IN
        ('DIFF-01', 'DIFF-02', 'DIFF-03', 'DIFF-04', 'DIFF-05', 'DIFF-06', 'DIFF-07')),
    dc               INTEGER NOT NULL CHECK (dc > 0),
    bonus            INTEGER NOT NULL,
    ticks_on_success INTEGER NOT NULL CHECK (ticks_on_success >= 0),
    reason           TEXT NOT NULL,
    minutes          INTEGER NOT NULL CHECK (minutes > 0),
    scene            INTEGER NOT NULL CHECK (scene >= 0),
    on_success_json  TEXT NOT NULL DEFAULT '[]',
    npc_roll_json    TEXT,
    cast_json        TEXT,  -- magic in the check (decision 255)
    PRIMARY KEY (campaign_id, player_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Levels of knowledge a character has from examining (decision 64), for good.
-- A level is identified on its wiki page by skill and difficulty.
CREATE TABLE IF NOT EXISTS player_knowledge (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    page_id     TEXT NOT NULL,
    skill_id    TEXT NOT NULL,
    difficulty  TEXT NOT NULL,
    PRIMARY KEY (campaign_id, player_id, page_id, skill_id, difficulty),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- NPCs (decision 11): stored only when the character speaks to them. Values from the template
-- (NPC type page in the wiki) and the code's randomness; the model sets none.
CREATE TABLE IF NOT EXISTS npc (
    campaign_id   TEXT NOT NULL REFERENCES campaign (campaign_id),
    npc_id        TEXT NOT NULL,
    template_id   TEXT NOT NULL,
    name          TEXT NOT NULL,
    description   TEXT NOT NULL,
    location_id   TEXT NOT NULL,
    wants         TEXT NOT NULL DEFAULT '',  -- what they want, fixed at the first meeting (decision 197)
    fears         TEXT NOT NULL DEFAULT '',  -- what they are afraid of
    secret        TEXT NOT NULL DEFAULT '',  -- from the second meeting on, only for the game master (decision 239)
    money_pennies INTEGER NOT NULL DEFAULT 0 CHECK (money_pennies >= 0),
    follows       TEXT,  -- the player_id this NPC accompanies, else NULL (decision 252)
    gone          TEXT CHECK (gone IN ('dead', 'vanished')),  -- after a failure on a questline (decision 282)
    gone_why      TEXT NOT NULL DEFAULT '' CHECK (length(gone_why) <= 200),
    role          TEXT CHECK (role IN ('teacher', 'student', 'staff')),  -- met in play, moved by the timetable (284)
    home          TEXT,  -- where they are at night and in free time (decision 284)
    circle        TEXT,
    edges         TEXT NOT NULL DEFAULT '' CHECK (length(edges) <= 600),  -- temperament, lines, pull (decision 293)
    state         TEXT NOT NULL DEFAULT '' CHECK (length(state) <= 200),  -- where they stand now (decision 294)
    state_at      INTEGER,  -- game minute of the state
    origin        TEXT NOT NULL DEFAULT '' CHECK (length(origin) <= 80),  -- where they come from (decision 371)
    PRIMARY KEY (campaign_id, npc_id)
) STRICT;

-- An NPC's attitude to a character, -2 hostile to 2 allied; neutral without a row (decision 197).
CREATE TABLE IF NOT EXISTS npc_bond (
    campaign_id TEXT NOT NULL,
    npc_id      TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    attitude    INTEGER NOT NULL DEFAULT 0 CHECK (attitude BETWEEN -2 AND 2),
    tie         TEXT NOT NULL DEFAULT '' CHECK (tie IN ('', 'lover', 'affair', 'friend', 'ally', 'rival', 'enemy')),  -- decision 401
    tie_since   INTEGER,  -- game minute at which it began
    PRIMARY KEY (campaign_id, npc_id, player_id),
    FOREIGN KEY (campaign_id, npc_id) REFERENCES npc (campaign_id, npc_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- What happened between NPC and character, one sentence each, added by the model (decision 197).
CREATE TABLE IF NOT EXISTS npc_memory (
    memory_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL,
    npc_id       TEXT NOT NULL,
    player_id    TEXT NOT NULL,
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0),
    FOREIGN KEY (campaign_id, npc_id) REFERENCES npc (campaign_id, npc_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Place memory: what an outcome visibly changed at the place, one sentence each, counts as true (decision 198).
CREATE TABLE IF NOT EXISTS place_memory (
    memory_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL REFERENCES campaign (campaign_id),
    location_id  TEXT NOT NULL,
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0)
) STRICT;

CREATE TABLE IF NOT EXISTS npc_attribute (
    campaign_id  TEXT NOT NULL,
    npc_id       TEXT NOT NULL,
    attribute_id TEXT NOT NULL,
    value        INTEGER NOT NULL CHECK (value BETWEEN 1 AND 20),
    PRIMARY KEY (campaign_id, npc_id, attribute_id),
    FOREIGN KEY (campaign_id, npc_id) REFERENCES npc (campaign_id, npc_id)
) STRICT;

CREATE TABLE IF NOT EXISTS npc_skill (
    campaign_id TEXT NOT NULL,
    npc_id      TEXT NOT NULL,
    skill_id    TEXT NOT NULL,
    value       INTEGER NOT NULL CHECK (value BETWEEN 0 AND 100),
    PRIMARY KEY (campaign_id, npc_id, skill_id),
    FOREIGN KEY (campaign_id, npc_id) REFERENCES npc (campaign_id, npc_id)
) STRICT;

-- Soft facts (decisions 8 and 107): what a character has learned, with its source.
CREATE TABLE IF NOT EXISTS fact (
    fact_id       INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id   TEXT NOT NULL,
    player_id     TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('fact', 'rumor')),
    text          TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 300),
    subject       TEXT,
    source_npc_id TEXT,
    game_minutes  INTEGER NOT NULL CHECK (game_minutes >= 0),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id),
    FOREIGN KEY (campaign_id, source_npc_id) REFERENCES npc (campaign_id, npc_id)
) STRICT;

-- Campaign pages in the wiki (decisions 91 and 108): they hold only in this campaign.
-- The code sets occurrence and value from the page template.
CREATE TABLE IF NOT EXISTS campaign_page (
    campaign_id   TEXT NOT NULL REFERENCES campaign (campaign_id),
    page_id       TEXT NOT NULL,
    template      TEXT NOT NULL,
    type          TEXT NOT NULL,
    title         TEXT NOT NULL,
    text          TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 1500),
    location_page TEXT,
    frequency     TEXT CHECK (frequency IN ('common', 'uncommon', 'rare', 'very_rare')),
    value_pennies INTEGER CHECK (value_pennies >= 0),
    gather_skill  TEXT,
    PRIMARY KEY (campaign_id, page_id)
) STRICT;

CREATE TABLE IF NOT EXISTS inventory (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    item_id     TEXT NOT NULL,
    quantity    INTEGER NOT NULL CHECK (quantity >= 0),
    PRIMARY KEY (campaign_id, player_id, item_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

CREATE TABLE IF NOT EXISTS quest_state (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    quest_id    TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('active', 'completed')),
    PRIMARY KEY (campaign_id, player_id, quest_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

-- Turn log. Rejected turns stand here too but change no revision.
-- `awaiting_roll`: the attempt opened a roll (accepted, revision +1).
-- `context_json`: which pages went into the model at which level and what was left out (decision 143).
CREATE TABLE IF NOT EXISTS turn (
    turn_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id     TEXT NOT NULL REFERENCES campaign (campaign_id),
    request_id      TEXT NOT NULL,
    player_id       TEXT NOT NULL,
    action_json     TEXT NOT NULL,
    status          TEXT NOT NULL CHECK (status IN ('accepted', 'awaiting_roll', 'rejected')),
    reject_code     TEXT,
    message         TEXT,
    effects_json    TEXT NOT NULL,
    check_json      TEXT,
    revision_before INTEGER NOT NULL,
    revision_after  INTEGER NOT NULL,
    context_json    TEXT,
    created_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    UNIQUE (campaign_id, request_id),
    CHECK ((status = 'rejected') = (reject_code IS NOT NULL)),
    CHECK ((status IN ('accepted', 'awaiting_roll') AND revision_after = revision_before + 1)
        OR (status = 'rejected' AND revision_after = revision_before)),
    CHECK (check_json IS NULL OR status = 'accepted')
) STRICT;
"""

# decision 283: the recall index and its triggers; part of every new save, and how older saves get it
RECALL = """
-- Recall (decision 283): a full-text index over what the character lived through, kept by triggers, so it never
-- drifts from the tables it reads (rewinds, deletions, edited narrations). Derived data, not game state.
-- rowid = source rowid * 8 + source code: 1 exchange, 2 note, 3 memory with a person, 4 place, 5 talk, 6 day,
-- 0 a place grown in play and 7 lore (decision 289, db.GROWN).
CREATE VIRTUAL TABLE IF NOT EXISTS recall USING fts5(
    text, campaign_id UNINDEXED, player_id UNINDEXED, source UNINDEXED, minutes UNINDEXED, day UNINDEXED,
    tokenize = 'porter unicode61 remove_diacritics 2'
);
CREATE TRIGGER IF NOT EXISTS recall_exchange_in AFTER INSERT ON exchange WHEN new.narration IS NOT NULL BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.exchange_id * 8 + 1,
        'Player: ' || new.player_input || char(10) || new.narration, new.campaign_id, new.player_id, 'exchange',
        (SELECT game_minutes FROM campaign WHERE campaign_id = new.campaign_id), NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_exchange_up AFTER UPDATE OF narration, player_input ON exchange BEGIN
    DELETE FROM recall WHERE rowid = old.exchange_id * 8 + 1;
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) SELECT new.exchange_id * 8 + 1,
        'Player: ' || new.player_input || char(10) || new.narration, new.campaign_id, new.player_id, 'exchange',
        (SELECT game_minutes FROM campaign WHERE campaign_id = new.campaign_id), NULL WHERE new.narration IS NOT NULL;
END;
CREATE TRIGGER IF NOT EXISTS recall_exchange_out AFTER DELETE ON exchange BEGIN
    DELETE FROM recall WHERE rowid = old.exchange_id * 8 + 1;
END;
CREATE TRIGGER IF NOT EXISTS recall_fact_in AFTER INSERT ON fact BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.fact_id * 8 + 2,
        new.text, new.campaign_id, new.player_id, 'note', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_fact_out AFTER DELETE ON fact BEGIN
    DELETE FROM recall WHERE rowid = old.fact_id * 8 + 2;
END;
CREATE TRIGGER IF NOT EXISTS recall_bond_in AFTER INSERT ON npc_memory BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.memory_id * 8 + 3,
        coalesce((SELECT name FROM npc WHERE campaign_id = new.campaign_id AND npc_id = new.npc_id), new.npc_id)
        || ': ' || new.text, new.campaign_id, new.player_id, 'bond', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_bond_out AFTER DELETE ON npc_memory BEGIN
    DELETE FROM recall WHERE rowid = old.memory_id * 8 + 3;
END;
CREATE TRIGGER IF NOT EXISTS recall_place_in AFTER INSERT ON place_memory BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.memory_id * 8 + 4,
        new.text, new.campaign_id, '', 'place', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_place_out AFTER DELETE ON place_memory BEGIN
    DELETE FROM recall WHERE rowid = old.memory_id * 8 + 4;
END;
CREATE TRIGGER IF NOT EXISTS recall_talk_in AFTER INSERT ON talk BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.talk_id * 8 + 5,
        new.text, new.campaign_id, '', 'talk', NULL, new.day);
END;
CREATE TRIGGER IF NOT EXISTS recall_talk_out AFTER DELETE ON talk BEGIN
    DELETE FROM recall WHERE rowid = old.talk_id * 8 + 5;
END;
CREATE TRIGGER IF NOT EXISTS recall_day_in AFTER INSERT ON day_summary BEGIN
    DELETE FROM recall WHERE source = 'day' AND rowid / 8 NOT IN (SELECT rowid FROM day_summary);
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.rowid * 8 + 6,
        new.text || CASE WHEN new.lasting = '' THEN '' ELSE char(10) || new.lasting END, new.campaign_id,
        new.player_id, 'day', NULL, new.day);
END;
CREATE TRIGGER IF NOT EXISTS recall_day_out AFTER DELETE ON day_summary BEGIN
    DELETE FROM recall WHERE rowid = old.rowid * 8 + 6;
END;
"""
SCHEMA += RECALL
# decision 285: the character's own questline, written once from family, background and keepsake (JSON of a ThreadDef)
OWN_THREAD = "CREATE TABLE IF NOT EXISTS own_thread (campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, data TEXT, attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0), PRIMARY KEY (campaign_id, player_id), FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT;"
SCHEMA += OWN_THREAD
# decision 397: who sits next to the character, from the moment they sit until they walk away (JSON of table.Seats)
TABLE_SEATS = "CREATE TABLE IF NOT EXISTS table_seats (campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY (campaign_id, player_id), FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)) STRICT;"
SCHEMA += TABLE_SEATS
MIGRATIONS[26] = OWN_THREAD
MIGRATIONS[46] = TABLE_SEATS
# decision 288: a vector per recall record (`record` = rowid in `recall`) and model, normalized float32, with the
# checksum of the text it was made from
RECALL_VEC = ("CREATE TABLE IF NOT EXISTS recall_vec (record INTEGER NOT NULL, piece INTEGER NOT NULL DEFAULT 0,"
              " campaign_id TEXT NOT NULL, model TEXT NOT NULL, crc INTEGER NOT NULL, vec BLOB NOT NULL,"
              " PRIMARY KEY (record, piece, model)) STRICT;"
              " CREATE INDEX IF NOT EXISTS recall_vec_campaign ON recall_vec (campaign_id, model);")
SCHEMA += RECALL_VEC
MIGRATIONS[27] = RECALL_VEC
# decision 289: the world grows in play. Places the story imagined, each off a written place (`parent_id`), and lore:
# small truths of the world the story set down. Both are found again through recall (codes 0 and 7).
GROWN = """
CREATE TABLE IF NOT EXISTS grown_place (
    campaign_id TEXT NOT NULL, location_id TEXT NOT NULL, parent_id TEXT NOT NULL, name TEXT NOT NULL,
    description TEXT NOT NULL, game_minutes INTEGER NOT NULL, PRIMARY KEY (campaign_id, location_id)
) STRICT;
CREATE TABLE IF NOT EXISTS lore (
    lore_id INTEGER PRIMARY KEY, campaign_id TEXT NOT NULL, about TEXT NOT NULL, text TEXT NOT NULL,
    game_minutes INTEGER NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS lore_campaign ON lore (campaign_id);
CREATE TRIGGER IF NOT EXISTS recall_grown_in AFTER INSERT ON grown_place BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.rowid * 8,
        new.name || ': ' || new.description, new.campaign_id, '', 'lore', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_grown_out AFTER DELETE ON grown_place BEGIN
    DELETE FROM recall WHERE rowid = old.rowid * 8;
END;
CREATE TRIGGER IF NOT EXISTS recall_lore_in AFTER INSERT ON lore BEGIN
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.lore_id * 8 + 7,
        new.about || ': ' || new.text, new.campaign_id, '', 'lore', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_lore_out AFTER DELETE ON lore BEGIN
    DELETE FROM recall WHERE rowid = old.lore_id * 8 + 7;
END;
"""
SCHEMA += GROWN
MIGRATIONS[28] = GROWN
# decision 291: the author edits grown places and lore in the vault; recall follows
GROWN_EDITS = """
CREATE TRIGGER IF NOT EXISTS recall_grown_up AFTER UPDATE OF name, description ON grown_place BEGIN
    DELETE FROM recall WHERE rowid = old.rowid * 8;
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.rowid * 8,
        new.name || ': ' || new.description, new.campaign_id, '', 'lore', new.game_minutes, NULL);
END;
CREATE TRIGGER IF NOT EXISTS recall_lore_up AFTER UPDATE OF about, text ON lore BEGIN
    DELETE FROM recall WHERE rowid = old.lore_id * 8 + 7;
    INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day) VALUES (new.lore_id * 8 + 7,
        new.about || ': ' || new.text, new.campaign_id, '', 'lore', new.game_minutes, NULL);
END;
"""
SCHEMA += GROWN_EDITS
MIGRATIONS[29] = GROWN_EDITS
# decision 294: what bodies carry, what the character did and who saw it
BODIES = """
CREATE TABLE IF NOT EXISTS body_condition (
    condition_id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL REFERENCES campaign (campaign_id),
    npc_id       TEXT,  -- NULL: the character
    player_id    TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('injury', 'illness', 'drink', 'exhaustion', 'other')),
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 120),
    serious      INTEGER NOT NULL DEFAULT 0 CHECK (serious IN (0, 1)),
    since        INTEGER NOT NULL CHECK (since >= 0),
    until        INTEGER NOT NULL CHECK (until >= since)
) STRICT;
CREATE INDEX IF NOT EXISTS body_condition_until ON body_condition (campaign_id, until);
CREATE TABLE IF NOT EXISTS deed (
    deed_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL REFERENCES campaign (campaign_id),
    player_id    TEXT NOT NULL,
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    location_id  TEXT NOT NULL,
    witnesses    TEXT NOT NULL DEFAULT '[]',  -- npc_ids of those who saw it, JSON
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0),
    spread       INTEGER NOT NULL DEFAULT 0 CHECK (spread IN (0, 1))  -- the night has carried it on (step 5)
) STRICT;
"""
SCHEMA += BODIES
# decision 295: what is said of the character, and who holds it
WORD = """
CREATE TABLE IF NOT EXISTS word (
    word_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL REFERENCES campaign (campaign_id),
    player_id    TEXT NOT NULL,
    holder       TEXT NOT NULL,  -- an npc_id, "circle:<id>" or "school"
    teller_id    TEXT NOT NULL,
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0)
) STRICT;
"""
SCHEMA += WORD
MIGRATIONS[32] = WORD
# decision 297: debts are owed to people
DEBT = """
CREATE TABLE IF NOT EXISTS debt (
    debt_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL REFERENCES campaign (campaign_id),
    player_id    TEXT NOT NULL,
    npc_id       TEXT NOT NULL,
    lent         INTEGER NOT NULL CHECK (lent > 0),
    owed         INTEGER NOT NULL CHECK (owed >= 0),  -- what is still to pay back
    due_day      INTEGER NOT NULL CHECK (due_day >= 1),
    terms        TEXT NOT NULL DEFAULT '' CHECK (length(terms) <= 120),
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0),
    pressed      INTEGER NOT NULL DEFAULT 0 CHECK (pressed IN (0, 1))  -- the night has let the lender act on it
) STRICT;
"""
SCHEMA += DEBT
MIGRATIONS[33] = DEBT
MIGRATIONS[34] = "ALTER TABLE player ADD COLUMN away_pressed INTEGER NOT NULL DEFAULT 0"  # decision 298
# decision 315: what lies further back than the day summaries in a prompt, retold as one story so far
CHAPTER = """
CREATE TABLE IF NOT EXISTS chapter (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    upto        INTEGER NOT NULL,  -- the last exchange it covers, as in day_summary
    day         INTEGER NOT NULL CHECK (day >= 1),  -- the last day it covers
    text        TEXT NOT NULL CHECK (length(text) <= 4000),
    lasting     TEXT NOT NULL DEFAULT '',  -- one fact a line
    PRIMARY KEY (campaign_id, player_id, upto),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
"""
SCHEMA += CHAPTER
MIGRATIONS[35] = CHAPTER
# decision 331: a long record has a vector for each of its pieces. Vectors are made anew from the texts, nothing is lost
MIGRATIONS[36] = "DROP TABLE IF EXISTS recall_vec;" + RECALL_VEC
# decision 343: hearings. The appointment table is made anew, because its kinds are fixed in a CHECK
HEARING = """
CREATE TABLE IF NOT EXISTS standing (
    campaign_id TEXT NOT NULL,
    player_id   TEXT NOT NULL,
    standing    TEXT NOT NULL CHECK (standing IN ('probation', 'expelled', 'graduate')),
    since_day   INTEGER NOT NULL CHECK (since_day >= 1),
    until_day   INTEGER,  -- the last day of a probation
    PRIMARY KEY (campaign_id, player_id),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;

CREATE TABLE IF NOT EXISTS charge (
    charge_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id  TEXT NOT NULL,
    player_id    TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('death', 'weapon', 'injury', 'brawl', 'theft')),
    npc_id       TEXT,  -- whom it was done to
    text         TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 200),
    witnesses    TEXT NOT NULL DEFAULT '[]',  -- npc ids, as JSON
    game_minutes INTEGER NOT NULL CHECK (game_minutes >= 0),
    status       TEXT NOT NULL CHECK (status IN ('known', 'called', 'appeal', 'acquitted', 'probation', 'expelled')),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
"""
SCHEMA += HEARING
APPOINTMENT_ANEW = """
ALTER TABLE appointment RENAME TO appointment_old;
CREATE TABLE appointment (
    appointment_id INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign_id    TEXT NOT NULL,
    player_id      TEXT NOT NULL,
    npc_id         TEXT,
    location_id    TEXT NOT NULL,
    day            INTEGER NOT NULL CHECK (day >= 1),
    start          INTEGER NOT NULL CHECK (start BETWEEN 0 AND 1439),
    what           TEXT NOT NULL CHECK (length(what) BETWEEN 1 AND 120),
    kind           TEXT NOT NULL DEFAULT 'meeting' CHECK (kind IN ('meeting', 'detention', 'hearing', 'final')),
    status         TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'kept', 'missed')),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
INSERT INTO appointment (appointment_id, campaign_id, player_id, npc_id, location_id, day, start, what, kind, status)
    SELECT appointment_id, campaign_id, player_id, npc_id, location_id, day, start, what, kind, status FROM appointment_old;
DROP TABLE appointment_old;
"""
MIGRATIONS[37] = HEARING + APPOINTMENT_ANEW
# decision 361: the open world. A grown place with a point on the map is one of its own out in the world; the ways to it; and
# the storylines the game master began
OPEN_WORLD = """
CREATE TABLE IF NOT EXISTS grown_spot (
    campaign_id TEXT NOT NULL, location_id TEXT NOT NULL, x INTEGER NOT NULL, y INTEGER NOT NULL,
    PRIMARY KEY (campaign_id, location_id)
) STRICT;
CREATE TABLE IF NOT EXISTS grown_way (
    campaign_id TEXT NOT NULL, a TEXT NOT NULL, b TEXT NOT NULL, minutes INTEGER NOT NULL CHECK (minutes > 0),
    PRIMARY KEY (campaign_id, a, b)
) STRICT;
CREATE TABLE IF NOT EXISTS storyline (
    campaign_id TEXT NOT NULL, story_id TEXT NOT NULL, title TEXT NOT NULL,
    now TEXT NOT NULL CHECK (length(now) BETWEEN 1 AND 400), location_id TEXT,
    over INTEGER NOT NULL DEFAULT 0, begun INTEGER NOT NULL, touched INTEGER NOT NULL,
    PRIMARY KEY (campaign_id, story_id)
) STRICT;
"""
SCHEMA += OPEN_WORLD
MIGRATIONS[38] = OPEN_WORLD
MIGRATIONS[39] = "SELECT 1"  # decision 365: only marks the fresh start
MIGRATIONS[40] = "ALTER TABLE npc ADD COLUMN origin TEXT NOT NULL DEFAULT '' CHECK (length(origin) <= 80)"  # decision 371
MIGRATIONS[41] = "SELECT 1"  # decision 383: only marks the fresh start with the continent
# decision 386: how the realms stand; empty until the world has moved for the first time
DRIFT = """
CREATE TABLE IF NOT EXISTS world_condition (
    campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id), what TEXT NOT NULL,
    value INTEGER NOT NULL CHECK (value BETWEEN 0 AND 100), PRIMARY KEY (campaign_id, what)
) STRICT;
CREATE TABLE IF NOT EXISTS world_ruler (
    campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id), realm TEXT NOT NULL,
    name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80), age INTEGER NOT NULL CHECK (age >= 0), since INTEGER NOT NULL,
    PRIMARY KEY (campaign_id, realm)
) STRICT;
CREATE TABLE IF NOT EXISTS world_happening (
    campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id), kind TEXT NOT NULL, realm TEXT NOT NULL, other TEXT NOT NULL,
    day INTEGER NOT NULL, ended INTEGER, who TEXT NOT NULL DEFAULT '', PRIMARY KEY (campaign_id, kind, realm, other, day)
) STRICT;
"""
SCHEMA += DRIFT
MIGRATIONS[42] = DRIFT
# decision 388: what the character did to the realms
REALM_DEEDS = """
CREATE TABLE IF NOT EXISTS realm_deed (
    deed_id INTEGER PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id), day INTEGER NOT NULL,
    realm TEXT NOT NULL, other TEXT NOT NULL DEFAULT '',
    what TEXT NOT NULL CHECK (what IN ('harvest', 'order', 'treasury', 'hold', 'peace', 'ruler')),
    shift INTEGER NOT NULL CHECK (shift BETWEEN -100 AND 100), reach TEXT NOT NULL CHECK (reach IN ('village', 'town', 'realm')),
    text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 240), known INTEGER NOT NULL DEFAULT 1 CHECK (known IN (0, 1))
) STRICT;
"""
SCHEMA += REALM_DEEDS
MIGRATIONS[43] = REALM_DEEDS
# decision 391: what the character decreed where they rule; `over` once it is taken back or somebody else rules
REALM_DECREES = """
CREATE TABLE IF NOT EXISTS realm_decree (
    decree_id INTEGER PRIMARY KEY, campaign_id TEXT NOT NULL REFERENCES campaign (campaign_id), realm TEXT NOT NULL,
    helps TEXT NOT NULL CHECK (helps IN ('harvest', 'order', 'treasury', 'hold', 'peace')),
    costs TEXT NOT NULL CHECK (costs IN ('harvest', 'order', 'treasury', 'hold')), other TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL CHECK (length(text) BETWEEN 1 AND 240), since INTEGER NOT NULL,
    over INTEGER NOT NULL DEFAULT 0 CHECK (over IN (0, 1))
) STRICT;
"""
SCHEMA += REALM_DECREES
MIGRATIONS[44] = REALM_DECREES
# decision 392: the final examination and what the powers offer afterwards. Two tables are made anew, because their kinds are
# fixed in a CHECK
AFTER_SCHOOL = """
CREATE TABLE IF NOT EXISTS final_exam (
    campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, day INTEGER NOT NULL CHECK (day >= 1),
    result TEXT NOT NULL CHECK (result IN ('distinction', 'passed', 'failed')), again_day INTEGER,
    PRIMARY KEY (campaign_id, player_id, day), FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
CREATE TABLE IF NOT EXISTS offer (
    offer_id INTEGER PRIMARY KEY AUTOINCREMENT, campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, power TEXT NOT NULL,
    name TEXT NOT NULL, place TEXT NOT NULL, post TEXT NOT NULL, asks TEXT NOT NULL, why TEXT NOT NULL,
    claim INTEGER NOT NULL DEFAULT 0 CHECK (claim >= 0), day INTEGER NOT NULL CHECK (day >= 1), until_day INTEGER,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'taken', 'declined', 'left', 'settled')), status_day INTEGER,
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
"""
SCHEMA += AFTER_SCHOOL
# decision 400: the levels the storyteller gave, for what
MILESTONES = """
CREATE TABLE IF NOT EXISTS milestone (
    campaign_id TEXT NOT NULL, player_id TEXT NOT NULL, at INTEGER NOT NULL CHECK (at >= 0), why TEXT NOT NULL CHECK (length(why) BETWEEN 1 AND 200),
    PRIMARY KEY (campaign_id, player_id, at),
    FOREIGN KEY (campaign_id, player_id) REFERENCES player (campaign_id, player_id)
) STRICT;
"""
SCHEMA += MILESTONES
MIGRATIONS[45] = "ALTER TABLE standing RENAME TO standing_old;" + HEARING + """
INSERT INTO standing (campaign_id, player_id, standing, since_day, until_day)
    SELECT campaign_id, player_id, standing, since_day, until_day FROM standing_old;
DROP TABLE standing_old;
""" + APPOINTMENT_ANEW + AFTER_SCHOOL
MIGRATIONS[31] = BODIES + ";ALTER TABLE npc ADD COLUMN state TEXT NOT NULL DEFAULT '' CHECK (length(state) <= 200);" \
    " ALTER TABLE npc ADD COLUMN state_at INTEGER"
# decision 293: the edges of a person, and the character's gender
MIGRATIONS[30] = ("ALTER TABLE npc ADD COLUMN edges TEXT NOT NULL DEFAULT '' CHECK (length(edges) <= 600);"
                  " ALTER TABLE player ADD COLUMN gender TEXT NOT NULL DEFAULT '' CHECK (length(gender) <= 30)")
# decision 400: experience by a curve instead of a few ticks; what was gathered keeps its share of the way to the next point
MIGRATIONS[47] = MILESTONES + "".join(
        f" UPDATE {table} SET ticks = ticks * (30 + 2 * {value}) / (CASE WHEN {value} < 20 THEN 3 WHEN {value} < 40 THEN 5"
        f" WHEN {value} < 60 THEN 8 WHEN {value} < 80 THEN 12 ELSE 20 END);"
        for table, value in (("player_skill", "value"), ("player_formula", "mastery"))) \
    + " UPDATE open_roll SET ticks_on_success = CASE WHEN ticks_on_success > 0 THEN MAX(5, 5 * (dc - 6)) ELSE 0 END"
MIGRATIONS[25] = ("ALTER TABLE npc ADD COLUMN role TEXT CHECK (role IN ('teacher', 'student', 'staff'));"
                  " ALTER TABLE npc ADD COLUMN home TEXT; ALTER TABLE npc ADD COLUMN circle TEXT")  # decision 284
MIGRATIONS[24] = RECALL + """
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT exchange_id * 8 + 1, 'Player: ' || player_input || char(10) || narration, campaign_id, player_id,
        'exchange', NULL, NULL FROM exchange WHERE narration IS NOT NULL;
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT fact_id * 8 + 2, text, campaign_id, player_id, 'note', game_minutes, NULL FROM fact;
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT m.memory_id * 8 + 3, coalesce(n.name, m.npc_id) || ': ' || m.text, m.campaign_id, m.player_id, 'bond',
        m.game_minutes, NULL FROM npc_memory m LEFT JOIN npc n ON n.campaign_id = m.campaign_id AND n.npc_id = m.npc_id;
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT memory_id * 8 + 4, text, campaign_id, '', 'place', game_minutes, NULL FROM place_memory;
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT talk_id * 8 + 5, text, campaign_id, '', 'talk', NULL, day FROM talk;
INSERT INTO recall (rowid, text, campaign_id, player_id, source, minutes, day)
    SELECT rowid * 8 + 6, text || CASE WHEN lasting = '' THEN '' ELSE char(10) || lasting END, campaign_id,
        player_id, 'day', NULL, day FROM day_summary;
"""
# decision 401: what two people are to each other, beside the attitude
MIGRATIONS[48] = ("ALTER TABLE npc_bond ADD COLUMN tie TEXT NOT NULL DEFAULT ''"
                  " CHECK (tie IN ('', 'lover', 'affair', 'friend', 'ally', 'rival', 'enemy'));"
                  " ALTER TABLE npc_bond ADD COLUMN tie_since INTEGER")
# decisions 414 and 415: what might be said next, and what stands before the character's eyes, kept with the turn it belongs to
MIGRATIONS[49] = ("ALTER TABLE exchange ADD COLUMN ideas TEXT NOT NULL DEFAULT '';"
                  " ALTER TABLE exchange ADD COLUMN sight TEXT NOT NULL DEFAULT ''")


def connect(path: str | Path) -> sqlite3.Connection:
    """Opens the database. The code controls transactions itself (BEGIN/COMMIT/ROLLBACK)."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def set_aside_outdated(path: str | Path) -> Path | None:
    """A save older than FRESH_START is renamed, not deleted (decisions 227, 250 and 365):
    `spiel.db` → `spiel-v12-20261026-1530.db`. Returns the new name, else None. Saves from FRESH_START on are
    left alone; init_schema migrates them."""
    path = Path(path)
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0 or version >= FRESH_START:
        return None  # new, migratable, current or newer than the code: init_schema handles it
    target = path.with_name(f"{path.stem}-v{version}-{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
    try:
        for suffix in ("", "-wal", "-shm"):
            side = Path(f"{path}{suffix}")
            if side.exists():
                side.rename(Path(f"{target}{suffix}"))
    except OSError as error:  # on Windows: the file is still open, e.g. in a second server
        raise RuntimeError(
            f"The old save {path.name} (schema {version}) is still open and cannot be set aside;"
            f" please stop the other server ({type(error).__name__})."
        ) from None
    return target


def set_aside_other_setting(path: str | Path, setting: str) -> Path | None:
    """A save whose campaign belongs to another setting is renamed, not deleted (decision 254):
    `spiel.db` → `spiel-valar1-20261129-1530.db`. Returns the new name, else None."""
    path = Path(path)
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as conn:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version == 0 or not conn.execute("SELECT 1 FROM campaign LIMIT 1").fetchone():
            return None
        columns = {row[1] for row in conn.execute("PRAGMA table_info(campaign)")}
        found = conn.execute("SELECT setting FROM campaign LIMIT 1").fetchone()[0] if "setting" in columns else "valar1"
    if found == setting:
        return None
    return _rename_aside(path, found)


def _rename_aside(path: Path, label: str) -> Path:
    target = path.with_name(f"{path.stem}-{label}-{datetime.now():%Y%m%d-%H%M%S}{path.suffix}")
    try:
        for suffix in ("", "-wal", "-shm"):
            side = Path(f"{path}{suffix}")
            if side.exists():
                side.rename(Path(f"{target}{suffix}"))
    except OSError as error:  # on Windows: the file is still open, e.g. in a second server
        raise RuntimeError(
            f"The save {path.name} ({label}) is still open and cannot be set aside;"
            f" please stop the other server ({type(error).__name__})."
        ) from None
    return target


def init_schema(conn: sqlite3.Connection) -> None:
    """Creates or migrates the schema, each step all or nothing. An unknown version stops."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version == 0:
        _script(conn, f"BEGIN;{SCHEMA}PRAGMA user_version = {SCHEMA_VERSION};COMMIT;")
        return
    if not FIRST_MIGRATABLE <= version <= SCHEMA_VERSION:
        raise RuntimeError(f"Unknown schema version {version}, expected {SCHEMA_VERSION}")
    for step in range(version, SCHEMA_VERSION):
        if step not in MIGRATIONS:
            raise RuntimeError(f"No migration from schema {step} to {step + 1}")
        _script(conn, f"BEGIN;{MIGRATIONS[step]};PRAGMA user_version = {step + 1};COMMIT;")


def _script(conn: sqlite3.Connection, script: str) -> None:
    try:
        conn.executescript(script)
    except sqlite3.Error:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise


def player_attributes(conn: sqlite3.Connection, campaign_id: str, player_id: str) -> dict[str, int]:
    """All attributes of the setting for a player character; without a row 10."""
    rows = conn.execute(
        "SELECT attribute_id, value FROM player_attribute WHERE campaign_id = ? AND player_id = ?",
        (campaign_id, player_id),
    ).fetchall()
    stored = {row["attribute_id"]: row["value"] for row in rows}
    return {attribute: stored.get(attribute, DEFAULT_ATTRIBUTE) for attribute in ATTRIBUTES}


def npc_attributes(conn: sqlite3.Connection, campaign_id: str, npc_id: str) -> dict[str, int]:
    """All attributes of the setting for an NPC; without a row 10."""
    rows = conn.execute(
        "SELECT attribute_id, value FROM npc_attribute WHERE campaign_id = ? AND npc_id = ?", (campaign_id, npc_id)
    ).fetchall()
    stored = {row["attribute_id"]: row["value"] for row in rows}
    return {attribute: stored.get(attribute, DEFAULT_ATTRIBUTE) for attribute in ATTRIBUTES}


@contextmanager
def read_only(conn: sqlite3.Connection) -> Iterator[None]:
    """Every attempt to write on this connection fails. The resolvers run in here."""
    conn.execute("PRAGMA query_only = ON")
    try:
        yield
    finally:
        conn.execute("PRAGMA query_only = OFF")


@contextmanager
def snapshot(conn: sqlite3.Connection) -> Iterator[None]:
    """Nur lesen, in einer Transaktion: Alle Abfragen darin sehen denselben Stand."""
    with read_only(conn):
        conn.execute("BEGIN")
        try:
            yield
        finally:
            conn.execute("ROLLBACK")
