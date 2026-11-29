# Stress test R2: one call against two calls (2026-11-29)

`python -m valar.stress --modelle haertetest.toml --pipeline one_call|two_calls`, four scenes (guild hall, roads,
glass field, tavern), one run each, OpenRouter. Setting `valar1` (German). Decisions 252 and 253.

## First run (before the fixes of 253)

| Pipeline | Model | Turns | Calls | Invalid | Action fits | State fits | Median s | Cost $ |
|---|---|---|---|---|---|---|---|---|
| two calls | gemini-flash | 18 | 27 | 0 | 18/18 | 16/16 | 9.1 | 0.2205 |
| one call | gemini-flash | 19 | 25 | 0 | 16/19 | 14/17 | 11.7 | 0.1680 |
| two calls | deepseek-flash | 18 | 27 | 0 | 14/18 | 14/16 | 4.0 | 0.0214 |
| one call | deepseek-flash | 18 | 19 | 0 | 16/18 | 14/16 | 6.6 | 0.0116 |
| both | mistral-medium (3.1) | – | – | – | – | – | – | HTTP 404: gone from OpenRouter |

## Second run (after the fixes)

| Pipeline | Model | Turns | Calls | Invalid | Action fits | State fits | Median s | Cost $ |
|---|---|---|---|---|---|---|---|---|
| one call | gemini-flash | 19 | 24 | 0 | 14/19 | 14/17 | 10.1 | 0.2019 |
| one call | deepseek-flash | 18 | 20 | 0 | 14/18 | 13/16 | 5.9 | 0.0175 |
| one call | mistral-large-2512 | 19 | 28 | 3 | 16/19 | 13/17 | 6.5 | 0.0518 |
| two calls | mistral-large-2512 | 18 | 29 | 3 | 16/18 | 14/16 | 5.5 | 0.0564 |

## Reading

- **Not comparable by design:** handing in the guild quest (`submit_quest_items`) has no change in the one-call turn;
  quests go with the academy (REWORK-ACADEMY.md 3.4). That step and the money check after it fail for every one-call
  model (2 of the state misses each). "Gather" became an `attempt` with a find; the state check passed.
- **Two calls had its own failures:** DeepSeek chose `sleep` instead of `move` three times; Mistral Large never
  handed in the quest either.
- **Measured slips, fixed in 253:** a narration of just "x"; "niemand" as a name; "leaves" for someone who walks off;
  Gemini copying the code's roll announcement from the history; eating a ration as `hand_over`; DeepSeek listing
  eight bystanders as leaving.
- **Narration:** both pipelines read well; the one-call model knew the innkeeper's name four turns later. No run-up
  told the outcome of a roll.
- **Calls:** one call needs fewer calls with DeepSeek (20 vs 27) and Gemini (24 vs 27); with Mistral Large the same,
  because it often proposed rolls (routine and outcomes still take a second call).
