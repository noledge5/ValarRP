# Towards a published game: review evaluation and priorities

Status: proposal, 2026-11-29. Not a decision yet; decisions follow in DECISIONS.md once the author agrees.

**Goal (the author's words):** publish ValarRP to a wide audience that wants a working, long-term, AI-supported RPG
with complete freedom, a persistent world and room to grow.

This document weighs an outside senior-developer review against the code as it is today (build `d40c4d3`,
decisions up to 262), keeps what holds, adds what the review missed for this goal, and orders the next steps.

## 1. What the review looked at

The review was written from an **old handover** (the Valar 1 crystal-rush era: PR #33, 1,142 tests, schema 12,
merchants, Gemini, three-step turns). It says so itself: no code was inspected. Its principles are sound; several of
its "confirmed issues" no longer exist, and some of its recommendations are already built.

## 2. The review, point by point

| Review point | Today | Verdict |
|---|---|---|
| Only `apply.py` writes state; validate structured changes, not prose | Holds. The model returns typed `changes`; each becomes an action that a resolver checks. | Keep, as the review says |
| Last action lost in three-step turns | Belonged to the old two-call path with "then" follow-ups. The default one-call turn has no such chain; refusals become visible corrections. | Obsolete; drop the old path for good |
| Narrator anticipates the roll's result | Rule 13 (text stops at the run-up), the code writes the announcement, copies are cut; the outcome is a second call. | Mostly solved; keep measuring |
| Idempotency: a retry must not pay twice | Every step has a request ID; a known ID returns the stored result without effect; a different input with the same ID is refused. | Already built |
| Transaction boundaries | Each action is one `BEGIN IMMEDIATE` transaction with a revision check. **A turn of several actions is not one transaction**: a crash in the middle leaves a half turn, and the exchange is recorded after. | **Valid, open** |
| Partial-failure policy | Explicit: every change stands or falls on its own; refusals are shown and fed back. | Exists; document it |
| Migration tests | Numbered migrations from schema 13 on, with tests that an old save keeps its data. | Already built |
| Invariants (no negative money, …) | Partly as database CHECK constraints and resolver rules; **no invariant checker over a whole campaign**. | **Valid, open** |
| Concurrent requests | One global lock around a whole turn, model calls included. Safe for one household; **one turn at a time for everyone**. | Valid, and for the publish goal a blocker |
| Backups | None. | **Valid, open, cheap** |
| Personality, memory, knowledge kept apart | Wants and fears (personality), shared memories per NPC (memory), notes as fact or rumour with source, wiki knowledge levels, secrets only through a won contest (knowledge). | Direction right; NPC knowledge of events elsewhere is missing |
| Memory lifecycle (layers, importance, summaries) | The model sees the last few memories per NPC and a chronicle of about 300 tokens. Older turns fall away; nothing is summarised or ranked. | **Valid, open; decisive for long play** |
| Autonomous world | Partial: the cast follows the timetable, the Cup moves at night, threads have events by day. Events do not react to what the player did; NPCs do not act on their own goals. | **Valid, open** |
| Three-layer economy | The academy feeds everyone; money is pocket money. | Later; not needed for the school |
| Long-run test suite (1,000+ turns, invariants, provider failures) | Unit and scenario tests with a fake model, real-model playtests of a few turns, replay and stress tools. **No long campaign is ever played through.** | **Valid; the most important point of the review** |
| "Build a 1,000-turn campaign that survives without inconsistencies" | Not done. | **Adopt as the next milestone** |

## 3. What the review missed for this goal

The review judges an engine. Publishing to a wide audience is a product question as well:

1. **One server is one world for one household.** There are no accounts, no per-player worlds (all characters share
   one campaign and one clock), no access control beyond Tailscale, and the global lock serialises everyone.
2. **Cost and who pays.** Each turn is one or two model calls. A long-term player makes thousands. There is no per-player
   cost measurement, no budget cap, and no decision between "bring your own key" and a hosted subscription.
3. **Growth needs content, and content is hand-written.** The world is one castle, one village, 26 people, one
   repeating week and seven threads for the first year. "Room to grow" means years two to seven, holidays, the land
   around the lake, new students and new secrets every term. Without a way to produce and check content at that rate,
   the game runs out after a few dozen hours, however stable the engine.
4. **Freedom inside a frame.** The timetable is the world, not a rail: the player may skip, sneak and leave. That is
   right. But "complete freedom" will also mean leaving the school's grounds, which the world does not hold yet.
5. **A public audience of teenagers' stories.** Students are 15. A wide audience needs a written content policy,
   input moderation, an age rating, and privacy handling for stored stories (EU players: GDPR).
6. **First hour and returning.** Character creation is minimal (R7 open), and a player who returns after a month gets
   no "previously" recap.
7. **Latency.** A turn takes several seconds without streaming (planned in R6).

## 4. Comparison with the current plan

The roadmap R0 to R8 is feature-driven for one player at home:

| Package | State | Under the publish goal |
|---|---|---|
| R0 to R5 | done | Foundation stands |
| R6 local models, streaming | open | Streaming moves up (latency); local models move down unless cost forces them |
| R7 UI, character creation | partly | Character creation and a return recap move up (first hour, retention) |
| R8 year-1 mystery, duels, outings | replaced in part by the hidden threads (262) | Duels and outings stay content; the threads become a **content pipeline** |
| — | not in the plan | Long-run harness, turn atomicity, backups, memory lifecycle, multi-player hosting, cost control, content policy |

**The plan is missing a reliability track and a product track.** Both matter more for the goal than further features.

## 5. Tier list

Ordered by how much a step moves the game toward the goal, and how much later steps depend on it.

### S: without these, publishing is irresponsible

1. **Long-run harness.** A bot plays scripted and generated campaigns of 1,000 turns and more against the fake model
   and recorded replies, and an **invariant checker** runs after every turn (money and charge never negative, an item
   in exactly one place, one location per character, no event twice, nobody acts while absent, notes only from what
   the character met). Live-model runs of a few hundred turns at intervals measure narrative drift. Milestone: a
   1,000-turn campaign without an invariant breach.
2. **A turn is atomic or resumable.** One transaction per turn (or a journal that finishes or undoes a half turn after
   a crash), and the exchange recorded in the same commit.
3. **Backups.** A daily copy of each save with rotation, and a tested restore.
4. **Memory lifecycle.** Summaries per day and per week in the chronicle, important events kept for good, a ranked
   long-term memory per NPC, so a player who has played 500 hours still meets a world that remembers what matters.

### A: what makes a long game work for many players

5. **Multi-player hosting.** Accounts, one world per player (or per group), a lock per world instead of one for all,
   hosting that scales beyond a NAS.
6. **Cost control.** Cost per turn measured and shown, a budget per player, a decision on keys (own key or hosted),
   the provider chain hardened.
7. **A world that reacts.** Thread events check state flags (the beast does not break out if it was moved), NPCs act
   on their wants when the player is absent, gossip spreads what NPCs saw.
8. **Content pipeline.** A written format and validators for terms, years, threads, people and places; tooling to
   draft content with a model and check it with the code; the second year as its first test.
9. **Content policy and safety.** Written rules for a teen cast, moderation of player input, age rating, privacy.
10. **First hour and return.** Character creation (origin, family, gift), a recap after a break.

### B: quality and retention

11. Progression loops: grades, standing with teachers, duels, the Cup's end of year.
12. Streaming and latency.
13. Observability: errors, corrections per turn, cost and latency per turn on a dashboard.
14. The narrative weak spots already found (the Old Wing hook in every scene, the people list overflowing at meals,
    summaries that invent progress).

### C: later

15. The land beyond the school, holidays, an economy beyond pocket money.
16. Local models (cost), a German version, shared multiplayer worlds.

### D: stop for now

- New special cases for the player's words without a measured need.
- More multi-step action chains (retire the old two-call path).
- More NPC memory detail before the memory lifecycle exists.
- A complex economy.

## 6. Proposed next three steps

1. Backups on the NAS (an evening's work) and the invariant checker run after every turn in the existing tests.
2. The long-run harness with a bot player against the fake model; then the first 1,000-turn run, and fix what breaks.
3. Turn atomicity and the memory lifecycle, measured with the harness before and after.

Product work (accounts, hosting, cost) starts once the 1,000-turn milestone holds.
