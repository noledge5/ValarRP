# ValarRP

Text roleplay game with a language model as game master; game state in SQLite. Python, Pydantic.

**Rework in progress** (branch `rework/akademie`): Valar becomes a magic academy. Plan and roadmap (packages R0 to
R8): [docs/REWORK-ACADEMY.md](docs/REWORK-ACADEMY.md).

- The great goal and the words for it: `CONTEXT.md` (decision 292). Prompt changes are measured on the
  off-the-rails bench (`python -m valar.bench`) before they ship.
- Read before any work: `README.md`, `docs/DECISIONS.md` (decisions from 241 on, plus what still applies from
  Valar 1), `docs/REWORK-ACADEMY.md`. Decisions 1 to 240 are archived in German in
  `docs/archive/DECISIONS-valar-1-de.md`; code comments cite them by number.
- Decisions change only through a new, explicit decision in `docs/DECISIONS.md`. Record every new decision there.
- Principle: the model proposes, the code decides the consequences. Hard state changes only through resolvers; only
  `apply.py` writes game state.
- The engine room (decision 301): the author edits prompts, messages, rules and data files in the app and leaves
  notes for Claude. Before working on ValarRP, read the open notes and what the author changed:
  `curl -s http://<synology>:8000/werkstatt/notizen.md` (or DATEN/werkstatt/notes.json). The author's versions win
  over built-in defaults; a new engine-room item is registered in `valar/engine.py`.
- Measure before changing a prompt: `valar.replay` and `valar.stress` (old against new).
- Documentation, code and identifiers are English. The game's language is the author's choice in the engine room
  (decision 305; live: German): player-facing strings go through `valar.ui.u` with German versions in `valar/i18n`
  (decision 307); strings the code parses or sends to the model stay English.
- Age and content (decision 290, replaces 243): Sturmfels is a college; the player character and every student are
  adults (first-years from 18). The engine sets no content rules of its own; the model's own judgment applies.
- Content in tests is test data, not fixed world content.
- Merging into the default branch means publishing: CI pushes the Docker image to ghcr.io and the Synology pulls it on
  rebuild (decision 188). The rework branch is merged only after the author has played the first slice (R3).
