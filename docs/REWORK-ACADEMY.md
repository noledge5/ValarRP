# Rework: Valar becomes a magic academy

As of 2026-11-28. This document takes stock of the project so far, gives a critique and audit, and lays out the plan
for the rework. In the new version the player character is a young student who has just arrived at a magic academy.
It stays a D&D-style roleplay game with a language model as game master (GM), played freely, with either a local model
or an API.

The author has answered the open questions (see the end), and the rework is recorded as decisions 241 to 248 in
`docs/DECISIONS.md`. Paths in this document that point to `docs/ENTSCHEIDUNGEN.md` now refer to the archive
`docs/archive/DECISIONS-valar-1-de.md`.

---

## Part 1: What has been achieved

Between 2026-10-21 and 2026-10-28 the project produced 116 commits, 43 PRs and 240 recorded decisions. The `valar/`
package holds about 11,500 lines of Python plus its own JavaScript and CSS. There are 1,176 tests: 1,173 pass, and 3
fail only on Windows (the 0600 file permission has no effect there, and `Wolf.md` collides in case-insensitive file
names). Checked locally on 2026-11-28.

| Area | Status |
|---|---|
| Core | One transaction per turn, `request_id` idempotency, revision check, rollback, read-only resolvers (`PRAGMA query_only`), only `apply.py` writes |
| Rules | d20 + attribute + skill, 7 DC tiers, ticks and skill advancement with anti-grinding rules, contested rolls (the code rolls for the NPC), near miss and fumble, seeded randomness |
| World | Map with coordinates and travel times (GeoJSON), world wiki in OKF format (`welt/`, validated in CI), knowledge tiers per page, occurrences by region and landscape |
| Simulation | Day change, sleep, rations, hunger, exhaustion, weather, scarcity, money in Gulden/Groschen/Pfennig, the stakes of a roll capped by source and scale |
| NPCs | Templates with stats from the code, a "soul" (wants, fears, attitude −2..2 that acts as a roll bonus, memory), a secret revealed only after a won roll, memory per location |
| Game master | Two calls per turn (A picks the action, B narrates), schemas narrowed to the allowed IDs each turn and flattened for every provider, several steps per turn, suggestions as buttons, the code announces a roll before it happens |
| Context | Lorebook-style selection with a token budget and ranking, FTS5 full-text search, a chronicle written by the code, a manifest per turn |
| Models | OpenAI-compatible client; rotation across OpenRouter, Gemini, Mistral and Ollama; circuit breaker; spending cap; model choice in the settings |
| Tooling | A log of every model call (30 days), a report button with export, `valar.replay` (replay logged calls with an old and a new prompt), `valar.stress` (stress test) |
| UI | Web app with no third-party JavaScript, chat without page reloads, character creation in steps, map and people tabs, installable on a phone, CSP and a host allowlist |
| Deployment | Docker image on ghcr.io, Synology over Tailscale, `start.bat` on the PC |

**The foundation is unusually solid.** Few hobby projects with an LLM game master have idempotency, a call log, replay
and a stress test. The habit of measuring instead of guessing (decisions 222, 224, 226, 231, 237) is the best part of
the project and must carry into the rework.

---

## Part 2: Critique

### 2.1 The core problem: lots of foundation, little game

Real play according to the call log and the saves on the PC: 5 sessions, 6 characters, about 30 inputs, about 2 hours.
Two characters got 0 or 1 input, the longest got 13. Compare that with 240 decisions, many of them about pennies,
rations, scarcity and travel time in minutes.

Decision 195 sets the priorities: **story and freedom** first, then fairness, then discovery, then progression. The
build went almost the other way round. Nearly all the effort went into bookkeeping the hard state, while the GM got a
narrow menu of ways to change the world. The game is **correct but not compelling**. It has no goal, no arc and no
reason to come back tomorrow. Not a single quest exists in any save.

### 2.2 Playability: the ten biggest problems

The evidence comes from `daten/spiel*.db` and `daten/protokoll.db`. Some of it has been fixed since 2026-10-26;
each item says which.

