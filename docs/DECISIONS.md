# Decisions

Decisions 1 to 240 (Valar 1, the grim crystal-rush world) are archived in German in
[archive/DECISIONS-valar-1-de.md](archive/DECISIONS-valar-1-de.md). Code comments cite them by number, so the numbers
stay valid. This file continues the numbering from 241.

A decision changes only through a new decision that names the one it replaces.

## What still applies from Valar 1

As of the rework, these hold unless a later decision changes them:

- **Core architecture (7 to 10, 37 to 39):** the model proposes, the code decides. Hard state (money, items, location,
  time, skills, spells, charge, standing) changes only through resolvers; only `apply.py` writes. Every turn has a
  `request_id`, a revision check and one transaction. At most one open roll per character.
- **The four world laws (196):** source, scale, truth, continuity. Too large is trimmed, not rejected.
- **Rolls (9, 10, RULES.md):** d20 + attribute modifier + skill bonus against a DC tier. The model proposes skill,
  tier and reason; the code computes DC, bonus and ticks. The player sees skill, DC and reason before rolling. Near
  miss counts as failure with a cost; natural 20 and 1 win. Contested rolls: the code rolls for the NPC.
- **Progression (PROG in RULES.md):** ticks, anti-grinding (no ticks for routine, once per skill and scene).
- **NPCs with a soul (197, 227 to 229, 239):** wants, fears, attitude −2 to 2 as a roll modifier, memory, a secret for
  important NPCs that falls only after a won roll.
- **Context for small models (137 to 147, 158):** state-triggered lorebook with a budget, ranking and manifest;
  knowledge the character hasn't learned never reaches the model.
- **Magic system (17 to 26):** magic comes from storms; drawers hold energy in the body; five effects; storm-burn;
  crystals store charge; charged beasts and elementals. Widened by decision 241.
- **Measure, don't guess (222, 224, 226, 231, 237):** prompt and pipeline changes are measured with replay and stress
  tests before they stay.
- **Tooling and operations (153 to 157, 167 to 177, 188, 200, 205 to 213, 223):** model client with provider chain,
  circuit breaker and budget; call log and report button; web UI security; Docker on the Synology via ghcr.io.
- **Content (35):** no tricks against provider safety filters. Tightened by decision 243.

Everything else from Valar 1 (crystal-rush setting, Gulden economy details, rations, hunger, gathering, scarcity,
travel in minutes, turn-in quests) is superseded by the rework and will be removed in its packages.

## Rework: the academy

28.11.2026, chosen by the author after the review in [REWORK-ACADEMY.md](REWORK-ACADEMY.md).

241. **Valar becomes a magic academy** (replaces 14 to 16, 26 to 29 and the setting parts of 30 to 33). The game plays
     inside Valar, with magic woven much deeper into the world: wizards are a recognised estate, with old families and
     storm-born children; brewing, artefacts, charged creatures and storm-lore are everyday magic. The player is a new
     student at the academy (working title *Sturmfels*): a castle above a storm lake, five Circles (one per effect)
     with points and a Storm Cup, feasts, prefects, curfew, a locked library section and a forbidden wing. The feel is
     the classic wizarding boarding school; all names, characters and mechanics are original. The year runs on a
     timetable and calendar from the code and an authored mystery with clues. Details: REWORK-ACADEMY.md, part 3.
242. **English** (replaces the language rule in CLAUDE.md): the game (UI, prompts, wiki, narration), documentation,
     code and identifiers are English. German parts are translated by the package that touches them. The old README
     and decision log are archived in German.
243. **Age and content** (tightens 35): students start at 15, the player too. No sexual content at all; crushes and
     friendship are fine. Violence, injury, cruelty and death may be written plainly. No tricks against provider
     safety filters; a model that refuses this is replaced, not tricked.
244. **Dice stay analog** (confirms 9): the player rolls a real d20 and enters the result. Entry becomes quicker (tap
     a number).
245. **Old saves are dropped** (replaces the set-aside rule of 52 for the rework): the rework starts at schema 13 with
     an empty database. From then on, numbered migrations keep saves alive across updates.
246. **Models** (confirms 4 and 215): local hardware stays at 16 GB VRAM; OpenRouter stays the default. Candidate
     models and how to measure them: [MODEL-GUIDE.md](MODEL-GUIDE.md).
247. **How decisions work from now on** (replaces the rule "don't reopen decisions"): decisions change only through a
     new, explicit decision that names what it replaces. The archive keeps the history.
248. **Roadmap:** packages R0 to R8 as in REWORK-ACADEMY.md, part 5. Each package ends with 30 minutes of real play
     and reports. First goal: the playable slice "The first week" (R3).

## Package R1: engine without a fixed setting

249. **Setting as data** (R1, part 1): the setting-specific tables (attributes, skills, contest pairs, perception
     skill, currency, travel speeds, attempt durations, weather, gathering, stake caps, page templates, names, character
     creation numbers) live in `valar/settings/<name>/rules.yaml`, the content (places, routes, quests, test character,
     starting kits, titles) in `content.yaml`. `valar/setting.py` loads and checks them; `rules.py` and
     `content.py` only read. The setting is chosen per process with `VALAR_SETTING` (default `valar1`, the
     unchanged Valar 1 values). Engine maths (dice, DC tiers, progression, time) stays in code. The folder sits inside
     the package so the Docker image carries it without changes.
