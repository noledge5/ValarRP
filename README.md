# ValarRP

A text roleplay game with a language model as game master, D&D style: you write freely what your character does, the
model narrates, and the code keeps the rules, the dice and the game state honest. Runs with a model over an API
(OpenRouter by default) or locally (Ollama, llama.cpp, LM Studio).

> **Rework in progress.** Valar is becoming a magic academy: you play a new student at Sturmfels, a castle
> college of storm magic (everyone there is an adult, decision 290). Plan and roadmap: [docs/REWORK-ACADEMY.md](docs/REWORK-ACADEMY.md). Since R3 the game is the
> academy (setting `academy`, the first week); the old crystal-rush setting `valar1` stays as test data. The previous
> README (German) is in [docs/archive/README-valar-1-de.md](docs/archive/README-valar-1-de.md).

- Decisions: [docs/DECISIONS.md](docs/DECISIONS.md) (from 241), archive of 1 to 240 in German:
  [docs/archive/DECISIONS-valar-1-de.md](docs/archive/DECISIONS-valar-1-de.md)
- Rules engine: [docs/RULES.md](docs/RULES.md)
- Which models to use: [docs/MODEL-GUIDE.md](docs/MODEL-GUIDE.md)

## Core idea

The model **proposes**, the code **decides the consequences**. Actions and effects are Pydantic models. Hard state
(money, items, location, time, skills) changes only through resolvers, and only `valar/apply.py` writes it. Every turn
has a `request_id` (a repeated request changes nothing), a revision check and one transaction (all or nothing).

## Roadmap

| Package | Content | Status |
|---|---|---|
| Valar 1 | Engine, rules, wiki, GM loop, web UI, model rotation, call log, replay, stress test (steps 1 to 4n) | done |
| R0 | Brief: decisions 241 to 248, archive, English docs, branch `rework/akademie` | done |
| R1 | Setting as data (`valar/settings/`), schema 13 with migrations, one open roll per character, provider chain hands over on errors, English rules doc | done |
| R2 | New turn: one call with proposed changes checked by the code, corrections, names instead of IDs, companions, routine without rolls, tap-to-roll; measured in [docs/STRESS-R2.md](docs/STRESS-R2.md) | done |
| R3 | Academy content: campus, Circles, teachers, classmates, timetable, English game; "The first week" playable | built; the author's playtest decides |
| R4 | Magic: formulas, charge, storm-burn; lessons teach formulas | built (decision 255); playtest with R3 |
| R5 | School systems: time blocks, calendar, standing, grades, threads, recap, repetition guard | |
| R6 | Local models: prose + data block, streaming, profiles, LAN access; new stress test | |
| R7 | UI: student creation, timetable, spellbook, relationships | |
| R8 | Year 1 mystery, duels, outings | |

## Run it on your PC

Python 3.12 is required (the system Python 3.11 cannot import `valar/llm.py`).

```bash
python -m venv .venv
.venv/Scripts/pip install pydantic pyyaml pytest   # Linux/macOS: .venv/bin/pip
.venv/Scripts/python -X utf8 -m valar.web --daten daten   # then open http://localhost:8000
```

On Windows, `start.bat` does the last step (local file, not in the repo).

The data folder holds the save `spiel.db`, the model settings `modelle.toml` (template: `modelle.example.toml`), keys
entered in the page (`schluessel.json`), changed budget limits (`budget.json`) and the call log (`protokoll.db`, 30
days). Without `modelle.toml` there is no game master and the command-line commands apply.

**Reports:** every turn has a "report" button (error, illogical, too hard, too easy, great, plus a sentence). Under
Settings → Log, "Export" downloads everything since the last export as `valar-protokoll-DATE-NR.json`. That file goes
into a **private** second repo, never this one.

## Model providers

Copy `modelle.example.toml` to `daten/modelle.toml` and check model names and prices with the provider. Keys go in the
environment or under Settings in the web page; they are never stored in the project, the database or the log.