1. **Story and state drift apart.** This is the most frequent failure and the biggest immersion breaker.
   - "Let's go outside" moved the character, while the NPC in the narration said "Here? No."
   - NPCs never come along, so 6 memory entries about one NPC (Lorenz) were rejected as `not_here`.
   - Cause: call A decides before the story exists, and its menu has no way to say "comes along".
   - **Open.**
2. **A third of all turns are rejected.** In the current save it is 12 of 55, mostly `unknown_npc`, because the model
   writes names instead of IDs. Rejected notes and relationship entries (`bonds`) vanish without a trace.
   **Partly fixed:** `_npc_id` now maps names to IDs (decision 240).
3. **The outcome was narrated before the roll.** **Fixed** in decision 233: the code now writes the announcement.
4. **Money and items changed only in the story.** **Mostly fixed** (decisions 220, 234). The root issue remains: whatever
   is not on the action menu only happens in the narration, for example a stolen crystal.
5. **Story threads are dropped.** "Report tomorrow morning" is recorded nowhere. The code has no concept of
   agreements or appointments. **Open.**
6. **Memory is short.**
   - The verbatim history holds 1,500 tokens, which is 3 to 6 exchanges.
   - The chronicle is mechanical ("talk to X").
   - Pure narration turns get no chronicle line, so conversations, of all things, leave no trace.
   - Result: repetition. One NPC repeats the same amber line twice, and the character's brass ring shows up in three
     narrations in a row.
   - **Open.**
7. **Too many rolls, and each one adds friction.**
   - Hartmut rolled 4 times in 13 inputs, each time with an extra round trip through "wurf N" (typing the roll).
   - Routine tasks are still rolled; they just give no ticks.
   - Strangling someone unconscious succeeded with a single roll against DC 12.
   - **Open.**
8. **The first impression failed.** Gemini never answered, waiting up to 60 s per attempt; one character never got a
   single reply. **Fixed** (decisions 215, 223). Still open: a turn can hang 60 s on each of 5 providers, and the
   global lock in `web.py:475` freezes everything meanwhile.
9. **Nothing guards against repetition.** All openings take place in the guild hall, and the same images ("mud", "the
   biting smell of crystals") come back in almost every scene. **Open.**
10. **Local models fail on the format, not on intelligence.** Two calls with strict JSON, narrowed enums and about
    3,500 tokens each are too much for 16 GB models; Gemma 4 and Mistral Small failed the stress test. There is no
    streaming and no setting for temperature or context length. Plain HTTP is only accepted for `localhost`, so the
    Synology cannot reach a model on the PC with the GPU. **Open.**

**What works well:** the tone and the distinct NPC voices ("…out faster than a prospector without a licence"),
openings that start in the middle of a conflict, and the model's grasp of free input (lying, eavesdropping, bribery,
violence). With Mistral a turn takes about 5 s, and all sessions together cost €0.08.

### 2.3 Architecture: what holds, what slows things down

**Keep, whatever happens:**
- `turns.py` with `apply.py`: idempotency, revision check, all or nothing.
- Read-only resolvers and seeded randomness.
- Per-turn narrowed schemas and the flattening that makes them work with every provider.
- Budgeted context with a manifest; knowledge tiers the character hasn't learned never reach the model.
- Call log, replay, stress test, report button.
- The web UI's security.

**Slows things down:**
- **`GameMaster` is a god class** (`gm.py`, 1,064 lines). Prompt text, German enum values, schema building and logic
  are tangled together (`gm.py:178-230`, `740-749`, `892-987`).
- **The world is Python code.**
  - Map, quests and starting kits live in `content.py:221-325`.
  - Skills and contest pairs live in `rules.py:43-137`, weather in `rules.py:395`.
  - Attributes are database columns (`db.py:33-38`).
  - A new setting therefore means changing code, not data.
- **The web UI depends on the CLI's text output.** `web.py` drives `cli.Session` and parses what it prints
  (`webview.py:201-213`). Any change of wording can break the UI.
- **No migrations** (decision 52). Every schema version sets the old save aside. For a game meant to be played over
  months that is not acceptable.
