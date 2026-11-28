# Rules

The rules engine of ValarRP. What is written here, the **code** computes; the language model only narrates. The IDs
stay stable and the code refers to them. The German original (Valar 1) is archived in
[archive/RULES-valar-1-de.md](archive/RULES-valar-1-de.md).

**Engine or setting?** Since decision 249, the engine maths (sections 1, 2, 6) lives in `valar/rules.py`. Everything
setting-specific (attributes, skills, contest pairs, currency, weather, names, character creation numbers) lives in
`valar/settings/<name>/rules.yaml`. The tables below show the setting `valar1` (crystal rush, German names) until the
academy setting replaces them in R3 and R4. Sections marked *(design only)* are not in the code yet.

## How a check works

1. The player describes what the character does.
2. The model proposes a skill, a difficulty tier (DIFF) and a short reason. In a contested check the code rolls for
   the NPC, and the NPC's total is the DC.
3. The code checks the proposal, computes DC and bonus and shows the player: skill, DC, reason and the stakes (what a
   success brings in money or goods, what a failure costs; decision 231). The turn is now `awaiting_roll`; the story
   pauses, and the code writes the announcement (decision 233).
4. The player rolls a **real d20** and enters the result (1–20) (decision 244).
5. The code adds bonus and modifiers, determines the outcome, awards ticks and applies the consequences.
6. The model narrates the outcome.

At most **one** check is open per character (decision 250).

## 1. Core engine (MECH)

| ID | Name | Rule | Description |
|---|---|---|---|
| MECH-01 | Base roll | d20 + ATTR-MOD + SKILL-BONUS | Standard for every check. |
| MECH-02 | Skill bonus | floor(SKILL / 10) | Skill 18 → +1, skill 20 → +2. |
| MECH-03 | Critical success | natural 20 | Automatic success, double effect or double damage. |
| MECH-04 | Fumble | natural 1 | Automatic failure with a consequence. |
| MECH-05 | Contested check | player roll against NPC roll | In conflicts (stealth against perception). The code rolls for the NPC. |
| MECH-06 | Difficulty (DC) | from the DIFF table or a contest | Must be met or beaten. |
| MECH-07 | Near miss | total = DC − 1 or DC − 2 | Counts as a failure; narrated as "almost", with a price or a catch. |
| MECH-08 | Attribute modifier | floor((value − 10) / 2) | 9 → −1, 10 → 0, 11 → 0, 12 → +1. |
| MECH-09 | Two lead attributes | the higher counts | For "STR / DEX" the higher modifier counts. |

Outcomes: **success** (total ≥ DC), **near miss** (MECH-07), **failure**. Natural 20 and 1 come first.

## 2. Difficulty and ticks (DIFF)

| ID | Tier | DC | Description | Ticks on success |
|---|---|---|---|---|
| DIFF-01 | Very easy | 8 | Routine, everyday. | +1 |
| DIFF-02 | Easy | 10 | Doable for the untrained. | +1 |
| DIFF-03 | Average | 12 | A challenge under stress. | +2 |
| DIFF-04 | Hard | 14 | Professional level. | +3 |
| DIFF-05 | Very hard | 16 | Expert task. | +4 |
| DIFF-06 | Extreme | 20 | A heroic deed. | +6 |
| DIFF-07 | Legendary | 24 | Hardly possible even for masters. | +8 |

**Against grinding:**
- No ticks if at most a 5 was needed to succeed (DC − bonus ≤ 5). That was routine.
- Ticks at most once per skill and scene.

A scene ends when the character changes location and at midnight.

## 3. Attributes (ATTR)

Range 1–20, average 10. Modifier per MECH-08. Since decision 250 attributes are rows in the database, so the set
comes from the setting. Valar 1 uses the German IDs below; the academy setting will use English ones.