```bash
export OPENROUTER_API_KEY=…   # default (decision 246)
export GEMINI_API_KEY=…       # Google project WITHOUT billing: free tier
export MISTRAL_API_KEY=…      # console.mistral.ai
```

`pipeline = "one_call"` (default) lets one call narrate and propose changes; `"two_calls"` is the old path.
Providers are tried in order. A provider that times out or answers 402, 429, 502, 503 or 504 rests for 5 minutes at the
end of the chain. Settings → "Check" pings a provider and shows whether key and model work. Local models: uncomment
the Ollama block at the end of `modelle.example.toml`.

Before changing the system prompt (`valar/spielleiter.md`), measure: replay reported turns with the old and new prompt.

```bash
git show HEAD:valar/spielleiter.md > old.md
python -m valar.replay --daten daten --gemeldet --prompt old.md --prompt valar/spielleiter.md --runden 3
python -m valar.stress --modelle haertetest.toml --aus OUTPUT_DIR    # stress test across models
```

## Deploy on the Synology

Docker on the Synology, reachable at home and over Tailscale. The Synology does not need the repo: CI builds
`ghcr.io/noledge5/valarrp` after every merge into the default branch, and the Synology pulls it.

1. Install **Container Manager** from the package center, and **Tailscale** for access on the go.
2. Create a folder, e.g. `docker/valarrp`, and put only [`docker-compose.yml`](docker-compose.yml) into it.
3. Create `daten` next to it and put [`modelle.example.toml`](modelle.example.toml) in it as `daten/modelle.toml`.
4. Create a file `.env` next to `docker-compose.yml`:

   ```bash
   VALAR_HOSTS=synology,synology.tailxxxx.ts.net,100.x.y.z,192.168.x.y
   PUID=1026
   PGID=100
   ```

   - `VALAR_HOSTS`: every name and address you type into the browser; the page rejects all others.
   - `PUID`/`PGID`: the numeric IDs of your Synology user, so the data folder is writable. Without a terminal: run a
     Task Scheduler script `id > /volume1/docker/valarrp/id.txt` once as your user.
5. Start: Container Manager → Project → Create, path `docker/valarrp` (or `docker compose up -d`).
6. Open `http://192.168.x.y:8000` at home, or `http://synology:8000` / `http://100.x.y.z:8000` over Tailscale, and
   enter the keys under Settings.

There is no login: never forward the port to the internet. If the Synology firewall is on, allow TCP 8000 for the home
network. **Updates:** after a merge CI rebuilds the image (about 5 minutes); Watchtower picks it up within 5 more
minutes (below). By hand: rebuild the project in Container Manager (`pull_policy: always` fetches the new version). The running version is
shown under Settings → Version.

**Automatic updates** (decision 259): the compose file runs Watchtower beside ValarRP. Every 5 minutes it looks for
a new image and restarts ValarRP with it; game data in `daten/` stays. It watches only containers labelled with scope
`valarrp`.

## Play without a model

```bash
python -m valar.cli --db spiel.db               # interactive; without a character, creation comes first
python -m valar.cli --db spiel.db < script.txt  # a whole run from a script
python -m valar.cli --db spiel.db --modell modelle.toml   # with the game master
```

Command words: `look`, `status`, `go`, `roll 14`, `help`, … (the old German words still work).

## World wiki and map

The wiki lives in [welt/](welt/index.md): one Markdown page per subject, fields at the top, text for the model below.
It can be opened as an Obsidian vault. Every change goes through a PR; CI checks the wiki.

```bash
python -m valar.wiki check                  # errors and hints
python -m valar.wiki index                  # rewrite index.md files
python -m valar.wiki import handover.txt    # add pages from a handover; never overwrites
python -m valar.geo check edited.geojson    # check a map edited in geojson.io
python -m valar.geo export > docs/testgebiet.geojson
```

## Tests

```bash
PYTHONUTF8=1 .venv/Scripts/python -m pytest -q
```