- **The action menu is too narrow for free play.** Any hard consequence the model wants has to fit one of about 12
  actions. Anything else is narrated but never happens. This causes problems 2.2.1 and 2.2.4.

**Bugs found in the audit:**
- The open roll is per campaign, not per character (`db.py:117`, `resolve.py:126`). With two characters, one blocks
  the other.
- In pure narration the text is stored before `paid` is checked (`gm.py:353`). If the payment is rejected, the
  history still says "you pay".
- The secret call runs even when call B has failed (`gm.py:298`).
- The chain does not move on to the next provider after HTTP 400 or 500, or after two invalid replies (`llm.py:344`,
  `llm.py:421`).
- The system Python is 3.11 and cannot import `llm.py` (PEP 695 syntax); only `.venv` with 3.12 works.

### 2.4 Process

- **"Don't reopen decisions" was right while the goal was fixed.** For a change of direction it is an obstacle: 240
  decisions, cited throughout the code, that no one can find their way through any more. The rework needs a clean
  supersession (see 4.6).
- **Stress tests with 4 scripted scenes measure rule fidelity, not fun.** Fun needs real 30-minute play sessions after
  every package.

---

## Part 3: The new setting

### 3.1 The setting: a wizarding school inside Valar, with magic woven into the world

Decided (Q2): the academy sits inside Valar, magic becomes a much larger part of the world, and the school should feel
like the classic boarding-school-of-wizardry fantasy: a castle, Circles competing for points, feasts, secret passages,
a forbidden wing, and a mystery that grows over the school year. All names, characters, places and mechanics are
original to Valar; nothing is copied from existing books or films.

**Magic in Valar, widened:**
- Magic still comes from storms, and Valar's existing system (decisions 17 to 26) is its core: a few people can
  **draw** storm energy, hold it in the body, and shape it into **five effects** (Force, Ember, Shield, Lifeflow,
  Sensing). Drawing too much causes **storm-burn**.
- New: since the century storm the gift has awakened in many young people. Wizards and witches are now a recognised
  estate of the realm, next to the church, the guild, the princes and the city league. There are wizarding families,
  "storm-born" children from ordinary families, and old dynasties who look down on them.
- Magic shows up everywhere: brewed draughts and salves (alchemy), charged artefacts and wards (crystals as focus,
  battery and currency), charged beasts and elementals (decisions 23 and 24) as magical creatures, and storm-lore as
  divination and weather-reading.
- The church still calls drawers "the Marked". The academy is the compromise that keeps young drawers out of
  forced church service; each power has a seat on its board and wants the best graduates. Valar's grey politics run
  underneath the wonder.

**The academy (working title *Sturmfels*):**
- A castle on a crag above a storm-lashed lake, reached by ferry on arrival night. Towers, cloisters, a great storm
  hall for meals and feasts, a library with a locked section, greenhouses, a crystal vault, and a sealed **old wing**
  that is strictly off-limits.