| ID | Valar 1 | Name | Relevant for |
|---|---|---|---|
| ATTR-01 | STR | Strength | Melee damage, carrying, intimidation, athletics |
| ATTR-02 | GES | Dexterity | Ranged combat, dodging, thievery, balance, initiative |
| ATTR-03 | KON | Constitution | Hit points, endurance, resistance, body charge |
| ATTR-04 | INT | Intelligence | Knowledge, tactics, crafting, alchemy, first aid |
| ATTR-05 | WEI | Wisdom | Perception, survival, insight, willpower, drawing |
| ATTR-06 | CHA | Charisma | Persuasion, leadership, haggling, charm |

## 4. Vitals (VIT) *(design only)*

| ID | Name | Rule | Description |
|---|---|---|---|
| VIT-01 | Max HP | CON + 10 + (level × 2) | Damage is subtracted from this. |
| VIT-02 | Wound threshold | 50 % of max HP | A single hit above it → serious wound (COND-01). |
| VIT-03 | Natural healing | CON-MOD + level per night of sleep | Slow. |
| VIT-04 | Knocked out and death | 0 HP = knocked out, −10 HP = dead | Knocked out: the code rolls on a consequence table. Death is final. |

## 5. Skills (SKILL)

Scale 0–100. The list is setting data (`rules.yaml`); Valar 1 has these (German names in the data):

| ID | Category | Skill | Lead attribute |
|---|---|---|---|
| SKILL-101 | Combat (melee) | Blades | STR / DEX |
| SKILL-102 | Combat (melee) | Blunt weapons | STR |
| SKILL-103 | Combat (melee) | Polearms | STR / DEX |
| SKILL-104 | Combat (melee) | Unarmed combat | STR / DEX |
| SKILL-105 | Combat (ranged) | Bow | DEX |
| SKILL-106 | Combat (ranged) | Crossbow | DEX |
| SKILL-107 | Combat (ranged) | Throwing weapons | STR / DEX |
| SKILL-108 | Combat (tactics) | Parry / shield | STR / CON |
| SKILL-109 | Combat (tactics) | Armour training | CON / STR |
| SKILL-110 | Combat (tactics) | Warcraft | INT |
| SKILL-201 | Thievery | Stealth | DEX |
| SKILL-202 | Thievery | Lockpicking | DEX |
| SKILL-203 | Thievery | Pickpocketing | DEX |
| SKILL-204 | Thievery | Traps | INT / DEX |
| SKILL-301 | Social | Persuasion | CHA |
| SKILL-302 | Social | Deception | CHA |
| SKILL-303 | Social | Intimidation | STR / CHA |
| SKILL-304 | Social | Haggling | CHA / INT |
| SKILL-305 | Social | Insight | WIS |
| SKILL-306 | Social | Leadership | CHA |
| SKILL-307 | Social | Charm | CHA |
| SKILL-401 | Knowledge | First aid | INT / WIS |
| SKILL-402 | Knowledge | Survival | WIS |
| SKILL-403 | Body | Athletics | STR / CON |
| SKILL-404 | Body | Acrobatics | DEX |
| SKILL-405 | Knowledge | Perception | WIS |
| SKILL-406 | Crafting | Crafting (general) | INT / DEX |
| SKILL-407 | Crafting | Alchemy | INT |
| SKILL-408 | Crafting | Nature lore | INT / WIS |
| SKILL-409 | Knowledge | Monster lore | INT / WIS |
| SKILL-501 | Energy | Drawing *(only with the gift; locked until R4)* | WIS |

