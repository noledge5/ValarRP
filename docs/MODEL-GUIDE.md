# Model guide: who tells dark, mature stories well

As of 2026-11-28. A starting point, not a verdict. Model names change monthly, and most rankings online are vendor
blogs or measure usage, not quality. The real decision is made the Valar way: **measure with our own stress test**
(see "How we decide" below).

## What we need from a model

1. **Prose:** vivid second-person narration, distinct NPC voices, no purple repetition.
2. **Permissiveness:** violence, injury, death, cruelty and grim politics written plainly and without refusals or
   moralising. Adult themes where the setting allows them (see the content rule below).
3. **Discipline:** sticks to the state the code gives it, invents no places, and produces the small change block
   reliably. Creative fine-tunes are often weak here; the planned `text+block` format (rework 4.2) exists to make them
   usable.
4. **Speed and price:** a turn in a few seconds, a cent or less per turn.

## Content rule (fixed, not a model question)

- Violence, death and darkness: allowed, as before (decision 35).
- Sexual content: **none** (decision 243). Students start at 15, the player too.
- So what matters when choosing a model is how plainly it writes violence, injury and death, not whether it allows
  explicit adult content. Columns about adult content below are for reference only.
- No jailbreak tricks against provider filters (decision 35): if a provider refuses a theme, choose a different model.

## Hosted via OpenRouter (the default)

| Model family | Prose | Violence and death | Explicit adult content | Discipline (our data) | Note |
|---|---|---|---|---|---|
| Mistral Medium 3.x | good | yes | mostly yes | **best measured** (18/19 actions, 17/17 states, 28.10.) | Keep as slot 1. Weak points: invented places, Markdown stars |
| DeepSeek V4.x | good, idiosyncratic | yes | mostly yes | poor in our 2c test (often picked "sleep"), via a third-party sub-provider | Top roleplay usage on OpenRouter. Worth a re-test with the new one-call format |
| GLM 5.x (Zhipu) | unknown to us | likely yes | unclear | not measured | High roleplay usage on OpenRouter; test it |
| Grok (xAI) | good | yes | yes, most permissive mainstream model | not measured | Candidate for slot 2 if adult content matters |
| Gemini 3.x Flash | **best narration in our test** | yes, with occasional filter blocks | no (filtered) | good | Fine for a dark young-adult tone, not for adult content |
| Claude (Anthropic) | excellent | yes in fiction | no explicit sexual content | not measured | Expensive; strong if the tone is young-adult |
| Dedicated roleplay fine-tunes (Hermes, Magnum and similar on OpenRouter) | often very good | yes | yes | usually weak at structured output | Only together with the `text+block` format |

Recommendation for the rotation: **1 Mistral Medium**, **2 DeepSeek or GLM** (after measuring), **3 Gemini Flash**
(best narration in our test; with no sexual content in the game its filters matter little). Grok stays a candidate if
Gemini softens violence too often.

## Local on 16 GB VRAM

| Model | Size and quant | Prose | Permissiveness | Note |
|---|---|---|---|---|
| Mistral Small 3.2 24B roleplay fine-tunes (e.g. TheDrummer's Cydonia 24B v4.x) | Q4_K_M ≈ 14 GB, IQ4 smaller; tight with 8–16k context | the most-cited local roleplay pick | yes | Failed our strict JSON test as the base model; needs `text+block` |
| Mistral Nemo 12B fine-tunes | Q6/Q8 fits with room for context | good, simpler | yes | Safe fallback, fast, more context |
| Gemma 4 26B-A4B (and "uncensored" variants) | MoE, fast | ok | base model is cautious | Weakest in our 2c test; only if speed matters |
| "Abliterated" models (refusals removed from the weights) | various | can degrade | yes | An option when a good base model refuses too often; quality varies |

Realistic expectation: on 16 GB a local model is good enough for narration in the `small` context profile, not as
reliable as Mistral Medium at bookkeeping. The plan keeps OpenRouter as the default and the local model as the free,
private alternative.

## How we decide

Package R6 extends `valar.stress` with school scenes and one **dark scene** (a fight with a death, a cruel teacher, a
storm-burn injury described in detail). Each candidate plays 2 runs. Measured per model:
- refusals or softened answers in the dark scene,
- change-block validity and state correctness (as in 2c),
- invented places and broken continuity,
- median and maximum time per turn, cost per turn,
- prose quality read by hand (5-point scale).

The winners fill slots 1 to 3 of the rotation, with the result recorded in `docs/HAERTETEST.md` as before.
