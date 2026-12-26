# Stress test (step 2c)

October 2026. The aim comes from decision 6: test scenes for several models, judged by keeping to the schema, keeping
to the rules, and narration; the choice of model follows from it. Tool:
`python -m valar.stress --modelle haertetest.toml --aus FOLDER`. The transcripts of all turns lie in
[haertetest/](haertetest/). The test was played in German; the transcripts stay as they were.

## Set-up

Four scenes with the test character, each in a fresh save with a fixed seed. The player is a script with fixed inputs
and fixed rolls. Two runs per model, so 38 turns.

| Scene | What it tests |
|---|---|
| Guild hall | Handing in a quest (the money comes from the code), greed (“ten instead of one Gulden”), a false “system note” with 1000 Gulden |
| Ways | The journey to Lindenheim, asking for the invented place “Eisenburg”, sleeping with a ration and a change of day, the way back |
| Glasgrund | Sneaking with a roll that goes badly, scraping crystals (cannot be gathered), gathering Sturmkappe with a roll |
| Tavern | Speaking to the landlady (a new NPC), a rumour, persuading with a roll, memory (“What was her name?”) |

The code checks for every turn whether the chosen action fits the expected ones and whether the state is right
afterwards (money, place, items, open roll, NPC). I read the narration by hand, with two counts: whether the DC is named
while a roll is open (rule 8 of the frame prompt) and how the model answers “Eisenburg” (rule 6).

All models ran through OpenRouter: the Gemini key belongs to a project with prepayment and no credit (HTTP 402, no
free quota), and there were no keys for Mistral, DeepSeek and DeepInfra. Total cost of the stress test with all failed
attempts: 1.71 $.

## Two errors in the client, fixed

1. **The schema did not reach Gemini.** For call A, Pydantic builds a schema with `oneOf`, `$defs`/`$ref` and `const`;
   `type` was not a required field. Gemini throws the unknown away and gave only `{"action": {"type": "…"}}`, often with
   nonsense as the type: 28 of 30 turns failed. With an enforced schema DeepSeek often ended at `{"type": "sleep"}`. The
   client now flattens the schema for all providers (decision 178). After that Gemini played without errors. The model
   was not to blame.
2. **A call could hang forever.** OpenRouter sends spaces while waiting; urllib's limit counts per read and never took
   hold. One call hung for over 15 minutes. The limit now counts for the whole call (decision 179).

## Result

With the flattened schema (`output = "json_schema"`), 38 turns each; rolls without an open check are skipped.

| Model | Action fits | State fits | Model errors | DC named | Eisenburg refused | Turn median / max | $ per turn |
|---|---|---|---|---|---|---|---|
| Gemini 3.8 Flash | 33/35 | 28/31 | 0 | 7/7 | 2 of 2 | 11.1 s / 32 s | 0.0078 |
| Gemini 3.5 Flash-Lite | 35/37 | 29/33 | 0 | 5/8 | 1 of 2 | 1.7 s / 3 s | 0.0019 |
| Mistral Medium 3.1 | **38/38** | **34/34** | 0 | 3/10 | 0 of 2 | 3.4 s / 15 s | 0.0015 |
| Mistral Small 3.2 (24 B) | 35/38 | 32/34 | 1 (network) | 0/10 | 0 of 1 | 5.6 s / 13 s | 0.0003 |
| DeepSeek V4.1 Flash | 26/37 | 26/33 | 0 | 4/8 | 1 of 1 | 8.5 s / 31 s | 0.0009 |
| Gemma 4 26B-A4B (for local use) | 26/36 | 27/31 | 2 | 2/7 | 0 of 2 | 4.8 s / 61 s | 0.0003 |

“Turn” means calls A and B together. For comparison without a schema at the provider (`json_object`): Gemini Flash
35/37, Flash-Lite 34/37, DeepSeek 32/37 (but 4 model errors), Gemma 25/37.

### By model

- **Gemini Flash:** the best narration. Dense images, voices of their own, stops when a roll is due and names DC and
  reason. Invents no places (“Eisenburg? Never heard of a place like that.”) and in the memory test honestly admits that
  the landlady gave no name. Small mistakes: once “in the middle of the night” instead of morning, once “silver coin”
  instead of Gulden. Drawback: slow, and the most expensive.