**Contest pairs** (player skill → the NPC's opposing skill): stealth and pickpocketing against perception; persuasion,
deception, intimidation and charm against insight; insight against deception; perception against stealth; haggling,
leadership, athletics and acrobatics against themselves. A skill without a pair cannot be a contest.

## 6. Progression (PROG)

| ID | Tier | Skill range | Ticks for +1 skill point |
|---|---|---|---|
| PROG-01 | Novice | 0–20 | 3 |
| PROG-02 | Apprentice | 21–40 | 5 |
| PROG-03 | Journeyman | 41–60 | 8 |
| PROG-04 | Expert | 61–80 | 12 |
| PROG-05 | Master | 81–100 | 20 |

**Character level:** 10 skill-ups (in any skills) = +1 level and +1 attribute point (attributes at most 20). Start at
level 1. Going from 0 to 100 in one skill takes about 960 ticks.

## 7. Combat (COMB) *(design only)*

"ATTR" always means the modifier here.

| ID | Name | Rule | Description |
|---|---|---|---|
| COMB-01 | Initiative | d20 + DEX-MOD | Order. |
| COMB-02 | Attack | d20 + ATTR-MOD + SKILL-BONUS | Must reach the defender's defence value. |
| COMB-03 | Defence value | 10 + DEX-MOD + shield | Passive protection. |
| COMB-04 | Damage | weapon + ATTR-MOD − armour | Net damage = HP lost. |

The academy plans duels instead (R8): a contest over three exchanges with charge at stake.

## 8. Weapons, 9. Armour, 11. Materials *(Valar 1 design, not in the code)*

The weapon, armour and material tables of Valar 1 are in the archived German original. They are not part of the
academy rework.

## 10. Conditions (COND)

| ID | Category | Trigger | Effect | In code |
|---|---|---|---|---|
| COND-01 | Wound | hit above the wound threshold | −2 on all checks, movement halved | no |
| COND-02 | Bleeding | cutting wound | 1d4 HP per time step | no |
| COND-03 | Knocked out | 0 HP / head hit | cannot act | no |
| COND-04 | Poison | poisonous plants and animals | hourly CON check, else damage or nausea | no |
| COND-05 | Exhaustion | no rest | stages; modifier on checks | yes (Valar 1) |
| COND-06 | Thirst | lack of water | CON drops sharply, hallucinations | no |
| COND-07 | Hunger | no daily ration | stages; modifier on checks | yes (Valar 1) |
| COND-08 | Cold | cold climate | DEX drops, frostbite (1d6) | no |
| COND-09 | Heat | hot climate | INT drops, heatstroke (1d4) | no |
| COND-10 | Storm-burn | overdrawing, a storm without protection | damage, fever or delusion; can cause a mutation | R4 |

Hunger and exhaustion count as a modifier per stage (0, −1, −2, −4, −6), already included in the bonus when a check
opens. The academy drops hunger and rations (REWORK-ACADEMY.md, 3.4).

## 12. Energy (ENRG) *(numbers open, R4)*

- **Crystals** have charge and purity. They discharge slowly, purer ones more slowly.
- **Body charge** (drawers only): the cap depends on CON. Drawing more than you can hold → COND-10.
- **Effects:** Force, Ember, Shield, Lifeflow, Sensing. Each costs charge, needs a check (drawing or artefact use) and
  has a fixed effect. More charge → more effect.
- **Artefacts:** one item, one effect, charge from an inserted crystal.

## 13. Character creation (CHAR)

Numbers from the setting (`character` in `rules.yaml`); Valar 1:
- **Attributes:** all start at 8, plus 18 points. At most 15 at the start.
- **Skills:** 2 main skills at 30, 4 side skills at 15, all others 0.
- **Background:** told freely, becomes soft state (origin, contacts, enemies).
- **Equipment:** a starting kit plus a personal item of little value.

Example: main skill 30 (+3) and attribute 14 (+2) = +5. Against DC 12 a 7 is enough, about 70 %.

## 14. Money

Stored as a whole number in the smallest unit; the denominations come from the setting (`currency` in
`rules.yaml`). Valar 1: 1 Gulden = 10 Groschen = 100 Pfennig.

**Stakes of a check** (decisions 196 and 231): at most what the source has (an NPC their purse) and at most by tier:
DIFF-01 5, DIFF-02 10, DIFF-03 30, DIFF-04 100, DIFF-05 300, DIFF-06 1000, DIFF-07 3000 (smallest unit). Critical:
money doubled, never above the source. Failure with a loss: half.