About 2,360 tests; the engine suite runs on the setting valar1, tests/academy runs in its own process with
VALAR_SETTING=academy. On Windows 3 fail by design (file mode 0600 twice, `Wolf.md` on a case-insensitive file system);
they pass on Linux and in CI.

## Layout

```text
valar/
  models.py      actions, effects, turn results (Pydantic)
  rules.py       rule tables and pure calculations; no database access
  setting.py     loads the setting (VALAR_SETTING, default academy) from settings/<name>/: rules.yaml, content.yaml,
                 world.md and an optional wiki/
  settings/      academy (Sturmfels, the default) and valar1 (the old crystal rush, test data)
  schedule.py    the academy's timetable: what is on now and next, where the cast is
  texts.py       code strings shown in the story
  content.py     shape and checks of the content (places, routes, quests, starting kits)
  db.py          schema and connection
  resolve.py     reads state, returns effects; never writes
  approach.py    how the character goes about a weighty roll: carefully, as said, all in, more charge (decision 389)
  practice.py    what the player's words practise or cast (decision 400); rules.py: the curve of experience
  apply.py       the only code that writes game state
  turns.py       submit_turn(): idempotency, revision, transaction
  queries.py     reads without a turn: look around, status
  context.py     what the model gets each turn, within a budget
  librarian.py   which sleeping entries of the world the player's words wake (decision 385); knowing.py: who knows them
  gathering.py   what grows wild around here and when, for whoever gathers it (decision 395)
  bonds.py       what two people are to each other: friend, ally, lover, enemy (decision 401); regard.py: what people think of the character, on the page
  table.py       who sits next to the character, food for later, who was asked to keep away (decision 397)
  drift.py       how the realms change week by week (decision 386), by what the character does (388) and decrees (391), from settings/academy/drift.yaml; drift_web.py: the author's sliders
  weeks.py       weeks that pass at once: the player's words, what the time brings, where it stops (decision 393)
  graduation.py  the final examination and what the powers offer whoever has passed (decision 392)
  search.py      full-text search (FTS5) over wiki sections
  wiki.py        world wiki: load, check, index, handovers
  geo.py         map as GeoJSON
  pictures.py    pictures from the author's ComfyUI; scene.py turns one moment of the story into words for it and finds
                 the pictures of the place and the people it is to follow (Ideogram 4.6)
  own_picture.py the author's own picture for a character, checked and stripped of a camera's notes (decision 401)
  ground.py      height, water, land and realm at any point of Valar (decision 384); static/gelaende.js is its twin
                 and paints the landscape beneath the map (390)
  plan.py        the college in metres: storeys and rooms, from settings/<name>/plan.yaml
  ties.py        every entry of the world and what play added, with their ties (decision 387); ties_web.py and static/netz.js draw it
  atlas.py       the map: what the page draws, what lies at a point, the author's own places
  static/        orte, bilder, filme: photographs of places and cast, loops (decision 345); karte.js draws the map
  sky.py         weather and light of the game for the pictures of the page (decision 408); static/himmel.js draws them,
                 wuerfel.js the die, leben.js and leben.css what else moves
  character.py   character creation
  llm.py         model client: provider chain, schema check, retries, cost and budget
  gm.py          the old game master (two calls), plus history, chronicle and result text both pipelines use
  cards.py       rule cards: the forms for rare changes stand in the task only when they are needed (decision 400)
  changes.py     the one-call reply: narration, proposed changes, roll; names matched to IDs
  turn_pipeline.py  the one-call game master (default): changes submitted as actions, corrections
  prompts/       storyteller.md, the English prompt of the one-call game master
  spielleiter.md system prompt
  cli.py, web.py, webview.py, static/   command line and web UI
  insight.py, insight_web.py   how each turn went between storyteller and engine; trades.py: faces for the nameless
  keys.py, journal.py, replay.py, stress.py   keys, call log, replay, stress test
tests/           scenario tests per step, unit/ per module
welt/            world wiki (OKF format)
docs/            decisions, rework plan, model guide, rules, stress-test results, archive/
```
