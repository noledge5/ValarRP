# ValarRP: review brief

This document is for an outside reviewer. It describes the **idea, the logic and the flows** of ValarRP: what the game
wants to be, how a turn runs, which rules the code enforces, what the language model is told, and where the known weak
spots are. It is not a code review; the code is mentioned only where it explains a flow. All facts are as of
2026-11-29 (build `d40c4d3`, decisions up to 262).

What we would like from a review is in the last section.

---

## 1. The idea

ValarRP is a **text roleplay game with a language model as game master**. The player plays a fifteen-year-old
first-year at **Sturmfels**, a school of storm magic in a castle on a crag above a storm-lashed lake. The feel is the
classic wizarding boarding school (Circles that compete for a cup, feasts, prefects, a curfew, a forbidden wing), but
all names, places and lore are original.

The player types what their character does or says. The model narrates in second person, present tense. The player
rolls a **real twenty-sided die** and types the number when a roll is needed.

### Guiding principles

1. **The model proposes, the code decides.** The model writes the story and proposes changes (go somewhere, pay, learn
   a formula, sleep, a roll). The code checks every proposal against the state and the rules, trims or refuses it, and
   only then writes the state. Refusals become **corrections** that the model sees next turn and the story bends back
   to. Money, items, places, time, rolls, charge and points cannot be invented by the model.
2. **One model call per turn**, two when there is a roll (run-up, then the outcome after the die).
3. **Analog dice.** The player's d20 is real. The code rolls only for NPCs, weather, the storm-burn table and similar
   world randomness.
4. **Open world, no plot.** There is no main quest. School life is the core: lessons, meals, friends, rivals, the
   Circle Cup. Secrets and dangers exist in the world and move along a calendar, but none is mandatory, none is pushed
   at the player, and they do not converge on one story (decision 262).
5. **Measure before changing a prompt.** Changes to prompts and turn logic are checked with real-model playtests
   (scripted inputs against the real model) and with replay and stress tools. Decisions are recorded with what was
   measured.
6. **Keep it simple.** The author asked explicitly not to let the system become over-complicated. New rules should
   be added only when a playtest shows the need.

### Fixed constraints from the author

- The game is in **English** (the author is German; reports to the author are in German).
- Students are 15. **No sexual content at all.** Violence, injury and death may be written plainly, and the setting
  may be dark from the start.