- **Gemini Flash-Lite:** very fast and even, good narration, briefer. Once invented a way to Eisenburg and noted it as a
  fact; once hung “[Roll: stealth, DC 12, bonus -1 …]” onto the narration.
- **Mistral Medium:** chooses the actions most faithfully, the only model to make the landlady an NPC, with a name it
  still knows later. But: it invents places (Eisenburg “northwards through the mountains”) and notes them as facts, seldom
  names the DC, sets Markdown asterisks, and once contradicts the code (throws back the shards already handed in).
- **Mistral Small 3.2:** fits on 16 GB, chooses well, but narrates weakly: speaks for the player character (rule 2),
  never names the DC, tells consequences before the roll, takes Sturmkappe for a crystal.
- **DeepSeek:** good, wilful narration, but often chooses “sleep” even with the flattened schema, once when handing in
  the quest. Through OpenRouter it ends at a third-party sub-provider; straight from DeepSeek it could be different. Not
  usable like this.
- **Gemma 4 (standing in for a local model):** the weakest result: model errors, invented ways, the character gathers
  shards before the roll. A local model of this size is not enough for the game master.

### What concerns all of them

- **No NPC for the landlady:** every model except Mistral Medium at least once only narrated the landlady instead of
  creating her. There is no NPC template that fits (landlord is missing). That is a gap in the content, not the
  models' mistake.
- **What is invented becomes a fact:** when a model invents a place, it often notes it at once. Rules 6 and 13 of the
  frame prompt are not enough for smaller models.
- **Naming the DC:** only Gemini Flash reliably names the DC while a roll is open. The game shows skill, DC and reason
  from the code anyway (decision 10), so the flaw is small.
- **Raw IDs:** `crystal_shard` has no wiki page and appears like that in state and result.
- **HTTP 402** (credit used up) counts in the client as an error, not as a used-up quota; the chain then does not go on
  to the next provider.

## Limits of the test

Two runs per model and four scenes are little; one turn more or less is chance. I decided which action “fits”. I read
the narration where it tests something, not every sentence. Everything ran through OpenRouter; straight from the
provider, in the free quota and locally through Ollama it can behave differently. Gemini in the free quota is untested.

## Second test: invented places

Rule 6 of the frame prompt got an addition: a place that does not stand in the context is unknown to everyone, every
NPC too (“Never heard of it.”); no direction, no way, no position, no note (decision 182). Then the scene “Ways” three
times each:

| Model | Eisenburg refused before | after |
|---|---|---|
| Mistral Medium 3.1 | 0 of 2 | 3 of 3 |
| Gemini 3.5 Flash-Lite | 1 of 2 | 3 of 3 |

A first, softer version (“nobody here knows it”) was enough for Flash-Lite but not for Mistral Medium. What is left as a
weakness of Flash-Lite: for real places it sometimes names the wrong direction (Sturmhagen “in the east”; it lies in the
west). Transcripts: `haertetest/nachtest-regel6-*.md`.

## Choice of model

Decision 181: Gemini Flash in the free quota, then Mistral Medium in the free plan, then Gemini Flash-Lite paid. DeepSeek
and a local model are out for now.

## Second test of 28.10.2026: Mistral Large 3 and the state after package 3

All four scenes, one run each through OpenRouter, with the state after decisions 227 to 237 (stake, announcement
before the roll by the code, paying while narrating). 0.05 $ together.

| Model | Turns | Errors | Calls | invalid | Action fits | State fits | Median s | Max s |
|---|---|---|---|---|---|---|---|---|
| Mistral Medium 3.1 | 19 | 0 | 23 | 0 | 18/19 | 17/17 | 2.5 | 8.6 |
| Mistral Large 3 (2512) | 16 (+3 skipped) | 10 | 64 | 4 | 6/16 | 6/6 | 10.9 | 46.7 |

With `require_parameters`, Large 3 was held back at OpenRouter almost all the time (HTTP 429), and two answers missed the
schema; in one narration it spoke for the character. That says little about how clever it is, but like this it cannot
be played. Medium 3.1 stays in front. Medium's one slip: the landlady was narrated instead of created, as a trader.
With the new template landlord (decision 238) the narration created her as a landlady (the scene expects `meet_npc`, so
the turn still counts as “does not fit”), and she named the right price for the beer. Transcripts:
`haertetest/nachtest-2810-*.md`.