- Around it: the village below (shop, inn, post), the moor and the forest (Valar's existing landscapes) with charged
  creatures, and messenger ravens from Rabenforst carrying letters home.
- **Five Circles** instead of houses, one per effect, each with its own tower, common room, colours, head of Circle
  and reputation. At the opening feast every first-year undergoes the **Trial of the Circles**: the storm-glass reacts
  to them, but the **player chooses** in the end, and the choice itself means something.
- **Circle points and the Storm Cup:** teachers award and take points for deeds and misdeeds; the cup is handed out at
  the end-of-year feast. Prefects, curfew, detentions and letters home give rules something to break.
- **Subjects:** Formulae (spellcraft), Wardcraft, Ember Arts, Lifeflow and Healing, Brewing (alchemy), Crystal Lore,
  Storm Lore (weather and divination), Beast Lore, History of the Realms. Each teacher is a memorable character with
  a loyalty to one of the powers.
- An original sport can come later (for example racing storm-gliders over the lake); it is not part of the first slice.

**Tone:** wonder and warmth first (friends, rivals, feasts, first spells, secret passages), with real danger
underneath: storm-burn, a creature loose on the moor, a teacher who isn't what they seem, and the question of whom
you will serve after graduating.

### 3.2 Age and content

Decided (Q3, decision 243): students start at 15, the player character too.
- **No sexual content at all.** Crushes, friendship and rivalry are fine.
- **Violence, injury, cruelty and death may be written plainly.** The danger in the school is real.
- No tricks against provider filters: a model that refuses this is replaced, not tricked (see MODEL-GUIDE.md).

### 3.3 The gameplay loop

The school almost solves the sandbox problem from 2.1 by itself: **a school year is a ready-made story arc.**

- **Time runs in blocks instead of minutes.**
  - A day has the blocks morning (classes), midday, afternoon (classes or practice), evening (free) and night (curfew).
  - A week has 7 days, a year 3 terms.
  - The code advances the block, and the model narrates it.
  - Travel times, rations and hunger disappear on campus.
- **The timetable and calendar come from the code.**
  - For each block the code knows what is on: a class in a subject with a teacher, free time, an appointment, or an
    event (exam, storm night, festival).
  - The GM receives this as an **agenda** and brings it to life.
  - Skipping class is allowed and has consequences.
- **There is always a reason to go somewhere:** a class, an appointment, a rumour, a clue or a punishment. The feeling
  of drifting goes away.
- **The year's mystery is the long arc.**
  - Each year has an authored central thread with 8 to 12 **clues** placed in rooms, with people and in books.
  - The code tracks which clues have been found and gives the GM only the ones reachable from the current scene.
  - The ending depends on what the character knows.
  - This is the knowledge-tier mechanic (decision 64) on a larger scale.

### 3.4 Systems: what stays, what's new, what goes

| System | Change |
|---|---|
| Attributes and rolls | **Stays** (d20 + modifier + skill, DC tiers, near miss, fumble). Attributes become data instead of DB columns |
| Skills | **New list:** subjects and school life (magic theory, crystal lore, storm lore, healing, history and politics, athletics, stealth, persuasion, deception, insight, perception …) plus the five effects as skills |
| Spells | **New.** Formulas per effect with mastery 0 to 100 (ticks and advancement as with skills). Learned in class, from books or from people. Casting is a roll with effect + formula and costs charge |
| Charge | **New.** Body charge with a cap based on constitution, restored by sleep, faster during storms. Overdrawing is possible, followed by a roll on the **storm-burn table** (fever, tremors, a mark, at worst permanent). This is what makes magic tense |
| Standing | **New.** Merits and demerits with the faculty, standing within your Circle. After a set number of demerits come detention or letters home, as calendar appointments |
| Grades | **New.** A grade per subject from class participation (rolls in class) and exams (a series of rolls run by the code) |
| NPCs | **Stays and becomes central.** Soul, attitude, memory, secret. Plus a fixed cast written by the author: 6 to 10 classmates, 5 to 7 teachers, staff |
| Threads | **New.** Agreements, promises, appointments, rumours worth following. The model opens and closes them, the code keeps them and puts appointments in the calendar |
| Location | **Stays, simplified.** The campus is a graph of rooms without minutes; some rooms are locked (curfew, forbidden wings). The surrounding land can be reached on outings |
| Money | **Simplified.** Pocket money in Groschen, a small shop in the village. No more day-wage arithmetic |
| Combat | **Later, as duels.** A contested roll over three exchanges with charge at stake; injuries and healing in simple form |
| **Removed** | Rations, hunger, staged exhaustion, gathering and scarcity, travel time from coordinates (kept only for outings), the crystal-rush content, turn-in quests |

---

## Part 4: Technical rework

### 4.1 The new turn: narrate and propose in one call

Most problems in 2.2 come from the split "pick an action from the menu first, narrate second". The new turn:

1. **One call per turn when there is no roll.** This is the normal case.
   - The model writes the narration, followed by a small block of **proposed changes**.
   - The changes come from a general list instead of an action menu: `move`, `npc_joins`, `npc_leaves`,
     `give_item`, `take_item`, `money`, `attitude`, `remember`, `thread_open`, `thread_close`, `clue`,
     `learn_spell`, `merit`, `demerit`, `charge`.
2. **The code checks every change against the four world laws** of decision 196, as 196 originally intended:
   - Source, scale, truth, continuity.
   - Changes that are too large are trimmed; impossible ones are dropped.
   - Soft changes (memory, threads, attitude ±1) are accepted generously.
3. **Against drift.** Whatever the code trims or drops appears as a **correction** in the next context ("Did not happen:
   Lorenz gave you 5 Groschen"). The model bends the story back on the next turn, and the page shows the correction in
   small print under the turn.
4. **With a roll:**
   - The block names a `roll` (skill or formula, difficulty, reason, stakes).
   - The narration then stops at the run-up; the code writes the announcement, as in decision 233.
   - After the roll, a second call narrates the outcome with its changes.
   - **Routine is no longer rolled:** if DC minus bonus is 5 or less, it simply succeeds.
5. **Names instead of IDs.** The model writes names. The code resolves them (fuzzy, against the names and aliases of
   the people in the scene) and creates unknown names as new people.
6. **Whoever is in the scene comes along.** NPCs added with `npc_joins` accompany the character until they leave or
   the block ends.

This halves the calls for most turns and frees the GM, while the code keeps the final say over everything hard.
Measure with `valar.replay` and `valar.stress` before the old path is removed.

### 4.2 Local models as a first-class choice

- **Output format per provider:**
  - `json_schema` as now.
  - New: **`text+block`**: free narration first, then a separator line and a short JSON block.
  - Small models write prose far better than prose inside a JSON string.
  - If the block is broken, only the block is requested again; the narration stays.
- **Streaming:** the narration appears word by word, which greatly reduces the felt waiting time. The block is read
  only at the end.
- **Profile per model:** `small` (about 2,000 tokens of context: only the agenda, the people in the scene and the
  last exchanges), `medium`, `large`. Plus temperature, `max_tokens` and `num_ctx` for Ollama, llama.cpp and
  LM Studio.
- **Allow HTTP on the home network and over Tailscale,** not only `localhost`. Then the Synology can call the model on
  the PC with the GPU.
- **Grammar:** where the server supports it (Ollama `format`, llama.cpp `json_schema`), the block is enforced.
- **Timeouts:** 15 s to the first token, then as long as text keeps coming. A local model does not fall back to a paid
  provider unless that is explicitly configured.

### 4.3 Memory

- **Recap written by the model:** about every 10 turns and at the end of each day, the model summarises "what has
  happened so far" (at most 300 words) in a separate call. The code's chronicle stays alongside as the hard record.
- **Threads and appointments** (3.4) are always in the context, so promises are no longer lost.
- **Against repetition:**
  - Recent narrations are checked for repeated phrases (n-grams); anything used three times appears as "avoid" in the
    context.
  - Personal items and quirks are mentioned at most every N turns.
  - Openings rotate through different rooms.

### 4.4 The setting as data instead of code

A new directory `setting/` (or `welt/_regeln/`) with YAML and Markdown files:
- Attributes, skills, contest pairs, spells.
- Charge and the storm-burn table.
- Currency (name, denominations, format).
- NPC templates, rooms and paths.
- Timetable, calendar, the year's mystery with its clues.
- The system prompt.

`rules.py` and `content.py` only read these files. Attributes and skills move into a key/value table instead of
columns, so a third setting later stays a matter of data.

### 4.5 Cleanup

- **Split up `GameMaster`:**
  - `prompts.py` with all prompt text, including the text now in `gm.py`.
  - `turn_pipeline.py` for the flow of a turn.
  - `changes.py` for proposals, checks and corrections.
  - `memory.py` for history, recap and threads.
- **Web without the detour through the CLI:** `web.py` calls the same pipeline and gets structured data instead of
  text. The CLI becomes a thin client next to it.
- **Migrations from now on:** the old saves are dropped (decided, Q5) and the rework starts at schema 13 with an
  empty database. From then on, numbered SQL migrations, so new saves survive updates.
- **Dice stay analog** (decided, Q4): the player rolls a real d20 and enters the result, as in decision 9. The
  roll prompt becomes quicker (tap the number instead of typing "wurf N").
- Fix the bugs from 2.3.
- The provider chain also moves on after HTTP 400, after 500, and after two invalid replies.
- The global web lock becomes per campaign instead of covering everything.

### 4.6 Decisions

- `docs/ENTSCHEIDUNGEN.md` moves to the archive as `docs/archiv/ENTSCHEIDUNGEN-valar-1.md`.
- A new document starts with one page, **"What still applies from Valar 1"**:
  - Core architecture, decisions 7 to 10 (in the form of 4.1).
  - The four world laws of decision 196.
  - Measure instead of guess.
  - Content rules, extended by 3.2.
  - Operations and deployment.
- Then decision 241, "Rework: academy".
- In `CLAUDE.md`, "don't reopen decisions" becomes "change only through a new, explicit decision".

---

## Part 5: Roadmap

Each package takes one or two sessions and ends with **30 minutes of real play** plus reports. The first goal is a
small playable slice: **"The first week"** (arrival, choosing a Circle, three subjects, six classmates, a first clue to
the year's mystery).

| Package | Content | Result |
|---|---|---|
| R0 | Settle the open questions, decision 241, archive the decisions, branch `rework/akademie` | a clear brief |
| R1 | Setting as data (4.4), attributes and skills as key/value, migrations from schema 13, bugs from 2.3 | an engine without a fixed setting, all core tests green |
| R2 | New turn (4.1): one call, changes checked by the world laws, corrections, names instead of IDs, companions, routine without rolls, quicker analog roll entry | measured against the old path with replay and the stress test |
| R3 | Academy content, part 1: campus (12 to 20 rooms), Circles, 6 teachers, 8 classmates, timetable, new system prompt | "The first week" playable without magic |
| R4 | Magic: formulas, charge, storm-burn, classes teach formulas | casting with risk |
| R5 | School systems: time in blocks, calendar, standing, grades, threads and appointments, recap, repetition guard | school life with consequences |
| R6 | Local models (4.2): `text+block`, streaming, profiles, LAN HTTP; a new stress test with school scenes (class, night outing, questioning a teacher, duel, exam) | a local model that is playable, measured |
| R7 | UI: creating a student (origin, family, gift, Circle), tabs for timetable, spellbook, relationships and threads | a polished feel |
| R8 | The year 1 mystery with clues and endings, duels, outings to the surrounding land | a full school year |

Older items from the "Offen" (open) section of ENTSCHEIDUNGEN (canon review, trading, full combat, world law 5 "the
world acts without you") come back only after R8. World law 5 fits the school well, though: classmates and teachers
pursue their own goals in the calendar.

---

## Answers from the author (2026-11-28)

| Question | Answer |
|---|---|
| Q1 Language | English |
| Q2 World | Academy inside Valar; add much more magic to the world; the classic wizarding-school feel (see 3.1), with original names and content |
| Q3 Age and tone | Students start at 15; no sexual content; violence and death written plainly. Replaced by decision 290: a college, everyone an adult, no content rules in the engine |
| Q4 Dice | Analog: the player rolls a real d20 |
| Q5 Saves | Drop the old saves |
| Q6 Models | Same hardware (16 GB VRAM); OpenRouter stays the default |

Follow-up to Q1: documentation and `CLAUDE.md` switch to English as well (decision 242).

## Open questions for the author (original list)

- **Q1, Language:** should the game itself (UI, prompts, narration) be German, English, or switchable? Switchable
  needs a translation layer for the UI and the prompts.
- **Q2, World:** an academy within Valar (recommended), or a completely new world?
- **Q3, Age and tone:**
  - Students from about 14 (young-adult fiction, no sexual content at all), or an academy from 18 (romance possible,
    fade-out as now)?
  - How dark: warm with danger, or "The Witcher goes to school"?
- **Q4, Dice:** roll in the app by default with a toggle for your own d20, or analog as now?
- **Q5, Saves:** the old Valar saves won't be playable after the rework. Is that OK?
- **Q6, Models:** which local hardware is fixed (16 GB VRAM as in decision 4)? And should paid play via OpenRouter
  stay the default?