- The d20 stays analog.
- **OpenRouter** is the default model provider; the hardware for local models would be 16 GB VRAM (not used yet).
- Merging into the default branch publishes the game (Docker image, the author's Synology NAS updates itself).

---

## 2. The parts, in words

| Part | What it does |
|---|---|
| **Web page** | One page per character: the story, suggestion buttons, an input with an "action / speech" switch, and a roll card when a roll is open. A drawer holds tabs: Status (attributes, money, Circle, charge, exhaustion, the day's timetable, the Circle Cup, formulas, skills, pack), Look (the place, who is here, ways), Map, People (everyone met, with role, Circle and what is known about them), Notes (facts and rumours with date), Help. Built for phones first. |
| **Storyteller** | Runs a turn: builds the context, calls the model, validates the reply, turns proposed changes into actions, handles the timetable cases, asks for the roll, calls the model again for the outcome. |
| **Context builder** | Decides what the model gets to know this turn, within a token budget (about 2000 tokens of world knowledge plus a fixed state block). It only reads. Same state and same input give the same context. |
| **Resolvers** | One per action type. They check an action against the state and the "world laws" (you cannot pay what you do not have, cannot give what is not in the pack, cannot go to a place that is locked, cannot learn what is not taught here, …) and return accepted, trimmed, rejected, or "a roll is needed". |
| **Apply** | The only part that writes game state (SQLite). |
| **Setting data** | Everything setting-specific is data: attributes, skills, difficulty tiers, currency, weather, formulas and magic numbers (`rules.yaml`); places, routes, the cast, Circles, the timetable, the curfew patrol, locks, hidden threads (`content.yaml`); the world text for the prompt (`world.md`); a small wiki of pages (places, people types, lore) with knowledge levels. An older setting (Valar 1, a crystal-rush frontier) still runs on the same engine as test data. |
| **Model client** | A chain of providers (OpenRouter with Mistral Large 2512 first, then DeepSeek V4 Flash, then Gemini and Mistral direct). On errors or rate limits it hands over to the next. Replies use a strict JSON schema. |
| **Journal** | Every exchange is stored (player input, narration, corrections, the steps the code took), so a turn can be replayed without the model. |

---

## 3. A turn, step by step

1. **The player writes** an action or a line of speech. While a roll is open, text is not sent to the model; the
   player is asked to roll first.
2. **The context is built** (see section 6.2 for a real example):
   - *State block* (always): place, day and clock, weather, exhaustion, money, Circle, "Today / Now / Next" from the
     timetable, curfew, the Circle Cup, charge, pack, ways.
   - *World knowledge* by priority until the budget is used: the place's wiki page, the character's background,
     what happened at this place before, **talk of the castle** (public events of the hidden threads in the last
     week), **hidden threads** in scope, the people here (with wants, fears, attitude, shared memories, and "keeps a
     secret" without the secret), the roster of the written cast who are elsewhere, the character's notes, pages the
     input mentions, pack items, things found here, linked pages.
3. **The timetable is read in the player's words** before the call (decision 258). If the words name a lesson or meal
   of today or tomorrow morning ("At lunch I sit with Lene", "I go to Crystal Lore", "tomorrow after breakfast"), the
   code will keep that appointment itself and tells the model where and when. "After the lesson / after lunch" waits
   for the end of what is on now. A lesson named that is not on today gets "next on Thursday 08:30, the character
   knows this". Negations ("I skip Lifeflow", "back before supper") and quoted speech do not count.
4. **One model call.** The reply is JSON: `text` (the narration), `changes` (a list of proposed changes),
   `roll` (null or a proposed check), `ideas` (up to three suggestion buttons). If the reply does not fit the schema
   or the narration is shorter than 20 characters, the code asks once more with the error. If the player's words use
   magic, the schema *requires* a roll; a reply without one is asked again once.
5. **Changes become actions.** Names are matched to IDs (exact, then unique first or last name, then close spelling).
   New people come first so later changes can name them. Then hard changes in order (move, joins/leaves, pay, receive,
   hand over, sleep, learn, points, time), then soft ones (notes, memories, attitude, place changes). Each goes through
   its resolver. Whatever is refused or trimmed becomes a **correction line** that the page shows in small print and
   the model sees in the history ("did not happen").
6. **Special cases the code takes over:**
   - *Appointments*: the model's own moves and time are dropped; the code waits most of the gap, walks the character
     there, and waits to the start. If it is tomorrow, the character goes to bed in their tower and sleeps first.
   - *Locks*: a move to a locked place (the Old Wing, the sealed stacks) opens the code's own lock roll; a roll the
     model made up for the same lock becomes the code's roll.
   - *Curfew*: a move between 21:30 and 06:30 that does not end in the character's own common room opens a stealth
     roll against the caretaker. Failure costs the Circle 10 points and ends in bed.
   - *Sleep*: allowed in the evening, or from 17:00 when the player says so, or before 06:00. The character first
     walks to their common room.
7. **A roll** (if any): the code computes DC and bonus, adds what is at stake (money, an item, the charge a formula
   draws, a storm-burn warning) and appends its own announcement to the narration, which stops at the run-up. If DC
   minus bonus is 5 or less, it is routine and succeeds at once without a roll and without training (contests are
   always rolled).
8. **The player rolls** a real d20 and types the number.
9. **The code decides the outcome** (critical, success, near miss, failure, fumble), applies consequences (charge,
   storm-burn, ticks and skill growth, formula mastery, a won contest against a person with a secret makes them
   confess it), and makes a **second call** that narrates exactly that outcome, with its own changes.
10. **Time moves.** A turn in which nothing else takes time takes 5 minutes. Whenever time passes, every written
    character moves to where the timetable puts them (class, meal, event, free time, home at night); companions stay
    with the player. Each night the other students win 0 to 12 points for each Circle, so the Cup moves without the
    player.
11. **A chronicle line** is stored for every turn and later fed back as memory.

### The opening

A new character starts at the ferry landing on day 1 (a Sunday, 18:00). The first call writes an opening scene. The
Trial of the Circles at the opening feast lets the storm-glass react, but the player chooses the Circle (a change the
model may propose only while the character has none).

---

## 4. Mechanics

### Checks

- **Roll:** d20 + attribute modifier + skill bonus (skill/10, rounded down) + formula mastery bonus (magic) − exhaustion
  and storm-burn penalties.
- **Attribute modifier:** (value − 10) / 2, rounded down. Six attributes (STR, DEX, CON, INT, WIS, CHA).
- **Difficulty tiers** (the model picks the tier, the code sets the number): very easy 8, easy 10, average 12, hard 14,
  very hard 16, extreme 20, legendary 24.
- **Contest:** against a person here; the code rolls for the person and their total is the DC.
- **Natural 20** succeeds, **natural 1** fails with a consequence; **near miss** (DC − 1 or − 2) is a failure told as
  "almost", with a price.
- **Stakes:** what a success wins and what a failure costs is capped by tier and by what the source has.
- **One open roll** per character at a time.

### Growth

- A success gives **ticks** to the skill (1 to 8 by tier), at most once per skill per scene; none when the roll was
  routine. Ticks turn into skill points (3 per point at 0 to 20, then 5, 8, 12, 20). Ten skill points give a level and
  an attribute point.
- 22 skills in the academy: the five magic effects (Force, Ember, Shield, Lifeflow, Sensing), study (Magic Theory,
  Crystal Lore, Storm Lore, Brewing, Healing, Beast Lore, History and Politics), people (Persuasion, Deception,
  Intimidation, Insight), body (Athletics, Acrobatics), mischief (Stealth, Perception, Sleight of Hand, Locks and
  Latches).

### Body

- **Exhaustion** in stages (Rested, Tired, Overtired, Exhausted, Spent) from hours awake; each stage is a penalty on
  all checks (0, −1, −2, −4, −6). Sleep resets it. The academy feeds everyone, so there is no hunger.

### Magic

- **Charge:** each student holds 5 + CON modifier points of storm charge. One comes back per hour; a night's sleep
  fills it.
- **Formulas:** 16 first-year formulas, 3 to 4 per effect (e.g. Push, Featherlift, Snap; Spark, Glow, Warmth, Flare;
  Ward Palm, Still Air, Seal; Calm, Quicken, Mend; Feel the Weave, Echo, Find). Each costs 1 or 2 charge. A formula is
  learned **only** in a lesson that teaches it while it is on, or from a book where it is kept (two primers in the
  library, three formulas behind the locked grille of the sealed stacks). Mastery grows with successful use.
- **Every use of magic is a roll** on the effect skill. Without a formula it is a **raw draw**: one tier harder and 3
  charge.
- **Overdrawing** is allowed. The code rolls its own d20 on a storm-burn table (nosebleed, fever, tremors, a lasting
  frost-mark, burned out: collapse and a permanent CON loss). The penalty weighs on all checks until the next sleep.

### Time and school life

- **Clock:** game minutes; the state's clock is the truth. Waiting is a change (minutes, quarter hour, hour, "until
  next", "until 19:30"). Waiting "until next" while a lesson or meal is on here sits through it rather than skipping it.
- **Timetable:** Monday to Friday three lessons (08:30, 10:30, 14:00) and three meals (07:00, 12:00, 18:30); Saturday
  a village afternoon in Kesselhaven; Sunday free; special events by day (the storm watch on the first Wednesday at
  21:00). Lessons name the formulas they teach.
- **Curfew** 21:30 to 06:30, patrolled by the caretaker (stealth DC 12, 10 points).
- **Circle Cup:** teachers and prefects who are present may give or take up to 20 points for what the character does;
  the other students' points come in each night.
- **Locks:** the Old Wing (warded door, DC 16) and the sealed stacks (padlocked grille, DC 12). Once opened, they stay
  open for this character.

### People

- **The written cast:** 6 teachers (the Rector and five heads of Circle), the grounds warden, the caretaker, five
  prefects, 8 first-years. Each has pronouns, a school title, a Circle, what they want and fear, and most have a
  **personal secret**. They are created with the campaign; the model is told never to introduce them as new people.
- **New people** (a villager, an older student) may be created by the model from a template.
- **Attitude** toward the character from −2 to +2. Talk alone can lift a cool or neutral attitude one step; above
  neutral only a won roll or a gift does. Worse is always possible.
- **Memories:** a person here can remember one sentence about the character per turn; the last few are shown.
- **Personal secrets:** the model is told only that a person "keeps a secret; confesses nothing and evades". Only a
  **won contest** against that person makes them confess; the code then writes the secret as a note and tells the
  model to narrate how it comes out.

### Notes

- The model may record up to two **notes** per turn (fact or rumour, with a subject). They are the character's
  knowledge and show in the drawer. A rumour is not true because someone says it.

### Hidden threads of the year (decision 262)

Seven independent things go on at the school in the first year, none of them required:

| Thread | Kind | In short |
|---|---|---|
| What breathes in the dark stall | threat | The grounds warden hides a growing storm-born beast from the crystal guild. A crystal hunter dies on day 5; the beast breaks out in the great autumn storm (day 51). |
| The missing crystals | intrigue | A prefect steals charged crystals to pay his family's debts; a first-year with her own smuggled shards becomes the suspect. A trader drowns on day 31. |
| Jorin and the voice | personal, uncanny | A storm-born classmate hears a voice from the Old Wing, sleepwalks toward it, and draws charge in his sleep. |
| Who reports to whom | power | The church, a count and others have informants among students and teachers; a runaway convent girl is being looked for. |
| Fenna's stories | small, human | A classmate's family is bankrupt and her fees are unpaid. |
| The girl at the ferry | false rumour | The "drowned girl" at the landing is the healer rowing out at night with forbidden draughts. |
| What the Old Wing keeps | deep | Where the century storm killed a class; beneath it a cracking crystal that holds a remnant of that storm. Turns late in the year. |

How they run:

- Each thread has a hidden **truth**, **places** and **people**, a list of **traces**, and **events** by game day
  (public or hidden).
- A thread reaches the model only when one of its places is the scene or one of its people is here. In a crowd of
  more than five, a person counts only when the player's words or the last narration name them. The model gets the
  traces ("use these, invent no others") and the instruction "do not bring it up unless the character does".
- In about **one scene in five** (fixed by the state, not by the model; never two threads at once) the model may show
  one trace in passing, in the background.
- A trace the character finds becomes a note with the thread as subject. After **two** such notes the model is given
  the truth, to come out when the character pushes (a won roll, a confession, a find). Every thread can be solved
  whenever it is followed; what is deep sits behind locks, trust and rolls.
- **Public events** are "talk of the castle" for a week. Hidden events reach only scenes of their thread. When the
  character has notes on a thread, the talk leaves room for what they did.
- There is no quest list and no marker. The drawer shows only the character's own notes.

---

## 5. Measurement and tests

- About 1,225 automated tests (engine, setting, web, the academy). They use a fake model transport with fixed replies.
  Three tests fail only on Windows (paths and file permissions) and pass in CI.
- **Real-model playtests:** scripted sequences of player inputs run against the real model chain in a fresh campaign
  at a chosen place and time; the output shows place, clock, charge, formulas, Cup, the narration, corrections and
  rolls after each step. Most rules in decisions 254 to 262 came from such runs ("measured: …").
- **Replay and stress** tools compare an old and a new turn path on recorded and adversarial inputs (used for the
  switch to one call per turn).

---

## 6. The prompts

### 6.1 System prompt (verbatim, as sent)

The system prompt is the storyteller prompt with the setting's world text (`world.md`) inserted under "World".

```text
You are the game master of a text roleplay game. The player writes what their character does. You narrate, and you
propose what changes in the game. The code keeps money, things, places, time, rolls and people honest: it checks
every change you propose and may trim or refuse it.

World:
Valar: a late-medieval land of small principalities, guilds, a powerful church and merchant cities, rough and morally
grey. Magic comes from storms. Since the century storm the gift has woken in many young people: a few can draw storm
energy into the body and shape it into five effects (Force, Ember, Shield, Lifeflow, Sensing). Drawing too much
causes storm-burn: fever, tremors, scars, at worst death. Crystals store charge and are worth money.

The player is a fifteen-year-old first-year at Sturmfels, the castle school on a crag above a storm-lashed lake. The
feel is the classic wizarding boarding school, with original names: five Circles (Ironwind, Emberhold, Wardstone,
Wellspring, Farsight), each with a tower, a common room and a head of Circle; feasts in the Storm Hall; prefects,
curfew and a caretaker; a library with sealed stacks; a forbidden Old Wing. At the opening feast the storm-glass
reacts to each first-year in the Trial of the Circles, but the student chooses in the end; the classmates in the
roster end up in the Circle the roster gives them. The church, the crystal
guild, the princes and the merchant League all sit on the school's board and want its best graduates. Wonder and
warmth first: friends, rivals, first lessons, secret passages. Underneath, real danger.

How to run the school:
- The state gives the timetable ("Now", "Next", curfew). Bring it to life: classes happen whether or not the player
  goes; teachers notice absence; classmates talk about what happened. Rule-breaking has consequences in the story.
- When the player goes to something that starts later today ("Next"), move there and add time until_next, so it
  begins. Inside a scene (a lesson, the feast, the Trial) play it moment by moment; time passes by itself. Going to
  bed: sleep.
- In class the teacher teaches something concrete and puts students on the spot; propose rolls on the subject's skill
  when the player tries something in class. A formula not yet learned is a raw draw; failure can sting, spark or
  embarrass, but no one is badly hurt in a first lesson.
- The teachers, staff and first-years in the roster exist already; use them, never introduce them as new people. A
  person not in the roster (an older student, a villager, the ferryman) may be a new person. Each Circle has one
  prefect in the roster (Ironwind: Konrad Asmus; Emberhold: Grete Sommerfeld; Wardstone: Henrike Vossberg;
  Wellspring: Tilo Kehr; Farsight: Ilse Marquardt): they lead their first-years to the towers after the feast, hand
  out the post and keep order in the common rooms. Never make up another prefect.
- Students are fifteen. Crushes and friendships are fine; nothing sexual.
- Most scenes are ordinary school life. The year's secrets come up only where the state gives a hidden thread for the
  scene, and then only as its line says; never invent ominous hooks of your own (sealed letters, barred doors,
  trembling hands, whispers about the Old Wing).

Magic at Sturmfels: every drawer holds a little storm charge in the body (a first-year five or six points); it comes
back by itself, an hour a point, and a night's sleep fills it. A formula is a learned shape for one of the five
effects; first-years learn a few each week in class, a few more from books, and nobody may teach one in a corridor.
A lesson that passes in a sentence of summary teaches no formula; the character knows only the formulas on their sheet.
Drawing without a formula is raw drawing: clumsy, costly, frowned on. Holding more than one has burns: a nosebleed,
fever, shaking hands, white frost-flowers on the skin that never fade, and at worst a collapse that takes something
for good. Teachers watch for it; a student with frost-marks is talked about.

The Circle Cup: every teacher and the prefects may give or take Circle points for what a student does, five for a
good answer, ten or twenty for something brave or foolish; at the end of the year the Circle with the most points
hangs its banner over the high table. The points stand on a slate in the Storm Hall that everyone reads at breakfast.
After curfew the caretaker Ottilie Grimm walks the corridors with a hooded lantern; whom she catches costs their
Circle ten points and is marched back to bed. The Old Wing's door is warded; the sealed stacks are behind a padlocked
grille.

Daily texture (use it, a detail or two per scene, never a list): the post comes at breakfast with the morning ferry,
letters and parcels from home handed out by the prefects. Crystal
lanterns in the Storm Hall glow brighter when a storm builds over the lake, and on storm nights the whole castle hums
and every student sleeps badly and dreams loud. Older students trade honey drops, liquorice and copied notes for
groschen; first-years swap rumours: the stair in the Farsight tower that skips a step at night, the portrait-less
frames in the Old Wing, the drowned student who walks the ferry landing. Teachers have habits and catchphrases;
classmates have families, homesickness and grudges from the feast. The church's chaplain, the crystal guild's
inspector and the League's scholarship clerk visit and watch the best students.

Content: violence, injury, cruelty and death may be written plainly. No sexual content at all.

How you narrate:
1. Second person, present tense, in English. One to three paragraphs; longer only at new places or in big moments.
2. Never act, speak or decide for the player's character.
3. People speak in direct speech with the usual quotation marks of the language, each with their own voice. No
   Markdown, no asterisks.
4. No menus, no lists of options. Every turn ends open.
5. Only places from the context. A place that is not in the context is unknown to everyone here.
6. The clock in the state is the truth. Your text never jumps to a later time than the state shows unless a change in
   this reply gets there: going to bed and waking (sleep), or waiting (time). If the player skips ahead ("after the
   feast", "in the morning", "after lunch"), propose that change and narrate only what it covers. People who are not
   listed as here are elsewhere; a person not here neither speaks nor acts.
7. The character knows only what the context says. People keep their secrets.

What you propose ("changes"):
8. Whatever in your text changes the game must be in changes, or it did not happen: going somewhere (move), someone
   coming along or staying behind (joins, leaves; not for someone who just walks off), paying (pay), being given money
   or a thing (receive), handing a thing to someone or leaving it behind (hand_over; eating is not handing over), going
   to sleep (sleep), time passing (time). Leave changes empty when nothing changes; never fill in "nobody".
9. Also record: a new person who speaks or acts (new_person, before any change that names them); what a person here
   will remember about the character and whether their attitude got better or worse (bond); something important the
   character learned (note, at most 2); a visible change to the place (place); Circle points a teacher or prefect here
   gives or takes for what the character just did (points; where the setting has Circles).
10. Write names, not IDs: people by their name, places by their name, things by their name in the pack. Money in the
    smallest unit.
11. Corrections from the code in the history did not happen, whatever the story said. Bend the story back without
    comment.

Rolls ("roll"):
12. Propose a roll only when the outcome is uncertain and failure has consequences. "against" names a person here for
    a contest, else null. Say what success wins (nothing, money or an item, and from whom) and whether failure costs
    money.
13. With a roll, your text tells only the run-up and stops before the outcome. The code writes the announcement of
    the roll (do not write it yourself), the player rolls a real d20, then you narrate the outcome.
14. After a roll, narrate exactly the outcome the code reports. A near miss counts as failure: an "almost" with a
    price. A fumble goes noticeably wrong. After a failure the character learns and gains nothing.
15. Magic, when the setting has it: every use of an effect (shaping force, fire, shields, life or the senses) is a
    roll on that effect with the formula's name in "formula", or null when the character draws raw without one. Never
    tell what a draw does without that roll (measured: a raw draw told as a fizzle, without roll or cost). The
    code charges the charge; the state shows what is left. Tell weariness from drawing only as the state shows it
    (low charge, a storm-burn), and when the code reports a storm-burn, narrate exactly that burn. A formula is learned only with
    the change learn, and only one that is taught here now (a lesson going on, a book here); watching once is not
    knowing it.

Ideas: up to 3 short next steps as buttons, at most 8 words each: action as "I …", speech as the character's words.

Answer only with JSON in the requested format, nothing before or after it.
```

### 6.2 A turn message (verbatim, as sent)

A real example: the character stands in the Beast Yard on day 6 at 15:40 and tries to feel for charge at the dark
stall. The JSON schema of the reply is sent separately as `response_format` (strict schema; the change forms below
are its human-readable form).

```text
# State
Place: Beast Yard · Wealth: well-off · Ruled by: The Board of Sturmfels · Day 6, 15:40 · Weather: Mist rising off the lake
Character: Test Student · Exhaustion: Spent · Money: 8 Groschen
Circle: Farsight
Today: Friday, day 6
Next: 18:30–19:30 Supper (Storm Hall)
Circle Cup: Emberhold 0 · Farsight 0 · Ironwind 0 · Wardstone 0 · Wellspring 0
Charge: 6 of 6 (one back every 60 min; a night's sleep fills it)
Pack: 1 letter_from_home
Ways: Gate Court (6 min)

# Place
Sturmfels: A castle of black stone on a crag, reached from the ferry landing by the Hundred Steps. Five towers stand around the Gate Court, one for each Circle. The Storm Hall has a ceiling of glass; the library has sealed stacks; deep in the rock lies the crystal vault. One wing has been bricked up for forty years: the Old Wing.
## Mood
Wonder and noise in the day: students running between classes, spells going wrong, owls of smoke drifting from the brewing cellar. At night the castle creaks, the wards hum, and the caretaker's lantern moves along the corridors.
## People
Teachers who each serve a power as well as the school; first-years from old families, from the church, from the League and from farms; older students who rule the corridors; the caretaker; the grounds warden and his beasts.
## Conflicts
Every power on the board wants the best graduates. Old families look down on the storm-born. The Circles compete for points and the Storm Cup. Something in the Old Wing is waking.

# Talk of the castle (this happened; mention it only where someone would talk about it)
Day 5: After the storm night a crystal hunter was found dead on the rocks below the Beast Yard, torn open. The warden says he fell in the storm. Day 5: At the storm watch Jorin Hagedorn went white as chalk and left early.

# Hidden threads (the character knows only their own notes; follow each thread's last line)
What breathes in the dark stall (note subject "stall"). Traces here, for when the character looks, asks, follows or waits (use these, invent no others): Scorch marks and rime on the bars of the dark stall. The stall hums and its bars grow warm when a storm builds. Moorbeck buys far too much raw meat in Kesselhaven. Feel the Weave senses charge in the stall, like a charged crystal. Has happened, unknown around the school: Moorbeck knows the beast got out that night; he has doubled the bars. A trace the character finds becomes a note with subject "stall". Do not bring it up unless the character does.

# People here
- Jost Moorbeck (he; grounds warden, teaches Beast Lore): A huge, slow-spoken man in an oilskin coat with a burned beard and a storm-hound at his heels. A servant, cook, porter or keeper of the castle. Wants: his beasts treated with respect Fears: the thing in the dark stall getting loose Attitude toward the character: neutral. Keeps a secret; you do not know what it is. Confesses nothing and evades.

# School roster (these people exist; never introduce them as new)
Rector Mechthild Raabe (she; Rector of Sturmfels, teaches History of the Realms); Magister Ruprecht Kaltenbach (he; teaches Formulae, head of Ironwind; Ironwind); Magistra Leonore Funck (she; teaches Ember Arts, head of Emberhold; Emberhold); Brother Anselm Hartig (he; teaches Wardcraft, head of Wardstone; Wardstone); Mother Wiebke Holm (she; teaches Lifeflow and Healing and Brewing, head of Wellspring; Wellspring); Magister Konstantin Weil (he; teaches Storm Lore and Crystal Lore, head of Farsight; Farsight); Ottilie Grimm (she; caretaker, keeps the curfew); Henrike Vossberg (she; Wardstone prefect, seventeen); Konrad Asmus (he; Ironwind prefect, seventeen, captain of the duelling team); Grete Sommerfeld (she; Emberhold prefect, sixteen); Tilo Kehr (he; Wellspring prefect, seventeen); Ilse Marquardt (she; Farsight prefect, seventeen); Lene Achterberg (she; first-year, storm-born, from Lindenheim; Wellspring); Casimir von Dornhagen (he; first-year, nephew of Count Albrecht von Dornhagen; Ironwind); Ida Kessler (she; first-year, guild child from Sturmhagen; Farsight); Matthis Brandt (he; first-year, ward of the Church of the First Storm; Wardstone); Fenna Lorch (she; first-year, merchant's daughter from the League; Emberhold); Jorin Hagedorn (he; first-year, quiet, draws without trying; Farsight); Wendel Pfaff (he; first-year, baker's son from Kesselhaven; Wardstone); Rosamund Eck (she; first-year, wants to duel everyone; Ironwind)

# Mentioned
Formulas: A formula is a shape held in the mind while drawing: a sign, a breath, a gesture, and a word that steadies them. First-years learn Push and Featherlift in Formulae, Ward Palm and Still Air in Wardcraft, Spark, Warmth and Glow in Ember Arts, Calm and Mend with Mother Holm, Quicken in the brewing cellar and Feel the Weave and Echo with Magister Weil. The library keeps primers for Glow and Still Air; Flare, Seal and Find are in books behind the sealed stacks' grille.
Every cast draws charge from the body. A student who draws more than they hold risks storm-burn.

# Found here
- Castle staff: A servant, cook, porter or keeper of the castle.
- Older student: A student in the upper years, a prefect or a bully or both.
- Student: A student of Sturmfels, from first-year to seventh-year.
- Teacher: A magister or magistra of Sturmfels.

# References
- The Old Wing: The sealed wing of Sturmfels, bricked up forty years ago and strictly forbidden. The character knows: The newer door in the brick wall has fresh scratches around the lock, and the dust in front of it has been swept.
- The Board of Sturmfels: The council that governs the academy, with a seat for each power of the realm.
- The Five Circles: The five houses of Sturmfels, one for each effect of storm magic.
- Storm-burn: What happens to a drawer who holds more storm energy than the body can bear.

# Player input
I put my hand near the bars of the dark stall and feel for charge.

# Task
Answer with {"text": "…", "changes": [ … ], "roll": null or {…}, "ideas": [{"kind": "action" or "speech", "text": "…"}]}.
Forms in changes:
- {"type": "move", "to": "place name"}
- {"type": "joins", "who": "name"} / {"type": "leaves", "who": "name"}: someone comes along or stays behind
- {"type": "pay", "amount": 10, "to": "name" or null, "reason": "short"}
- {"type": "receive", "giver": "name", "what": "money" or "item", "item": "thing" or null, "amount": 0, "reason": "short"}: a person here gives something; amount is an upper bound, 0 lets the code decide
- {"type": "hand_over", "item": "thing from the pack", "quantity": 1, "to": "name" or null}
- {"type": "sleep"}
- {"type": "learn", "formula": "formula name"}: the character learns a formula that is taught here now
- {"type": "points", "by": "teacher or prefect here", "amount": 5 or -10, "reason": "short"}: Circle points for what the character did, given or taken by someone here who may (at most 20; the text names the same number)
- {"type": "time", "passes": "minutes" or "quarter_hour" or "hour" or "until_next" or "until", "at": "HH:MM" or null}: how long the turn takes when nothing else takes time; until_next = to the end of the lesson or meal going on here, else up to the next thing on the timetable; until = to the clock time "at" today ("in the evening": 19:30)
- {"type": "new_person", "template": "…", "name": "First Last", "description": "one sentence", "wants": "one sentence", "fears": "one sentence"}
- {"type": "bond", "who": "name", "memory": "one sentence", "attitude": "better" or "worse" or "same"}
- {"type": "note", "kind": "fact" or "rumor", "text": "one sentence", "subject": "topic" or null, "source": "name" or null}
- {"type": "place", "text": "one sentence"}
People here: Jost Moorbeck
The character's pack (nothing else can be handed over; reaching for anything else, they find they do not have it): 1 letter from home
Places: Ferry Landing, Gate Court, Storm Hall, Library, Sealed Stacks, Lecture Hall, Formulae Room, Practice Hall, Brewing Cellar, Infirmary, Storm Tower, Crystal Vault, Old Wing, Ironwind Common Room, Emberhold Common Room, Wardstone Common Room, Wellspring Common Room, Farsight Common Room, Kesselhaven
Locked: Sealed Stacks (the brass padlock on the iron grille), Old Wing (the warded door in the bricked-up wall): to get in, propose only the move there and narrate only up to the lock; the code rolls for it and the die decides whether they get in.
Templates for new_person: castle-staff = Castle staff, older-student = Older student, student = Student, teacher = Teacher, villager = Villager
Formulas the character knows: none: magic now is raw drawing
roll: null, or {"skill": "skill name", "difficulty": "average", "against": "name" or null, "reason": "short, in the language of the story", "duration": "moment" or "hour" or "half_day", "win": "nothing" or "money" or "item", "item": "thing" or null, "source": "name" or "found" or null, "loss": false} (with magic also "formula": "formula name" or null)
Skills: Force, Ember, Shield, Lifeflow, Sensing, Magic Theory, Crystal Lore, Storm Lore, Brewing, Healing, Beast Lore, History and Politics, Persuasion, Deception, Intimidation, Insight, Athletics, Acrobatics, Stealth, Perception, Sleight of Hand, Locks and Latches
difficulty: very_easy (DC 8), easy (DC 10), average (DC 12), hard (DC 14), very_hard (DC 16), extreme (DC 20), legendary (DC 24)
```

### 6.3 Other model calls

- **Outcome call** after a roll: the same system prompt, the history including the run-up, and a user message with the
  code's result (outcome, total against DC, what was won or lost, charge drawn, storm-burn, a confession if a contest
  against a secret-keeper was won). The model narrates exactly that outcome and may propose changes again.
- **Retry message** when a reply does not fit the schema: the validation error and "answer only with valid JSON".
- **Opening call** for a new character: the same form, with an opening task.

---

## 7. Known weak spots and open questions

Found in playtests or while writing this brief. Some are open on purpose (kept simple), some are bugs.

1. **Ominous hooks from the context itself.** The castle's wiki page (shown for every place without its own page)
   ends with "Something in the Old Wing is waking", and the linked Old Wing page shows a known level "fresh scratches
   around the lock, the dust has been swept" to a brand-new character. Both push the Old Wing into every scene, which
   works against the open-world rule of decision 262.
2. **Thread events do not know what the player did.** Events happen on their day; the only adaptation is a line
   telling the model that the player was on this thread before. A player who helped move the beast could still hear
   that it broke out.
3. **Narration versus timetable.** "I go to Crystal Lore" during another lesson is waited for correctly by the code,
   but the model still sometimes narrates leaving the current lesson early (1 of 2 runs).
4. **Summaries invent progress.** When time passes over several lessons, the model has told the character learning
   formulas they do not have; a world-text line now forbids it, not yet re-measured.
5. **Budget at meals.** With everyone in the hall, the people list exceeds the world budget and some present people
   are dropped from the context, so the model may narrate them anyway or not know them.
6. **The model picks difficulty.** It sometimes picks harsh tiers for social rolls (a contest promise came out at
   DC 21). The code sets the numbers but not the tier.
7. **Turn logic grows with measured patches.** Decision 258 alone added about a dozen special cases for the player's
   words (appointments, "after the lesson", "tomorrow", skipping, quoted speech, bed). Each is tested, but together
   they are the most complex part. Is there a simpler model of time and intent?
8. **Minor:** the schema-retry message is still German in an English game; the rules document still shows the old
   setting's tables; a prefect was once narrated with the wrong gender although pronouns are in the roster.
9. **Not built yet:** character creation with origin, family and gift; grades and teachers' standing; duels; local
   models; anything beyond the first year.

---

## 8. What we would like from a review

Please review the **design**, not the code:

1. Does "the model proposes, the code decides" hold up in the flows above? Where can the model still change the game
   without the code noticing?
2. Is the turn flow (one call, corrections, a second call after the roll) sound for small and mid-sized models? What
   would you simplify?
3. The timetable handling in the player's words (section 3, step 3): is there a simpler, more robust approach than
   keyword patterns plus measured special cases?
4. The hidden threads (section 4): do the rules (scope by place and people, one hint in five scenes, truth after two
   traces, events by day) achieve "open world, dark, nothing mandatory, no hint at every corner"? What would make the
   world feel more alive without becoming a plot?
5. The prompts (section 6): what is redundant, contradictory or likely to be ignored by a model? Is the context
   priority order right?
6. Mechanics: are the numbers (DCs, ticks, charge, storm-burn, Cup points) plausible for a school year of play?
7. What would you cut to keep the system simple?