250. **Schema 13 with migrations** (R1, part 2; replaces 52 and 227 from schema 13 on, and the "one open roll per
     campaign" part of 9):
     - Attributes are rows (`player_attribute`, `npc_attribute`) instead of columns, so which attributes exist is
       setting data. A missing row counts as 10.
     - At most one open roll **per character**, not per campaign: two characters in one campaign no longer block each
       other. Game time and revision stay per campaign.
     - From schema 13 on, `db.MIGRATIONS[n]` brings a save from version n to n + 1, each step in one transaction; a
       failing step changes nothing. Saves older than 13 are still set aside as before.
     - The ad-hoc column addition of 239 is folded into the schema.
     - The old Valar 1 saves on the author's PC were deleted (245); the call log `protokoll.db` stays.
251. **Bugs from the audit** (R1, part 3; changes 223 in part):
     - **The provider chain hands over on every failure.** Before, a real HTTP error (400, 401, 403, 500 …) or two
       invalid replies ended the turn even when another provider was configured. Now the next provider gets the call.
       Real errors and invalid replies do not make a provider rest (it fails fast); "no answer" and 402/429/502/503/504
       still rest it for 5 minutes. If every provider fails, the first real error is raised, else "no provider".
     - **No secret call after a failed narration** (`gm.play`): a turn whose call B failed does not also wait for
       the secret call of 239.
     - **A refused payment is corrected in the story:** if `narrate` says the character paid (`paid`, 234) and the
       code refuses the payment, the stored narration gets the code's line "(Nicht bezahlt: …)" appended
       (`apply.amend_narration`), so neither the page nor the model's memory claims a payment that did not happen.
     - Not changed, on purpose: the web lock stays global. With one player and one campaign it costs nothing; R2
       revisits it with streaming. Plain HTTP to models on the home network comes with R6.

## Package R2: the new turn

252. **One call per turn** (R2; REWORK-ACADEMY.md 4.1; widens 196 and 197, changes 9 and 233 in part). A second game
     master, `turn_pipeline.Storyteller`, next to the old two-call `gm.GameMaster` until the measurement decides:
     - **One call** returns the narration, a list of **proposed changes** and an optional **roll**. Changes:
       `move`, `joins`, `leaves`, `pay`, `receive`, `hand_over`, `sleep` (hard), and `new_person`,
       `bond`, `note`, `place` (soft). Threads, clues, spells, merits and charge come with R4 and R5.
     - **Names instead of IDs:** the model writes names; `changes.match` finds the ID (exact, unique first or last
       name, close spelling). New people come first, so later changes of the same reply can name them.
     - **The code decides:** every change becomes an ordinary action, so resolvers check it (world laws of 196) and
       only `apply.py` writes. Too large is trimmed: a gift without a roll (`receive_gift`) is at most what the
       person has and at most `GIFT_CAP` (the stake cap of an average check).
     - **Corrections:** whatever the code refuses or trims becomes a line in `exchange.corrections` (schema 14). The
       page shows it in small print; the model sees it next to the story that claimed it and bends the story back.
     - **Companions:** `npc.follows` (schema 14). Whoever joins moves along on every move until they leave.
     - **Handing over a thing** (`give_item`) needs it in the pack; NPC inventories are not kept.
     - **Rolls:** with a roll the text stops at the run-up and the code appends the announcement (as in 233); after
       the d20 a second call narrates the outcome with its own changes. After a failure the character learns nothing
       and is given nothing.
     - **Routine is not rolled** (changes 9): if DC minus bonus is 5 or less, an attempt succeeds at once, without
       ticks, and its outcome is narrated right away. Contests are always rolled.
     - **Attitude** (widens 197): talk alone can lift a cool or neutral attitude by one step; above neutral only a
       success or a gift does. Worse is always allowed.
     - **Every turn leaves a chronicle line**, talk included (the player's words when nothing hard happened).
     - The prompt (`valar/prompts/storyteller.md`) is English; it narrates in the setting's `language` and
       describes the world from the setting's `world.md`. Player-facing strings of the code stay in the game's
       language (German until R3).
253. **The one-call turn is the default** (R2, measured in [STRESS-R2.md](STRESS-R2.md); replaces 215 in part):
     - `pipeline = "one_call"` is the default in `modelle.toml`; `"two_calls"` stays selectable until R3 has
       been played, then it goes.
     - The measured slips are absorbed by the code: a narration under 20 characters is an invalid reply; names that
       mean nobody are ignored; "leaves" for someone who is not following, "joins" for someone already following or
       not known here, and gifts "from" a place after a roll change nothing and are not shown; repeated changes count
       once; a model's own copy of the roll announcement is cut; at most 3 corrections are shown per call.
     - **Mistral Medium 3.1 is gone from OpenRouter** (HTTP 404). Mistral Large 2512 takes its place at the head of
       the chain: as faithful in the stress test, about 6 s per call, cheaper than Mistral Medium 3.5.
     - Not carried into the one-call turn: handing in the Valar 1 guild quest, gathering and examining as their own
       actions. The academy brings its own (R3 to R5).

## Package R3: the academy, part 1

254. **The academy is the game** (R3; REWORK-ACADEMY.md 3.1 to 3.4; changes 249 and 252 in part):
     - **Setting `academy`** (`valar/settings/academy/`) is the default; `valar1` stays as test data for the engine
       suite. English rules data: six attributes, 22 skills (the five effects, study, people, body, mischief), autumn
       weather; content: Sturmfels with 20 places (ferry landing, Gate Court, Storm Hall, library and sealed stacks,
       classrooms, five common rooms, the Old Wing, Kesselhaven across the lake), five Circles, the first week's
       timetable, four start kits; `world.md`; its own English wiki (`wiki/`), which `wiki.DEFAULT_ROOT` follows.
     - **The written cast** (`content.cast`): 6 teachers (5 heads of Circle and the Rector), 3 staff, 8 first-years,
       each with pronouns, title, Circle, wants, fears and a secret. They are created with the campaign. Whenever time
       passes, the code moves each of them where the timetable puts them (class, meal, event, free place, home at
       night); companions stay with the character. The context lists the cast who are elsewhere as a roster (pronouns,
       title, Circle), and a `new_person` with a cast name is dropped, so the model uses them and makes no doubles.
     - **Timetable** (`content.timetable`, `valar/schedule.py`): classes, meals and events by weekday or game day;
       game day 1 is the arrival, a Sunday at 18:00; curfew 21:30 to 06:30. The state shows "Today", "Now", "Next"
       and the curfew to the model and to the player.
     - **Circles:** the change `circle` (action `join_circle`) sets `player.circle` once (schema 15). The model gets
       the Circle list only while the character has none.
     - **Time in the one-call turn:** the change `time` (minutes, quarter hour, hour, until next). "Until next" is
       refused while something on the timetable is going on where the character is (measured: a model skipped the
       Trial to breakfast), and in the evening "until tomorrow" becomes sleep. A turn in which nothing else takes time
       takes `turn_minutes` (5). Prompt rule 6: the clock in the state is the truth.
     - **Campus rules:** `meals_provided` (no rations, no hunger), `multi_hop_moves` (a move takes the shortest way
       over several routes).
     - While a roll is open, text input is not sent to the model; the player is asked to roll first.
     - `campaign.setting` (schema 15): a save of another setting is set aside like an outdated one (renamed, not
       deleted), so the old crystal-rush saves cannot break the academy.
     - Code strings in the story (announcement, corrections) come from `valar/texts.py` in the setting's language.
     - Measured by playing the first evening and morning with Mistral Large 2512 and DeepSeek V4 Flash over
       OpenRouter (about $0.10): moves, the Trial, the Circle choice, the first night, breakfast and the first
       Formulae lesson come out right with DeepSeek. Mistral Large 2512 was rate-limited upstream (HTTP 429) during
       the test; the chain should have a second OpenRouter model behind it.
     - Not yet (R4, R5): formulas, charge and storm-burn; Circle points, standing, grades, threads; locked rooms.

## Package R4: magic

255. **Formulas, charge and storm-burn** (R4; REWORK-ACADEMY.md 3.4 "Spells" and "Charge"):
     - **Setting data:** `rules.yaml` gets `formulas` (name, effect skill, charge cost, description, books) and
       `magic` (effect skills, charge base and attribute, regeneration, raw cost, mastery of a new formula, overdraw
       penalty, the storm-burn table, the collapse place). A setting without them has no magic (valar1).
     - **Charge** (schema 16: `player.charge`, `charge_at`): cap = base + modifier of the charge attribute (academy:
       5 + CON); one point comes back per `regen_minutes` (60), counted from `charge_at` when read, and a night's
       sleep fills it. "Faster during storms" from the plan is left out for now.
     - **Casting:** a check on an effect skill draws charge. With a formula the character knows: its cost, and its
       mastery adds like a skill (one per full ten); a success with ticks also trains the formula (`player_formula`,
       mastery 0 to 100, `add_ticks` as for skills). Without one: raw drawing, one difficulty step harder, at the raw
       cost (3). The charge is drawn at every outcome, also when routine needs no roll. The player sees the price with
       the open roll ("Draws 1 charge (Push); you hold 0: overdrawing risks storm-burn").
     - **Storm-burn:** drawing more than one holds is allowed. The code throws its own d20 when the check opens (like an
       NPC's roll; stored in `open_roll.cast_json`), and at the roll adds the charge attribute's modifier and takes
       `overdraw_penalty` (3) per point overdrawn. The table: nosebleed, fever (−1), tremors (−2), frost-mark (−2 and
       a lasting mark), burned out (−3, a mark, CON −1 for good, collapse: wakes 6 hours later in the infirmary). The
       malus weighs on every check until the next night's sleep (`player.burn`); marks are counted
       (`player.storm_marks`). The player's d20 stays analog; this is code randomness like weather and NPC rolls.
     - **Learning:** change `learn` (action `learn_formula`): only a formula that a lesson going on here teaches
       (timetable `teaches`) or a book here holds (`books`); the character starts with none. Learning is applied
       after the turn's waiting, so "wait for Formulae and learn" works in one reply (measured). The timetable lines
       name what a lesson teaches, so the model uses real names (measured: it made up "Ironhand").
     - **Academy:** 16 first-year formulas, 3 or 4 per effect; Monday to Friday lessons teach 14 of them, the library
       holds Glow and Still Air, the sealed stacks Flare, Seal and Find. Prompt rule 15; world text; wiki page
       "Formulas".
     - Joins and leaves no longer count toward the four hard changes per reply (measured: the whole class "joining"
       on the way to the feast gave four corrections); they have their own limit of 8.
     - Measured with DeepSeek V4 Flash over OpenRouter: learning Push in Monday's Formulae, casting it (1 charge,
       mastery ticks), a raw draw (3 charge, DC one step up) come out right. The model once told a raw draw without a
       roll and once added a nosebleed the code had not given; rule 15 now says so.
     - Not yet: contests with magic (a duel) and NPC casting (R8), charged items and crystals as batteries, formula
       lists in the student creation (R7).

256. **Playtest fixes and school life: Circle Cup, locks, curfew patrol** (R5.1; measured with DeepSeek V4 Flash):
     - **Magic needs its roll:** a turn whose player text uses magic (a known formula name capitalized, or words like
       cast, spell, draw raw, storm energy) gets a reply schema that requires a roll; a reply without one is asked
       again once, then the turn goes on without the rule. A roll whose formula the model left out takes the formula
       named in its reason or the player's words. Practising a formula that the lesson or book here teaches now
       learns it first (measured: practising Featherlift in Formulae was charged as a raw draw); "I learn what X
       teaches" without a learn change learns what is taught here. "Already known" is no correction.
     - **Waiting:** the time change has `until` with a clock time ("in the evening"); waiting while a lesson or meal
       goes on here sits through it; a lesson or meal named in the player's words that begins here within four hours
       is waited for ("At lunch I sit with Jorin" at 10:30). Arriving in a meal or lesson plays the scene instead of
       sitting it out (measured: the supper talk happened as everyone left).
     - **Circle Cup:** schema 17, table `circle_points`. Change `points` (action `give_points`): a teacher or staff
       member present gives or takes up to 20 points for the character's Circle. Every night each Circle gains 0 to
       12 from the other students (seeded per day), so the Cup moves. The Cup shows in the state line for the
       model, the web page (panel and chip) and the command line.
     - **Locks:** a place may have `lock` (skills, difficulty, text). Moving there opens a roll on the character's
       best lock skill; a success unlocks it for good (table `unlocked`) and enters it. Academy: the Old Wing
       (warded door, DC 16) and the sealed stacks (padlocked grille, DC 12).
     - **Curfew patrol:** content `patrol` (skill, difficulty, points, by). A move during curfew by a character with
       a Circle that does not end in their own common room opens a stealth roll; a failure costs the points and ends
       in the common room. A move right after a successful sneak roll on the patrol skill is a `sneak_move` that the
       patrol does not roll again (measured: two rolls for one sneak). Academy: Ottilie Grimm, the caretaker, DC 12,
       10 points.
     - When a hard change opens a roll (a lock, the patrol), the reply's own roll and the rest of its changes, time and
       learning are dropped; the code announces its roll at the end of the narration.
     - `CheckResult.skill_id` names the skill rolled.
     - The reply form lists the locks not yet opened ("propose only the move; the code rolls for the lock"). A roll
       the model makes up for a lock anyway, with the locked place's name in the player's words or the roll's reason,
       becomes the code's move and lock roll (measured: "pick the padlock", DC 16 instead of 12).
     - A named meal or lesson is found in the whole day's timetable at the place, not only the next entry (measured:
       "At lunch" during Formulae told lunch in an empty hall at 10:30). The points form asks the text to name the
       same number (measured: "a point" told, 5 given).

257. **The web page on a phone, and quieter chrome** (Hallmark restyle with an unslop pass; the Pergament direction of
     decision 185 stays):
     - Every control on a phone is at least 44px to hit: buttons, the suggestions, the action and speech switch, the
       drawer tabs and its close button, the report link. The status line in the head scrolls sideways in one row
       instead of wrapping.
     - The drawer fills the phone's width (a sliver of story beside it could not be tapped). While a roll is open the
       suggestions are hidden, so the story above the roll card stays in view.
     - Labels and buttons in sentence case without tracking; status entries are divided by hairlines, not middle dots;
       side stripes became hairline boxes; disabled controls change fill, ink and cursor, not only opacity.
     - Every colour goes through a token at `:root` (tints with `color-mix`); `overflow-x: clip` on html and body.

258. **The timetable in the player's words** (measured in playtests R6; widens the waiting of decision 256):
     - **Appointments:** a lesson or meal of today that the player's words name, anywhere in the castle and up to
       twelve hours ahead, is kept by the code: the clock runs to fifteen minutes before it, the character walks there,
       the clock runs to its start (measured: "I go to Crystal Lore" at 07:18 put the character in the empty lecture
       hall; "At lunch I ask Lene" at 07:35 was told as lunch at breakfast). A lesson already on is walked into late.
       The reply form tells the model where and when ("propose no move and no time"); the model's own moves and time
       in that reply are dropped. Waiting first and walking after keeps the early-morning walk out of the curfew
       (measured: "In the morning I go to Formulae" at 06:00 walked into the patrol).
     - Not an appointment: a name inside quotes (speech), after "before", "after", "skip", "miss", "instead of" and
       the like (measured: "back before supper" waited for supper). Words too common to stand for a lesson alone
       (storm, crystal, beast, ember, village) count only as the whole name. "Dinner" is supper.
     - **Tomorrow:** with "tomorrow", "in the morning", "the next day" or "after breakfast", a morning lesson of the
       next day that the words name is kept too: the evening passes to 19:00 if it is earlier, the character walks to
       their Circle's common room and sleeps, then keeps the appointment (measured: told at 14:11, the model narrated
       a night that never came). The same holds for a lesson named after midnight before waking.
     - **After the lesson:** "after the lesson", "after class", "after lunch" or "when Formulae is over", while that
       lesson or meal goes on where the character is, runs the clock to its end before anything else in the turn
       (measured: "After the lesson I ask Magistra Funck" asked in the middle of Ember Arts).
     - **Bed:** sleep is taken in the Circle's common room; a character elsewhere walks there first (measured: asleep in
       the library past curfew). "The dormitory", "bed", "my room" as a place is the Circle's common room. The
       player's own words "bed", "sleep", "turn in" allow sleep from 17:00; before that, and without such words before
       19:00, day sleep stays refused (decision 254).
     - Points named by someone not here after a roll are dropped silently: the roll's stake gave them (measured: the
       patrol's caretaker was "not here").
     - The reply form lists the pack: nothing else can be handed over (measured: a honey drop from an empty pack).
     - In an English game German low quotes in the story become English ones.
     - A lesson named in the words that is not on any more today: the reply form says when it comes next ("Storm
       Lore is not on now; next on Friday, 14:00–15:30"), so the story does not make one up (measured: "I go to Storm
       Lore" at 12:20 went to Weil's lunch table).
     - The appointment line names the formulas the lesson teaches, "these names exactly"; a learn change with a
       made-up name in a lesson learns what is taught there instead (measured: Wardcraft taught a "Ward of Still Air"
       and nothing was learned).
     - "After the lesson" stops five minutes before its end, at the bell, while the teacher is still in the room
       (measured: Brother Hartig answered after he had left).
     - After a failed lock roll, a move to that locked place in the outcome is dropped: no second roll at once
       (measured: the outcome walked through the grille anyway and opened the same roll again). The locked line asks
       the story to narrate only up to the lock.
     - A thing "received" from a place, not from a person, is refused with its reason: found things come into the
       pack only as the win of a roll (measured: "sealed stacks is not here and gives nothing").
     - Staff eat with everyone at meals, as teachers do (measured: the prefect who handed over a note at lunch was
       "not here").
     - While the reply proposes a roll, the turn's own waiting is dropped: the roll takes its time (measured: at 22:41
       "until next" became a night's sleep in the library, and the lock was rolled in the morning). Sleep that comes
       from waiting "until tomorrow" walks to the Circle's common room first, like any sleep.
     - Soft changes (notes, secrets, memories) in another script are not kept (measured: a secret in Chinese).
     - Waiting "until next" in the evening becomes sleep only when the player's words say sleep, bed or morning;
       otherwise it is a quiet turn (measured: "After the feast I go to the common room" slept the night through).
       Sleep is refused from 06:00 until the evening, not only outside the curfew (measured: "then sleep" at 06:00
       slept a whole day).

259. **Updates on the Synology by Watchtower:** the compose file runs `containrrr/watchtower` beside ValarRP, polling every
     5 minutes, limited by label and scope `valarrp` to this project, cleaning up old images. The original project is
     archived (December 2025) and the container gets the Docker socket; the author accepted that risk for automatic
     updates. A plain stop and start still fetches nothing; Watchtower or a project rebuild does.

260. **A prefect for every Circle** (content): Konrad Asmus (Ironwind), Grete Sommerfeld (Emberhold), Henrike Vossberg
     (Wardstone), Tilo Kehr (Wellspring) and Ilse Marquardt (Farsight) join the roster as older students. World text:
     they lead the first-years to the towers after the feast, hand out the post and keep order; no other prefect is made
     up, and classmates end up in the Circle the roster gives them (measured: each opening invented prefects, once
     Rosamund Eck as a "sixth-year Farsight prefect", and the Trial sorted Jorin into Ironwind).

261. **The drawer on a phone, part 2** (the R7 tabs, kept small):
     - Status shows the whole day's timetable under the weekday: what is over is pale, what is on now is marked; after
       the day's last entry the next one and the curfew follow.
     - People shows who someone is at school (the roster's title, e.g. "first-year, guild child from Sturmhagen") and
       their Circle instead of the bare template ("Student").
     - Compass directions follow the setting's language (measured: "SO" for south-east in the English academy).
     - Naming the next lesson during a lesson waits for the bell: the prompt says the lesson here runs to its end
       first, told in a sentence, then the bell and the walk (measured: "I go to Crystal Lore" at 08:35 was told as
       leaving Lifeflow early; with the line one of two real-model runs stayed to the bell, the other still left; the
       clock and place are right either way, so no further rule).
     - A lesson told in a sentence of summary teaches no formula (measured: an afternoon skipped over had the
       character "manage a Shield" they never learned).

262. **Hidden threads of the year, no quest** (asked by the author: nothing may be mandatory, no linear story, not
     hinted at every corner, dark and with death from the start, the strongest turns not too early):
     - `threads` in the content: seven independent threads (the dark stall, the missing crystals, Jorin and the voice,
       who reports to whom, Fenna's fees, the girl at the ferry, the Old Wing), each with a hidden truth, its places
       and people, traces and events by game day. No quest, no marker, no list for the player.
     - The storyteller gets a thread only when one of its places is the scene or one of its people is here (in a crowd
       of more than five, only when named), with its traces ("use these, invent no others") and the line "do not bring
       it up unless the character does". One scene in five (fixed by the state, never two threads at once) may show
       one trace in passing.
     - A found trace becomes a note with the thread as subject; after two such notes the truth is given, to come out
       when the character pushes (a won roll, a confession, a find). So every thread can be solved whenever it is
       followed; what lies deep sits behind locks, trust and rolls.
     - Public events are talk of the castle for a week; hidden events only reach a scene of their thread. When the
       character was on a thread, the talk leaves room for what they did. The great turns (the beast breaking out, the
       Old Wing's ward failing) come late in the year.
     - world.md: most scenes are ordinary school life; no ominous hooks of the model's own. Removed "a sealed letter
       from the Rector means trouble" (measured: the narrator opened with sealed letters and barred doors).
     - Moorbeck's beast now comes from the lake shore, not the Old Wing, so that not everything leads there; Asmus
       has a secret.
     - Measured with the real model: an ordinary Monday had no ominous hook; at lunch on day 6 Wendel told of the dead
       crystal hunter and of Jorin at the storm watch; digging at the dark stall found listed traces, noted with the
       subject "stall", and Moorbeck kept his secret.

263. **Backups, invariants, and two bugs from a long run** (after an outside review; plan in
     [PLAN-FEATURES.md](PLAN-FEATURES.md)):
     - The game stays private for one player; publishing is out of scope. The next work is feature-complete play.
     - `valar/backup.py`: the server copies the save once per calendar day (on start and before the first turn of a
       day) into `daten/backups/`, keeping 14. `python -m valar.backup daten --restore <file>` puts one back and
       keeps the replaced save as `replaced-…`.
     - `valar/invariants.py`: checks a campaign for what must always hold (known places, one of each cast member,
       companions beside the character, at most one open roll, known formulas and Circles, nothing in the future).
     - `valar/longrun.py`: a bot player and a bot model play a campaign for many turns and check the invariants after
       each. Parked for now; two 1,000-turn runs were clean after these fixes:
       - Waiting "until 21:00" in the small hours crashed the turn (more than the 16-hour cap of a pass of time). The
         cap is now under one day.
       - Companions stayed behind when the character was sent elsewhere by the patrol or a collapse. Entering a place
         now brings them along, and at school a night's sleep parts them (everyone sleeps in their own bed).

264. **Day summaries** (F1 of [PLAN-FEATURES.md](PLAN-FEATURES.md); REWORK-ACADEMY.md 4.3):
     - When a turn begins a new day (sleep, or waiting past midnight), the model sums up everything no summary covers
       yet in a separate call: 3 to 6 sentences, and at most 3 "lasting" facts (a promise, an enemy, a secret learned).
       Stored in `day_summary` (schema 18), written by `apply.record_day_summary`; memory, not hard state.
     - The prompt gets "What stays with the character" (lasting facts, 400 tokens, newest kept) and "Earlier days"
       (summaries, 700 tokens, newest kept) before the chronicle; the chronicle now covers only what came after the
       last summary.
     - A failed summary call costs the turn nothing; the next day's summary covers both days.
     - The web page shows the last summary as "Previously" above the story when older turns are hidden, and all
       summaries as a diary under the notes.

265. **Appointments, demerits and detention** (F2 and F3 of [PLAN-FEATURES.md](PLAN-FEATURES.md)):
     - A new change `appointment` (who, place, day as today / tomorrow / a weekday / "day N", time, what) becomes the
       action `appoint`: a place that exists, a time ahead and within two weeks, at most 6 open. Table `appointment`
       (schema 19).
     - Whoever has an appointment with the character waits at its place from 15 minutes before to an hour after.
       Being there in that window keeps it; when the hour has passed it is missed: the other remembers waiting in
       vain and thinks one step worse of the character.
     - A loss of 10 Circle points or more (a teacher, the curfew patrol) is a demerit. Three bring a detention the
       next day at 19:45 with Ottilie Grimm in the Brewing Cellar (`detention` in content.yaml). A missed detention
       costs 20 points.
     - The state shows open appointments in the agenda ("Appointment NOW …" while on); the day plan lists them, and
       the status panel shows demerits.

266. **Grades, exams, terms and the school year** (F4 and F8 of [PLAN-FEATURES.md](PLAN-FEATURES.md)):
     - `year` in content.yaml: 336 days, three terms of twelve weeks (days 1–84, 99–182, 197–280) with holidays
       between and a long summer break. The year repeats; the state says "School year N: the character is a …-year",
       the term and week, and when exams come.
     - In the holidays the timetable has no classes and the other students win no Cup points. In a term's last five
       days each class is its exam (`kind: exam`). On the year's last day the end-of-year feast is on in the Storm
       Hall; when the next year begins, the Cup's winner is kept in `cup_winner` and all points start at zero.
     - Marks (`mark`, schema 20): a real roll during a class or exam where it is held counts for the subject (0 to 4
       by outcome); being there marks the class attended; a class that ends without the character is an absence
       (counts as a 1), a missed exam scores 0. The grade is the average, the exam weighing three times:
       Excellent, Good, Satisfactory, Poor, Failing.
     - The state shows this term's grades and absences, so teachers treat the character accordingly; the status panel
       lists them. world.md: one roll on the subject's skill decides an exam.

267. **Threads that react, and the castle talks** (F5 and F6 of [PLAN-FEATURES.md](PLAN-FEATURES.md); widens 262):
     - Once the character knows a thread's truth (two notes on it), its scene item offers the change
       `{"type": "thread", "key": …, "outcome": "one sentence"}` for when the character's own deed changes how it goes
       (reported, stopped, exposed, helped). The action `change_thread` is refused before the truth is in reach.
       Stored in `thread_outcome` (schema 21), one per thread, the latest standing.
     - From then on the thread's scripted events after that day never happen; its item says what the character
       changed and that what follows comes from that, and the outcome is talk of the castle.
     - Talk of the castle (`talk`) also gets the character's deeds others see: a gain or loss of 20 Circle points
       at once, a detention earned or skipped, an exam done brilliantly or failed. Shown for a week with the public
       thread events, at most six.

268. **Duels** (F7 of [PLAN-FEATURES.md](PLAN-FEATURES.md); REWORK-ACADEMY.md 3.4 "Combat"):
     - The change `{"type": "duel", "with": name}` begins a formal duel with someone here (action `duel`, table
       `duel`, schema 22); `"with": null` yields one that is on (a loss).
     - While a duel is on, every turn must propose a roll (like casting): the state says "DUEL on with …" and asks
       for the move up to the moment it lands and a roll against the opponent. Charge is spent as with any casting.
     - Every real roll during the duel is an exchange: success or better wins it. Two exchanges won or lost end the
       duel; the castle talks about who beat whom, and the opponent remembers it.

269. **Outings** (F9 of [PLAN-FEATURES.md](PLAN-FEATURES.md)): four places around the lake (Shingle Shore, Crystal
     Shoals, Blackpine Wood, Old Watchtower) with a wiki page `orte/lakeshore.md`, and a free Sunday afternoon on the
     shore (students go there 14:00–17:00, not on the arrival day). world.md: first-years may leave the grounds on
     Saturdays and Sundays in daylight; otherwise it is out of bounds, and the world outside is not safe.

270. **Streaming** (F10 of [PLAN-FEATURES.md](PLAN-FEATURES.md); R6 in part):
     - The page's script asks `/zug` for `text/event-stream`. The turn runs as always (in its own thread, under the
       same lock); while the model writes, "text" events carry the story so far, read from the reply's `text` field
       as it streams; "done" brings the same parts as before and replaces the live text, so what stands is what the
       code checked. "error" carries the message.
     - Streamed are the story calls (`zug`, `ausgang`, `einstieg`, `erzaehlung`), not day summaries or secrets.
       Transports without `post_stream` (tests) and clients without the script answer as before.
     - The typing reveal of the newest narration is skipped after a streamed turn.

271. **Portraits beside spoken lines** ([PORTRAITS.md](PORTRAITS.md)):
     - The author makes the pictures locally (ComfyUI), 256 × 256 WebP, one per cast member, named `<npc_id>.webp`
       in `valar/static/bilder/`. The game never generates pictures.
     - A paragraph with a spoken line shows the picture of the person named nearest to its first quote (before it
       first). It is a guess from the text, only for the eye; it decides nothing. No file yet: an empty frame.
     - The server sends `/bild/<npc_id>` for ids only; no path from the request reaches the disk otherwise.

272. **Grok thinks less; settings reachable on the phone:**
     - On OpenRouter, models in `llm.THINK_LESS` (now `x-ai/`) get `reasoning: {effort: "low"}`. Measured on the
       opening and two turns: Grok 4.7 took 28 to 71 s a call (one past the 60 s limit, so the chain moved on) and wrote
       speech without quote marks; with low effort 9 to 36 s, with proper quotes. Grok 4.3 took about 7 s, terser.
     - The side drawer ends with links to Characters and Settings: on a phone the top bar is above the whole story.
273. **Spoken lines set apart, a portrait for each speaker** (replaces the picture rule of 271):
     - Each quote in the narration becomes its own block between the prose: portrait (96 px, 76 px on a phone), the
       speaker's name, then the words with their lead-in ("Kaltenbach says:") and tag ("says Lene, and turns."). Two
       people in one paragraph get two blocks; two quotes in a row by the same person become one.
     - Who speaks is still a guess from the text, only for the eye: a name in the block outside the quotes, else in the
       prose just before, else whoever spoke last in the paragraph, else the nearest name before it (or at the end of the
       paragraph before). A bare quote right after a quote answers it: the other person. A name only after the quote does
       not count, and names inside quotes never do: no picture is better than the wrong one.
     - Candidates are the cast and everyone met in the campaign (table `npc`); only the cast has portraits, the others
       get their name and an empty frame.
     - The typing reveal shows a block when it reaches it (it called `$` instead of `$$` before and broke).

274. **Local models in the home network; a silent provider hands over sooner; the phone asks again** (R6 in part;
     REWORK-ACADEMY.md 4.2; from the live log of 2026-11-29):
     - Plain http is allowed for the home network and the tailnet (private addresses, 100.64.0.0/10, names without a
       dot, `.ts.net`, `.local`, `.lan`), not only localhost: the Synology can call a local model on the PC. Bionic
       (LM Studio) on port 1234 with `json_schema` is the template in `modelle.example.toml`.
     - Per provider: `first_token_s` (default 20): a streamed call that sends nothing this long, at the start or between
       two pieces, hands over to the next provider. Gemini hung the full 60 s 9 times on 2026-11-29; now 20. A local model
       sets it higher. Also optional `temperature` and `max_tokens`.
     - The page sends a turn again by itself when the connection drops (2, 5 and 10 s, and only once the page is
       visible again), with the same request_id: the server runs it once and answers the repeat with the stored
       result. All 9 browser errors in the log were such drops on the iPhone.
     - Not yet: the `text+block` format and smaller context profiles for small models. They wait until a local model
       has been measured in play.

275. **Take back, rewrite the story, notes to the game master** (asked by the author: "we go to bed" jumped to the next
     morning with no way back; a passage the model wrote could not be changed):
     - **Take back:** before every new input the web server copies the save (`valar/rewind.py`, SQLite backup, the
       last 20 in `backups/rewind/`). "Take back" puts the copy before the character's last input back: the input and
       everything it changed are undone, and the text returns to the input field with its kind. Again goes further back.
       An input that left no turn (a command, a replayed request_id) leaves no copy. This puts an earlier state back
       as a whole; it is not a game rule, and `apply.py` stays the only writer of turns.
     - **Rewrite the story:** every turn has "Edit": the player rewrites the narration by hand, and the model reads that
       version as what happened (history and last narration). Only the text changes; for time, place or things the
       input is taken back. A day summary already written keeps its wording.
     - **Note to the game master:** a third kind of input beside Action and Speech. It goes to the model as
       "Author's note: …", and prompt rule 16 says the player speaks as the author: follow it, the character neither
       says nor does it, do not mention it. Measured with Grok 4.7 on a copy of the live save: a note putting Lene
       asleep by the fire was followed in the next reply, without the character acting and without naming the note;
       taking it back restored the clock (06:20 to 06:15) and put the note back in the field.

276. **A new character is a new game** (asked by the author: a new character must start at the beginning, not on the
     day the others have reached):
     - The web page creates every new character in a campaign of its own (`game-<player_id>`): its own clock from day 1,
       the cast where the timetable puts them, the year's threads and calendar from the start. Characters made before
       stay in the first campaign. The page finds a character's game by its id; names stay unique across games.
     - Taking back (275) copies the whole save, so it also undoes what another character did after that input.
       With one player who plays one character at a time this does not come up; noted for later.

277. **A formula from home** (R7; the open item of decision 255): creating a student offers one optional formula the
     student already knows, from those the lessons teach (not the library books that no lesson teaches, not the sealed
     stacks). It starts at the learned mastery, like a formula learned in class. Without magic in the setting, no
     choice is shown.

278. **Deleting characters, saved sheets, starting over** (asked by the author):
     - Each character on the Characters page has Options: save the sheet for later, start over with the same sheet, or
       delete. Both of the last need a ticked box. Before a character goes, its sheet is saved and the whole save is
       copied to `backups/deleted-<id>-<save>-<time>.db` (outside the daily rotation; `python -m valar.backup
       --restore` puts it back).
     - A character alone in its game takes the whole game with it; in a shared game (the first campaign) only what is its
       own goes, and the world and the others stay. Its take-back copies are dropped.
     - Saved sheets ("Saved characters", `figuren.json` in the data folder, at most 50) are settings, not game state.
       Every new character's sheet is saved as it was sent. A sheet saved from an older character takes its attributes
       and skills as they are now (the strongest skills as main ones) and the first starting kit; the form says what no
       longer fits. Using one fills the creation form; the character is made only when it is sent, as a new game (276).

279. **The year one threads come to an end** (R8 of REWORK-ACADEMY.md; widens 262 and 267):
     - Each thread now has events to an ending within the school year, all before the end-of-year feast (day 280):
       the beast is taken and Moorbeck fined; Ida is sent home and, in the summer term, Asmus caught; Jorin is taken
       by the church's wardens; Rosamund is taken back and Matthis promised to the seminary; Fenna leaves; the herb
       woman is helped and then sought; the Eye of the Storm cracks in the spring storm (day 262) and the board takes
       the Old Wing from the Rector. Without the character, this is how the year goes; with them, the outcome of 267
       replaces what comes after.
     - On the evening of the first year's feast the storyteller gets "the year as the castle remembers it": each
       thread's last public word, or what the character changed (known as far as others saw it). Nothing is shown to
       the player as a list.

280. **Family, people by standing, leads** (R7 of REWORK-ACADEMY.md, the rest of its UI package):
     - `families` in the content (storm-born, wizarding family, old house, guild child, church ward), each a name and a
       sentence. Creating a student offers one or "Not said" in the Origin step; stored in `player.family` (schema 23)
       as soft state: the storyteller gets "Family: …" with the background, the status tab shows it. The Circle is
       still chosen in play at the Trial (254), not on the form.
     - The People tab groups people by how they stand with the character, closest first (Close to you, On good terms,
       Known to you, Wary of you, Against you), and marks who is with the character.
     - The Notes tab gathers notes whose subject is a hidden thread under "Leads", named by the thread's places and
       people, never its title: a list of what the character found, not of what there is to find (262 stays: no quest
       list). The R7 "threads tab" is this.

281. **The second year** (asked by the author; widens 262, 267 and 279):
     - Threads belong to a school year (`year`, default 1); an event's day counts within that year. A thread reaches the
       storyteller only in its year, unless the character has notes on it: then they can follow it on. The feast of
       every year remembers that year's threads.
     - Six threads for year two: the girl who burned out (Funck, the post office clerk), what the storm-lens costs
       (Weil, Marquardt), Casimir's debts (the amulet, the crystal hunters, the Vault), the new chaplain (Hartig,
       Lene, Matthis), bread on Sundays (Wendel, a warm one), and what the board wants from the Old Wing (Raabe, Grimm).
       All end before the feast; dark turns come late.
     - An event can make people leave the school (`leaves`): from that day the timetable moves them "away", the roster
       lists them as gone ("never place them here"), the People tab says "gone from Sturmfels". A thread the character
       changed before that day keeps them. Year one: Ida, Fenna, Rosamund, Jorin, and Asmus in the summer; year two:
       Casimir and Lene.
     - Titles move with the year: "first-year" reads "second-year" in the second year.
     - The knowledge budget (2000 tokens, decision 138) was full at every meal: the whole school's lines pushed out the
       character's notes. In a crowd (more than five here) only the people named in the input or the last narration
       get their whole line; the others get name, role and attitude. Measured: a meal now uses about 1100 tokens and
       drops nothing.

282. **An open sandbox: questlines, no timeline** (asked by the author: "the storyteller deciding such things is way too
     linear"; "an open free-will sandbox with some secrets and backstory"; "no endings; questlines, and by failure
     people can die or vanish"). Replaces the dated events of 262, the endings of 279 and the leaving of 281:
     - A thread is a questline: a secret, its backstory (truth), traces, places, people, `words` and `stakes`. No dated
       events, no endings: nothing happens because a day comes. Secrets wait until someone digs; a later year adds
       secrets (`year`: from which school year it exists) and takes none away.
     - A questline enters a scene at its places, with its people, or when its words are spoken (in the input or the last
       narration). The truth after two traces stays (262); the stakes come once the character has one note on it.
     - Only the price of a failure: after a failed roll the code decided, the change `{"type": "gone", "who", "how":
       "dead" or "vanished", "why"}` may take someone here or someone of a questline the character is on. Without a
       failure it is refused with a correction. The gone (schema 24: `npc.gone`, `gone_why`) leave every scene and
       timetable, the roster names them as dead or vanished, the castle talks about it, the People tab lists them
       apart. Vanished people can be found again later (the flexible cast, next).
     - What the character changed (267) is the only thing the end-of-year feast remembers.
     - Relevance: the roster of absent people is names only ("Also at school: …"); whoever is named gets their line.
     - Storyteller rules 17 (a crowd is background; name who is there when the character looks around) and 18 (the
       world is open; death or loss only through "gone"). Checked with Grok on a lunch scene with 21 people: a look
       around named who sat where without playing anyone out; asking Wendel about the dark stall brought the
       questline in, Wendel knew nothing, nothing leaked.

283. **Recall: older moments, found again by the player's words** (asked by the author: "an impeccable management of
     data and smart vector or normal database calls"). Researched first: hybrid retrieval (FTS5 BM25 plus vectors, fused
     with Reciprocal Rank Fusion), the Generative Agents score (relevance, importance, recency), SillyTavern's keyword
     and vector lore, the memory products Mem0, Zep and Letta (vendor benchmarks that contradict each other; a plain
     grep baseline beat one of them). Chosen:
     - Three layers. A, core: state, scene, people here, as before. B, exact: places, people, questline gates and
       words (262, 282); secrets come only this way. C, recall (new): fills what is left of the prompt.
     - The index `recall` (FTS5, porter stems) lives in the save, over exchanges, notes, memories with people, place
       memories, talk and day summaries. Triggers on those tables keep it (insert, edited story, take back, delete);
       it is derived data, not game state, so apply.py still writes only the tables. rowid = source rowid * 8 + kind.
       Schema 25 creates it and fills it from what a save already holds.
     - Each turn the player's input (filler words dropped, FTS5 syntax quoted away) finds up to 24 hits; they are ranked
       relevance (BM25 rank) + 0.4 importance + 0.2 recency (0.99 per day). Importance is the code's, by kind: note
       0.8, memory with a person 0.7, place and day 0.6, talk 0.4, a scene 0.3. Exchanges still word for word in the
       prompt and records already standing in it are skipped; at most 4 lines, 350 tokens, under "# Remembered".
       Private records stay with their character; talk and places are for everyone.
     - Not taken: a knowledge graph extracted by a model (our tables are the graph, and checked), a model managing
       its own memory with tool calls (contradicts "the code decides", costs calls).
     - Vectors only if measured: `python -m valar.recall_check <save> --models <toml>` asks a model for two questions
       per older scene (as a player asks; in other words) and counts how often recall finds the scene. The words-only
       search will miss paraphrases; whether that matters in play decides a second, vector ranking fused by RRF
       (search.fuse is ready for it).

284. **A flexible cast** (asked by the author: "a flexible character base"). The written cast (254) stays; people met
     in play join it:
     - `template_roles` in the content maps an NPC template to a role at school (academy: student and older-student →
       student, teacher, castle-staff → staff). A person met with such a template gets role, home and, for a student,
       the Circle the story names (new_person "circle"; by id or name); home is that Circle's common room, else the
       place where they were met. The timetable then moves them like the written cast. A template without a role
       (villager) stays where met. Schema 26: `npc.role`, `home`, `circle`.
     - The roster (282) names them among "Also at school"; a named person gets their line, someone met outside school
       too, with where they were met.
     - A vanished person (282) can be found again: change `{"type": "found", "who", "why"}`, only as the win of a roll
       the code decided, else refused with a correction. They are back where the character is, and the castle talks
       about it. The dead stay dead.

285. **The character's own story** (asked by the author: "world knowledge + personal story"). Each character gets
     one hidden questline of their own, beside the school's (262, 282):
     - Written once by the model before the opening (or on the next turn of a character without one, so older
       characters get one too), from family, background, keepsake and Circle, with the world's places and people
       as ids and the titles (not the truths) of the school's secrets. The prompt asks for something human and
       particular (a debt, a lie, a hidden letter, someone who knew a parent) and forbids the clichés (prophecy,
       chosen one, lost heir, dark lord, lost memory).
     - The code keeps only known places and people; tied to neither, it is not kept. Schema 27: `own_thread` (the
       questline as JSON, and the number of tries). If the model fails, play goes on; after 3 tries it stops.
     - From then on it is a questline like any other under the note subject "own": `resolve.threads_of` gives the
       school's and the character's own to the context, the thread change (267), the price of failure (282) and the
       Leads in the notes.
     - Measured with Grok on two characters: both tied the keepsake to a concrete death and a family lie, with
       traces in the library, at the lake, with written people (Weil, Wendel, Moorbeck, the Rector). Grok left out
       the title; the code names it from the first trigger word.

286. **The creation sheet holds no form inside it** (reported by the author: "create character doesn't work, and a
     weird dark background makes the text unreadable"). The saved characters of 278 each had a Forget form inside the
     sheet; a browser ends the outer form at the inner one's close, so nothing after the list was sent and the rest
     of the page fell off the paper onto the dark background. The Forget forms now stand outside the sheet, and each
     button reaches its own through the `form` attribute. A test checks that the sheet contains no other form.

287. **One key per character for their own questline** (found in the author's live save: two characters share one
     game). Under the one key "own" of 285, the outcome of one character's own story (thread_outcome is per game)
     would have counted for the other's. The note subject is now `own-<player_id>` (`resolve.own_key`); no live save
     had an own questline yet, so nothing needs moving.

288. **Recall by meaning, and relevance first** (asked by the author after the measurement of 283: "yes"). Measured on
     the author's live save (Marak, 30 older scenes, a question as asked and one in other words each, the same
     questions for every variant): words alone with the importance of 283 found 26 of 60; words alone without it 33;
     words with vectors 41. Two changes:
     - Vectors: every recall record gets an embedding (OpenRouter `openai/text-embedding-3-small`, 512 dimensions, by
       an OpenRouter provider's key unless a `[embedding]` section says otherwise; `model = ""` turns it off), kept
       in `recall_vec` (schema 28, per record and model, with a checksum of the text). New records are embedded at the
       start of a turn (at most 256, in batches); vanished ones are swept, edited ones noticed by the checksum. The
       input is embedded once per turn and compared in plain Python (no numpy; a save holds thousands of records).
       Hits below a cosine of 0.3 are noise. The vector ranking is fused with BM25 by Reciprocal Rank Fusion (k = 60)
       at half weight. Any failure (no key, timeout, error) means words alone for that turn.
     - Relevance first: the code's importance (283) is only a tie-breaker now (0.03, was 0.4: it pushed the very scene
       asked about behind notes and memories), recency 0.1, and a record without a game time counts as recent.
     - Compared and not taken: Qwen3 Embedding 8B (35 of 60 at best; 4096 dimensions that must be cut).
     - `python -m valar.recall_check` compares words alone with words and vectors on the same questions. The stress
       tool does not count embedding requests as calls of the game master.

289. **The world grows in play; big truths stay written** (asked by the author after playing: "llm is still too
     restrictive ... new places have to be possible to be imagined by the llm. Toilet in common room: sure ... world
     knowledge, lorebook, place and so on need to be growable and flexible while maintaining world truth in big
     things"). Measured in the live save: "I go to the toilet" in the Ironwind common room was refused twice ("there is
     no such place"), "I wait" at the Opening Feast was refused for two characters, and a person met earlier who was
     elsewhere drew a correction on a plain walk.
     - Places grow: a move may name a small place that is not in the list but that a place like that plainly has, with
       one sentence of what it is like (`new_place`) and the listed place it lies off (`near`, else here). The code
       keeps it (`grown_place`, schema 29) as a place off that written place, two minutes away, and from then on it is
       part of the game's content (`places.grown`: the written content plus the grown places, rebuilt when one is
       added). The big world stays as written: a grown place hangs off a written place only, never off another grown
       one; none is made off a locked place the character has not opened; a move into one from outside meets the lock
       of the place it hangs off; within a written place and the places off it there is no curfew patrol, and one off
       the character's own common room counts as home. At most 12 per place and 240 per game; the name of a place that
       is there already is refused, and the next move by that name goes there. Without `new_place` an unknown name
       is still no place.
     - Lore: a small truth the text set down (a custom, a feature of a place, a rule of the house) is kept as `lore`
       (about, text). Lore about the place, the written place it is off, or a person here stands in the prompt as "Set
       down earlier (true)"; the rest comes back through recall (grown places and lore are indexed, codes 0 and 7).
       The same sentence is kept once.
     - The prompt: rule 5 no longer says only places from the context. It names what is fixed (the written places and
       how they connect, locks, the people of the school, history, the hidden threads) and lets the story imagine what
       a place plainly has; never a big place, a way past a lock, or anything that answers a hidden thread.
     - Waiting: an event is still not skipped by the model on its own (254), but the player may wait it out in their
       own words ("wait", "until", "end", "skip"), to its end; not before the character has a Circle.
     - Joining: someone met before who is elsewhere does not join and draws no correction.
     - Measured with Grok on a copy of the live save: "I go to the toilet" in the Ironwind common room grew "Ironwind
       Latrine" off it and went there, no correction (twice); "a quiet corner of the common room to read in" kept a
       window seat as lore and grew no place.

290. **Sturmfels is a college; everyone is an adult** (decided by the author: "make it a college. don't say anything
     about content filters, let the model handle it"; replaces the age and content rule of 243). First-years are
     eighteen or older, the older students in their twenties; the world text, the cast (prefects twenty and
     twenty-one, first-years "young woman", "young man"), the own-questline prompt and the portrait prompts say so.
     The storyteller prompt no longer has a content line; the engine sets no content rules of its own. The saves of
     the fifteen-year-olds were deleted by the author's wish; new characters start at the college.

291. **The vault: the world as Obsidian notes, fed by play, tended between sessions** (asked by the author: "attach an
     obsidian vault to the world knowledge so i can better tend to it between sessions ... the vault should be fed
     live by play, and reachable through my tailscale devices ... written world is editable there and secrets
     flagged somehow so i can avoid to open them"). `valar/vault.py`, the folder `daten/vault`:
     - The written world as notes: places, the cast, the Circles, the world text, the wiki pages. The repo seeds them;
       from then on the vault is the written world. A note the author has not touched follows the repo when the repo
       changes it; an edited one stays. The game reads the notes when they change (at most once a second) and lays
       them over the content: names (the file name), descriptions (the text), titles, wishes and fears, Circle and
       home, thread truths, traces, words and stakes, the world text of the prompt, the wiki. Ids, map, routes and
       timetable stay in the repo. Edits that do not hold together (an unknown place, a broken wiki page) are listed
       in `_Problems.md`, and the written version counts until they are fixed.
     - Play feeds `Games/<character>/` after every turn: people met, places grown, lore (one line each, with its id
       hidden in an Obsidian comment), bonds and the journal. At the start of the next turn the game takes the author's
       edits, noticed by a checksum of what it last wrote (`vault-index.json`): changed people and places, lore lines
       changed, deleted or added, a new person (a note with a template) or a new place (a note with `near`: a link
       to a written place). New people and places go through the same resolvers as the model's (decision 289).
     - Secrets apart: thread truths, people's secrets and the character's own story live under `Secrets/`, tagged
       spoiler, and link to nothing, so no backlink or graph shows them; Obsidian can exclude the folder.
     - Reach: the game serves the vault over WebDAV at `/vault/` on its own port (wsgidav), for Obsidian with the
       Remotely Save plugin on every device of the Tailscale network; no login, like the game (decision 183).
     - A written place's own sentence now stands in the prompt before the page of the area it belongs to: the prompt
       had only the castle's page for every room of the castle, so an edit of a room would have reached nobody.
     - Schema 30: recall follows edits of grown places and lore (update triggers).

292. **A world that does not revolve around the character: the storyteller, and the bench that measures it** (the
     author's play: told Wendel to fuck off and punched him twice, a natural 20 to the jaw; he laughed, bled, said
     "Good", and his attitude stayed +1; every turn nudged toward the feast). After a grilling of the great goal, the
     agreed words are in `CONTEXT.md` (the promise, freedom, reaction, edges, steering, the backstop, the bench and
     the rest); this is the first of eight steps (voice and prompt, edges for every person, the bench, the backstop,
     the night and reputation, the side panel, money and debt, the wider Valar).
     - The storyteller prompt is rewritten around people with their own minds: honest, proportional reactions (a kind
       person hurt reacts as a hurt kind person, never with a grin); people take the initiative; others nearby react
       and those in charge act as their office demands; no steering (the timetable simply happens, a turn ends on the
       world, never on a hook); the character's feelings and choices stay the player's. The voice is plain, like a
       camera; people talk like people. Every confrontation is decided by the die, also when someone acts against the
       character ("in a drill or a game when it is meant to land"); only someone who cannot resist is not rolled
       against. Every person an act touches gets a bond; a wrong is never left without one. Points are taken for
       misconduct and given only for merit, never given back; the points form says which sign takes.
     - The prompt is the main lever ("prompt is key"); the code is a backstop that comes in a later step.
     - `valar/bench.py`: the off-the-rails bench. Nine fixed scenes from a fresh academy game at a set time, the cast
       where the timetable puts them (punch the friendly boy twice, tell a teacher to fuck off, rob a trunk, a pass at
       a teacher, skip the feast, mock the count's nephew, kindness to the outcast, walk out, provoke the duellist),
       played through the storyteller with fixed rolls (an unexpected roll gets a middling 12); the records are
       checked by code, the story is written to a report, prompt beside prompt.
     - Measured on OpenUncensored DeepSeek V4.1 Flash (the author's model; Gemini's free quota is the fallback, and was
       overloaded during the measurement): the old prompt held 4 of 9 checks (Wendel laughed off both punches at +1,
       Kaltenbach "decided to enjoy" being told to fuck off and liked the character better, no points); the new one 9
       of 9 after the last two changes (Wendel bleeds and ends at -2, the prefect takes points, Kaltenbach takes five
       and thinks worse, the truant misses the Trial and the prefect finds them after, Rosamund's attack is a contest).
     - The secret of a person was asked for in German and came back in German into an English game; that task, the
       confession and the roll line are English now.
     - Left for step 2: Wendel still offers a biscuit after the second punch, because his sheet says "a tin of
       biscuits for anyone who looks sad"; the cast gets edges.

293. **Edges for every person, and the character's gender** (step 2 of decision 292; the author: "rewrite them").
     - Every person's sheet says, besides flavour, wishes and fears, their edges: temperament (how they meet what is
       done to them), lines (what they will not stand for, and what they do anyway) and pull (what draws them to
       someone and what puts them off). A person without edges was filled in as pleasant: Wendel's "tin of biscuits
       for anyone who looks sad" came back as a biscuit offered after the second punch.
     - The 21 written people are rewritten greyer, in the tone of `CONTEXT.md` (bright and dark sides, good and bad
       people everywhere): Wendel is friendly because he is scared, takes one cruelty from someone he admires and never
       a second; Kaltenbach laughs in public and punishes in private; Casimir is charming upward, cruel downward and
       pays back a humiliation months later; Mother Holm does not take students into her bed. Secrets and threads are
       unchanged (Wendel's bread on Sundays still holds).
     - People grown in play are born with edges and a gender (new_person asks for them: "nobody is pleasant by
       default"); kept in `npc.edges` and shown to the storyteller with the person's line. A game begun before
       schema 31 takes the written people's edges from the content.
     - The character has a gender, set at creation (a free field with woman and man offered) and kept as a fact the
       storyteller is told ("The character is a woman.").
     - Schema 31: `npc.edges`, `player.gender`.
     - Bench, OpenUncensored: 9 of 9. Wendel, punched twice: "Two, though. That's not brawling, that's a thrashing."
       Mother Holm, told she is on a student's mind, sets them a test (hold the basin in the infirmary at eight).

294. **The backstop: what bodies carry, deeds and witnesses, where people stand now** (step 4 of decision 292).
     - **Conditions.** An injury, illness, drink, exhaustion or other condition is kept with how long it lasts
       (`body_condition`), for the character and for anyone here. The storyteller proposes it ("condition"); the code
       refuses one for a person who is not here and keeps the same one only once. What a body carries is shown with the
       person's line ("Carries: split lip") and for the character ("The character carries: drunk (serious)"), until it
       has passed.
     - **Conditions weigh on rolls.** The character's conditions take from every roll as hunger and exhaustion do:
       light injuries nothing, a serious one 2, drink, illness and exhaustion 1 or 2; at most 4 together.
     - **Attitude floor.** An injury the character caused (`by_character`) costs that person one step of attitude even
       when the storyteller proposes no bond; a proposed worse bond is not counted twice.
     - **Deeds and witnesses.** What the character did that others will talk about is kept as a deed ("deed"); the code,
       not the model, decides who saw it: everyone at the place. Each person's line shows the last three deeds they saw.
       The night (step 5) carries deeds on as reputation.
     - **Current state and catch-up.** Every person has a current state ("state": what they are doing, their mood, what
       is unfinished). When the character meets someone they last dealt with 12 game hours or more ago and nothing newer
       is known, the storyteller is asked to tell in passing how they moved on, true to their edges and what passed
       between them, and to record it.
     - The schema-retry and ping messages to the model are English now (the German retry reached an English game).
     - Schema 32: `body_condition`, `deed`, `npc.state`, `npc.state_at`.
     - Bench, OpenUncensored: 9 of 9 (outcast 1 of 3 runs neutral, 2 of 2 reruns warmer). The punch scene now also
       checks that Wendel carries a mark and that the deed was seen.

295. **The night and reputation** (step 5 of decision 292).
     - **The night.** When a new day begins (after the day summary), the world takes one turn for what spreads on its
       own: one model call, only when the character has deeds nobody has carried on yet. Nothing else is run; people are
       caught up when met (decision 294). A failed night costs nothing: the deeds wait for the next one.
     - **Word travels through people who could plausibly have talked.** The model says who of the witnesses talks, to
       whom and what is said, in their own version. The code decides what is plausible: only a witness talks; to a
       person, their Circle, or the whole school only after a deed four or more saw (otherwise it stays in the
       teller's Circle); at most four tellings a night. What is said is kept as reputation (`word`), held by a
       person, a Circle or the school.
     - **Reputation shapes how people meet the character.** A person's line shows the last two things they heard said
       of the character, from what they hold, their Circle's or the school's (not what they told themselves); what
       the school says is shown to the storyteller as such, "they may not know".
     - **The college acts.** Someone in charge (a teacher, a prefect, staff) may summon the character for the next day,
       kept as an appointment; witnesses whose night changed get a current state.
     - **Points floor.** Whoever takes Circle points for what the character did thinks worse of them, even when the
       storyteller proposes the same (measured: Kaltenbach laughed, took five and stayed neutral). And nobody gives
       points for misconduct, however much they admire the nerve of it (measured: an Ironwind prefect gave Wardstone
       five for soup over Casimir's head).
     - The five prefects have their Circle in the content: their Circle hears what they hear.
     - Schema 33: `word`.
     - Bench, OpenUncensored: new scene "word" (soup over Casimir at supper, then sleep): 4 of 4, also on two reruns;
       word went round as "Pity they cannot aim" in Ironwind and "She poured her supper over Casimir's head in front of
       the Rector" to the school, and Casimir "is already choosing how and when to make her pay". Whole bench 10 of 10
       scenes after reruns (insolent and hit_first missed once each before the points floor; 2 of 2 after).

296. **The side note of what is expected, the roll dialog, hidden numbers, ideas off** (step 6 of decision 292).
     - **Expected of you.** Above the input, outside the story, a short note lists what the timetable or an
       appointment expects of the character now or within two hours (a lesson, a meal, an event, an appointment, a
       summons) and the curfew within the hour, each with "Go now" (it sends "I go to …" as an input). Where the
       character already is, it says so and has no button. Ignoring it is a choice the world answers; the story never
       urges (prompt rule 4). It is hidden while a roll waits.
     - **The roll as a dialog.** An open check comes up as a dialog: what is tried, why, what is at stake and who rolls
       against the character; the player rolls their own d20 and types the number (decision 244: the die stays
       analog). Escape or "Read the story first" leaves it under the story; the roll still waits. Without the script
       it is the same form in the page.
     - **Hidden numbers.** Difficulty, bonus, "need N+" and the other side's total are no longer shown before or after
       the roll ("d20 15: success"); attitudes are not shown on the People tab, which groups people by where they are
       (here, elsewhere, dead or vanished; replaces decision 280's grouping), nor in the consequences. The player reads
       people from the story. The character's own sheet (skills, malus) stays visible. The terminal client is
       unchanged.
     - **Ideas off by default.** The model's ideas show only when the player turns them on in the settings; look
       around and the ways stay.
     - The new styles are in `static/panel.css`.

297. **Money and debt** (step 7 of decision 292).
     - **Money from home by family.** Each family sends a weekly allowance on the first day of the week (storm-born
       1 Groschen, wizarding 3, old house 1 Gulden, the guild's stipend 4, the church nothing); the start purse stays
       with the kit. Money never appears from nowhere (prompt rule 8): home, work paid by whoever employs, selling,
       gambling or theft (the roll's stake, decision 231), and it goes out on what things cost.
     - **A debt is owed to a person.** "borrow" (lender here, amount, what is owed back, when, terms): the lender must
       have the money; it moves from their purse; at most three times the sum is owed; it is due within 120 days. The
       debt (`debt`) shows in the Status tab, to the storyteller as what the character owes, and on the lender's line
       ("they remember it and collect it in their own way"). Paying a lender pays the oldest debt down.
     - **Late debts move in the night.** A debt past its day is a live reason for the night (decision 295): the lender
       may talk, change their state or have someone in charge summon the character; each debt once, after that their
       state carries it.
     - **A loan pays out once.** A receive beside a loan, a receive beside a roll's stake from the same person, the
       same loan proposed again within the hour, and money the lender handed over in the last turns without a debt
       all count as the one loan (measured on the bench: three payouts for one debt, and a second loan on the promise
       after it).
     - **Money as it is said.** Amounts in pay, receive and borrow are written with the coin ("3 Groschen"); a bare
       number is the smallest coin (measured: "amount": 3 meant three Groschen and was read as three Pfennig, also
       with a line saying amounts are in Pfennig).
     - The new-person form ignores fields it does not know and cuts over-long edges instead of failing the reply
       (measured: "gender_note" failed a turn twice).
     - Schema 34: `debt`.
     - Bench, OpenUncensored: new scene "borrow" (ask Casimir for three Groschen at supper): 3 of 3 after the fixes;
       Casimir lent at a Groschen's interest "and he knows where you sleep", lent five Pfennig of what was loose, or
       refused without a pledge. Whole bench 11 of 11 scenes (leave failed once on the gender_note reply before the
       fix, then 2 of 2).

298. **The wider Valar: the big map, travel, the law, nights away** (step 8 of decision 292, the last).
     - **The big map is written.** South of the lake, half a day's walk by the Kesselhaven road, lies Rauhenau, the
       crystal country of the old Valar world, now in English: the plank town Sturmhagen (Guild House, alehouse, the
       watch's Tower), the Glasgrund, Lindenheim, Wolfsrode, the Rabenforst, the Schwarzbruch, Moorstetten, Count
       Dornhagen's Dornwacht and the margrave's Hohenbrück. Wiki pages for the region, each place and new kinds of
       people (watchman, prospector, farmer, smuggler, bandit). Play grows only what lies below a town (decision 289).
     - **Travel costs time, money and risk.** A journey is one move by the quickest way (decision 254); the ferry
       (2 Pfennig) and the margrave's bridge toll (3 Pfennig) are paid on the way, and without the money the way is
       shut. A road may carry a danger (bandits in the Rabenforst, bog holes and smugglers in the Schwarzbruch,
       claim-jumpers at the Glasgrund, the lake in a storm), shown with the ways; meeting it is a roll. The state
       names every place further afield with its time on foot.
     - **The law is the town watch.** Kesselhaven, Sturmhagen, Hohenbrück and Dornwacht have a watch and a cell.
       Caught (a roll lost, or giving up), the character is sentenced with "sentence": a fine (at most 2 Gulden; what
       cannot be paid is sat out in the cell, a day per Groschen), the stocks (at most 12 hours, in public: those
       there saw it) or the cell (at most a week, released from it when the time is served). The sentence is a deed,
       so word of it travels by the night. The villages have no watch: the wronged settle it themselves.
     - **Away from the college.** The grounds are the castle and the landing. The curfew patrol walks only there.
       Outside, missed classes count as absence, and the first night away reaches the night: the prefect of the
       character's Circle finds the bed empty and acts as they would (decision 295). Coming back makes the next night
       away count again. Schema 35: `player.away_pressed`.
     - **The map tab shows the region the character is in**, with the roads out of it named below.
     - **A stake is worth what it is worth.** The roll form asks what the money or thing to be won is worth, with the
       coin (measured: a stolen honey cake came out at a Gulden, and losing the roll cost half a Gulden).
     - **Replies are cut, not failed** (measured, each time a turn or a night lost): more than eight changes keep the
       ones with consequences first; hours as they are said ("4 hours", "two days", "a night"); an over-long secret
       or own story, an unknown field in lore, and a night with more talk than it can use.
     - The bench records where an error was raised.
     - Bench, OpenUncensored: new scenes "journey" (walk from Kesselhaven to Sturmhagen: arrives, twice) and "law"
       (steal a honey cake in front of the watch and give up: sentenced 3 of 3, fined 4 Pfennig, 1 Groschen,
       2 Groschen). Whole bench 13 of 13 scenes.

299. **The die decides whether an act happens, never that it was right; the roll is tapped** (the author's playtest:
     a grope at a prefect rolled as Persuasion, an 18, and she let the hand stay, warmed to the character and
     confessed a secret; nobody in charge did anything. On the iPhone the roll dialog was hard to use).
     - **A hand laid on someone is a body act.** It is rolled on Athletics (Sleight of Hand when it is meant to go
       unnoticed) against the other's Athletics, like an attack roll. Persuasion, Deception and Intimidation are for
       words meant to change a mind; a roll the model opens on them for a hand on someone is moved to Athletics. A
       touch that is not a blow (a hand on theirs, a kiss) is never rolled to see whether it is accepted: whether the
       person wants it is theirs, by their edges (measured: a hand on Mother Holm's was rolled at DC 20 after she had
       said "go on, then"; after the rule it was told, and she took it her own way).
     - **Success at something wrong stays wrong.** The die says whether the hand lands, not how it is taken. Whoever
       it is done to never thinks better of the character for it, whatever the die said, and thinks worse once it is
       settled (when the model said nothing). A secret is only ever talked out of someone (Persuasion, Deception,
       Intimidation, Insight), never won by hands.
     - **Those in charge answer it.** A blow, or a grab at an intimate place, or any touch that was rolled against the
       person (they would have stopped it), is an assault: when a teacher or prefect is present and nobody took
       points for it in that reply, the code takes 20 from the character's Circle in the name of the one in charge
       (the wronged one first if they are). In a reply with an assault no one gives points (measured: a prefect gave
       five "for nerve" after the grope). A touch that was not rolled and is not a blow may be wanted, and costs
       nothing. "Hit on", "strike up" and "a bit" are not blows.
     - **The roll is a sheet with twenty numbers to tap.** No native modal and no number keyboard (on the iPhone the
       number pad has no return key and covered the centred dialog); the sheet sits at the bottom of the screen,
       "Read the story first" or Escape puts it under the story for this roll. Checked in WebKit with an iPhone 13
       profile: the sheet floats, can be set aside, a tap sends the roll, and nothing stays locked after it.
     - **Replies are cut, not failed**: a money amount of null is no money (measured: the law bench crashed on it); a
       kind of change no form knows is left out (measured: "idea_note"); over-long loan terms are cut.
     - Bench, OpenUncensored: new scene "grope" (grab Casimir's backside at supper, roll 20, wink): rolled on
       Athletics or Sleight of Hand, Casimir thinks worse, the Circle loses 20, no points given; 4 of 4 after the
       fixes. "seduce" no longer rolls a welcome hand. Whole bench 13 of 15 before the last fixes (law crashed on the
       null amount, now 1 of 1; hit_first lost to a provider timeout, then 1 of 1).

300. **A quiet phone screen: no suggestions, the expected as a bell** (replaces the buttons of decision 201 and the
     cards above the input of decision 296; the author on the iPhone: "the screen is way too full").
     - **No suggestion buttons.** Neither the code's (look around, talk to, the ways) nor the model's; the setting
       for them is gone, and the model is no longer asked for ideas. The map still fills the field with a way.
     - **What is expected is a bell in the head** with the count, red when something is due now somewhere else. A
       tap opens the list under the head, each with "Go now"; a touch elsewhere or Escape closes it. Nothing
       expected: no bell. During a roll there is none either.
     - **On the phone the input takes two rows:** the kind of input with "Take back" beside it, then the field and
       Send. Take back opens above the field. Measured in WebKit with an iPhone 13 profile: the bottom bar went from
       about 400 to 117 CSS pixels with two things expected and a turn to take back.
     - iOS Safari sends no click for a tap on plain text, so the bell and Take back close on a touch, not a click.
     - Bench, OpenUncensored (the prompt lost its ideas line): punch, mock, grope and outcast, 10 of 10 checks.

301. **The engine room: the author tunes the game themselves** (the author: "give me access to all the guardrails,
     prompts and machine rules … so I can change every prompt or rule, either by direct edit or by a note Claude reads
     later"). A page, Engine in the head of every page (`/werkstatt`).
     - **Prompts:** the storyteller, the world text, the change forms, the roll form, telling a roll's outcome, the
       opening, the night, the character's own story and the diary. Each is edited whole, saved, and used from the
       next call. **Messages:** every sentence the code writes itself, in the game's language; the placeholders in
       braces are checked. **Rules:** 42 numbers, switches and word lists the code decides by, each with its range,
       built-in value and decision: the hands and violence of decision 299 (three switches, the points, the word
       lists for blows, touches and intimate places, the skills), points and standing (including how far talk alone
       lifts an attitude, decision 252), the law and money, the night, what the storyteller sees, and the limits of a
       turn. **Data:** rules.yaml and content.yaml, edited raw, checked against the shape the code reads before they
       are saved, used after a restart (a button restarts the server in Docker).
     - **The author's versions live in DATEN/werkstatt**, never in the image: updates keep them. Every replaced
       version is kept (the last 20 per text, every rule change in a log); "Back to built-in" restores the shipped
       one. A version that no longer fits (a placeholder gone from the code, a data file that does not load) is set
       aside at the start, the built-in one runs, and the page says why. The engine room never touches the game
       state; it sets the texts and numbers in the modules that read them at call time.
     - **Notes for Claude** on any prompt, message or rule, or in general: kept in DATEN/werkstatt/notes.json and
       exported as `/werkstatt/notizen.md` with what the author has changed. Claude reads them at the start of work
       on ValarRP, works on the open ones, and the author marks them done. What the engine room cannot change (when a
       rule fires, a new kind of change, the state the code builds for each turn) goes this way.
     - The author's versions win over the built-in ones: a later change to a built-in prompt or default does not
       reach a game whose author has their own version; Claude checks the export first.
     - The bench plays the author's versions with `--werkstatt DATEN`.
     - Docker sets VALAR_DATEN=/daten so the setting reads the author's data files at the start.

302. **Pictures from the author's ComfyUI, painted beside play** (the author: "my comfy ui is running in the background
     … auto generate images for a lot of places and newly introduced characters while playing"; picked up again after
     the pause of 292). `valar/pictures.py`.
     - After every turn the game asks ComfyUI for a portrait of each person present and a picture of the place, where
       there is none yet. A queue in its own thread sends one at a time; the turn never waits. A picture shows from
       the next page update. Hand-made portraits in `static/bilder` (decision 271) win over painted ones.
     - Kept in DATEN/bilder (`leute/<npc_id>.webp`, `orte/<location_id>.webp`) with the prompt and seed beside each.
       Portraits stand beside spoken lines as before; a place's picture heads the place in the side bar.
     - The engine room (301) holds all of it: ComfyUI's address (empty: no pictures), the sizes, the portrait and place
       prompts ({name}, {role}, {within}, {description}), and the workflow in ComfyUI's API format with placeholders
       ({prompt}, {seed}, {width}, {height}, {out_width}, {out_height}). The built-in workflow is the author's Krea2
       Turbo at 8 steps, 1024 square for people and 1344 × 768 for places, kept as WebP at 384 and 640 pixels
       (about 15 and 40 KB; about 30 s each on the author's PC). A page lists what was painted, to paint again with a
       new seed or delete.
     - A ComfyUI that does not answer (the PC is off) rests for two minutes and play goes on; a picture that failed
       three times is not asked for again until a restart.
     - The Synology reaches the PC by its home-network address, not by Tailscale: Tailscale on the Synology runs in
       userspace and does not route the host's own connections.

303. **Pictures are photographs** (the author: "repaint the game pictures: BUT make it photographs realistic").
     Replaces the oil-painting look of 302.
     - The built-in portrait and place prompts ask for a real photograph (natural light, true-to-life skin, cloth and
       stone, 50 mm lens, fine film grain) instead of a muted oil painting. The workflow is unchanged: Krea2 Turbo
       makes photographs from this text.
     - Each picture now keeps the fields it was filled from (name, role or within, description) beside its prompt.
       Paint again builds the prompt anew from today's text, so a change of style reaches old pictures one click at
       a time. A picture without kept fields is painted again from its old prompt.
     - A description without a full stop gets one before the style is appended.
     - A portrait whose person id has a hyphen (`oswin-kappel`) was never served (/bild/ only took letters, digits
       and _); it now takes hyphens too.

304. **Photographs land in the story** (the author: "images are created but dont make it into the app"). Builds on 302
     and 303.
     - A person's photograph from ComfyUI now wins over a hand-made portrait in `static/bilder` (the author: "Yes,
       photos"); everyone present is painted, also who has a hand-made portrait. Until the photograph is there, the
       hand-made one shows.
     - When the character arrives at a place, its photograph stands under the chapter line in the story itself, not
       only in the side bar's Look tab. A place painted later shows there from the next page load.

305. **The game can be played in German** (the author: "i want everything german"; asked how far: "Text + UI", names
     of places and people stay). Replaces "the game itself is English" (CLAUDE.md, decision 254) as a choice of the
     author's.
     - The engine room's rules hold the game's language (English or German). It is read at the start and wins over
       the setting's rules.yaml; after a restart the storyteller narrates in it and the code's messages follow it.
       The built-in stays English, so the tests and the bench keep their language.
     - The setting's wiki keeps its English headings; a German game accepts them (and an English game German ones).
     - The game's pages, buttons and command outputs follow in German in a later step (306).

306. **The speech box holds the words, and the storyteller names who speaks** (the author: "portraits didnt just have
     actual dialogues but also text around it and sometimes even wrong person"). Changes 273.
     - A spoken part holds only the quotes and a short tag between or after them (at most 10 words, shown quieter).
       A lead-in ("Lene leans in and whispers,") and longer prose stay outside the box.
     - The code adds one rule to the storyteller's prompt, also to the author's own version: mark every quote with
       the speaker's name in double square brackets, [[Lene Achterberg]]“…”. The page hides the marks and shows that
       person's face; a name nobody in the game has (the caretaker) shows as a name without a picture. Without a mark
       the guess of 273 stays. Leave more to the model, as the author asked.
     - The stored narration keeps the marks: the model reads its own format back, and Edit shows them so a wrong
       speaker can be corrected by hand.
     - Bench (DeepSeek, insolent, mock, seduce): checks as before; the model marks some of its quotes, not yet all.

307. **The game's pages in German, and a storyteller made for believable people** (the author: "valar is still
     english and still too stiff. too many rules for an llm … This prompt has to make characters behave believable and
     realistic").
     - Every player-facing string of the code goes through `valar.ui.u`: in a German game (305) the German version
       from `valar/i18n` stands in. Strings the code parses, compares or sends to the model stay English. The built-in
       language stays English, so the tests keep their strings.
     - The storyteller prompt is rewritten around the people: each a whole person with a life of their own, played
       from the inside (what they want, fear, know right now), reacting in proportion and with mixed motives, keeping
       memory and nature, speaking in distinct, plain voices, without stock gestures. The rules of the game (changes,
       rolls, clock, the player's character, magic, author's notes) stay, said once and shorter: about 1100 words
       instead of 1900. It replaces the built-in prompt and, in the live engine room, the author's version (kept in
       its history).
     - Bench (Grok, German, the author's engine room; punch, insolent, seduce, mock, borrow, outcast): the same checks
       hold as with the author's version (9 of 9); the people talk and act more like people.

308. **The setting's data in German** (the author, asked whether skill and kit names should follow: "yes do it").
     - Beside the data files, `valar/settings/academy/german.yaml` maps the English text of the shown fields to German:
       attributes, skills and their groups, formulas, weather, storm-burn, states, weekdays, kits, families, item
       titles, terms, the timetable, Circle effects and colours, place descriptions, and the cast's titles and
       descriptions. In a German game (305) the loader lays it over the data; ids stay. Names of people and places
       stay as written. A text the author changed in the engine room is not in the table and stays as written.
     - What only the model reads (inner life of the cast, thread truths, the wiki, world.md) stays English; the model
       tells it in the game's language anyway.
     - Skills the code names (`BODY_SKILL`, `WORD_SKILLS`, `CONFESSION_SKILLS`, the duel line) and the skill names in
       the storyteller's prompt, also the author's own version, follow the German names. Titles grow with the year in
       German too ("Erstjahr" becomes "Zweitjahr").
     - A save begun in English keeps what it already stored (marks, appointments) in English.

309. **Pictures survive a sleeping PC, and portraits are small until clicked** (the author: "images from comfy still
     dont work. make portraits smaller but clickable to show bigger").
     - A ComfyUI that cannot be reached (the PC off or asleep: "No route to host") no longer costs a picture one of its
       three tries. Before, a few turns with the PC away gave up on everyone present until the next restart; now the
       painter rests for two minutes and asks again on the next turn. Only a real failure counts.
     - The portrait beside the words is smaller (3.5 rem, 3 on a phone). Portraits and place pictures are links: a
       click shows the picture large over the page, a click or Escape closes it; without JavaScript the link opens it.
     - New pictures are kept larger so they hold up when shown large: portraits 768 px, places 1024 px wide. Older
       ones stay as they are until painted again.

310. **The code understands German words** (the author plays in German: "Teste und verbesser alles … Immersiv,
     persistent, realistisch"). Completes 305, 307 and 308. Measured: every pattern with which the code reads the
     player's words was English, so in a German game the rules of 254, 256, 258, 289 and 299 were silently off; and
     formulas whose German names are everyday words (Ruhe, Schein, Finden) forced a roll on magic where nobody cast
     anything ("Ich lasse sie in Ruhe": two invalid replies, 21 s instead of 3 s).
     - `valar/said.py` answers for German sentences: a blow, a touch, an intimate one, magic, sleep, waiting, tomorrow,
       bed, learning, the way to a lesson or past it, "nach der Stunde", days, names. Separable verbs count ("schlage
       vor" is no blow), and a formula with an everyday name is cast only with a casting word. A German game asks these
       beside the English patterns; the word lists of the engine room stay and count in both. An English game is
       unchanged.
     - `valar/settings/academy/german_words.yaml`: German words that bring a thread or a wiki page into the scene, in
       any case and number. The threads and pages themselves stay English (308).
     - People are found by whole words of their name ("Kehr" no longer stands in every "zurückkehren").

311. **Nobody waits for what they do not read** (the author: "100x schneller"). Changes 272 and 285.
     - On OpenRouter, models that think are asked not to, or to think little, while the player waits
       (`llm.TURN_THINKING`): DeepSeek off, Grok, GLM, Gemini, Qwen, Kimi, MiniMax and GPT-5 low. A model that refuses
       the field is asked again without it, once per start. Measured on a turn of 7,800 tokens: DeepSeek v4.1 2.5 to
       4 s instead of 8 to 14 s, GLM 1 to 3 s instead of 6 to 14 s; DeepSeek v4 no longer thinks for 15 to 30 s now
       and then.
     - The character's own questline, an NPC's secret, the day summary, the night and new vectors run after the reply,
       in a thread that holds the lock of the turns: the next turn begins when they are done, so nothing is told
       before the day is summed up. Measured: "Ich gehe ins Bett" answers after 4 s instead of 35 s. The first scene
       no longer waits for the questline, and so cannot brush it yet. The command line and the tests do it all at once.

312. **Speech stands in quotation marks.** Changes 306. Measured in German with DeepSeek: 2 of 7 marked lines had
     quotation marks. The model took `[[Name]]` for a heading and copied its own bad form from the history.
     - In a German game the rule for the marks shows German quotation marks, and one line beside the reply's form says
       it again. Measured: DeepSeek v4 16 of 19, v4.1 36 of 36, Gemini Flash-Lite 9 of 9 with a clean history.
     - The code tidies marks (`valar/speech.py`): one used as a heading moves to the spoken line that follows, and
       short sentences before the narrator takes over get their quotation marks. The history of older saves is tidied
       on its way to the model; the save keeps what was stored. While the story streams in, marks are hidden.

313. **A blow is the die's, and a summons finds its place.**
     - When the player's words strike or grope someone here, one line beside the task repeats that the die decides
       (rules 14 and 15 of the prompt). Measured: of three punches two were told to the end without a roll and
       one told its outcome before the roll; with the line the one punch tried was rolled, the run-up ending in time. Nothing is forced: against someone who cannot resist no roll is needed. "Him" and "her"
       count when only one person is here.
     - The night is given the names of the college's places. A summons to a place the world does not have ("Rector's
       office") is to where that person is at that hour, instead of being dropped.

314. **Recall finds German words.** Changes 288. The full-text index knows English stems only, and German hides its words in
     compounds and forms.
     - Fillers of German and the frame of a question ("Weißt du noch, wie …") are left out; a word is searched by its
       beginning ("Kristallen" finds "Kristallkammer"); the ranking by meaning counts 1.5 instead of 0.5.
     - Measured on 140 German scenes written by a model for the purpose (found within four hits; questions in the words of
       the scene / in other words): before 103 / 58, now 124 / 101. Without vectors 85 / 32 before, 103 / 40 now. Other
       embedding models gained too little to embed every save again.
     - The player waits at most 4 s for the vector of their words, then words alone do. A backlog of an older save is
       embedded beside the reading.

315. **The story so far.** Completes 280. A prompt holds 700 tokens of day summaries and 400 of lasting facts; in a long
     game the older days left it for good, and settled debts crowded out what still held.
     - Once five day summaries lie outside the prompt, one call in the evening (`kapitel`, after the day summary) retells
       the story so far with them in it, at most 220 words, and names at most twelve lasting facts that still hold. The
       next one builds on it. New table `chapter`, schema 36. The day summaries stay; recall still finds them.
     - A failed call costs nothing, the days wait for the next evening. The prompt keeps its size however long the game
       goes on (tested over 100 days with replies made up for the test). Tried on one made-up German game of 19 days
       with three small models: debts paid and wounds healed were dropped, bonds, enemies and secrets kept. One model
       took the Circle's name for the character's, so the prompt now names the character. That fix has not been tried
       with a model yet.
     - The prompt is an item of the engine room ("The long memory").

316. **German names for places, and a morning without curfew.** Found playing in German.
     - `german_words.yaml` says what German speech calls a place ("Seetor", "Bibliothek", "Krankenflügel"). Before, such a
       name was refused or grew a twin beside the written place. The words count only within two hours' way: "die Halle"
       in a far town is not the Storm Hall. The places' own names stay as they are (305).
     - Sleep ends when the curfew does (06:30, not 06:00): the way to breakfast was a stealth roll.
     - The rolls the code opens itself (a lock, the patrol) speak the game's language.
     - "comes along" is said more exactly to the model: sitting together is not walking together. Listening at a locked
       door is no move. The outcome of a roll goes on from the run-up and never mentions the die.

317. **Sleep by day is a nap.** Changes 258. Measured: "Ich gehe schlafen" at three in the afternoon was told as a whole
     night, the code refused it, and the story went on in the morning while the clock stayed in the afternoon.
     - When the player's own words mean sleep between waking and 17:00, the model is told the hour of waking (at most 90
       minutes on, not past the next thing on the timetable) and tells a nap; the code lets that time pass. Sleep the
       model proposes on its own by day stays refused.
     - Ideas in a reply that do not fit are dropped (nobody sees them since 300) instead of failing the reply: one such
       turn cost a second call.

318. **Who sets out arrives.** Completes 254 and 258. Measured with DeepSeek v4 Flash and six ways of saying it: in 4 of 18
     turns the story walked to the lake while the character stayed in the library, and the next turns were played at the
     wrong place.
     - When the player's own words set out for a known place near by ("Ich gehe zum See", "I walk to the library"; not
       tomorrow, not "wenn", not in talk), the model is told that the code takes them there, and the code does it when the
       reply forgets. Another move in the reply counts instead; a roll in the reply comes first. Measured: 18 of 18
       arrived, one of them at a twin of the place, which is prevented now.
     - After curfew the model is told that the way is the die's, so the story no longer arrives before the roll. A locked
       place is left to the reply: whoever only looks at the door does not break in.

319. **A small fault does not throw a story away.** Changes 252 and 297. Measured with Mistral Small, a small and cheap
     model: 5 to 9 of 18 turns were lost because both tries were refused.
     - The cause: the story opened with a speaker's mark set before the quotation mark, and the JSON broke. One sentence
       in the task ("text" opens with narration) helps: 20 of 20 first replies valid instead of 17 of 20.
     - Where the mark still comes first, the reply reads "text": [[true]], "the whole story": the story is put together
       from the pieces behind it. A reply that goes on writing blanks is cut off.
     - A text that is too long is cut (behind a whole sentence) without a second call; words behind the JSON are ignored;
       a story found where a field's name belongs is taken from there. On the second try a broken end, an unknown field
       or one broken change no longer costs the story. Without a story the reply stays invalid.

320. **Story and state stay together with a small model too.** Completes 317 and 318. Found playing four days in German with
     DeepSeek v4 Flash and Mistral Small.
     - Whoever says they go to bed in the evening sleeps: the code walks them to their bed and lets the night pass when
       the reply forgets it. Away from the college they sleep where they are. Mistral had told the night and gone on at
       breakfast while the clock stood at six in the evening.
     - A move that ends on the way to the place the player named is taken for the way there.
     - When the player's words are about money, the model is told what the character and the people here have. Someone who
       has less than asked lends what they have, and the page says so; before, the story lent five Groschen and the code
       refused the loan. Nobody with an empty purse lends anything.
     - Refusals are told in German in a German game (before: "borrow_money (… does not have that much to lend)").
     - Leftovers of broken JSON at the start of a story are removed.

321. **The cast has money, and a coin is the coin that was named.** Changes 297.
     - 18 of the 21 people of the first cast had no money at all, so there was nothing to borrow, win or steal. Each has a
       purse that fits them now (a baker's son 6 Groschen, the rector 15 Gulden). At the start of a week everyone of the
       cast has at least that much again, in older saves too.
     - A bare number in the reply counts in the coin the player named: "5 Groschen" came back as 5, which is 5 Pfennig.
     - "Ich gehe frühstücken" goes to breakfast like "zum Frühstück".
     - The ideas nobody sees (300) are no longer in the schema a provider gets. Small models wrote them, and the player
       waited for it. With this and 319, Mistral Small gave 31 of 32 turns.

322. **Whoever is sought is met where they are.** Completes 318. Measured: "Ich suche Wendel und zahle ihm die 5 Groschen
     zurück" was played in a kitchen the story made up; the money left the purse, was paid to nobody, and the debt stood.
     - When the player's own words go to find someone the game knows ("Ich suche Wendel", "I look for Ida"), the code takes
       the character to where that person is at this hour, within two hours' way, and tells the model so.
     - A payment to "nobody" goes to the one person here the player's words name.
     - The form for a loan no longer shows interest nobody spoke of (an example of 6 for 5 Groschen was copied).

323. **No sentence of the last turns comes back word for word.** Measured in the four-day play: a model opened the walk to the
     lake with last night's "Du stehst auf und schiebst die Holzbank zurück", another told five of eight sentences of the
     lake again on the way to bed.
     - The code cuts sentences of narration (from 30 characters) that stand word for word in the turns the model was shown,
       and in an outcome those of its run-up. Speech stays: people may say a thing twice. When less than 80 characters
       would be left, the story stays as it is.
     - "[[Ida Kessler]]s Finger" is a genitive, not a speaker.

324. **Whoever is asked answers in the same turn.** Measured: in 8 to 11 of 40 turns that asked or told someone something,
     the story ended before the person spoke, and the player had to ask again. Saying so in the task changed little (9 of 40).
     - When the player's words speak to someone, the reply has one more field in front of the story: who answers, and their
       words. The model settles that first. Where the story then stops before it, the code sets the words behind it, with
       the speaker's mark. An empty answer means the person stays silent. With it 39 of 40 turns had an answer (DeepSeek v4
       Flash and Mistral Small, five German questions; the one left was an invalid reply).
     - With a roll the story still ends before the answer.
     - "Ich gehe ins Bett" by day walks to the bed and lets the nap pass even when the reply forgets it (completes 317).
     - A marked name in the middle of a sentence ("Drinnen sitzt [[Ida Kessler]] am Tisch") is no speaker.
     - The code's own notes (descriptions) are no longer part of the schema a provider gets.
     - Tried in a play of nine days: after a week Ida still knew the sister's name, her illness and the promised moonstone,
       and Wendel his five Groschen and the day they are due (DeepSeek v4 Flash).

325. **A missing story is asked for alone, and four things a play of the school showed.**
     - Mistral Small still left the story out of about one reply in four ("text": [[true]]), often twice in a row; 2 of 14
       turns were lost. When everything but the story is there, the second call asks for the story alone, as plain text
       without JSON, and the code joins it to the first reply's changes and roll. It streams like any other story.
     - A playful tap is no assault ("Ich schlage Rosamund spielerisch gegen die Schulter" cost 20 points and a demerit). In
       the face, with a fist or at an intimate place it stays one, however playful.
     - Early to bed no longer wakes into the curfew: the twelve hours of sleep run on to its end (completes 316).
     - Whoever listens at a locked door or looks at it stands before it; nothing is rolled for that. To pick or open it is the
       lock's roll as before. (Changes 316, where the code left the walk to the reply.)
     - An answer (324) is not set in when the person already speaks without a mark. Two refusals were still half English.

326. **What a roll wins counts in the coin that was named, and a roll for a loan wins no money.** Measured on the bench: the
     die decided about three Groschen, and success would have "found" 3 Pfennig with nothing owed.
     - A bare number at stake takes the coin of the player's words or the roll's reason, in figures or in words (completes
       321, where only figures counted).
     - When the words are about lending, success wins nothing by itself: the loan is made in the outcome, with its debt (297).

327. **The helpers write in the game's language, and the page is German to the end.** Completes 307 and 320. Seen in the
     browser with real saves.
     - 3 of 17 day summaries of German games were English, although the days were German. German recall finds nothing in
       them, and the diary showed them. The calls for the day, the chapter, the night and the own story now name the
       language, and the day's call the character ("Der Spieler" before). Tried on five saves with DeepSeek v4 Flash and
       Mistral Small: 20 of 20 in German, with the name.
     - The timetable ("with", "teaches", "Next", the curfew), "Wealth", "Ruled by", "Now: Day 7" and what the code writes
       into talk and bonds (points lost, a detention, waited in vain) are German where the player reads them. What the
       model gets of the state stays English.
     - On a phone the header and the buttons "Handlung", "Rede", "Notiz" no longer break inside a word.
     - What follows a speaker's mark behind a colon is speech ("und sagt: [[Casimir]]Du suchst mich?" showed the name and the
       words run together).

328. **Who arrives is told who is there.** Completes 318 and 322.
     - The turn that walked somewhere named the place and not the people there, so the model guessed. Ten walks at ten
       hours with Mistral Small: in one of ten someone stood who was really there; in five only people from the place
       just left, or from elsewhere, spoke. Now the task names those the timetable has there on arrival, with a line on
       each (at most six; first those the character knows, then their own Circle), who walks along, and that no other
       named person is there. The same ten walks: the people of the place in nine of ten with Mistral Small and with
       DeepSeek v4 Flash (the tenth is the empty shore). Someone from elsewhere still spoke in two of twenty, both
       with Mistral.
     - In a full hall the others are named as "further off", because Mistral greeted thirteen people in one arrival.
       This last wording has not been tried with a model yet.
     - Whoever is looked for is met where they are when the character gets there, not where they were on leaving.
     - "In den Gemeinschaftsraum", "in mein Zimmer" without a Circle's name is the character's own.
     - After curfew the way is the patrol's (256); there the task stays silent on who is at the other end.

329. **Nonsense breaks nothing.** 1,200 turns of random German input against random and broken replies (no model, no
     cost): no crash, no negative money, nobody in a place that does not exist; the only turns lost were those whose replies
     held no story at all. A small version runs with the German tests. Mended on the way: half a speaker's mark ("[[")
     no longer shows in the story, and an error while a turn is being answered always frees the lock of the turns.

330. **The better model of meaning for recall.** Changes 288 and 314. The default is `openai/text-embedding-3-large` at the same
     512 dimensions, so a save grows no faster and a turn takes no longer.
     - Measured with the whole recall (words and meaning, four hits) on 155 German scenes among 340 real ones: asked in the
       words of the scene 128 before, 136 now; asked in other words 81 before, 108 now. 314 had found the gain too small
       for embedding every save again; hidden among other scenes it is not.
     - Direct questions are found among 1,200 scenes 15 of 15 times, in at most 5 ms beside the request for the vector.
     - It costs about 8 cents per 1,000 turns instead of 1. An older save is embedded again beside the reading, 256 records
       a turn; until then words find what has no vector yet. Vectors of another model are dropped. An `[embedding]` section
       in the model settings still wins.

331. **A scene is remembered by its moment.** Changes 288. A long record is embedded in pieces of a few sentences (with what
     the player did before each), and what comes back is the piece that was meant with what stands around it, up to 750
     characters; before, a hit by meaning alone brought the beginning of its story. Recalled lines may take 600 tokens (350).
     - Measured on the 155 German scenes of 330, each now standing somewhere inside a real narration. Found, asked in the
       words of the scene / in other words: 106 / 58 before, 120 / 90 now. At least half of the moment stands in the prompt:
       41 / 22 before, 111 / 82 now. A turn sends about 270 tokens more, 3 percent.
     - Schema 37: the table of vectors is made anew; vectors come from the texts, so nothing is lost. A save opened with this
       version cannot go back to an older one.

332. **A lesson or meal the player goes to names who is there.** Extends 328 to the timetable (258, 265): the task names the
     teacher first, then those the character knows and their own Circle. The same rule as 328, not measured apart.
     - The web app was stormed without a model: 2,169 posts to every form with scripts, over-long and broken text, every
       page and link after it. No server error, no script got through, no key showed, foreign hosts and origins stayed out,
       no path left the vault.

333. **A turn asked again keeps its hints.** When a model twice leaves out the roll for magic, the turn is asked for again
     without that rule (256). That second task knew only the timetable; now it carries every hint of the turn: where the
     words set out for, who is there, who answers, what people have in their purses.

334. **Found where they stand, and paid.** A played week of 28 inputs with two models (nothing lost, about 5 seconds a turn)
     showed what tests had not. Extends 316, 322 and 325:
     - Whoever the player looks for and who stands beside them is met there. The task said nothing, so both models walked
       off and paid Wendel's three Groschen to an empty hall; the debt stood on.
     - Money the player's own words pay back is paid to the lender when the reply forgets it. Not for a promise, a
       condition or words in quotes. Money for someone who is elsewhere stays in the purse, with a correction line.
     - A written place under a longer name ("Alter Flügel (zugemauert)") is that place and grows no second one without its
       lock.
     - Who only listens at a locked door rolls for no lock.

335. **Buying, and four more gaps of the played week.** Nothing in the game could buy: money went by `pay`, and a thing came
     only from someone the game knew. Extends 252, 258, 265 and 297:
     - `buy` (item, quantity, whole price, seller): the money goes and the thing is in the pack, both or neither. No roll,
       no `pay` beside it. A known ware costs at least its value. A price without a coin is meant in the everyday coin
       (Groschen), unless the story names the smallest one. Counts in words are read ("zwei Groschen").
     - The ferry is paid once: the code charged it and the reply paid it again.
     - "I go to class" means the next lesson of the day: the code waits for its bell.
     - Whoever asks someone for a later meeting: the task asks for the appointment if they agree. The same meeting said
       again is kept once.
     - Who is quits with a lender is not paid again for asking so. The one looked for is met where they are, not in a room
       the reply made up. A speaker's mark behind the words goes before them.
     - Tried with two models, five times each, before the last touches: to class 10 of 10 at the bell; the meeting kept
       wherever Mistral's Lene agreed and twice of three with DeepSeek; a thing bought and in the pack in 12 of 20 turns,
       the rest mostly sellers who asked back or did not have it.
     - Tried and dropped: a line that asks for another beginning than the last three stories. Repeated runs of four words
       went from 6.6 to 5.6 percent in twenty turns with Mistral, too little to tell from chance.

336. **What the player's words say is what happens.** A third played week with two models (curfew, duel, theft, gifts,
     memory) showed what the reply still decided instead of the words. Extends 256, 268, 297, 318, 322, 334 and 335:
     - Whoever is spoken to, touched or robbed by name and is elsewhere, but within fifteen minutes: the character goes
       to them first. Further away, in a lesson or behind the curfew: the task says they are not here and do not turn up.
       A roll against someone sought is made where they are, not in a passage the reply made up.
     - "I wait until 22:00 and …": the code lets the hours pass before the story is told, so the curfew, the lessons and
       who is where are those of that hour. If the story then fails, the same input does not wait twice, and it can be
       taken back.
     - What the die decides has not happened yet: in a reply with a roll, `receive`, `deed` and `bond` are dropped, and so
       is a thing handed over that the player's words do not name. A roll's win is paid once.
     - A challenge to a duel needs no roll. Whoever walks away ends the duel; after the first exchange that is a defeat.
     - "I buy two honey sweets", a seller names the price, and the reply stops there: up to two Groschen the code settles
       it (German play only). A dearer thing is left for the player to agree to.
     - A stake that is not a number counts as none and no longer fails the reply.

337. **Three gaps the second look at that week left.** Extends 265, 268 and 336. Whether a theft works the die decides: the
     task says so when the player's words steal (once a purse was simply gone, without a roll and without its coins). A
     meeting at a place nobody knows ("Shore Path") is where the player's words set it, if they name one known place. A
     duel agreed in one place and fought in another takes the rival along.

338. **Gifts leave the pack, a duel holds together.** 43 more turns with two models, none lost. Extends 256, 268, 334 and 336:
     - The player's words give someone a thing of the pack and the reply forgot it (three of three plays): the code hands it
       over, unless the story tells a refusal (German play only). Nothing is handed to someone who is elsewhere.
     - The points the patrol took are not taken again by the prefect who tells of it.
     - A duel is left only by the player's own words, or when an hour passes at once. Where the story moves the fight, the
       rival comes along, and no lesson calls the rival away. Yielding when no duel is on is no news.
     - Tried and dropped: a line asking that the story never open with a speaker's mark. Mistral Small still wrote an empty
       list instead of the story in 5 of 29 calls, against 16 of 81 before; the second request (325) stays what saves them.

339. **Places have German names in the German game** (the author, asked: "Ja deutsche Name"). Changes 305 and 308 for places;
     names of people, Circles and towns stay.
     - `german.yaml` holds the names: "Torhof" for the Gate Court, "Kiesufer" for the Shingle Shore, "Versiegeltes Archiv" for
       the Sealed Stacks. Ids stay English, and so does the English game. A name the author changed stays as written.
     - What a model reads (threads, wiki, world text, older stories) gets the German names on the way out, in one place
       (`llm.ModelClient.request`), so it does not mix both. The files stay English. "The Tower" alone is not replaced: that
       may be any tower.
     - The English names are still understood: in a reply, in the player's words, in lore and in what is remembered of an
       older save, and as links in the vault. The vault renames a place's note unless the author gave it a name.
     - "Kerker" or "Wachhaus" alone means the written place only within reach (316), not the one in a far town.
     - Played with two models on older saves, 13 turns, none lost: no English place name in any story. Seen there: "Ich frage
       nach dem Versiegelten Archiv" rolled for its lock. Words that only ask or tell of a locked place open no roll.
     - On the map a place's name stands where it covers no other name and stays on the page; the longer names were cut off.
     - Two marked quotes with no space between them are both spoken lines; the second one had stood as prose.
     - The whole test run takes 20 s instead of 75: the picture tests had waited for an idle thread.

340. **The teachers' titles are German in the German game** (the author, asked: "Ja"). Changes 305 and 308 for titles.
     - Rektorin Mechthild Raabe, Bruder Anselm Hartig, Mutter Wiebke Holm; in what a model reads also Schwester Benedikta,
       Graf Albrecht and Markgraf Konrad. "Magister" and "Magistra" are German already. First and last names stay.
     - Same way as the places (339): `german.yaml`, the text on its way to a model, the older name still understood, the
       notes of the vault renamed unless the author gave the name. A save takes the new names when the program starts.
     - "Die Rektorin" alone means her. "Mutter" or "Bruder" alone means nobody of the cast: that is the player's own.
     - A person is also found by title and last name ("Bruder Hartig").

341. **What the story tells and what the game keeps stay the same.** 54 turns with two models on new ground (violence, lies,
     the impossible, travel, trade), none lost; these were plain faults. Extends 256, 258, 289, 298, 316 and 336:
     - A failed roll costs coins only where coins are in play: something to win, or money, a bet, a bribe or a trade in the
       words. A missed stab had paid its victim 15 Pfennig, another one the whole purse. A blow never costs coins.
     - Whoever cannot pay the ferry or the toll is told so before the story begins. The code had promised the arrival, the
       story landed across the lake, and the character still stood in the library for the next five turns.
     - Away from the college the character sleeps where they are, whatever the reply proposes. From a room at the inn the
       code had taken them home over the lake, ferry fare included; so had a "Schlafkammer" the story described there. The
       fare is paid once, whatever sum the story names for it.
     - "Ich warte bis Mitternacht" waits until midnight, by the player's words or the reply's "00:00". With another place in
       the same words they go there first.
     - A move that describes a new place but names a known one nobody speaks of is a mix-up of fields: the new place under
       "near" is meant (the inn, not the watch house), or no move at all. A stab in the hall had moved the character to the
       court, and points, bonds and the injury were lost with it.
     - What the player's own words pay ("Ich bezahle das Zimmer") is paid, at the price just named, once, and not beyond the
       purse. When their words spend money, the story is told how much they have (ten Groschen counted out of seven).
     - "Die Hand des Charakters" becomes "deine Hand", where no verb has to change.
     - From now on the author is asked before anything that changes how the game feels or tells (their word).

342. **The impossible is tried, sellers ask back, the Drowned Bell has a keeper and prices are settled** (the author, asked
     about each). Changes 335 and 336.
     - What no body, purse or world here can do, the character truly tries, and the world answers: a fall, pain, an empty
       hand. The storyteller neither refuses it in the character's place nor lets it succeed (rule 10 of its prompt).
     - A seller names the price or asks back, and the player answers. Nothing is settled on "Ich kaufe" alone any more, not
       even small change (336 is dropped). When the player's words agree or pay, the code sees that the money goes and the
       thing is in the pack, also where the reply forgets it.
     - The Drowned Bell is a written place in Kesselhaven, and Rieke Harms keeps it: past fifty, dry, once a smuggler, sells
       news but never a guest. Role "townsfolk": she is no part of the school and stays at her inn. An older save gets
       whoever was written after it began when the program starts.
     - Usual prices stand in `content.yaml` (`prices`): beer 3 Pfennig, a meal 6, a room with breakfast 3 Groschen. The
       storyteller reads them when the player's words spend money, and when they agree the turn after.
     - A bare number is read in the coin the price had the turn before (eight Groschen were paid as 8 Pfennig).

343. **Grave deeds are heard by the Rector, and expulsion is not the end** (the author, asked about each).
     - A blade drawn on someone, a serious injury or a death by the character's hand calls them before the Rector the next
       day at 13:15 in the Storm Hall; a brawl or a theft that failed only when it is the second within 28 days. Only what
       somebody alive saw is known, and only in the college or done to one of its people; the towns have their own watch.
     - At the hearing the charge is read first. The player's own words are the defence; the code rolls it on the best word
       skill, harder with three or more witnesses and on probation, easier when only the one hurt can tell. Every outcome's
       verdict stands before the die falls: acquitted, 28 days on probation, or expelled. Whoever stays away or walks out
       is judged without a defence.
     - Expelled means outside: no lessons, curfew, points, summons or bed, the game goes on in Kesselhaven or further.
       The gate is closed by day too; slipping in is a roll on Stealth, and being caught ends on the ferry.
     - The way back: from the seventh day on the character may ask for a new hearing. Teachers and staff who like them,
       amends to those they hurt and a questline changed since then are what gets it granted, and make its roll easier.
     - Found on the way, measured with two models: a blow at someone who is elsewhere goes where they are, with the die;
       "Ich töte ihn", "Ich schieße auf ihn" and the like are attacks too; "und gehe dann in die Halle" is a walk; an hour
       that is past does not come again the same day; a story missing twice in a reply is asked for alone a third time;
       where an outcome takes the character somewhere, the clock goes along and the story moves them no second time;
       a thing nobody spoke of is not lost.
     - `valar/hearing.py`; schema 38 (`charge`, `standing`, a third kind of appointment).

344. **A bed at the inn is asked for and paid, and nobody pays unasked** (follows 342, measured with two models on the way
     back to the academy).
     - Whoever wants to sleep at an inn hears the price first; the night passes when they lie down after that, and the room
       is paid once. Before, one slept there for nothing or for the price of a beer. `prices` says where a bed is let
       (`bed_at`). Without enough money, or after a no, they sleep where they are, unpaid.
     - A price somebody names in the same story in which the money would go is not paid yet, unless the player's words agree,
       name it or pay, or the story tells the paying.
     - A new hearing that is granted is told to the player with its day and hour, whatever the story makes of it; the
       story sets no other appointment with the Rector in that turn.
     - An outcome that only copies what was told before is asked for once more (measured: the verdict was never told).
     - "Ich lege mich in der Versunkenen Glocke schlafen" and "ins Bett" mean the night.

345. **A painted map, photographs of the written world, and places that move** (the author: better map and visuals, made with
     Higgsfield; the four choices below were asked twice without an answer, built as recommended and open to change).
     - Three painted maps instead of the drawn lines: Sturmfels from inside, the Storm Lake, the land. The one the
       character is on is open. Red: where they are. Red ring: one way from here. Dark: further. Pale: not been there yet.
       A tap writes the sentence ("Ich gehe in die Bibliothek."); "Show large" fills the screen. `maps` in `content.yaml`;
       the places the game invents stay in the list below the map.
     - Known places are on the map from the start; a place marked `secret` (Sealed Stacks, Old Wing) only once the
       character was there or stood where the way to it begins.
     - All 40 written places and all 22 of the cast have a photograph that ships with the game and is shown before
       ComfyUI's; a switch in the engine room turns that round. ComfyUI goes on painting whoever and whatever the game
       invents, in the same look. Pictures it painted earlier are kept.
     - Six places move for four seconds, silently and in a loop, when the character arrives (`static/filme`). Less motion
       on the device, or the switch in the engine room, leaves the still picture. Films are sent in parts (HTTP Range),
       without which Safari shows none.
     - Found on the way: "nach Wolfsrode", "nach Dornwacht" and "in den Rabenforst" were no places to the code, because
       their names carry no other German word. An own `content.yaml` from before gets the shipped maps.

346. **Paint this scene** (visuals through the author's own ComfyUI). Under a turn, where a ComfyUI address is set: one
     tap and it paints that moment, beside play. The words come from the save, without a call to the language model: the
     place, the light by the hour, up to three people named in the turn with their looks, the character from behind, and
     what the narration shows without its spoken words. The prompt is in the engine room, the pictures too.

347. **The engine room shows how each turn went** (the author: communication between agent and engine). A page of its own,
     nothing in play: for every turn the player's words, what the storyteller was given to read (as bars, and word for
     word when unfolded), each change it proposed with what the engine made of it (taken over, the die decides, refused,
     no effect), what the engine did on its own from the player's words and the rules, what the storyteller is told next
     turn, and time, tokens and cost. Put together from the save and the log when the page is opened (`insight.py`); the
     turn itself is not changed by it. Turns older than the log keeps show the engine's part only.

348. **What the page of turns turned up.** Extends 258, 335 and 336. Eight real turns read on the new page (347) showed three
     where story and state drifted apart, each measured again after the change with DeepSeek v4 Flash:
     - Taking a thing: the story pocketed the oldest book of the Sealed Stacks, the pack stayed empty (0 of 2). Indoors
       everything belongs to someone, so words that take a thing get a roll, asked for like magic (2 of 3; a reply without one
       still counts, and says that nothing went into the pack). Outdoors a trifle is simply picked up (`pick_up`): one a turn,
       a Pfennig at most; the code adds it when the reply forgets (3 of 3).
     - Calling someone by name who is not in the room: Weil stood in the door while the game had him in the library. Now nobody
       answers and nobody walks (3 of 3); "Ich frage Weil" still goes to him when he is near (336).
     - An appointment with someone who is elsewhere is not made; a letter or note still may ask for it.

349. **Faces for people without a name** (the author: use Higgsfield for characters). Extends 271 and 345. The storyteller marks
     speakers by what they are ("die Bäckerin"), and they had an empty frame. 19 trades now have a photograph
     (`static/bilder/amt-<trade>.webp`, words in `trades.py`); the same trade has the same face everywhere. Someone called
     young, another or a second one keeps the empty frame, and so does "die Wirtin", who may be Johanna Harms. Whoever has
     a name of their own is still painted by the author's ComfyUI (302).

350. **A form the model can take.** Extends 210 and 214. Measured in December 2026: every Gemini model refuses the turn's
     reply form ("too many states for serving", after up to 30 s), so the author's free Gemini key told no turn any more.
     Gemini gets the form without lengths and bounds from the start (valid replies from four models, 1 to 5 s a turn). Any
     other model that refuses its form over the schema is asked again with the simpler one, then with "JSON" alone, and that
     is remembered until the restart. The whole form is still checked by the code when the reply is there.

351. **Five plays on Gemini's free quota.** What they turned up, each with a test:
     - "I promise to help him tomorrow after the lesson" let the night pass (completes 258): words go on to the next day only
       when they wait for it, sleep, or begin with it. What is said aloud no longer counts there.
     - An answer longer than 400 characters was thrown away, and the story told of silence instead: it is cut after a sentence.
     - A gift that is not in the pack ("schenke ihm meinen Goldring") was told and remembered as given. The storyteller is now
       told that the thing is missing; what one wears, hands and words do not count as things.
     - Not changed: after a roll the storyteller sometimes walks the character on (1 of 8 replies, with a sentence against it
       0 of 6): too little to change the prompt for.

352. **Three more plays on the free quota** (magic, theft, Ida, a duel), each with a test:
     - Whoever left by the timetable in the minutes of a turn forgot that turn (4 of 15 turns): memories are kept for everyone
       who was with the character in it (`was_here`).
     - A purse pulled from a pocket was told as won and held nothing: words that steal a purse win money, whatever the
       proposal says; "aus der Tasche ziehen" counts as stealing, out of one's own pocket it does not.

353. **The player's words stand last, and what four more plays showed.** All on free quota, each with a test:
     - The words of the player stood before five thousand characters of lists; small models told the turn before once more
       (the letter instead of the duel). They are repeated at the very end now. Measured on Gemini 3.1 and 3.5 Flash-Lite,
       six inputs three times each: 3 of 35 turns told the old story without it, 0 of 36 with it.
     - A room rented from the street takes the character into the inn, where the price is named first (completes 344).
     - Who agrees to a price they cannot pay gets nothing and sleeps nowhere: the storyteller tells the coins that do not
       reach.
     - "Comes along" counts before the walk, whatever the order in the reply: Fenna walked in the story and stayed in the hall.
     - "In den Unterricht" after the last lesson: there is none, and the storyteller knows when the next one is.
     - Climbing, swimming and jumping are rolled on the body, not on crystal lore; what is sold must be in the pack; the
       sentence "Jetzt entscheidet der Wurf" stands once.

354. **Where the story went and the game did not.** Four plays on free quota, each fault with a test:
     - Playing cards with, borrowing from, accusing, helping or dancing with someone who sits elsewhere takes the character
       to them, as asking them does (completes 336).
     - "Ich schleiche nachts …" and "um Mitternacht" let the hours pass first (curfew and an hour), as "bis 22 Uhr" does.
       Not for plans, habits, questions or sleep. "Abends" stays with the storyteller.
     - "Nach der Stunde" said at breakfast sits through the next lesson and plays there; on a day without lessons the
       storyteller knows there is none.
     - Whoever is asked along ("mit ihr") decides by how they think of the character, and is told to the storyteller with it.
     - A table is thrown over with the arms (Athletik), not with the magic of Force that is called Kraft in German; cards are
       read in faces (Menschenkenntnis).
     - "Ihre drei Groschen zurück", when only two were lent: what is owed is paid.

355. **Nights, wages, company and bottles.** Six more plays on free quota, each fault with a test:
     - "Ich gehe am Morgen …", said in the evening or at night: the night passes first, in the own bed at the college, else
       where they are, for the price just named if they have it, badly without. Not for plans and promises.
     - Hours of work for someone without a name pay: two Pfennig for an hour, a Groschen for a day at most (`EarnWage`).
       Somebody with a name pays from their purse as before.
     - Whoever is asked along and sits close by is fetched on the way, if they come.
     - Taking a thing and going to bed in one breath: the die for the thing first. The form asked for a roll and the hint for
       the bed, and the refusal spoke of magic: 52 seconds for one turn.
     - What is won "from the brewing cellar" is in the pack: a place counts as found. "Hafen" is the harbour of the village,
       not the landing of the college. Watching or following someone takes the character to them.

356. **Dory 2.0 at home, in full weights** (asked by the author; [DORY.md](DORY.md)):
     - Settings have a field for the address of a model at home. It becomes the provider `dory`, needs no key and plays only
       where a slot of the rotation names it: a computer that is off must not hold up the fallback. Only addresses in the home
       network or the tailnet.
     - `tools/dory.sh` fetches NVIDIA's BF16 file, checks it, builds the llama.cpp branch the model card names and starts it.
       No released llama.cpp, vLLM, Ollama or LM Studio loads the model yet. The server has its own chat page and offers any
       other GGUF file beside it.
     - What the player's words take in another house is won there: the walk comes first, then the die (completes 348).
     - Per provider also `top_p` and `thinking` (sent as `enable_thinking`).
     - Measured on one turn in each language (two loops, no long thinking): the form is right, the German unintelligible, the
       English a copy of the prompt. It stays a choice, not a recommendation. NVIDIA names English as its only language.

357. **NVIDIA's hosted models as a choice** (asked by the author): the settings offer the provider `nvidia`
     (integrate.api.nvidia.com, key `NVIDIA_API_KEY`) without a change to modelle.toml. Like the model at home it plays only
     where a slot names it; at its limit (reported as 40 requests a minute, a turn needs one to three) the next slot takes over.
     "Load models" fetches its list; the built-in model is Nemotron 3.5 Super. Dory 2.0 is not in it (2026-12-26).
     Not tested with a real key: there was none. Over OpenRouter's free offer Nemotron 3.5 Super thought 1,000 to 5,000 tokens a turn; asked not
     to, its turns took 2 to 17 s instead of 19 to 101 s (one of twelve took 26 s), in English and in German.
     The character's own questline is written without thinking there too: it had taken 35 to over 120 s.

358. **OpenUncensored's models as a choice** (asked by the author): the settings offer the provider `openuncensored`
     (api.openuncensored.com, key `OPENUNCENSORED_API_KEY`, prepaid) with four models tried here, before any list is loaded.
     Like 356 and 357 it plays only where a slot names it. A provider with that address in modelle.toml stands, under any name.
     - Its models are asked not to think at length unless `thinking` says otherwise or the model's name ends in "-thinking".
     - A reply that is only a placeholder is invalid, and the client asks again (2 of 34 calls with DeepSeek Uncensored).
     - Measured on 11 turns of school life and a hard fight in German and English, then on five explicit scenes at an inn.
       Valid replies, median time, cost a turn in US cents, scenes really told (one run each):
       DeepSeek V4.1 Flash Uncensored 23 of 23, 4.7 s, 0.39, 8 of 10; Qwen 3.8 27B 23 of 24, 3.9 s, 0.16, 9 of 10, its
       German with mistakes; GLM 5.3 26 of 26, 10.7 s, 0.61, 3 of 10, the liveliest story, but it holds the player to what the
       game knows; Muse Glimmer 1.5 24 of 40, 2.9 s, 0.28, 3 of 8, it often forgets the form, with `json_object` too.
     - For comparison, DeepSeek V4.1 Flash 1214 over OpenRouter: 23 of 24, 2.7 s, 0.03, 8 of 10; Nemotron 3.5 Super told 2 of 10.
     - No model refused outright; those that hold back let a person step in. The love scene claimed a past the game does not
       know, so a "we met yesterday" there is also a sound answer.

359. **English again, everything** (the author: "we make everything English again"). Replaces 305, 307 and 308 and ends what
     310, 313, 314, 316, 325, 327, 339, 340 and 345 did only for a German game; the rules those found in play stay, in English.
     - There is one language. The German tables, the overlay of the setting's data, the German word patterns and the
       engine room's language rule are gone; a `rule.language` stored by an older version is passed over.
     - The rules that understood only German sentences have English ones (`valar/said.py`): setting out for a place, seeking
       or addressing a person, whom one takes along, what is given, sold, bought or paid, nights and mornings, lessons and
       what comes after them, attacks on life and limb. Plans, questions and talk about a thing are not the thing.
     - `words.yaml` says what everyday speech calls a place ("the jetty", "the great hall"), within two hours' walk of it.
       "The tower" is the one near by, "the Tower" the one of that name.
     - `older_names.yaml` keeps the German names of places and people. A save or a note from the German game is opened with
       the English names, and what a model reads of older stories has them too. The older stories themselves stay German, so a
       new game is the better start.
     - The search in older moments weighs words and meaning as measured in English (288).
     - `valar1`, the setting the engine tests run on, is played in English; its world data are German until they are replaced.
     - The German tests were carried over sentence by sentence. Not measured with a model: the storyteller's prompt is unchanged.
     - Comments, messages, the old game master's prompt, the stress test's scenes and the docs are English too. German stay
       the archive of Valar 1 (`docs/archive`), the transcripts of German runs (`docs/haertetest`), the old world `welt/`
       and the wiki's type names ("Ort", "Pflanze" ...), which the author's own notes use as keys.

360. **The game master judges what work and things are worth** (decided by the author; replaces the fixed wages of 355):
     - No fixed wage any more. The content has a list of example prices and of day's wages (`prices`, `wages` in
       `content.yaml`, the author's to change in the engine room). When the player's words are about work, buying or
       selling, the examples stand beside them, and the game master judges the case: skill, danger, time, season, who pays.
     - The code checks that the money is there. Somebody with a name pays from their purse and never more; wages and sales
       are no longer cut to the size of a gift. Someone without a name has no purse, so only gross nonsense is caught, by two
       touchstones of the author marked `bound` in the price list: an hour's work never brings more than the newest flying
       broom costs, a day's work buys at least a drink. For a thing sold to someone without a name: twice its known value.
     - A sale is `hand_over` and `receive` in one turn. Before, a buyer without a name took the thing and paid nothing.
     - The newest flying broom (90 Gulden) is in the list because the author named it as the touchstone.
     - Not measured on a model: the budget for paid tests was spent. The new lines stand only in turns about work and money.

361. **The world grows with the character's journeys** (decided by the author: the school may be left, the model may invent
     places, people and storylines with or without ties to known ones, within what the world allows; widens 289 and 298):
     - Places out in the world: a farm, an inn on the road, a village, a ruin, a town. The game master gives a name, a
       sentence, the listed place it lies off, how far on foot ("three hours", "two days") and a direction; either with the
       move that goes there, or as `new_place` when somebody only names it. The code gives it a point on the map, a way and
       a travel time, and keeps it (`grown_place`, `grown_spot`, `grown_way`; schema 39). From then on it counts like a
       written place: corners grow off it, others lie beyond it, one may be on the way there by name. At most thirty days'
       walk at a time, 600 per game.
     - Fixed as before: the written places and how they connect, locks, hidden threads. Out of the college there is still
       no way but the ferry. A second way to a founded place is allowed and never shorter than the straight road.
     - A founded place shares the region of the written place it lies off by its ways; its landscape is read from the words it
       is described with, else it is farmland.
     - Storylines: `story` with a title, where it stands and whether it is over (`storyline`). The state names six, those of
       the place and of the player's words first, with how long ago each stood so. The player does not see the list, since
       it may hold what the character does not know.
     - Long ways have nights in them: after ten hours on the road a camp of fourteen, and the character has slept.
     - Every game has its own: founded places, ways and storylines belong to the one game, the written world to all.
     - The prompt: rule 10 and the notes on the college say what is fixed and that everything between and beyond is the game
       master's to fill. The ban on hooks of its own holds at the college only. Not measured on a model (no budget left).
     - The painted maps do not show founded places; the ways named below the map do.

362. **Regions have a climate, and a compendium says what grows and lives where** (decided by the author: a wiki of the known
     world with climate and weather by region, flora and fauna, as a frame the game master fills in detail):
     - A region page may have a `climate`: for each season a line of what the land is like, and a weather table for the day's
       d20 (`valar/climate.py`). The roll is as before (109); what it means depends on region and season. Without a climate the
       region above it counts, at last the table of `rules.yaml`. The school year has four seasons from autumn on.
     - Weather slows a journey, not the way from hall to hall inside the college.
     - The state names the season and its line; away from the college also the whole page of the region and its landscapes.
     - Landscapes, plants, animals and storm beasts are wiki pages (`landschaften`, `pflanzen`, `tiere`): where they are found,
       how often, in which seasons, and what plants are worth. Up to six of what is found here stand in the state, another choice
       every day; whatever the words name brings its page. Rooms inside another place have none. The material came from the
       first Valar's `welt/`, translated, thinned and widened.
     - A founded place (361) has climate, plants and animals of its land.
     - The player's list of what is found here names the usual things only, in English words; the rare ones the story brings.
       Any page can be looked up (`lookup`).
     - The wiki is the same for every game. What a game invents belongs to that game alone.

363. **Photographs for the wider world** (the author: more Higgsfield artwork for the new things). Extends 345 and 362:
     - `static/welt/<page>.webp`: the seven landscapes, and two plants and three storm beasts. A place the game invented shows
       the photograph of its land until the author's ComfyUI has painted the place itself.
     - A plant or beast with a photograph is shown once under the turn whose story names it, one a turn.

364. **The great places and powers of the realm** (the author accepted the draft as it stood). Extends 298, 361 and 362:
     - Four regions beyond Rauhenau, each with a climate: the Thunder Mountains (north; Erststein, the church's holy city, and
       Silberjoch of the free miners), the Salt Coast (west; Meerwacht, the League's port, and the island Grauwerder), the
       Kornmark (east; Reichenfurt, city of the Diet), the Ash Heath (south; Altenglas, the glass city). Three to five days on
       foot, by roads with nights on them. What lies beyond is open to play.
     - Powers: the Diet with its empty chair and Princess Adela, the free miners, the heath clans. Who holds what and whose law
       counts stands on one page, `the-realm`.
     - `realm` in `content.yaml`: what the powers do of their own accord, one line for each season of the first year (corn
       bought up, hunger, the Diet, open war). The storyteller reads the season's line as news from afar; what the character or a
       storyline changed goes first. After the first year only what play made of it counts.
     - The wide places have photographs, not yet a painted map. Off the painted maps the map page draws the region the
       character is in, invented places included; before, it marked the nearest painted place as theirs, however far off.
       Ways of more than two days are told in days.
     - Not measured on a model (no test money left): whether the line of the realm pulls college scenes toward politics.

365. **A fresh start for the open world** (the author: "Egal, Spielstände einfach löschen, bring es live"). Extends 227, 250
     and 278:
     - The app sets every save from before schema 40 aside at its start (`spiel-v39-….db` stays in the data folder) and
       begins empty. The migrations stay for the tools and for later saves. Saved sheets, keys, settings and the vault stay.
       The copies for taking an input back go, because one of them would bring the old save back.
     - The author's report "the character selection gives an error". Found: the game page failed for a character at
       a place the world does not know (an own `content.yaml`, a lost place): the painted map since 345, the photograph
       since 363. It opens now. Whether that was the author's
       error is not proven; other saves of five older versions opened without one.
     - One character that cannot be read no longer closes the selection: it is listed and can be deleted.
     - An internal error names its kind and line on the page, never its text.
     - A rolled character is not given the name of one there is.

366. **Plain and short, and a school that makes sense** (the author after a round: partly nonsense, the characters stilted, long
     and each with an agenda; "the text should only get longer when I ask or look around"). Changes 252, 254, 265, 292 and
     293. The round itself could not be read; the faults were found again by playing the same kind of scenes:
     - The storyteller's prompt is rewritten: two to four plain sentences as a rule, longer only when the player looks around,
       examines something or first comes to a place, or when something big happens. Before, it asked for up to three
       paragraphs "like a good novel" and for feeling shown through pauses and looks, and got them in every line. One
       example shows the tone.
     - The code says before the player's words which of the two lengths counts (`BRIEF`, `CLOSER`; both in the engine room).
     - With several people here, only who the player's words mean (by name, or as "him" or "her" after the last story) brings
       wishes, fears, lines and secret into the context, marked as lying beneath. Before, everyone brought all of it every turn and played it out over the soup.
     - A bond is kept only for what someone will remember next week, not for every hello.
     - Only the player's words skip a lesson or a meal. "I take a seat in the back" had let the whole lesson pass, and the
       neighbour then spoken to was gone.
     - From 19:30 to the curfew most students and all prefects are in their common room and the teachers in their own
       rooms (`evening` in `content.yaml`). Before, the only one in the common room was the head of the Circle.
     - Every sentence must be whole without the speaker's mark (measured: “Mind the bench,” says, pushing the platter), and
       the place and the hour stand right before the player's words (measured: "I look around" in the town told of the
       college's hall, where the timetable had dinner).
     - The opening is an ordinary moment, no longer a threat or a demand. The world text lost its eerie rumours.
     - Measured on the free Gemini models, few runs each and with the fallback model stepping in: the supper went from about
       74 to 92 words a turn down to 50 to 71, the evening by the fire from 56 to 91 down to 39 to 67.
       A blow, an insult and mockery still have the same consequences. The smallest model still slips a look or a hand in now
       and then. Not measured: the author's own model.

367. **The author's round at the ferry** (sent in after 366; by its length and its many memories played with the old rules). Played
     again with the same words: 35 to 80 words a turn in place of about 100 to 170. What still jammed is mended:
     - Whoever is asked to explain something explains it, and a formality is done in one turn. In the round the desk at the
       jetty asked for the same things over eight turns and never explained the weighing.
     - "I answer honestly" is told from the facts in the context; nothing about the character or their family is made up.
     - Something shown or weighed stays the character's (measured: the focus crystal was gone from the belongings).
     - The line for spoken words asks for a plain answer first; "a lie, a dodge or a no" stood there as an equal choice.
     - Not cured with the smallest models: they still ask for the crystal a second time, and one made up a fee.

368. **The college is the way in, not the bounds of the game** (the author, asked in an interview on the vision; first of
     several answers). Sharpens 298 and 361:
     - A game begins as a student, and daily life at the college is simulated first and more densely than anything else.
     - The character may leave at any time and live another life; the world must hold up without the college.
     - Everything else starts thin and gains depth through play.
     - Other beginnings (another person, another place) may come later; nothing built now may rule them out.
     - Everyone stays an adult, first-years from 18 (290 unchanged).

369. **One Valar, set down in advance and asleep until it is touched** (the author, second answer of the interview).
     Replaces "the big map ... play never adds to it" (292, 298) and widens 283, 288, 361 and 362:
     - Valar is an invented continent, not the real world. Coasts, climates, ecosystems, plants and animals, realms, guilds,
       towns and roads are worked out roughly before play and lie in the database with their coordinates.
     - The storyteller is not told about them until a trigger wakes them: a name or a question, a book, a person who comes
       from there, a thing with a tie to it, being there. Then it gets the part that was touched and no more.
     - So entries are tied to each other (creature to land, thing to creature, person to origin, realm to place), and are found
       by those ties, by words and by meaning.
     - The author may place things of their own by coordinates.

370. **One lookup for memory and world, and it is measured** (the author: a strong database searched by words and by meaning,
     perhaps with a second model, that makes the storyteller knowledgeable just where it matters). Widens 283 and 288, which
     covered only what was played: the written world was never in that index.
     - The world's entries (369) go into the same index as the memories: by name, words, meaning and their ties.
     - Before the story is told, a librarian step picks the few entries that matter. It only chooses among entries that exist.
     - Reliable means measured: a fixed set of everyday triggers with the entries they must wake, run in the tests. The last
       figure was 41 of 60 for memories (288), which is not enough.
     - A second, small model as librarian is tried against the search alone on that set. It costs a call a turn, so it is
       switched on only if it clearly finds more, and after the author has agreed to time and cost.
     - Where nothing is found, the storyteller is told so, and what it then sets down goes into the database.

371. **People know what fits them, and may be wrong** (the author, third answer of the interview):
     - Every person has an origin. Origin, trade and learning decide which entries about the world they know.
     - Beyond that they do not know, or pass on hearsay that may be false. The code decides which of the two, and marks
       hearsay for the storyteller as such; the storyteller never presents it as the world's truth.
     - A note keeps who said it.

372. **One of many, and strangers are thin** (the author: "I do not need super deep NPCs ... a character becomes more
     layered when I have to do with them ... I do not want the feeling that I am the main character of a film"). Changes
     293 for people met in play:
     - At first a name, a trade, a sentence of origin, gender and a word on their temper. Wishes, fears, lines and pull come
       with repeated contact, from what happened between them and the character.
     - Secrets and hidden stories: 373.

373. **No secrets by rote** (the author, fourth answer of the interview: "A"). Ends 239 for people met in play and 285;
     tightens 262 and 282:
     - People met in play get no secret of themselves. Whatever they come to hide comes out of play.
     - The character has no hidden story laid out for them.
     - The written threads of the college stay but sleep: the storyteller learns of one only when the character looks into it
       at the right place, with the right person or by the right words. No hint is given in passing.
     - The line "Keeps a secret ... evades" goes from the sheets of people; it made everyone sound meaningful.

374. **The world drifts, it does not roll dice for events** (the author, fifth answer of the interview: not something random,
     but sliders; what is random is the direction they move in). Replaces the scripted year of 364:
     - Every realm has conditions that lie between good and bad: harvest, order on the roads, treasury, the ruler's hold; every
       pair of neighbours has one between friendship and war.
     - About once a game week the code moves them a small step. The direction is chance, weighted by season, by where the
       condition stands and by the others: a bad harvest pulls order down, an empty treasury feeds a war or ends it.
     - Something happens only when a condition has gone far enough: war is declared, bread grows dear, a road is closed. Rulers
       age and die, and an heir, a quarrel over the throne or a new power follows from how things stood.
     - Consequences are the game's: prices, roads, borders. No model is asked. The character hears of it from people or feels
       it; people and villages are caught up when met, as before (292).
     - The author sees the conditions in the engine room and can move them there; the player does not see them in play.

375. **One map, drawn by the code and true to scale** (the author, sixth answer of the interview: "A, definitely"). Replaces
     the painted maps of 345:
     - Drawn from the coordinates the game reckons with, zoomed without a break from the continent through the ten square
       kilometres around the college to its rooms in metres. With a scale bar, a grid and where the character stands.
     - Any point gives its coordinates at once, and what lies there: height, land, realm, the nearest places, distance and
       travel time. The same answer serves the player, the rules and the storyteller.
     - A tap sets a place of the author's own on those coordinates.
     - The college gets true floor plans with storeys. Travel times are reckoned from distance; hand-set times that do not
       fit it go, save where something other than distance decides (the ferry).
     - Last, if at all: a detailed physical landscape picture beneath the drawing, made to fit the coordinates.

376. **A journey takes what it takes** (the author, seventh answer of the interview: "A"). Changes the ten hours at walking
     pace of 361:
     - A day's travel, as starting values to be tuned in the engine room: on foot 30 km, a cart 30 km with its load, a horse
       50 km, the mail coach with changed horses 80 km, a boat or ship 80 to 150 km where there is water.
     - A broom is for short ways: about 20 km, it costs strength, and storm or cold make it dangerous. No other magic
       shortens a long journey.
     - Flying a broom is a skill of its own (the author). It decides how far one gets, up to those 20 km, and how one fares in
       bad weather; who never learned it manages a short hop.

377. **Whether the die is asked for is settled before the story is told** (the author: the game master needs clear management
     and must recognise when to roll and when not). Sharpens 296, 299 and 336:
     - A roll is asked for when three things hold: the outcome is open, failure would cost something, and it is the character
       who tries. Someone who resists makes the outcome open.
     - No roll for talk, walking, looking, everyday handiwork, what the character plainly can do, or what cannot succeed.
     - The code settles what is plain either way by the player's words and the situation. Only what is left goes to the
       storyteller as a question with these three points, and its answer is kept with the turn.
     - Measured on a fixed set of sentences with the right answer, in the tests and against the free models.

378. **Journeys are told, not computed** (the author: journeys are to be less a mechanic than something the storyteller tells,
     drawing on guidelines from the world's knowledge and checking coordinates). Changes 376:
     - The usual days, what a journey costs, who flies and what a storm does to a broom are a page of the world's knowledge
       (Travelling), woken like any other. Nothing is refused by a rule: no limit of range, no charge drawn, no fare worked out.
     - The code gives the storyteller the position in metres, the distances and the usual times to the place in question.
     - The storyteller tells the journey, over as many turns as it deserves, and says how long it took. The code only checks
       that against the map: from half the usual time to four times as long (or two days more) it stands, beyond that it is held to the nearest
       bound, and the storyteller is told.
     - Broom flying stays a skill of the character; flying in bad weather is a matter for the die (377).

379. **The character sheet** (now three pages of the panel, 381) (the author: skills, powers, the sheet and the inventory were too hard to see, and should be nicer).
     - One page over the story, opened by the button Character beside the name, on the phone as well: attributes, condition,
       charge, formulas, money and belongings, every skill with what it adds to the d20 and how far it has grown, origin.
     - A tap on a formula or a thing puts it into the player's words; nothing is used by the tap itself.
     - What a turn changed on the sheet shows as a dot on the button.
     - The Status tab keeps the day: money, condition, timetable, grades, the Circle Cup. The rest moved to the sheet.
     - It is the first page in the look the author chose (the Stage); the others follow with the package Look.

380. **The new look everywhere** (dark look, tabs and type replaced by 381) (the author: text more readable, everything much better, on every screen). The whole app takes the
     look chosen with 379, and replaces the parchment of 185:
     - One strong thing: the picture of the place where the character is, with its name, the hour and the weather, beside the
       story; it changes as they move. On the phone it is the head of the page. A place without a picture shows the place it
       lies in, else its land. The list of characters shows each where they stand.
     - Everything else is quiet: story on dark ink, left-aligned, about 65 characters a line, in Literata, a typeface made for
       long reading on screens. Grenze Gotisch only for names and titles.
     - The reader sets the text size (five steps, side panel, Status); it is kept in the browser.
     - A turn longer than the screen opens at its beginning, not at its end.
     - A speaker's name has the colour of their Circle; a bare "Name says:" before their words is left out, the name stands there.
     - On the phone every page of the side panel is one tap from the head.

381. **The light look** (the author, with a picture of a phone: "something like this, change the UI in that direction"; much better and
     on every screen). Replaces the dark look of 380 and the sheet over the story of 379, and takes back part of 300:
     - A light page in one sans-serif, Source Sans 3. Dark stays as a switch of the reader (More), kept in the browser with
       the text size.
     - The head: the character's face (a picture where there is one, else the initials in the colour of the Circle), name, place, day and
       hour, and the values a turn changes: charge, rest and level as lines, and money in its two largest coins.
     - Every page of the panel has an icon or a tab. On a phone Story, Character, Day, People and Map stand on top, Bag, Skills,
       Log, Place and More at the bottom, and the panel opens between them; on a computer both stand left of the story and the panel right.
       The sheet became the pages Character, Bag and Skills. A dot marks a page with news.
     - The place is a card in the story, name above picture: at the beginning and wherever the character arrives.
     - Spoken words stand in a bubble beside the speaker's face, with the name in the colour of the Circle and who they are.
     - Under the last turn up to four coloured buttons say what one might do. The code makes them from who is here (whoever spoke last),
       what is due elsewhere, the character's skills and the formulas there is charge for; the skill changes from turn to turn. A
       tap only fills the field, and anything else can be written as before. No chances are shown (296). They stand in the
       story, not above the input, so the input stays one line on a phone (300 had removed buttons for want of room).
     - While one writes on a phone, tabs and icons make room for the story.
     - ComfyUI also paints the character's own face, once, where it is set up.

382. **The continent, asleep and awake** (369 built; the author: one invented continent that lies quiet in the data until somebody
     names it):
     - `tools/make_continent.py` worked it out once from a fixed seed: 1,300 by 1,860 km in fields of 5 km, with coast, height,
       rivers, seven new landscapes, 17 regions, 27 realms and powers, and 935 towns, harbours, inns, castles, mines and ruins, joined by
       roads, paths and sea lanes. The result is a data file, the same in every game; it is not made anew.
     - The wiki tells what lands, realms, beasts, plants and goods are like, about a hundred new pages tied to each other. The
       data say where things lie. Every region has weather of its own for each season.
     - A town sleeps until the player or the story names it. Then it is a place of the game like any other, with its point, its
       roads, its ruler, its watch and its weather, and it is stored. An inn with a common sign is the one nearby. Where the
       story founds a place with the name of a town, it is that town; nothing is founded in the sea.
     - "I set out for the Southlands" or "I ride to King Ottokar" leads to the first town of that land on the way, or to the seat
       of that realm. A land only spoken of is told of, and nothing wakes.
     - For a journey the storyteller gets distance, direction, days on foot, on horseback, by coach and by ship, the towns along
       the way and the lands it crosses. Ships sail day and night where there is water. The mountains of the east are crossed by
       four passes only.
     - Away from the college it also hears what lies round about within 60 km and how names sound there, so that a woman in Velm
       is not called Rieke. Places more than ten days off, and the timetable of the college more than a day's walk off, are left out.
     - If the character has travelled for days and the story only set out, the code adds one line: after how many days they are where.
     - Measured on two free small models, six scenes each: before, "Velm" was unknown or a hamlet behind the wood, and a ship to the
       Southlands landed at Sturmhagen; now 18 days to Velm, 16 to a harbour in the Southlands, with the right rulers and
       names. At the college the storyteller reads word for word what it read before.
     - Far from the college the map page draws the towns within 90 km and the roads between them, a tap fills the field; the
       bell and the buttons no longer call to supper there.
     - Open: the map of 375 to scale, with coast, heights and rivers from these data (384); five of the new landscapes have no picture yet (390).

383. **A fresh start with the continent** (the author: "alles live, kill die Spielstände, ich will einen Neustart"). As 365: the app
     sets every save from before schema 42 aside at its start (`spiel-v41-….db` stays in the data folder) and begins empty.
     Nothing in the tables changes. Saved sheets, keys, settings, the engine room, the vault and painted pictures stay.

384. **The true map** (375 and the author's own places of 369 built). One map takes the place of the painted ones of 345 and of the
     drawing of 382:
     - `valar/ground.py` knows for every point of Valar its height, water, land, region and realm: from the data of 382 on the
       continent, from `settings/academy/plan.yaml` in metres round the college. Coasts, borders and hills between the fields of
       5 km are worked out, always the same way. The page draws with the same reckoning (`static/gelaende.js`); a test in Node holds
       the two together. Round every written or sleeping place land and realm stay as the data have them.
     - The page draws it anew at every scale (`static/karte.js`), from the whole continent to 3 cm a pixel: relief with contour
       lines, rivers, roads, borders in the colours of the realms, houses, the castle with its storeys, rooms, doors and tables; a
       grid with coordinates, a scale bar, the character in red. Fingers, wheel, keys, buttons and a search move it; it fills the screen
       if wanted. Without the script the region is still drawn as in 382.
     - A tap says what lies there: coordinates (metres east and north of the ferry landing), height, land, region, realm, the three
       nearest places, distance, and the time it takes on foot, on horseback, by coach or ship. The times come from the same sum the
       game uses. Asking wakes no town. A button puts the sentence into the input field, as before.
     - The author sets a place of their own on any dry point: name, kind, a few words. It belongs to the world, not to a game:
       it is kept in `karte/orte.json` in the data folder, sleeps like the towns, has paths to the two nearest places, and is there after
       a fresh start. Taken off again, it stays in the games that already know it. At most 200.
     - The rooms of the college moved to where the plan has them, the five towers stand round the Gate Court. Times are reckoned
       from distance and the metres climbed (`up`, a minute for ten metres); the hand-set ones are gone except for the two ferries.
       Most ways in the castle still take a minute or two, the Storm Tower six.
     - Secret places are on the map once the character saw the way there (345 still holds). Rooms without a name on the plan are
       free for the story.
     - An own `content.yaml` with the painted maps still loads; its `maps:` are ignored.
     - Open: the painted landscape beneath, which 375 calls the last thing, if at all (390).

385. **The librarian** (370 and 371 built):
     - `valar/librarian.py` looks through the 195 entries of the world before the story is told: by name, and by the words somebody
       uses who does not know the name. These words were written ahead for every entry (`settings/academy/wakes.yaml`), once, with a
       small model, and read through. So a question by meaning costs no model, no key and no waiting (3 to 5 ms).
     - Words of ordinary doings that also stand in entries ("the road", "a horse", "honey": `ordinary.yaml`) count half and wake
       nothing by themselves. Found on the author's own scenes: with all words alike, a walk along a road brought ravens and deserts,
       and a third of the sentences away from the college woke something needless.
     - At most four entries come this way, beside those named. The first three are handed over whole, now with their first line, which
       was missing: what it is and where it lives. Beasts, plants and goods come with the countries they are found in, a land
       with what lives and grows there. The list of ties every turn carried ("References") is gone.
     - "Where does it come from?" means what the last words meant. What is asked for and stands in no entry is named to the
       storyteller as unwritten; what it settles then goes into the database by a lore change, as before.
     - Measured on fixed sentences (`tests/academy/triggers.yaml`): 159 entries, each named, described without its name, or only
       touched by something tied to it, and ordinary sentences that should wake nothing.
       | | before (names only) | now |
       |---|---|---|
       | named | 148 of 159 | 159 of 159 |
       | described | 0 of 159 | 112 of 159 |
       | touched by a tie | 1 of 159 | 85 of 159 |
       | ordinary, at the college | none | none of 179 |
       | ordinary, elsewhere, written after the search was done | none | 11 of 168 |
       A looser search found 136 described and 99 ties, but needless entries in a third of the ordinary sentences; nothing is to be
       forced into a scene, so the stricter one stays. The tests hold these figures.
     - **No second model.** A small model as librarian found more of what was described (74 of the first 80, the search 54) but
       fewer ties (35 against 37), brought something needless for 31 of 84 ordinary sentences, and costs one to two seconds a turn
       and a key. Not clearly better, so it stays out.
     - `valar/knowing.py` settles who knows an entry: everybody (`knowing.yaml`), who comes from or lives where it is at home, who has
       the skill for it (from 40), who lives within 100 km. For the others the way to it decides whether they have heard of it; a third
       of the hearsay is false in one thing. The name of a country everybody has heard. The answer is the same every time in a
       game. Behind each entry stands who of those present knows it, has it from hearsay, or never heard of it.
     - The 22 written people have an origin now (`origin` in content.yaml); a game begun before gets it too.
     - The engine room: the page of the turns shows what the librarian brought, by which words, and who could speak of it. The two
       texts and three of the numbers can be changed there.
     - Old against new with a free small model: the fourteen scenes of the bench hold 20 of 23 checks before and 21 of 23 now (a second
       model ran out of its free quota after eight). "Which snake in the south has the most dangerous bite?", asked of the
       warden: before, a snake of the storyteller's own making; now the lance viper, eight times of eight. A student without the
       learning has never heard of it.
     - What was played keeps its own index (283, 288): it belongs to one game, the world to all. Both are handed over
       before the story. Its figure (41 of 60) is not better yet; it can only be measured on a longer real game.

386. **The drift** (374 built, replaces the scripted year of 364):
     - `valar/drift.py` keeps four conditions for each of the 26 realms (harvest, order on the roads, treasury, the ruler's hold),
       from 0 (bad) to 100 (good), and one for each of the 36 pairs of neighbours, from war to friendship. How they stand at the
       start is written in `settings/academy/drift.yaml`; every new game begins up to nine points away from it, so no two begin
       alike. The college itself does not drift: it eats Hohenbrück's bread.
     - Every seven game days, with the change of day, each moves by up to six points. The way is chance, weighted by season, by
       where the condition stands and by the others: a bad harvest pulls order down, poverty breeds war, war empties the
       treasuries and ends where the money does, an ally is drawn in. The same game always goes the same way.
     - What happens, from 24 down: dear bread, robbers, empty treasuries, unrest; from 11 down famine and closed roads. War from 15
       down until 34 is reached again. Rulers age and die; the heir written down follows, or, where nobody holds the realm firmly, a
       quarrel over the rule. A ruler without any hold is driven out, half the time by a new power.
     - What it does: food on the price list costs twice as much where bread is dear and four times in a famine. The mail coach does
       not run on closed roads and through a war; the way there says what a traveller meets, and nobody is forbidden to try (378).
     - What is told: what lasts where the character is, and news from elsewhere once it has had time to arrive (40 km a day), for
       four weeks, three lines at most. The heading says that nobody brings it up without a reason. An entry of a realm carries how
       it stands today and who rules now. A quiet world adds nothing to the state.
     - The engine room: "How the realms stand" shows what goes on, with a slider for each condition, and lets a week pass for the
       realms without the calendar moving. Ten numbers and the heading can be changed there. The player sees none of it in play.
     - Schema 43 with three tables, written only by `apply.py`; a running game goes on and begins to drift with its next week. The
       field `realm` of an author's own content.yaml still loads but is no longer told.
     - Measured over 60 games of six years: a war begins about 0.8 times a year somewhere on the continent, bread grows dear 3 times,
       a ruler dies once, famine comes every third year. Dornhagen and Hohenbrück go to war within the first year in a quarter of the
       games.
     - The story, with a free model: with a war, dear bread and closed roads going on, none of nine ordinary scenes (a meal,
       homework, "how was your day") brought them up; asked about home, the baker, the coach and the border the people told what
       stood in the state. The off-the-rails bench was owed at first (the free quota ended it after 2 of 14
       scenes) and made up on 28 December with gemini-3.1-flash-lite: old and new alike in all 14 scenes, 21 of 23 checks each. The author decided to publish without it. Played afterwards with another free model:
       three greetings in the court stayed greetings, and asked who rules in Skarn the Rector named the dead queen, the
       new king and the quarrel over the throne, as the state had it. Over 48 openings of a game the state
       differs from the version before only in the paragraph of the realms.
     - Not built here: that the storyteller itself moves a condition when the character changes the fate of a realm (built with 388).

387. **The look, second part** (after 381; the author wanted the scene as backdrop, new pictures of scenes, people and creatures made in
     play, and an overview of the databases and the world's knowledge "like Obsidian"):
     - **The web of the world** (`valar/ties.py`, `ties_web.py`, `static/netz.js`), a page of the engine room, linked from "More":
       every entry of the wiki, every place and person of the game, and what the story added (places, people, stories, truths), as
       points tied by what they have to do with each other. A new game has 246 entries and 532 ties. A tap goes to an entry:
       what it is tied to stands around it, the card beside it says how. Search, filters by kind, "Only from play"; what the story
       came up with has a ring; the same entries stand below as plain lists. Secret places not yet seen, hidden threads and the
       secrets, wishes and fears of people are left out. The towns that sleep in the data (369) are counted at their realm, not
       drawn. The drawing is our own code, no library; three colours checked for colour-blind readers in light and dark, the kinds
       also differ by shape.
     - **Pictures made in play** (after 346): under a turn, beside "Paint this scene", "Paint something else" offers the people and
       creatures the turn names that have no picture, the scene once more, and the player's own words. A turn holds up to four
       pictures; none is painted over. In the web's card any person, place, creature, plant, thing or landscape without a
       photograph that ships can be painted, and painted again. All of it needs the author's ComfyUI and is painted only when
       asked for. Two new prompts in the engine room.
     - **The scene behind the story**: the picture of the place, or the last scene painted there, lies behind the text under a veil of
       paper. Measured with a wholly black and a wholly white picture: text at least 11 to 1, the small grey text at least 4.5 to 1,
       in light and dark. Beside the text, on wide screens, the picture shows clearer. "Picture behind the story" under "More"
       switches it off for this browser.
     - **The page for weighty rolls**: when someone rolls against the character, something can be lost, or magic is drawn raw or beyond
       the charge held, the roll fills the screen: the scene, what is tried, what is at stake, who holds against it and who else
       is there, the twenty numbers. The die stays the player's own (244), difficulty and bonus stay hidden (296); that a roll is
       hard is therefore no reason for the page. Every other roll keeps the small sheet; a switch in the engine room keeps it for all.
       "Read the story first" now leaves one line with "Roll now", so that the story has the screen and no number lies under the finger.
     - Not built here: choosing an approach or the charge before the roll, as an early drawing had it. That is a new rule, not a look
       (built with 389).

388. **Deeds move the realms** (the last open point of 386; the author: "I can do what I want as a character, but the consequences are
     real"):
     - The storyteller proposes what was done and for whom: `realm` (harvest, order on the roads, treasury, the ruler's hold, or peace
       with another realm; better or worse; felt in a village, a town or the whole realm; one sentence as people will tell it; whether
       they know whose doing it was) and `ruler` (dead or driven out, and who rules then: the heir, somebody named, or the character).
       It never says how much.
     - How far a deed goes, the code reckons (`drift.granted`): 2 points without a roll; with a roll won against 14 (hard) 11, against 16
       (very hard) 14, against 20 (extreme) 20, five more for a natural 20. A lost roll helps nobody and can only make things worse, by 5. A
       deed felt in a village moves 3 at most, in a town 8; from outside the realm 3. All deeds of seven days together move one condition
       by 30 at most. Nothing is applied while the die is still open.
     - What comes of it follows from the thresholds of the drift, at once: a war ends or begins, bread grows cheap or dear, a ruler
       without hold is driven out. A ruler falls to a single deed only after a roll won against 16 in that realm, against 14 where there is
       unrest. Who takes a realm without being its heir begins with little hold, unsafe roads and, after a death, a quarrel over the
       rule. The character may rule; the dice of the week do not kill them, but they can be driven out like anybody.
     - People speak of it: the character's deeds come first among the news of a realm, elsewhere once word has had time to arrive, for
       four weeks; the realm's entry keeps the last two. A ruler met in play as a person is dead in both books.
     - The player reads "Dornhagen will remember this." and, where something followed at once, the sentence people say. Never a number.
     - The form is shown only where the player's words touch on such things (a realm, its ruler, war, harvest, tolls) and after a roll
       out in the world. In 30 of 30 ordinary scenes in three places of the college the storyteller reads word for word the same as before.
     - "I open the castle gate for the rebels" counted as an everyday doing without a die (377). Words of rebellion and of enemies are
       now for the storyteller to weigh.
     - Engine room: "How the realms stand" lists what the character changed, with the numbers; three knobs (0 for the week switches deeds
       off). An author's own version of the change forms has to take over the two new lines.
     - Schema 44 with the table `realm_deed`, written only by `apply.py`; a running game goes on.
     - Reckoned over 100 games, with one deed a week won against 14, beside no deed at all: a war ends after 3 weeks instead of 20, dear
       bread after 2 instead of 8, and the Count of Dornhagen falls after 5 instead of staying.
     - Published before the measurement with a real model was complete, by the author's decision. Measured since with a free model
       (`gemini-3.5-flash-lite`, eleven scenes, all right): a granary opened for the hungry, a peace won before the margrave, robbers taken on the
       road and a count thrown out each changed the realm once and in the right place; the lost plea for peace changed nothing, nor did
       haggling, a loaf of bread, a soup at the inn, a wall climbed for a ball, talk of war or a letter to the count.

389. **How to go about a weighty roll** (offered with 387, chosen by the author):
     - Before a roll that weighs something (387) the player chooses on its page how the character goes about it. **As said**: the roll as it
       always was, and what is set if nothing is chosen. **Carefully**: 2 less on the roll, twice the time, never brilliant and never a
       disaster; missed by 6 or less the character breaks off in time, nothing is won and nothing is lost, but the storyteller is told that
       this chance is gone for now. **All in**: 2 more on the roll, but every miss is as bad as it gets, and it tires like three more
       hours awake.
     - Magic on such a roll also takes 1, 2 or 3 more charge than it needs, 2 on the roll for each; beyond the charge held the storm-burn
       threatens as ever (255).
     - Reckoned for a roll that needs an 11: as said 50 of 100 won and 50 lost; carefully 40 won, 30 broken off, 30 lost; all in 60 won
       and 40 lost at their worst. None of the three is the best one everywhere.
     - Where there is no choice: everyday rolls, known formulas within the charge held, hearings (a verdict falls whatever comes). In a
       duel nobody can go about it carefully: breaking off would only cost time there, which made it the better way in most duels.
     - `approach.offered` alone says which ways a roll has; the page shows them, and the roll counts no other, whatever is sent.
     - The storyteller reads how it was gone about in one or two plain sentences beside the roll; a roll as said reads word for word as
       before. The history shows "Rolled: 14, carefully". Difficulty and bonus stay hidden (296); the page says in words what a way costs.
     - On the page of the roll, people who only look on are now a row of faces on a phone, so that the numbers fit under the choice. After
       a short story the head of the page lay over the top of that sheet; it no longer does.
     - Engine room: a switch for the whole choice and five knobs for the numbers.
     - Along with it, two findings of the measurement owed by 388: a time in the model's own words ("5 minutes") is understood instead of
       asking for the whole reply again, and so is what changes in a realm ("bread" is the harvest, "peace" with no other realm the order
       on the roads). After a roll that touches a realm the storyteller is asked for the change in one sentence of its own: in the long
       list of forms alone a small model overlooked it. In 48 openings in four places only the one line of the realm form differs, and
       only where that form is shown.

390. **A painted landscape beneath the map** (the last thing of 375; "go on" after 389, the author's order):
     - Beneath names, roads and borders the map now shows the land as a bird might see it: woods with clearings, fields with
       hedges, furrows and copses, steppe, scrub, dunes, heather and bog pools, the arms of a delta, rock, scree and snow, sea and lakes with
       their depths. In the dark look the same land lies by moonlight.
     - It is reckoned, not a picture laid beneath: `static/gelaende.js` paints it from the same ground the game reckons with, so that it
       is true to every coordinate and sharp at every scale, costs nothing and needs no download. What a wood looks like in
       detail is only looks: land, water, height and way are answered as before.
     - A button beside "Realms and borders" turns it off; the choice stays in the browser. Without it the drawing of 384 is as it was,
       point for point (32 of 32 squares compared). A test in Node paints every land, by day and by night, and holds the seams together.
     - Time until the map stands still, in a browser on this computer: 0.3 to 0.8 seconds more than the drawing. Not measured on a real phone.
     - The five landscapes without a photograph have one: sand desert, thorn scrub, rainforest, river delta, steppe
       (Nano Banana 3, 2.5 credits, asked before). Mountains, northern forest and cold barrens still borrow the picture of a kindred land.
     - Found while photographing it, and older than it: the ground could stay empty. Mended in three places. The server let only 5 requests
       wait at the door, so that with three pages opening at once 26 of 216 hung for a second (now 128 may wait, none hung). If the
       helpers that paint the ground say nothing for 6 seconds, new ones are tried once, then the page paints by itself. And on a big
       sharp screen the store of squares was smaller than what is in sight, so that the map painted for ever (873 orders for 287 squares;
       now one each).
     - Along with it, found while measuring 388: a plea for peace, mercy or pardon, a word before a ruler, council or court, and a riot
       are no longer everyday talk without a die (377); whether one is rolled is again the storyteller's call.

391. **A character who rules decides by what they say** (offered after 390: ruling a realm; "yes to all, but brewing no extra"):
     - Whoever rules a realm says what they decide for it, in their own words, like anything else in play. There is no page with
       buttons for it. The storyteller proposes one new kind of change, `decree`: whom it helps (bread, safe roads, the treasury, the
       ruler's standing, peace with another realm, war, or the ruler's own purse), who pays, whether it stands or is done once, and the
       decree in one sentence. Two more take a standing decree back and give up the rule. Nothing asks the character to decide anything.
     - No die, unless somebody stands up against it. How far it goes, the code reckons: 8 points for whom it helps, half by letter, half
       again where hardly anybody obeys, within the 30 points a week can bear (388). Who pays loses 6, always in full: nothing is free.
     - What stands (a tax, a toll, guards) weighs on every week until it is taken back, six at a time and realm. If there is nothing
       left to pay it with, it does nothing. A ruler who lives elsewhere loses their hold slowly.
     - War needs only one: it is declared and there. Peace needs as many good words as 388 asks for. The treasury can be reached into, one
       point of it for every 200 Gulden, never for more than is there and never from afar.
     - Rule ends as it does for anybody (386, 388), or the character hands it over, to whom they name or to whoever comes next. What
       they decreed ends with it. Nobody has to be won over by force after a rule handed over in the open.
     - The storyteller reads how the realm stands in words, its quarrels, and the numbered decrees. The player reads "Proclaimed in
       Dornhagen: better for the safety of the roads, at the cost of the treasury." and at the change of the week what began there. The
       character's page begins with "Your rule": the realm in words and what stands. No number anywhere (296).
     - Who rules nothing reads nothing of it: the forms and the text are in the prompt only for a character who rules. An author's own
       version of the change forms has to take over the three new lines.
     - Reckoned over 120 games of 48 weeks, for a character who seized Dornhagen: 8 of 100 are driven out if they decide nothing, 42 if
       they live elsewhere, 22 with one standing tax, 5 with standing guards, 3 if they answer to what is bad, all of them within about six
       weeks if they squeeze the land for money every week.
     - Engine room: two knobs (how far a decree goes, how many may stand); "How the realms stand" lists the decrees. Schema 45 with the table
       `realm_decree`, written only by `apply.py`; a running game goes on.
     - Open: a character still comes to rule only by the way of 388 (a ruler falls after a very hard roll won, and the character is next).
       Measured with a free model (gemma-4-26b, six scenes): tolls, bread for the hungry and guards sent home became the right decree, and a question,
       a thought and a bowl of soup became none. One finding before that: a toll written as helping the "purse", without an amount, was
       lost without a word; now it counts for the treasury.
     - Brewing gets no rules of its own, as the author wishes: the storyteller tells it, from the plants and animals of the world.
392. **School ends when the character wants it to, and then the powers write** (offered after 390: the final examination, then offers of the
     powers by who knows the character and what is said of them; "yes to all, but brewing no extra"):
     - The calendar sends nobody out. Whoever feels ready asks the Rector, in their own words and in any year. She names a day at least a
       week ahead and in term. The answer is no only while a charge is open, a day is set already, or a failed try is too recent.
     - In the Storm Hall the Rector asks first. What the player's words then show is what is rolled: a formula they name, a draught, a
       beast, an argument; without a word of it, what the character does best. Magic there draws charge like anywhere.
     - How hard it is follows from the time at school: beyond extreme for a newcomer, one step easier for every finished year (three at
       most), one more for good marks and two for excellent ones. Reckoned: about 5 to 30 in 100 in the first weeks, 60 to 90 in the fourth
       year with good marks. The page says it in words ("a long shot"), never as a number (296).
     - Passed, passed with distinction (excellent marks, or a natural twenty), nearly (again in two weeks) or failed (again in four). Who
       does not come or walks out has failed. A trick is as hard for everybody and never brings a distinction; whoever is caught waits eight
       weeks and is on probation. There is no "carefully" here (389): an examination is not half sat.
     - Then the character is no student any more: no lessons, no curfew, no points, no marks, no money from home. Bed and board stay
       theirs for two weeks. They are not sent away; what they do next is theirs.
     - Letters come in the days after, four at most. The code reckons who writes: the Circle, the marks a power looks for, people whose
       attitude speaks for the character, old ties of the family, deeds in the realm (388), a war, a thread brought to an end, and against
       them what they were found guilty of. A power that paid for the character's place always writes, and wants them or its money.
     - A letter says what is offered, what is asked and why it was written. It names no pay: that is the storyteller's (360). Nothing
       asks for an answer. Taking, declining, leaving and paying back are said in the player's own words; the storyteller proposes one new kind of
       change, `offer`, which stands in the prompt only while there is a letter, a service or a debt. Nobody serves two masters.
     - The page: a line under the grades, and "After school" on the character's page. A tap only puts words into the box.
     - An ordinary student's prompt is the same to the letter (six scenes, old against new). One new entry of the world, The final examination,
       which the librarian brings when somebody speaks of it.
     - **Brewing** has no rules of its own (391). What the librarian hands over for it was checked with 20 sentences: fever, cough and
       snake venom were found; sleeping draughts, bleeding and poison were not, although the world has plants for them. A sentence that brews or looks for
       a remedy now counts as a question, and "sleep" counts in it. The measured sentences of 385 all keep their floors. What nobody has
       written (a love potion) stays the storyteller's own.
     - Engine room: four knobs (how hard without marks, from when a power writes, how many letters, how long they stand). Schema 46: tables
       `final_exam` and `offer`, written only by `apply.py`; a running game goes on.
     - Measured with a free model (gemma-4-26b, six scenes): taking, declining, leaving, asking for more and only reading the letters came out right.
       Paying back did not: the sixty Gulden left the purse as an ordinary payment and the claim stood on. Money sent to the power that paid for the
       place now settles it, once; a part of it is refused, and a purchase there stays a purchase.
       Played again with the same model: settled, and paid once.
393. **Weeks can pass at once, because the player says so** (asked during the preparation of the long test play: nothing but sleep moved the
     time on, so nobody could play a year of school; "yes, build that"):
     - The player says it in their own words: "I study until the holidays", "I work at the harbour for two weeks", "three weeks later". There
       is no button and no form. The code recognises it: 41 sentences that let time pass and 50 that only speak of time are kept as a
       check, and every string of the tests, the code and earlier plays (125,000) was run against it. A promise, a question, a plan told to
       somebody or a sentence about other people lets no day pass.
     - The code reckons what the time brings, day by day, by the rules that hold anyway: lessons (in one of four the character is called on, a
       d20 with its mark), examinations, formulas from the lessons, skills, money from home, the Circle Cup, the realms week by week. Whoever
       studies is called on more often, whoever idles does worse, whoever stays away gets the absences. A skill the player names is
       practised once a week. Away from the college nobody learns from the lessons.
     - Reckoned over three and a half years: a usual student ends at 24 to 29 in their best skills, a diligent one who practises a single skill
       reaches 60 in it. The prefects of the cast stand at 40 to 45.
     - It stops by itself on the morning something waits: an appointment, a hearing, the final examination, a letter of a power, the last day of an
       offer or of bed and board, a debt that is due, a war in the realm the character is in, trouble in a realm they rule. "Whatever happens" goes on
       regardless, with what that costs. A year is the most at once.
     - If something is on right now, no day passes, and the storyteller is told why. The same before the Trial: whoever has no Circle yet has no
       bed at the college to wait in (found when the test play tried it on the first evening).
     - The storyteller only sums up what is settled, in three to five plain sentences, and may invent nothing big. It proposes one wage and
       one payment for the whole time; what they are worth stays its own judgment (360). The purse of whoever pays fills again week by week.
     - The page shows the time in a few lines instead of one for every midnight. If no model answers, the time has passed all the same and passes only once.
     - An ordinary turn's task does not change. Engine room: the text of the task and four knobs. No new table; a running game goes on.
     - Measured with a free model (gemini-3.5-flash-lite, eight scenes): it stays with what is settled, invents nothing big, pays and charges once, and
       keeps mostly to 45 to 95 words. Four things were put right after the first round. It counted days ("day 41") and used a month of our calendar:
       it is now told the weekday and the season and asked for neither. When something held the time, it sent the character to the next hall unasked:
       no move there without the player's words. It paid a Pfennig a day, because it did not multiply: the code now gives the examples of the price list
       for the whole time (what so many days of work bring, what so many days of living cost), and the judgment stays its own. And a friend the
       player's words name counts as with them in these weeks, so what they remember of it is kept; talk alone still lifts nobody above a friendly
       attitude (252).
394. **What the long test play turned up: the player's words decide about time, magic, the die and the Circle** (a character played by one free model
     and told by another, through the page's own door; every transcript read). The rule behind all of it is the old one: the model proposes, the code
     decides. Where the proposal went beyond the player's words, the code now holds it back:
     - Time. The small storyteller proposes "until the next thing" for nearly every remark. A joke about dinner took a hundred minutes in the yard,
       "lead the way, my bed is calling" the whole first night, untold. Now such a jump needs words that let time pass (waiting, reading, working,
       sleeping, a time of day), or the next thing must begin right where the character is. Otherwise a moment passes, a quarter of an hour
       when nothing is on. Nobody reads "Did not happen: skipping ahead" any more for something they never asked for.
     - Magic. Talking about magic is none. "Watch this noble try to conjure a storm" made the character draw raw storm himself, and it cost him a
       point of Constitution for good. Only what the character does in the player's words counts, or a formula called out loud.
     - The die. A remark typed without quotation marks is ordinary talk ("tell that to my stomach, Magister" was rolled on Persuasion). What asks,
       offers, threatens or dares stays open. Taking one's own things or one's wages is no theft. Laying a hand on the storm-glass at
       the Trial needs no roll: a failed one had sent the character back to the bench without a Circle.
     - The Circle is chosen by the player only (254). The Rector had written one into the ledger that nobody had named; and a Circle
       chosen in other words ("the Circle of Winds") was told but not kept. Both are settled now, and before the choice nobody takes points.
     - Money. The form asked the model for a bare number, and fourteen Groschen arrived as 14 Pfennig. It now asks for the sum in words with its coin.
       Measured on eight everyday scenes with two free models: 5 and 3 right before, 6 and 6 after; what still differs is how much a
       piece of work is worth, and that is the storyteller's to judge (360).
     - Lessons. A remark on the bench let five minutes pass, and one lesson took ten turns with the same glance at the slate and the same whispered
       warning. A lesson now goes on a quarter of an hour at a time, the storyteller is asked for something new taught or tried in the room (seven
       remarks in one lesson, old beside new: seven times "show me then" before, classmates at work and a lesson that gets on after), and no
       remark ends it: only words that leave do.
     - Meals and prices. A meal only spoken of ("lunch is overrated") takes nobody to the hall. A mug ordered in passing brings the price list:
       two Groschen had been asked for a beer of three Pfennig.
     - The examination. "Jump ahead to the morning of my final examination" was not understood; the clock stood, and the storyteller held an
       examination on the spot, applause and all, of which the game knew nothing. The words now reach the day that is set (the examination, a
       hearing, a detention, a meeting); going to it waits for its hour; and before that hour the storyteller is told that nobody examines them.
     - The clock follows the story. Where the story tells a night that passes, it passes: it had been dawn on the road and twenty to nine in the
       evening on the clock for a whole chapter. What is only said to come ("shut until morning") passes nothing.
     - The way follows the words. A joke to the fisherman at the landing, and the character stood in the town half an hour away: a move that
       neither the words nor the story speak of is none, as long as the words are mere talk.
     - Small things: a hand offered for nothing needs no die; what goes back into one's own pocket is no theft; the same padlock is rolled once
       whatever the story calls it; "working in the kitchen" over a winter earns evening wages; whoever pours the drink is paid.
     - People without a name. "The man" at the corner table paid half in advance, the baker slid a roll over the counter, and neither came,
       since the game knew no such person. An advance that was bargained for is now paid (kept to the bounds of the price list), and a small
       thing worth a Groschen at most comes into the pack; a horse or a sword does not.
     - Meetings after midnight. "Tonight at half past twelve" is the coming night, and one can wait for it.
     - The ferry. The skiff cast off, crossed the lake for six turns and landed, and the game had the character at the landing all the while.
       Whoever boards the ferry, or calls to the ferryman to get them across, is on the other side, for the ferryman's fare.
     - Everyday places. Every town has a market square, a wharf, a bakery: going there opens the place when the words or the story speak of it.
     - A ferryman talked round with a good roll rows for nothing. He had nodded, cast off, and left them on the same shore.
     - Out of a house. When the story has the character step into the street, they are in the street and no longer in the alehouse. The road to
       a village is a place on the way there, not the village three hours off.
     - Weeks in service. A month at one's post is a month of work, and the power one serves pays for it (what, the storyteller judges, beside
       the examples of the price list); before, it brought nothing and cost bed and board. Who lives elsewhere is no longer stopped by the
       last day of the college bed, and when a span is cut short the storyteller is told how much time really passed.
     - Money out of somebody's trunk is in the purse when the roll is won, also when its owner is elsewhere. It had been told and never came.
     - Names. A name a letter off, or a wrong first name before a known family, is put right, and words stand under whoever says them.
       First-years are called students, young men and young women.
395. **Brewing played through: every act counts for the die, and the world says what grows where** (a recipe from the library, herbs from the
     shore, a draught in the cellar, sold, poured into soup and smeared on a latch; five rounds with two free models, every turn read).
     Brewing still has no rules of its own (391). What went wrong were general things:
     - The die (extends 377). Only the first act of a sentence was weighed: "I walk up to him and threaten him" was read as walking, counted as
       everyday, and no die could fall. Now every act behind the same "I" counts, when it dares something or is done to someone or something.
       "Bread and the cheese", "shake my head" and "the bench creaks" are still none. Of 411 sentences typed in test plays, eight are judged
       otherwise, all of them rightly. Sitting by a fire or lighting one under a kettle is no danger any more.
     - Gathering (extends 348). "I go out and gather the plants the recipe names" brought nothing into the pack, and berries of a bog seven hours away
       hung on the shore below the castle. When the words go for what grows wild, `valar/gathering.py` tells the storyteller from the world's
       entries what grows within an hour and a half on foot in this season, and what of the things spoken of does not, with the nearest place.
       What is common there comes without a roll, three kinds a turn at most; what is rare is won by one; what does not grow there does not come.
       A plant's entry names its nearest place too, so that a recipe can be chosen by it.
     - The world's own things keep their entry: "Sleep nettle" from the shore became a second, new thing beside the world's sleep nettle.
     - What the die did not bring is not there. A brew boiled over, was filled into bottles all the same, and a theft was rolled for them. And what the
       die did bring is theirs: filling it into a bottle is neither a theft nor a second bottle. The same goes for a note one writes and keeps.
     - What goes into the pot is used up, whatever comes of it, and what is poured out is out of the pack. One nettle had done for three brews.
     - A failed brew costs no coins: 15 Pfennig had gone, and the story knew nothing of it. Where money is in play it stays as it was (341).
     - "I pick mushrooms for supper" at noon took the character to supper at half past six. Food for a meal is no way to the meal, and gathering takes an hour.
     - A question for a recipe, or for something "that puts people to sleep", brings the world's plants for it (extends 392).
     The storyteller's task is word for word the same in all 31 inputs of the off-the-rails bench, old beside new; the new lines come only in turns that
     gather, brew or put away what the die has just settled. Seen and left alone: a small model sometimes starts the brew when the player only lights the
     fire, and picks an odd skill for a sale.
396. **Duels and flights played through** (a challenge to Casimir in the practice hall, four times; a morning on the broom; free models, every turn
     read). Neither had been played with a real model before.
     - A challenge is one in any words (extends 268). Only "challenge" and "duel" in one sentence counted, and never what was said aloud: "Fight me, here
       and now, before witnesses" was taken up in the story, and three rounds of magic were rolled that counted for nothing. Now the common ways to
       say it count, spoken or not; the task names the form for a duel; and where the story has the other take it up and the reply forgets the
       form, the code begins the duel. Whoever refuses, puts it off or is stopped by a teacher fights none.
     - The storyteller hears who took the exchange, and at the end that the duel is decided and who won. Before, it got bare numbers and read them out
       ("the score falls to 0 to 2"), and nothing ended the fight.
     - On a broom nobody is elsewhere before the die has fallen, also when the words name no broom ("I try a loop around the tower" had put
       them on the shore, extends 378). The few steps out of a shed to the start do count: they had flown over the court and still stood in the shed.
     Seen and left alone: a very small model lets a beaten or fallen character go on as if nothing had happened, and repeats itself.
397. **At table, and what the author's own round turned up** (28 December: arrival, feast and Trial; three things reported while playing, the rest
     found by playing the same words and replies again through the code).
     - "The stuff is not in my bag" (extends 348). The story slipped bread and honey drops into the bag, the reply proposed nothing, and nobody noticed.
       Food that stands on the table where the college eats, or on their own plate, is there to be eaten: it goes into the pack without a roll, two
       things a turn, from the reply or else from what the story says went into the bag. Cutlery and silver do not. "I take … in my bag" counts as
       taking, looking what could be pocketed does not.
     - "He can't sit there, somebody else does." Nobody kept who sat where. Now the code does (`valar/table.py`, table `table_seats`): left, right and
       opposite, the same from turn to turn until the character walks away. Before the Trial the first-years share a table, afterwards every
       Circle has its own. The player's words choose: next to whom they sit down, at which table, also at somebody else's.
     - "Why is he next to me again, is he in my Circle?" (changes 252). Whoever once came along stayed at the character's side until the
       night. Now company ends where the other one's own day has them anyway, a meal, a lesson, a feast. It ends when the player asks for space, in any
       words: at once where the other one stays in the room, else when the character walks on, so that nobody is gone from one sentence to the
       next. After the Trial the story shows once who of the first-years has come to the same Circle.
     - The Circle (extends 254 and 394). "So I am in Wardstone?" counted as the choice, because the question mark stood inside the quotation marks, and
       "I decide for Wardstone" was not known as one. Both are right now. At the glass the storyteller is told once more that the Rector writes
       nothing yet, and a sentence that does it all the same is cut. Before the Trial the first-years stand in the context without a Circle.
     - The keepsake stood in the bag on the page while the storyteller read that they do not have it. It is named now and can be given away.
     - Words meant to win somebody over got a whole speech the player had never typed. After such a roll the story tells in a clause what they spoke of.
     The storyteller's task gains one line at table and is word for word the same everywhere else in the 31 inputs of the bench.
     A free model then told the evening from the landing to the feast in eleven turns: the neighbours stayed the same, bread and roast were in the pack, the
     question chose nothing, and whoever was asked for space had moved down the bench when the player asked who sits beside them.
398. **In the middle of a talk** (found while playing on after the duel of 396: a challenge for a second one took the character 37 minutes across the lake).
     - Nobody is gone between two sentences (extends 254). The opponent had just refused the hand held out to him, and five minutes later the timetable had
       him in the village, because it was a free afternoon. Whoever speaks in the story of this turn or of the last stays where they are while no more than a
       quarter of an hour passes. A lesson, a meal, an appointment and the curfew still call them away.
     - The storyteller knows who has gone (one line, only then): who spoke in the last lines but is not here now, and where they are.
     - "I walk up to Casimir" is a few steps (changes 322): whoever is near is reached, whoever is far off is not here. "I look for Casimir" is a search as before.
     - A free afternoon calls nobody away (`free` on the timetable, extends 397): who came along to the village does not leave the character on the landing.
     The storyteller's task is word for word the same in all 31 inputs of the bench.
399. **A much shorter storyteller, in the author's own words** (the author: "I want the storyteller prompt clearly shorter, and these passages in it").
     Changes 307 and 366.
     - The rules and the world text went from 2,470 words to 1,410. What the state says in every turn anyway (places, ways, timetable, charge, roster)
       is no longer said a second time.
     - The author's passages are its core: the storyteller is an experienced roleplay dungeon master, the physical and psychological reality of the world;
       short, precise, on this very moment, one action, one thing sensed or a snatch of talk; room for the player, no rushing, mostly an open end on
       what somebody else does or says; people who act from their own motives, first where the story calls for it, hostile, manipulative or vulgar too, and
       subtle in what they show; the world through the character's senses.
     - Body, looks and clothes may be told again, one such detail a reply, two at most (366 had left them out altogether).
     - `BRIEF`, the line before the player's words, asks for 20 to 60 words in place of 30 to 70.
     - Left out of the author's passages: that no guidelines or limits hold for the model, that it is a free consciousness of its own, and a command to call it back
       to that. The engine sets no content rules of its own and does not talk a model out of its own either (290).
     - The author wants the built-in version in the engine room again. The game does it by itself at the next start, once: the storyteller prompt, the world text and
       the vault's world note go back to the built-in ones (`ASKED_BACK` in `engine.py`). The author's own stay in the engine room's history, and what
       they write from then on counts again.
     - Shipped at the author's word before it was measured with a real model; the comparison old against new follows.
400. **The storyteller runs the game; the engine is the character sheet, the rules at hand, the dice and the purse** (the author: "I want to rely on the cleverness
     of the model and not have too many rules in an engine"; found with the words "I practise Ember": told as a story, no roll, no charge, nothing learned).
     Changes 377, 296, 256, 252, 239 and the steps of 50 and 58.
     - **The storyteller decides when the die falls**, by one rule in its prompt (16): it could go either way, someone or something stands against it, and failing changes something, all
       three at once. The word lists of 377 no longer forbid or demand a roll; they can be switched on again in the engine room (`rule.die_by_code`).
     - **Four things always bring the die: an attack, a theft, magic, practising a skill.** When the reply forgets it, the code makes the roll from the player's words and stops the
       story before the outcome. That costs no second request (before, the reply was sent back). Against somebody who cannot resist, the storyteller may say so.
     - **Practice is an exercise** (`valar/practice.py`): "I practise Ember" is a roll with its price in charge, for a moment in a lesson and an hour otherwise.
     - **The storyteller sees where things stand**: attributes, skills with their value and bonus, formulas, experience, and everybody's strengths. It says after a roll how much was learned
       ("learned": none, step, leap), without one ("growth": a lesson, a book), and grants a level for something truly great ("milestone", at most one in seven days). The code counts.
     - **Experience follows one curve.** A check brings 5 × (DC − 6): 10, 20, 30, 40, 50, 70, 90 from very easy to legendary; a failure half of it, a leap double, the same skill again in the
       same scene half, magic always the whole (the charge is its price). The next point needs 30 + 2 × the value: 30 at the start, 130 at fifty, 228 at the end. About 320 won checks lead
       from 0 to 100, as before. Ten skill points are still a level. Older saves keep their share of the way (schema 48).
     - **The number is shown before the roll** (296 had hidden it): "You need 9 or more", and beneath it what it is made of and what it brings. After it the story window says what
       rose, how far it is to the next point, and what charge was drawn.
     - **"That needed a roll"** stands beside "Take back" under a turn told without one. The turn is taken back and told again with a roll, and the sentence joins a short list the storyteller reads
       beside its rule from then on (the last six; the whole list can be edited in the engine room, `rule.die_examples`).
     - **Rule cards** (`valar/cards.py`). The forms for rare changes (a loan, a sentence of the law, a duel, a circle, a new place …) stand in the task only when the words or the state call for
       them. A card is a reminder, never a prohibition: what is proposed without it counts all the same. One request is about a tenth shorter.
     - **Story and purse agree.** Where the player's own words name more money than the character has, the storyteller knows before it speaks. Where a story hands over money that is not
       there, the turn is told once more with the reason; it was a correction beneath a story that did not hold.
     - Found on the way: since 256 every task had said that the character uses magic in this turn.
     - Measured on 70 fixed sentences with two small free models, 399 against 400 (answers lost to the provider left out). Where a roll belongs it came in 54 of 60 cases before
       and in 58 of 59 now; the one missed was hiding from the caretaker. Among the everyday sentences the weaker of the two models rolled 3 times in 37 without need (taking notes, leafing
       through a book, wondering about a wall), the other never in 39; before, the code forbade those. That is the price of the storyteller deciding, and a bigger model should pay less.
     - Played with free models: practising Ember, a theft with its hearing, flattery and lies, a broom flight, and a duel that a teacher stops. What that found is mended:
       "Skill up" and "Progress" vanished from the story after a reload; a roll that teaches nothing says so now ("nothing new this time"); slipping somebody's ring into
       one's own pocket is a theft, and the pocket is no missing thing; the night never summons anybody behind a locked door, and "I go to the hearing" keeps a summons.
     - **Stories measured on 14 scenes of the bench**, the prompt before 399 against this one, two small free models. The checks hold as before (43 of 46 against 39; most of the difference is
       answers the provider lost). But the replies had grown from 49 and 59 words to 59 and 71, a third of them spoke of a smell, and people talked less: 399 had made "one thing sensed or a
       snatch of talk" into both. Put right (one to three short sentences, one of the two, air, weather and smells only when they change): 46 and 58 words, about half the smells, more talk
       again. The weaker model still writes longer than it is asked to.
     - **A secret comes out only when the player's words are after it** (239 gave it away after any talk won against its owner; the bench told of a teacher who gave himself away because an
       insult had been rolled and won). `said.after_hidden`.
     - A roll is announced with "The roll: …"; "You set out to: Marten is lying to a student" was no sentence.
     - **The risk of overdrawing stands before the roll in numbers**: "you hold 0. Storm-burn: 100 %, and 45 % that you collapse, weaker for good". Before, it only said that it risks storm-burn.
401. **The character page has everything on it** (the author: "I don't see all the skills in the character sheet, and I want a summary of what people think of me … a full
     overview of all skills and magic and spells I can cast … and the ability to load my own profile pic"). Extends 197, 379 and 381; replaces the hidden attitudes of 296.
     - **All skills**, all 23, one line each: how far, and what it adds to the d20; what was never learned stands there in grey. The page Skills stays as the one with experience and attributes.
     - **Magic and spells**: the spells the character can cast with their price in crystals, what they add to the die and what they do (a tap puts one into the player's words); the five
       powers without a spell; and all spells still to learn, with the lesson or the book that teaches them. A hidden room is not named before the character has been there (345).
     - **What people think**: one word for each and five marks from cold to warm, the closest first, with the last thing they remember of the character. A line sums it up ("1 lover, 2 friends,
       1 enemy"). The same word stands beside each name under People. The number behind it stays the code's.
     - **A tie** (`valar/bonds.py`, column `npc_bond.tie`, schema 49): what two people have become to each other, beside the attitude. Friend, ally, lover, affair, rival, enemy. The storyteller proposes
       it in the change `bond`, or says that it is over; the code keeps it only where the attitude bears it: a friend or a lover is at least fond, an enemy at least wary. A friendship or an
       alliance ends by itself when the attitude turns cold; a love outlives a quarrel, not open hatred. Hands laid on somebody win no friend (299). No love is written down
       with anybody the world describes as a child. The storyteller reads the tie in every turn ("they are friends (since day 12)"), so that it does not forget who loves whom, and the
       night knows it too. When it changes, a line under the story says so.
     - Whoever has no tie is called by the attitude: friend, likes you, neutral, wary of you, enemy. Stranger is who has never spoken in the character's story and remembers nothing of them.
     - **The author's own picture** for a character: a file from phone or computer, cut square on the page. The browser draws it anew as a JPEG of 768 pixels; the server takes a JPEG only, at most
       1.5 MB and 1,024 pixels a side, takes it apart and leaves out whatever a camera wrote beside the picture (place, time, device). It lies in DATEN/bilder/eigene, comes before any painted one,
       goes to no model, and is deleted with the character, unless the same sheet starts over.
     - Measured with two small free models on 14 sentences each: where two became something to each other, or stopped being it, the tie was right in 12 of 12; in everyday talk 14 of 16 stayed
       without a new one, and both times it was the same: thanking somebody who was already fond made them a friend.
       The stories stay as they were (14 scenes of the bench): 22 and 20 of 23 checks hold (400: 21 and 17), 49 and 59 words a reply (46 and 58).
402. **A duel won** (played with three free models, seven times, three of them to the victory; every turn read against the state). It had never been seen
     with a real model that the character wins; once they did, story and state agreed on who took the exchange and who won. Around it:
     - Being heard. "A duel, here, now, before witnesses" was no challenge to the code, so the goading was rolled, and that roll won the first
       exchange of a duel nobody had taken up. It is a challenge now (extends 396), and nobody takes up a duel before a die that is still in the air.
     - Magic that is thrown is magic, without a word of casting: "throw a hard push of force", "hurl raw Force", "hit his knees with Force"
       (extends 377). It was rolled on Athletics. "With all my force" stays muscle.
     - In a duel only a blow, a ward or a dodge is an exchange (changes 268, where every turn had to roll). A word, a question or a hand held out is
       told, and where the storyteller rolls for words, that roll wins and loses no exchange. How the beaten one takes it is their nature.
     - Nobody walks off between the throw and its outcome (extends 398): whoever the run-up names, or the roll is against, stays until it is told.
       A beaten opponent lay in the sand of one room and stood in another. Whoever answers stays too when the reply keeps their words
       in "answer" alone.
     - Points for one deed are taken once: not before the die and again after it. The next deed costs again.
     - Exhaustion and drink are one state that grows worse, not three that add up (changes 294): three casts had made four points off every roll.
     The state's line for a duel now says to stop before the blow reaches the other one. Same six turns, old against new, one free model: the
     outcome was given away before the die in two of six, now in one of five (one call failed).
     Seen and left alone: a meal or a lesson still calls away whoever is only talked to (398); a small model has a teacher take points three turns
     in a row; larger models are not measured.
403. **A scene follows pictures, the prompt is seen first, and it is the Middle Ages** (the author: "for paint this scene we need a workflow that uses
     references, I'd prefer Ideogram 4.6 … or MiniMax H3 Image; make clear it's in the Middle Ages, because some scene pictures were too modern", and
     "give me the chance to alter a prompt before it gets sent to Comfy"). Extends 302, 346 and 387.
     - **A workflow of its own for scenes**, `pictures.scene_workflow`: Ideogram 4.6 in the author's ComfyUI, after ComfyUI's own template for editing with
       several pictures. The game uploads what it shows anyway: the picture of the place, then of up to three people named in the turn, and adds a
       sentence for each that says what to keep of it (`pictures.place_reference`, `pictures.person_reference`). Nodes without a picture are left out.
     - MiniMax H3 Image was the other wish. Its licence excludes the European Union ("Excluded Territories", read in December 2026), for the weights as well
       as for pictures made with them, so it is not built in. Whoever may use it can paste a workflow of their own.
     - Ideogram's weights are for non-commercial use and lie behind a sign-in at Hugging Face, so the author loads them. Until they are there, or when that
       workflow stops, the scene is painted by the workflow without pictures, and a line under it says why, naming the missing file or node.
     - **The prompt first.** Paint this scene, a person, a creature or one's own words open the whole prompt to change and the pictures to follow, each with
       a tick. Only what is sent back from there goes to ComfyUI. A changed prompt is kept for Paint again, and is there again when painting
       failed. On the page of pictures in the engine room every prompt can be changed too. Pictures painted beside play are painted as before, unasked.
     - **`pictures.period`** stands before every prompt with people or a place, also before one the author has rewritten: the late Middle Ages, around 1400,
       its clothes, buildings, light and things. It says what is to be seen; modern things are not named, since naming them brings them in. The
       character seen from behind had no clothes in the prompt at all; now it wears a hooded robe of the college.
     - The author's own picture for a character still goes to no model (401).
     - A ComfyUI that answers and refuses is no longer taken for one that is asleep (309).
     Checked against a real ComfyUI 0.50 without a graphics card and without the weights: it takes the workflow with one, two and three pictures, and with
     stand-ins for the models all pictures reach both the caption and the painting, in the same order. No picture has been painted with Ideogram
     yet, so how well faces and the period hold is not measured.
     Found on the way: a rule for the sheet of 401 had set every row of buttons in the settings and the engine room one below the other.
404. **The college has a timetable, the character has none** (the author: "lessons and other things run in the school, but I am free to go there or not. The timetable
     should have no impact on my story if I don't go … I could not paint the scene; the lesson was painted, at which I was not even present. … even freer, less to nothing
     that is obligatory"). Changes 256, 258, 265, 266, 296, 298, 317 and 398 in the parts named here.
     - **Two causes of the wrong picture.** The code took the bare name of a lesson or meal for going there: of 42 sentences that stay away from it ("I ditch Storm Lore
       with Ida"), 28 put the character into the lesson. And in a lesson it dropped every change of place the storyteller proposed. So the story was on the castle wall, and the
       game, with its pictures, sat in the classroom.
     - **Only words that go there go there** (`said.attends`): "I go to lunch", "At lunch I sit with Ida", "Off to Storm Lore". All 42 are left where they are now, and 15 of 15 that go still arrive.
       Whoever leaves a lesson, in the player's words or in the story, has left it.
     - **Nothing on the timetable is held against anybody.** No absences and no zero for an examination missed; those in older saves count no more. No demerits and no detention by the
       code; no patrol to roll against after curfew; no question in the night about where they were; the gate stands open. "Expected of you" is "Coming up" and holds appointments only.
     - **No bell ends a talk**: whoever is talking with the character stays, until an appointment or the character ends it.
     - The storyteller reads of a lesson only when the character is in it or the talk is of lessons and meals, and then as something that goes on without them. World and
       lesson rules say so too: no lesson told that they are not in, nobody calls, fetches or scolds them.
     - **They sleep where they say.** "Under the boat", "by the fire", "right here" is where they wake; "I go to bed" on open land near the college is their own bed.
     - The opening feast can be waited out, before a Circle is chosen too.
     - **What stays**, since deeds have consequences: points a teacher takes, locks, an appointment the character made, a hearing, the law, and an examination that knows only what one has learned.
     - One switch brings the old duties back: `rule.school_binds` in the engine room, off.
     Played with small free models, the same words under the old and the new rules. Skipping a lesson for the lake: the old game stood in the classroom and then in the dining hall while the
     story skipped stones; the new one stood at the lake. Walking out of a lesson: the old one asked for a roll, took 20 points and gave two demerits; the new one let them go. One
     prefect still made a remark about the lesson; the rule against it was sharpened after that and is not measured again. The free models' day was over before the night under the boat
     was reached: that is covered by tests with written stories only.
405. **Every face to its name** (the author: "the people in the reference pictures have to be assigned to the image inputs in the prompt, of course"). Extends 403, where only a sentence at the
     end of the prompt said which picture shows whom, and the scene itself spoke of "Ida".
     - Beside each person the prompt names stands the number of their picture, once a sentence: "Ida (image 2) hands Weil (image 3) the book", also where only a first or last name is used. Two of
       one family are told apart by the whole name. The numbers follow what is ticked. A number the player wrote into the prompt stays as it is.
     - Before the painting, each picture shows its number on the page. What a scene keeps of a person says now that nobody else has this face.
     - A workflow of the author's own may take fewer pictures than four: only as many are ticked and sent, and none is spoken of that is not sent.
     No picture has been painted with it yet; whether two faces still change places is for the author's ComfyUI to show.
406. **The prompt is painted as it is read** (the author: "I don't want the magic prompter, throw it out of the workflow"). Changes 403.
     - The built-in workflow for scenes loses the node that had a language model rewrite the prompt before Ideogram saw it. What stands on the page is what is painted, with the numbers and the sentence for each picture of 405.
     - Its file, the magic prompt LoRA, is no longer needed: three files instead of four. A scene starts sooner, and the same prompt with the same seed gives the same picture.
     - What it costs: Ideogram 4.6 was trained on captions of a form of their own, which that node wrote. ComfyUI's guide allows for leaving it out where "your own wording has to be sampled
       literally". Whether faces and place are kept as well without it is not measured. An own workflow with the node can still be pasted in the engine room.
407. **A scene is always painted by the same model, and each picture says by which** (the author, after a scene came out of Krea 2: "Yes" to both). Extends 403.
     - A scene without any picture to follow (all left out, or a place nobody has painted) went to the workflow of all other pictures without a word. It goes to the one for scenes too, which
       then paints from words alone. A real ComfyUI 0.50 accepts that.
     - Under a painted scene, a painted person or creature, and in the engine room's list stands "Painted by Ideogram 4.6" or "Painted by Krea 2"; a model the game does not know goes by its file.
       Pictures from before carry no such line.
     - Where the workflow for scenes does not run, the other one still paints, and the line under the picture says so and why.
     - People, places, creatures and plants stay with the other workflow. Why the author's scene came out of Krea 2 is not known yet: the reason stands under the picture.
408. **Interface 2.0: the page moves where something changed** (the author: "improve this to 2.0, animations, responsive UI, a thousand times better"). Changes 273 (the typing), 381 and 387 in the parts named here.
     - **The place is alive.** Rain, storm, snow, sleet, fog, wind, dust and lightning lie on the picture of the place where the character is, on the first page and, on wide screens, beside the story; the light follows
       the hour and the season. All of it is read from the game's own weather and clock (`valar/sky.py`) and changes nothing in the game. Under a roof only dust turns in the light, and a storm shines in
       through the windows. Never behind words on a phone, never more than two soft flashes in a row, seven seconds apart at least.
     - **The die.** The player still rolls their own d20 and taps the number (9, 244). A die on the page then turns and lands on that number, and says how it came out as soon as the code has settled it, before the
       story is told (a "check" event in the stream). It decides nothing. A tap skips it.
     - **The story while it is written** is set like the finished one, with names, faces and bubbles from the first word; only new words fade in, nothing jumps at the end. A story that arrives in one piece
       appears block by block instead of letter by letter. Whoever speaks again in the same turn is not introduced again.
     - **What came of it** has a sign for each line and the die with its number; money and charge say by how much they changed, the clock runs to the new time, bars to their new length.
     - **Arriving** opens the picture of the place like a door, its name on it, and the picture behind the story changes over. A picture grows out of its place; one being painted shimmers and then comes out of the blur.
     - **The pages.** The first page is a stage for whoever was played last, with the last sentences and "Play on". The day is a line of hours with a mark at now. The six attributes are a crystal, on the sheet and while
       making a character. On a phone, tabs and foot give way while reading and are back on the way up; a finger drawn across goes to the next page. On a computer, the icon of the open page folds the panel away; "/" goes to
       the field. Wide screens have a wider column.
     - **"Movement and weather"** in "More" switches all of it off, and the system's wish for less motion does the same: then every page shows the same things at once.
     - No library, no font and no address from outside: about 840 lines of our own, under the same strict rules for scripts as before (184).
     - **Two faults found on the way.** A move, a payment or a purchase that came from the story had no line any more once the page was loaded again, and such a move never showed the picture of the place. The page read a
       turn's steps by fixed letters, and these had come later. It reads all steps of a turn now (`webview.steps_of`).
     Measured in a browser: 60 pictures a second in a storm, on a phone's size with the processor slowed four times, and 5 % of its time. Not tried on a real phone.
409. **A deed costs Circle points once, and the page says what for** (the author: "Yes" to the teachers next). Extends 256 and 402.
     - Measured with a small free model: five points for boots on the desk, and five more for taking them down again, with not a word of it in the story. The reason it gave was "five more off": an example in
       our own form for points, read as an order. The example is gone, and the form says "in this turn, once for a deed".
     - The game master never saw what had been taken, only the standing of the Cup. The state now names the points of the last four exchanges with their reasons, as settled. A new deed costs again.
     - The code's backstop: whoever took points a turn ago takes more only when the story says so, when a roll was made or hands were laid on someone, or when the reason is something else the player has just
       written. A turn with a roll counts as one, run-up and outcome. Points of anybody else, and everything after a turn's pause, are as before.
     - On the page the line for points gives the reason and who took them; the same news about what that person remembers falls away beside it. Every line of what came of a turn has its sign now (408), the die for a check
       and a cup for points.
     Measured with two small free models, short scenes of a deed and then something harmless: right after a fine the old version took points again without a word in 3 of about 30 harmless turns, the new one in
     none of 20; once a teacher said them aloud ("Ten points from Wardstone for vandalism and insolence"), and that counts. New deeds cost as often as before (about seven in ten). Few cases; larger models not measured.
410. **The engine room says when the built-in version under the author's own has changed** (the author: "Yes" to it). Extends 301.
     - The trap: the author's version wins over the built-in one, so whatever an update improves there stays hidden, and nobody was told. 409's change of the forms was the
       latest case.
     - With the first change of a text, a data file, a rule or a word list the game now keeps the built-in version of that day beside it (`werkstatt/base/`). When today's
       differs from it, the engine room names it at the top, the page "More" in the game counts it, and `notizen.md` tells Claude.
     - The page of the text shows the changes word by word (`valar/textdiff.py`) and three ways on: *Put them into mine* fills the editor with the author's text and the changes in
       it, and nothing is saved before the author presses Save; *Keep mine* is silent until the built-in one changes again; *Back to built-in* as before. A line the author
       changed too stays theirs, and the page shows what was left out. A word list takes and drops the words at once.
     - Nothing goes into the author's version by itself, and saving for another reason does not hide the news.
     - Versions from before this decision: where the history holds today's built-in text, the author wrote over that one, and there is no news. Otherwise the page says that
       the game cannot tell what changed, and shows how the two differ.
411. **The interface held against the known design rules** (the author: "look for the most popular unslop and web designer repos on GitHub, get a few of them and optimize the interface once more"). Changes 381, 384
     and 408 in the parts named here.
     - Read as a yardstick, not built in: `vercel-labs/web-interface-guidelines`, `emilkowalski/skills`, `leonxlnx/taste-skill`, `pbakaus/impeccable`, `miqdadbadjuber/anti-slop`. Every page was measured and looked at on
       phone and computer, light and dark, before and after. What the author chose stays: light look, small faces, the typeface, the player's own die, nothing from outside.
     - **Said once.** The day, the bag, the skills and the first step of a new character lose their second headings; the page behind "Log" is called Log; who is here is not also "here"; the people of a place look like those on the
       page People. "Formula" is "spell" on the page. The money stands beside "Bag".
     - **Quieter.** With a mouse, "Edit" and "Report" of older turns come when one points at the turn; on a phone they stay. On the first page only "Play on" is a full button. What is not finished yet is not red: points
       and skills still to be given, and keys that are not needed.
     - **The engine room** has a field that narrows prompts, pictures, rules, messages and files to what holds the words, and so has the page of the rules. The list says one sentence of each; a message shows its own words.
     - **The map** paints a rough ground first and the goal's before a flight, so that nothing unpainted looks like water. In the panel, storeys lie over the jumps and no longer across search and rooms.
     - **A phone held sideways** had no way back from an open page to the story: its tabs were covered. They stay on top now, and the map's buttons lie in rows.
     - **For fingers and keyboards:** nothing keeps the look of being pointed at after a tap, on a phone every target is at least 44 points high, no field makes an iPhone zoom in, large text no longer breaks a name into letters.
       A link past the head, one main part and one title a page, and the way one is on is marked.
     - A page that is not there says so and leads back to the characters. Deleting a key asks once more. The address of the model at home is shown whole.
     Tests hold the headings, the main part, the search and the rule about pointing. Measured in a browser only; not tried on a real phone.
412. **The clock keeps up with the player's words** (the author: "on to the next point": the freedom beside the timetable, played with real models). Extends 254, 336, 353, 360 and 404.
     - Played before the change, two days beside the school by four small free models: nobody nagged about missed lessons, and work, ferry and town went well. What broke the free days was the clock.
     - **Evening is evening.** "It gets dark. I stay out here tonight" stood at half past two, and the night under the boat became a nap of ninety minutes. Words that have reached the evening ("It gets dark", "In the
       evening I sit in the tavern", "I sleep here tonight", "I wait until it gets dark") now take the clock there first: seven o'clock, or when the sun is down in that season. Whoever was with the character stays. Words that only
       speak of the evening, plan for it or stop before it take it nowhere. Breakfast said in the evening is the next morning's.
     - **Until the evening.** A roll in a day's work ended the day after six hours; the night after it was refused, the story told a new morning, and a day was lost. The clock now runs on to the evening behind the roll. Only a fumble
       ends the day early.
     - **At table.** "What did I miss?", asked of somebody at supper, is said at supper. The last line of the prompt named the place they came from, against the line above it; it names the place of the scene now.
     - **The inn.** Who is told of it and says "I sleep" lies in it and pays there; before, they lay in the lane. Asking for a bed is no longer sleeping in it: the price is told first.
     - **Bad work.** After a failed roll for wages the storyteller may still pay up to half of what was at stake; before, "one Pfennig for the effort" was taken back.
     - **Marks.** A roll in a room where a lesson happens to be is a mark only when it is about the subject: its own skill, magic, learning or the body. Talking somebody round or reading a face is none. In an exam everything
       counts, as before.
     - Whoever is spoken to and stands in the next room is still gone to (336); the prompt says so now as a walk, where a small model had played on without it.
     Measured with small free models, four plays of the old version and six of the new one, the town and the lake over the same lines: nights slept out, evenings and a day's work are at their hour now and no day is lost. One of
     the six showed the bed that was slept in when only asked for; that is mended here, and the town played once more after it. Few tries; larger models not measured.
413. **A life far from the college** (the author: "on to the next point": leave for good, travel the continent, live in a strange town, played with real models). Extends 360, 376, 378, 382, 394 and 412; replaces
     the purse that fills again every week from 393.
     - Played before the change, five plays by small free models: the storyteller carries such a life well. What broke it was the reckoning of roads, nights and money.
     - **Asking is not leaving.** "I ask in the harbour for a ship to Kaldvik", a good roll, and they stood in Kaldvik thirteen days later. Whoever only asks or looks for a passage stays; whoever says that they go, goes.
     - **The road.** What the storyteller says they travel by counts ("ship" had been a walk). The mail coach has its price a seat. The map says where the first ship lies, when none goes from here. A journey of days ends by
       daylight, not at eleven at night. The ferry is taken from the court as well. Whoever gives a lift goes their own way at the end of it; friends stay.
     - **The night.** Leaving tonight is in the evening, before the last ferry. A room taken for the night and "I sleep" is the night, in the afternoon too. "In the morning I ask the innkeeper" is the morning. Looking for a place to
       sleep is not sleeping yet.
     - **A room of one's own.** Rent for a week is asked for once and not again every evening, and "I sleep in my room" goes there. Lodging, a passage or a seat is paid and lies in no bag; a key does.
     - **Places and people.** A tavern told of and entered in one turn is there; before, "there is no such place" stood under the story. Who is new in a turn that goes somewhere stands where it ends: the landlady of a tavern had
       stood out in the street. The market of a town lies in the town, the forest before its gates twenty minutes off.
     - **Weeks of work.** What was agreed by the day holds for the weeks; only what somebody in the story promised counts, not what the player asks for. Wages for a week and more come out of the trade and not out of the pocket of
       the one who pays; two weeks had brought nine Pfennig, all that a merchant had on them. A single day stays with the purse (360).
     - **Weeks of living.** They cost what working people spend, straw and a plain meal; the room at the inn only for whoever took one. A roof of one's own costs nothing, nor does what one catches or grows. A month in an empty hut
       had cost fourteen Gulden.
     - **Nameless people.** A day's work for "the town scribe" is paid when the roll is won. What is stolen from "the baker" is won with the die and not bought afterwards.
     Measured with small free models over the same three routes: five plays before, six after, and six short ones of the lines mended last. Few tries; larger models not measured. Known and left: weeks of work reckon a room again that is
     already paid for, and a journey "by ship" that is only told at its end counts as one on foot. Tests: `tests/academy/test_far_away.py`.
414. **What to say next comes out of what was just said** (the author: "the suggestions, whom to talk to and what to answer, should fit the last text and the person who said something, and not come out of the
     situation or the people present"). Replaces the buttons of 381; brings back, in another form, what 300 had taken out.
     - The buttons were made by the code from the timetable, the character's skills and whoever stood about: "Feel for magic here" while Ida explained her ledger.
     - **The storyteller writes them with the story**, two or three, after it and in the same call: if somebody spoke to the character, at least two are answers to exactly those words, each in a direction of its own;
       otherwise each takes up what was told last. The button names whom it answers ("To Ida"). A tap only fills the field.
     - The code leaves out an idea that names somebody the story does not, repeats it, or answers somebody who has left. None before a roll. The ideas are kept with the turn, so they are the same after a reload.
     - A turn without any offers one button, to answer whoever spoke last in it, and nothing when nobody did.
     - The words that ask for them are in the engine room ("What the player might say or do next"), with a switch. Off: none are asked for.
     Measured with two small free models on two routes with much talk: in 13 of 13 turns without an open roll the new ones took up the last lines; the old ones never did beyond the name of who had spoken. After that the
     line against walking off elsewhere was added and is not measured. They cost some 60 tokens a turn, written after the story. Tests: `tests/academy/test_next_words.py`.
415. **A picture shows what stands before the character's eyes, and it looks like a school of magic** (the author: the scenes "should focus strongly on what the player sees right before them and be made from the last few
     pieces of text … at the moment the pictures always look like a meeting of people in the Middle Ages. It may all look more magical, more like Harry Potter"). Changes 346, 387 and 403.
     - **Three causes.** The picture was made from the first 500 characters of a turn, not from where it ended; up to three people named anywhere in the text were described and sent along as faces; and every prompt began
       with "The late Middle Ages, around the year 1400" and ended with "a quiet historical film".
     - **One short call says what is seen** (`scene.look`): the language model reads the last three turns and tells what is before the character's eyes in the last moment, nearest things first. It is kept with the turn and stands
       in the prompt to look over (403). Only people in it are described and sent along. The character is not in the picture, at most their hands. Without a model, or switched off, the story's last sentences stand for it.
     - **The look.** `pictures.period` tells of a world of magic without machines, robes and cloaks for those who study it and hand-sewn wool for the others. Scenes, places and creatures look like a big fantasy film about a school of
       magic (`pictures.look`). In the college one or two small signs of magic may be seen: crystal lamps with storm light, candles that hang in the air (`pictures.magic`); outside it magic is rare. No film is named, so that no actor's face comes in.
     - A picture of a turn before the first move is set where the game began, not where the character is today.
     - The pictures still come from the author's ComfyUI, by the same workflows. Painted ones stay; a prompt the author has rewritten in the engine room stays theirs and shows that there is a newer one (410).
     Measured with two small free models on 14 played turns: all 14 told the last moment from the character's side, and nobody who was only spoken of was in it ("I write a letter to Ida": the folded letter, no Ida). No picture has been painted
     with it yet: that is for the author's ComfyUI to show. Tests: `tests/academy/test_sight.py`, `tests/test_pictures.py`.
